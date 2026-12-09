"""As ações que o painel pode executar no acervo e no pipeline.

Duas, e as duas são **propostas que o humano confirma**: triar uma nota e disparar
um comando do ciclo. O chat pode sugerir; nada acontece sem clique.

Por que proposta e não execução direta: a única coisa que o painel escreve no vault
é a triagem, que é **julgamento humano**. Um modelo decidindo que um link é
`descartado` apagaria a informação que o acervo existe para guardar — e apagaria em
silêncio, porque `descartado` é estado terminal.

## A escrita da triagem é cirúrgica, de propósito

O caminho óbvio seria `frontmatter.split` → mexer no dicionário →
`frontmatter.compose`. Funciona, e reescreve o frontmatter inteiro: ordem
normalizada, escalares recitados, listas reformatadas. Para uma mudança de uma
palavra, isso põe em risco tudo que foi editado à mão no Obsidian.

Então a troca é de **uma linha**: acha `triagem:` dentro do bloco de frontmatter e
substitui só ela. O resto do arquivo — inclusive tudo abaixo de
`## Minhas notas` — sai byte a byte igual. O teste compara o arquivo antes e depois
para provar que a única diferença é a linha esperada.

Disparar comando é `python3 -m dlb <cmd>` em subprocess, e não chamada de função.
É o mesmo caminho do container e do terminal, então passa pelo mesmo `flock` e pelo
mesmo journal — um só lugar decide quem pode rodar, e o painel não é exceção.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from . import env_io, journal
from .config import Config
from .corpus import LINKS_DIR
from .models import AREAS, CATEGORIAS, TRIAGENS

MINHAS_NOTAS = "## Minhas notas"
COMENTARIO_FRONTEIRA = (
    "<!-- Daqui para baixo é seu. O pipeline nunca reescreve nada abaixo "
    "desta linha, nem com --force. -->"
)
NOTAS_MAX_CHARS = 100_000

# Comandos que o painel pode disparar. Lista branca curta e explícita: `sync` e
# `backfill` alimentam o acervo, `sintese` e `temas` só leem. Fora daqui,
# nada — `responder` é laço infinito, `migrar` reescreve nota em massa, e
# `ressurgir` **posta no Discord**, que é a única ação irreversível do projeto.
COMANDOS = {
    "sync": "captura o que chegou desde o último cursor",
    "backfill": "mastiga uma fatia do histórico",
    "sintese": "gera a síntese do período, se houver material novo",
    "temas": "relatório de conceitos — não escreve nada",
}

TIMEOUT_PADRAO_S = 1800.0


class Recusado(RuntimeError):
    """Ação que não vai acontecer, com o motivo em português."""


@dataclass
class Triagem:
    nota: str
    de: str
    para: str
    caminho: Path


@dataclass
class Avaliacao:
    nota: str
    de: int | None
    para: int | None
    caminho: Path


@dataclass
class NotasPessoais:
    nota: str
    texto: str
    caminho: Path


@dataclass
class Reclassificacao:
    nota: str
    categoria_de: str
    categoria_para: str
    area_de: str
    area_para: str
    caminho: Path


def _bloco_frontmatter(texto: str) -> tuple[int, int]:
    """Posições de início e fim do bloco `---`. `(-1, -1)` se não houver.

    Só o primeiro bloco conta: um `---` no meio do corpo é linha horizontal em
    markdown, e mexer nele seria editar o texto do humano.
    """
    if not texto.startswith("---\n"):
        return -1, -1
    fim = texto.find("\n---\n", 4)
    if fim == -1:
        return -1, -1
    return 4, fim + 1


def caminho_da_nota(cfg: Config, nome: str) -> Path:
    """Resolve o nome da nota dentro de `50_LINKS/`, recusando fuga de diretório.

    O nome vem de requisição HTTP. `../../.ssh/id_rsa` como "nota" não pode virar
    caminho — e a checagem é por `resolve()` e comparação de pai, não por filtro de
    substring, porque filtro de substring é jogo que não se ganha.
    """
    if not nome or nome != nome.strip() or "/" in nome or "\\" in nome:
        raise Recusado(f"nome de nota inválido: {nome!r}")
    diretorio = (Path(cfg.vault_path) / LINKS_DIR).resolve()
    alvo = (diretorio / f"{nome}.md").resolve()
    if alvo.parent != diretorio:
        raise Recusado("a nota tem de estar em 50_LINKS/")
    if not alvo.is_file():
        raise Recusado(f"não achei a nota {nome!r}")
    return alvo


def triar(cfg: Config, nome: str, para: str, hoje: str | None = None) -> Triagem:
    """Muda `triagem` de uma nota de link. Uma linha, nada mais.

    Também atualiza `atualizado`, que é o que o `ESQUEMA` do vault pede de quem
    mexe numa nota — e é o que faz o memo do painel reler só este arquivo.
    """
    if para not in TRIAGENS:
        raise Recusado(f"triagem '{para}' não existe. Use: {', '.join(TRIAGENS)}.")
    caminho = caminho_da_nota(cfg, nome)
    texto = caminho.read_text(encoding="utf-8")
    inicio, fim = _bloco_frontmatter(texto)
    if inicio == -1:
        raise Recusado("a nota não tem frontmatter — não sei onde escrever a triagem.")

    cabeca, meio, cauda = texto[:inicio], texto[inicio:fim], texto[fim:]
    if MINHAS_NOTAS in meio:
        # Só pode acontecer com arquivo corrompido, mas o custo de conferir é zero
        # e o custo de errar é escrever dentro do texto do humano.
        raise Recusado("frontmatter estranho: a fronteira do pipeline está dentro dele.")

    achado = re.search(r"^triagem:[ \t]*(.*)$", meio, re.M)
    if achado is None:
        raise Recusado("a nota não tem a propriedade `triagem` — não é nota de link.")
    de = achado.group(1).strip() or "(vazio)"
    if de == para:
        raise Recusado(f"{nome} já está em `{para}`.")

    novo_meio = meio[: achado.start()] + f"triagem: {para}" + meio[achado.end() :]
    novo_meio = re.sub(
        r"^atualizado:[ \t]*.*$",
        f"atualizado: {hoje or date.today().isoformat()}",
        novo_meio,
        count=1,
        flags=re.M,
    )

    temporario = caminho.with_suffix(".md.tmp")
    temporario.write_text(cabeca + novo_meio + cauda, encoding="utf-8")
    os.replace(temporario, caminho)
    return Triagem(nota=nome, de=de, para=para, caminho=caminho)


def avaliar(
    cfg: Config, nome: str, valor: int | None, hoje: str | None = None
) -> Avaliacao:
    """Atualiza `nota` (1..5 ou vazia) de uma nota de link. Edição cirúrgica.

    Mantém o resto do frontmatter e tudo abaixo de `## Minhas notas` byte a byte
    intactos, atualizando apenas `nota:` e `atualizado:`.
    """
    if valor is not None:
        if isinstance(valor, bool) or not isinstance(valor, int) or not (1 <= valor <= 5):
            raise Recusado("a nota deve ser um inteiro de 1 a 5 (ou vazia para limpar).")

    caminho = caminho_da_nota(cfg, nome)
    texto = caminho.read_text(encoding="utf-8")
    inicio, fim = _bloco_frontmatter(texto)
    if inicio == -1:
        raise Recusado("a nota não tem frontmatter — não sei onde escrever a avaliação.")

    cabeca, meio, cauda = texto[:inicio], texto[inicio:fim], texto[fim:]
    if MINHAS_NOTAS in meio:
        raise Recusado("frontmatter estranho: a fronteira do pipeline está dentro dele.")

    triagem_match = re.search(r"^triagem:[ \t]*.*\n", meio, re.M)
    if triagem_match is None:
        raise Recusado("a nota não tem a propriedade `triagem` — não é nota de link.")

    achado_nota = re.search(r"^nota:[ \t]*(.*)$", meio, re.M)
    if achado_nota is not None:
        bruto = achado_nota.group(1).strip()
        de = int(bruto) if re.fullmatch(r"[0-9]+", bruto) else None
        if de == valor:
            if valor is None:
                raise Recusado(f"{nome} já está sem nota.")
            raise Recusado(f"{nome} já está com nota {valor}.")
        linha_nova = f"nota: {valor}" if valor is not None else "nota:"
        novo_meio = meio[: achado_nota.start()] + linha_nova + meio[achado_nota.end() :]
    else:
        de = None
        if valor is None:
            raise Recusado(f"{nome} já está sem nota.")
        novo_meio = (
            meio[: triagem_match.end()]
            + f"nota: {valor}\n"
            + meio[triagem_match.end() :]
        )

    novo_meio = re.sub(
        r"^atualizado:[ \t]*.*$",
        f"atualizado: {hoje or date.today().isoformat()}",
        novo_meio,
        count=1,
        flags=re.M,
    )

    temporario = caminho.with_suffix(".md.tmp")
    temporario.write_text(cabeca + novo_meio + cauda, encoding="utf-8")
    os.replace(temporario, caminho)
    return Avaliacao(nota=nome, de=de, para=valor, caminho=caminho)


def salvar_notas(
    cfg: Config, nome: str, texto_notas: str, hoje: str | None = None
) -> NotasPessoais:
    """Grava o bloco humano abaixo de `## Minhas notas`, sem tocar no que o pipeline gerou.

    Atualiza apenas `atualizado:` no frontmatter e o conteúdo abaixo da fronteira
    `## Minhas notas` (preservando o comentário-fronteira quando existir).
    """
    if not isinstance(texto_notas, str):
        raise Recusado("as notas pessoais devem ser texto.")
    if len(texto_notas) > NOTAS_MAX_CHARS:
        raise Recusado(f"as notas pessoais passam do limite de {NOTAS_MAX_CHARS} caracteres.")

    caminho = caminho_da_nota(cfg, nome)
    texto = caminho.read_text(encoding="utf-8")
    inicio, fim = _bloco_frontmatter(texto)
    if inicio == -1:
        raise Recusado("a nota não tem frontmatter — não sei onde salvar as notas.")

    cabeca, meio, cauda = texto[:inicio], texto[inicio:fim], texto[fim:]
    if MINHAS_NOTAS in meio:
        raise Recusado("frontmatter estranho: a fronteira do pipeline está dentro dele.")

    if re.search(r"^triagem:[ \t]*.*$", meio, re.M) is None:
        raise Recusado("a nota não tem a propriedade `triagem` — não é nota de link.")

    limpo = texto_notas.replace("\r\n", "\n").strip()

    novo_meio = re.sub(
        r"^atualizado:[ \t]*.*$",
        f"atualizado: {hoje or date.today().isoformat()}",
        meio,
        count=1,
        flags=re.M,
    )

    m = re.search(r"^## Minhas notas[ \t]*$", cauda, re.M)
    if m is not None:
        resto = cauda[m.end() :]
        m_coment = re.match(r"\s*(<!--\s*Daqui para baixo é seu\.[^>]*-->)", resto, re.S)
        if m_coment is not None:
            comentario = m_coment.group(1)
            nova_cauda = (
                cauda[: m.end()]
                + "\n\n"
                + comentario
                + (f"\n\n{limpo}\n" if limpo else "\n")
            )
        else:
            nova_cauda = cauda[: m.end()] + (f"\n\n{limpo}\n" if limpo else "\n")
    else:
        nova_cauda = (
            cauda.rstrip()
            + f"\n\n{MINHAS_NOTAS}\n\n{COMENTARIO_FRONTEIRA}"
            + (f"\n\n{limpo}\n" if limpo else "\n")
        )

    temporario = caminho.with_suffix(".md.tmp")
    temporario.write_text(cabeca + novo_meio + nova_cauda, encoding="utf-8")
    os.replace(temporario, caminho)
    return NotasPessoais(nota=nome, texto=limpo, caminho=caminho)


def reclassificar(
    cfg: Config,
    nome: str,
    categoria: str | None = None,
    area: str | None = None,
    hoje: str | None = None,
) -> Reclassificacao:
    """Atualiza `categoria:` e/ou tag `area/...` no frontmatter de uma nota de link.

    Edição cirúrgica: altera apenas as linhas correspondentes e `atualizado:`,
    preservando o restante do frontmatter e tudo abaixo de `## Minhas notas`
    byte a byte intactos.
    """
    if categoria is None and area is None:
        raise Recusado("informe categoria ou área para atualizar.")
    if categoria is not None and (not isinstance(categoria, str) or categoria not in CATEGORIAS):
        raise Recusado(f"categoria '{categoria}' não existe. Use: {', '.join(CATEGORIAS)}.")
    if area is not None and (not isinstance(area, str) or area not in AREAS):
        raise Recusado(f"área '{area}' não existe. Use: {', '.join(AREAS)}.")

    caminho = caminho_da_nota(cfg, nome)
    texto = caminho.read_text(encoding="utf-8")
    inicio, fim = _bloco_frontmatter(texto)
    if inicio == -1:
        raise Recusado("a nota não tem frontmatter — não sei onde reclassificar.")

    cabeca, meio, cauda = texto[:inicio], texto[inicio:fim], texto[fim:]
    if MINHAS_NOTAS in meio:
        raise Recusado("frontmatter estranho: a fronteira do pipeline está dentro dele.")

    triagem_match = re.search(r"^triagem:[ \t]*.*\n", meio, re.M)
    if triagem_match is None:
        raise Recusado("a nota não tem a propriedade `triagem` — não é nota de link.")

    cat_match = re.search(r"^categoria:[ \t]*(.*)$", meio, re.M)
    categoria_de = cat_match.group(1).strip().strip("\"'") if cat_match is not None else ""

    area_de = ""
    area_linha_match = re.search(
        r'^([ \t]*-[ \t]*)(["\']?)(area/[^"\'\s]+)\2([ \t]*)$', meio, re.M
    )
    if area_linha_match is not None:
        area_de = area_linha_match.group(3)
    else:
        tags_inline_match = re.search(r"^tags:[ \t]*\[([^\]]*)\]", meio, re.M)
        if tags_inline_match is not None:
            area_in_match = re.search(r'area/[^\s,\]"\']+', tags_inline_match.group(1))
            if area_in_match is not None:
                area_de = area_in_match.group(0)

    novo_meio = meio

    if categoria is not None and categoria != categoria_de:
        cat_atual = re.search(r"^categoria:[ \t]*(.*)$", novo_meio, re.M)
        if cat_atual is not None:
            novo_meio = (
                novo_meio[: cat_atual.start()]
                + f"categoria: {categoria}"
                + novo_meio[cat_atual.end() :]
            )
        else:
            tm = re.search(r"^triagem:[ \t]*.*\n", novo_meio, re.M)
            assert tm is not None
            novo_meio = (
                novo_meio[: tm.end()]
                + f"categoria: {categoria}\n"
                + novo_meio[tm.end() :]
            )

    if area is not None and area != area_de:
        m_linha = re.search(
            r'^([ \t]*-[ \t]*)(["\']?)(area/[^"\'\s]+)\2([ \t]*)$', novo_meio, re.M
        )
        if m_linha is not None:
            novo_meio = (
                novo_meio[: m_linha.start(3)]
                + area
                + novo_meio[m_linha.end(3) :]
            )
        else:
            m_inline = re.search(r"^tags:[ \t]*\[([^\]]*)\]", novo_meio, re.M)
            if m_inline is not None:
                conteudo_inline = m_inline.group(1)
                m_area_in = re.search(r'area/[^\s,\]"\']+', conteudo_inline)
                if m_area_in is not None:
                    ini = m_inline.start(1) + m_area_in.start()
                    fim_in = m_inline.start(1) + m_area_in.end()
                    novo_meio = novo_meio[:ini] + area + novo_meio[fim_in:]
                elif not conteudo_inline.strip():
                    novo_meio = (
                        novo_meio[: m_inline.start()]
                        + f"tags:\n  - {area}"
                        + novo_meio[m_inline.end() :]
                    )
                else:
                    novo_meio = (
                        novo_meio[: m_inline.end(1)]
                        + f", {area}"
                        + novo_meio[m_inline.end(1) :]
                    )
            else:
                m_bloco = re.search(r"^tags:[ \t]*\n", novo_meio, re.M)
                if m_bloco is not None:
                    novo_meio = (
                        novo_meio[: m_bloco.end()]
                        + f"  - {area}\n"
                        + novo_meio[m_bloco.end() :]
                    )
                else:
                    sep = "" if (not novo_meio or novo_meio.endswith("\n")) else "\n"
                    novo_meio = novo_meio + f"{sep}tags:\n  - {area}\n"

    if novo_meio == meio:
        raise Recusado(f"{nome} já está com essa classificação.")

    novo_meio = re.sub(
        r"^atualizado:[ \t]*.*$",
        f"atualizado: {hoje or date.today().isoformat()}",
        novo_meio,
        count=1,
        flags=re.M,
    )

    temporario = caminho.with_suffix(".md.tmp")
    temporario.write_text(cabeca + novo_meio + cauda, encoding="utf-8")
    os.replace(temporario, caminho)
    return Reclassificacao(
        nota=nome,
        categoria_de=categoria_de,
        categoria_para=categoria or categoria_de,
        area_de=area_de,
        area_para=area or area_de,
        caminho=caminho,
    )


@dataclass
class Execucao:
    comando: str
    ok: bool
    codigo: int | None
    saida: str
    recusado: bool = False


def rodar(cfg: Config, comando: str, timeout: float = TIMEOUT_PADRAO_S) -> Execucao:
    """Dispara um comando do ciclo por subprocess. Nunca levanta.

    `python3 -m dlb <cmd>`, e não `cmd_sync(cfg, args)`: assim o job passa pelo
    `main()`, que é onde vivem o `flock` e o journal. Chamar a função direto daqui
    seria um segundo caminho de execução — e o segundo caminho é o que não tem
    proteção, sempre.

    Código 3 é recusa pelo lock, e recusa não é falha: é o sistema se protegendo
    porque outra execução está no ar.
    """
    if comando not in COMANDOS:
        return Execucao(comando, False, None, f"comando '{comando}' não é permitido pelo painel.")
    raiz = Path(cfg.env_path).parent
    try:
        saida = subprocess.run(
            [sys.executable, "-m", "dlb", comando],
            cwd=str(raiz),
            # O filho relê o `.env` sozinho, e para isso o ambiente do painel não
            # pode ficar na frente — ver `env_io.ambiente_limpo`. Sem isto, salvar
            # o token na tela e clicar aqui ainda recusava com "DISCORD_TOKEN não
            # definido", porque o painel subiu com o vazio do `.env.example` e
            # `setdefault` não sobrescreve string vazia.
            env=env_io.ambiente_limpo(cfg.env_path),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return Execucao(
            comando, False, None,
            f"o comando passou de {int(timeout)}s e foi abandonado. O journal tem o run.",
        )
    except OSError as exc:
        return Execucao(comando, False, None, str(exc))

    texto = ((saida.stdout or "") + (saida.stderr or "")).strip()
    return Execucao(
        comando=comando,
        ok=saida.returncode == 0,
        codigo=saida.returncode,
        saida="\n".join(texto.splitlines()[-40:]) or "(sem saída)",
        recusado=saida.returncode == 3,
    )


def propostas(pergunta: str, resposta_texto: str, usados: list[dict]) -> list[dict]:
    """O que o chat pode oferecer depois de responder. Só oferece.

    Heurística deliberadamente boba, e boba é a qualidade certa aqui: o que decide
    é o clique do humano, então esforço em adivinhar melhor só produziria sugestão
    mais convincente para uma decisão que não é da máquina.

    - notas citadas na resposta → oferecer marcar como `lido` ou `aplicado`;
    - pergunta que fala de captura recente → oferecer rodar `sync`.
    """
    saida: list[dict] = []
    for u in usados[:5]:
        saida.append(
            {
                "tipo": "triagem",
                "nota": u.get("nome"),
                "rotulo": f"marcar “{(u.get('titulo') or u.get('nome') or '')[:60]}” como",
                "opcoes": ["lido", "aplicado", "descartado"],
            }
        )
    gatilhos = ("hoje", "agora", "última", "ultima", "recente", "novo", "novos", "atualiz")
    if any(g in (pergunta or "").lower() for g in gatilhos):
        saida.append(
            {
                "tipo": "comando",
                "comando": "sync",
                "rotulo": "a pergunta é sobre o que chegou agora — rodar um sync antes?",
            }
        )
    return saida
