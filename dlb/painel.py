"""O painel: segunda face da CLI que já existe, servida pela biblioteca padrão.

Quatro dos cinco objetivos do painel são **projeção de dado que o sistema já
produz** — o acervo está em `50_LINKS/`, o cursor em `.state/`, a agenda no
`docker/scheduler.sh`, a configuração no `.env`. O único que era buraco de
verdade, o histórico de execução, ganhou `dlb/journal.py`. Daí este arquivo não
ter regra de negócio: ele lê, monta HTML e sai da frente.

**Roda no host, não em container.** Disparar `docker compose up` de dentro de um
container exigiria montar `/var/run/docker.sock`, o que é root no host — por um
botão de conveniência, num processo que também vai ter chat de LLM. O painel roda
onde o `dlb.sh` roda.

**Bind em `127.0.0.1`.** `http.server` não tem timeout de leitura nem limite de
conexão: como servidor de borda é inaceitável, e isso não se disfarça. Expor no IP
da tailnet exige proxy real na frente, e o comando **recusa** subir fora de
loopback justamente para essa decisão não ser tomada por descuido.

Somente leitura nesta fase: qualquer método que não seja GET ou HEAD é 405. O que
escreve entra depois, junto da fronteira de mutação (`Origin`, CSRF, token) — e
não antes, para não haver uma janela em que exista botão e não exista guarda.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import signal
import socket
import subprocess
import threading
import time
from dataclasses import dataclass
from datetime import date, datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import (
    acoes,
    agenda,
    chat as chat_mod,
    compose,
    env_io,
    gestor,
    journal,
    painel_dados,
    painel_schema,
    ressurgir as ressurgir_mod,
    sintese as sintese_mod,
    svg,
    temas as temas_mod,
)
try:
    from . import nostr_auth
except ImportError:  # pragma: no cover — módulo opcional criado em paralelo (Frente A)
    nostr_auth = None  # type: ignore[assignment]
from . import nostr_connect, ws
from .acervo import Acervo, filtrar, resumo
from .config import Config, ConfigError
from .models import AREAS, CATEGORIAS, TRIAGENS
from .render import Raw, bento_card, escapar, juntar, lista, pagina, rolagem, substituir, tabela


def _modulo_nostr():
    global nostr_auth
    if nostr_auth is None:
        try:
            from . import nostr_auth as _mod
            nostr_auth = _mod
        except ImportError:
            return None
    return nostr_auth

ESTATICOS = Path(__file__).parent / "static"
FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"

# Só estes nomes são servidos de `static/`. Lista branca em vez de sanear o
# caminho: `..%2f` e amigos são um jogo que não se ganha por filtro.
ARQUIVOS_ESTATICOS = {
    "painel.css": "text/css; charset=utf-8",
    "painel.js": "application/javascript; charset=utf-8",
}

# Mesma regra de lista branca para o explorador interativo em `frontend/`.
ARQUIVOS_FRONTEND = {
    "index.html": "text/html; charset=utf-8",
    "src/styles/tokens.css": "text/css; charset=utf-8",
    "src/styles/layout.css": "text/css; charset=utf-8",
    "src/styles/components.css": "text/css; charset=utf-8",
    "src/data/taxonomy.js": "application/javascript; charset=utf-8",
    "src/data/demoData.js": "application/javascript; charset=utf-8",
    "src/state/api.js": "application/javascript; charset=utf-8",
    "src/state/searchEngine.js": "application/javascript; charset=utf-8",
    "src/state/store.js": "application/javascript; charset=utf-8",
    "src/state/urlPresets.js": "application/javascript; charset=utf-8",
    "src/components/charts.js": "application/javascript; charset=utf-8",
    "src/components/views.js": "application/javascript; charset=utf-8",
    "src/components/inspector.js": "application/javascript; charset=utf-8",
    "src/components/exporters.js": "application/javascript; charset=utf-8",
    "src/components/triageAndRediscover.js": "application/javascript; charset=utf-8",
    "src/components/omniboxAndStatus.js": "application/javascript; charset=utf-8",
    "src/main.js": "application/javascript; charset=utf-8",
}

LOOPBACK = {"127.0.0.1", "::1", "localhost"}

COOKIE = "dlb_painel"

# Teto do corpo de um POST. O formulário de configuração inteiro, com as 55 chaves
# preenchidas, não passa de alguns KB — 256 KB é folga de duas ordens de grandeza
# e ainda impede que alguém prenda memória mandando um corpo infinito.
CORPO_MAXIMO = 256 * 1024

# Tempo real do dashboard. Cinco segundos porque nada aqui muda mais rápido: o
# heartbeat do sync é escrito a cada ciclo de horas, e o relógio da tela é
# atualizado no **cliente**, sem rede. Um segundo custaria cinco vezes mais e não
# mostraria nada novo.
SSE_INTERVALO_S = 5.0

# `ThreadingHTTPServer` gasta uma thread por conexão, e SSE não fecha. Quatro é
# folga para um usuário com abas abertas; sem teto, aba recarregada mil vezes
# viraria mil threads.
SSE_MAXIMO = 4

# Relay embutido do Nostr Connect (`/nostr-relay`). Cada conexão do Amber prende
# uma thread enquanto está aberta — mesmo raciocínio do teto do SSE. Um login usa
# uma conexão por alguns segundos; oito é folga para reconexão e várias abas.
RELAY_MAXIMO = 8
RELAY_PING_S = 30.0
RELAY_OCIOSO_S = 300.0     # sem mensagem por 5 min: a sessão de login já expirou
RELAY_VIDA_S = 900.0       # teto absoluto de uma conexão

VERSAO_APP = "2.0.0"
_CACHE_BUILD: dict | None = None


def info_build() -> dict:
    """Versão da aplicação, commit e instante do build (em cache por processo).

    Ordem de leitura:
      1. `dlb/_build.json` gravado no build da imagem Docker (`prod`);
      2. variáveis `DLB_BUILD_COMMIT` / `DLB_BUILD_DATE`;
      3. `git rev-parse --short HEAD` quando rodando direto do clone no host.
    """
    global _CACHE_BUILD
    if _CACHE_BUILD is not None:
        return dict(_CACHE_BUILD)

    commit = ""
    build_em = ""

    meta_build = Path(__file__).parent / "_build.json"
    if meta_build.is_file():
        try:
            bruto = json.loads(meta_build.read_text(encoding="utf-8"))
            commit = str(bruto.get("commit") or "").strip()
            build_em = str(bruto.get("build_em") or "").strip()
        except (OSError, ValueError):
            pass

    if not commit:
        commit = (os.environ.get("DLB_BUILD_COMMIT") or "").strip()
    if not build_em:
        build_em = (os.environ.get("DLB_BUILD_DATE") or "").strip()

    if not commit or commit == "dev":
        try:
            saida = subprocess.run(
                ["git", "rev-parse", "--short", "HEAD"],
                cwd=str(Path(__file__).resolve().parent.parent),
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
            if saida.returncode == 0 and saida.stdout.strip():
                commit = saida.stdout.strip()
        except OSError:
            pass

    commit = commit or "dev"
    rotulo = f"v{VERSAO_APP} · {commit}"
    _CACHE_BUILD = {
        "versao": VERSAO_APP,
        "commit": commit,
        "build_em": build_em,
        "rotulo": rotulo,
    }
    return dict(_CACHE_BUILD)


class Erro(RuntimeError):
    """Falha que o comando reporta como mensagem, não como traceback."""


# --------------------------------------------------------------------- leitura


def _idade(caminho: Path) -> float | None:
    """Segundos desde o instante gravado no arquivo de heartbeat.

    O agendador escreve `date +%s` **só depois de um sync com código 0**, então
    heartbeat velho significa "o último sync falhou ou o agendador morreu" — não
    "o container está de pé". É a diferença entre monitorar processo e monitorar
    resultado, e é por isso que o painel usa este arquivo em vez de perguntar ao
    Docker se o container existe.
    """
    try:
        return max(0.0, time.time() - float(caminho.read_text(encoding="utf-8").strip()))
    except (OSError, ValueError):
        return None


def _mtime_ns(caminho: Path) -> int:
    try:
        return caminho.stat().st_mtime_ns
    except OSError:
        return 0


def _humano(segundos: float | None) -> str:
    if segundos is None:
        return "nunca"
    if segundos < 90:
        return f"{int(segundos)} s"
    if segundos < 5400:
        return f"{int(segundos // 60)} min"
    if segundos < 172800:
        return f"{segundos / 3600:.1f} h"
    return f"{int(segundos // 86400)} d"


@dataclass
class Instantaneo:
    """Fotografia consistente de uma requisição: cada fonte em disco é lida uma vez."""

    entradas: list
    leitura: dict
    versao_tupla: tuple[int, int]
    versao_acervo: str
    resumo_acervo: dict
    heartbeats: dict
    indice_runs: dict
    lock: dict | None
    env: dict[str, str]
    cursores: list[dict]


class Estado:
    """Tudo que o painel mostra, lido do disco sob demanda e memorizado por assinatura.

    Nenhuma memorização usa TTL: toda entrada é chaveada por assinatura de disco
    (`(mtime_ns, size, ino)` ou `mtime_ns` do diretório `runs/`), garantindo
    invalidação instantânea assim que o arquivo muda.
    """

    PULSO_JANELA_S = 2.0

    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.acervo = Acervo(cfg.vault_path)
        self._trava = threading.Lock()
        self._trava_pulso = threading.Lock()
        self._ultimo_pulso: dict | None = None
        self._ultimo_pulso_em: float = 0.0
        self._resumo_versao: tuple[int, int] | None = None
        self._resumo_cache: dict | None = None

        # O chat reusa o memo do acervo: perguntar não relê 77 arquivos se nada
        # mudou, e a resposta sai do mesmo dado que a tela do acervo mostra.
        self.chat = chat_mod.Chat(cfg, self.links)

        # Agregados do dashboard, memorizados por versão do acervo. É o que faz o
        # tempo real custar 0,3 ms por tick em vez de 5 ms: enquanto nenhuma nota
        # muda, o dicionário volta como está.
        self.agregado = painel_dados.Agregado()

        # Instante em que este processo subiu, para o painel dizer desde quando
        # está de pé sem depender do journal.
        self.subiu_em = time.time()

        # Token de CSRF por processo. Sem cookie e sem sessão: o token vai no
        # formulário, e uma página de outro site não consegue lê-lo por causa da
        # política de mesma origem. É o que impede um POST cego de fora — que é o
        # modelo de ameaça real aqui (navegador hostil na mesma máquina), não DoS.
        self.csrf = secrets.token_urlsafe(32)

        # Resultado do último POST, mostrado no GET seguinte. POST-redirect-GET
        # existe para F5 no navegador não reenviar o formulário ao recarregar.
        self.ultimo_aviso: Raw = Raw("")

        # Sessões abertas, em memória. Reiniciar o painel derruba todas, e isso é
        # aceitável: são segundos para entrar de novo, e guardar sessão em disco
        # pediria decidir expiração, rotação e onde o arquivo mora — peça a mais
        # para um painel de um usuário.
        self.sessoes: set[str] = set()

        mod_nostr = _modulo_nostr()
        self.desafios_nostr = mod_nostr.GerenciadorDesafios() if mod_nostr is not None else None
        # Login por QR (NIP-46). O desafio e a validação final são os mesmos do
        # login NIP-07/NIP-55: o Nostr Connect só muda o caminho até a assinatura.
        self.connect = nostr_connect.GerenciadorConnect(self.criar_desafio_nostr, self.entrar_nostr)

    def _garantir_desafios_nostr(self):
        if self.desafios_nostr is None:
            mod_nostr = _modulo_nostr()
            if mod_nostr is not None:
                self.desafios_nostr = mod_nostr.GerenciadorDesafios()
        return self.desafios_nostr

    @property
    def nostr_habilitado(self) -> bool:
        return bool(getattr(self.cfg, "painel_nostr_npubs", ()))

    @property
    def exige_token(self) -> bool:
        return bool(self.cfg.painel_token or getattr(self.cfg, "painel_nostr_npubs", ()))

    def hosts_aceitos(self, endereco_de_bind: str = "") -> set[str]:
        """Nomes que este painel responde. Fora deles, 421.

        Três origens, e nenhuma é adivinhação:

        - **loopback e o endereço de bind** — o que o próprio servidor atende;
        - **o hostname da máquina** — é o que se digita numa tailnet com MagicDNS
          (`http://maquina:8765`), e um atacante não controla esse nome, então
          aceitá-lo não abre o caminho de rebinding;
        - **`PAINEL_HOSTS`** — para nome completo de MagicDNS ou domínio de proxy,
          declarado por quem opera em vez de deduzido por mim.
        """
        aceitos = set(LOOPBACK) | {"0.0.0.0", "[::]"}
        if endereco_de_bind:
            aceitos.add(str(endereco_de_bind).lower().strip("[]"))
        for nome in (socket.gethostname(), socket.getfqdn()):
            if nome:
                aceitos.add(nome.lower().rstrip("."))
        for extra in (self.cfg.painel_hosts or "").split(","):
            limpo = extra.strip().lower().rstrip(".")
            if limpo:
                aceitos.add(limpo)
        return aceitos

    def entrar(self, token: str) -> str | None:
        """Confere o token e abre sessão. `None` se não bateu.

        `hmac.compare_digest` porque comparar segredo com `==` vaza o tamanho do
        prefixo comum pelo tempo de resposta. É barato de fazer certo.
        """
        if not self.cfg.painel_token:
            return None
        if not hmac.compare_digest(token or "", self.cfg.painel_token):
            return None
        sessao = secrets.token_urlsafe(32)
        self.sessoes.add(sessao)
        return sessao

    def criar_desafio_nostr(self, host: str = "") -> dict | None:
        """Gera um desafio Nostr de uso único (NIP-98/NIP-55/NIP-07)."""
        desafios = self._garantir_desafios_nostr()
        if desafios is None:
            return None
        return desafios.criar(host=host)

    def entrar_nostr(self, evento: dict, host: str = "") -> tuple[str | None, str, str]:
        """Valida evento assinado Nostr contra `PAINEL_NOSTR_NPUBS` e abre sessão."""
        npubs = getattr(self.cfg, "painel_nostr_npubs", ())
        if not npubs:
            return (
                None,
                "",
                "Autenticação Nostr/Amber não está configurada (defina PAINEL_NOSTR_NPUBS no .env).",
            )
        mod = _modulo_nostr()
        desafios = self._garantir_desafios_nostr()
        if mod is None or desafios is None:
            return None, "", "Módulo nostr_auth indisponível neste servidor."

        res = desafios.validar_e_consumir(evento, npubs, host_esperado=host)
        if isinstance(res, tuple):
            if len(res) == 3:
                ok, pubkey, motivo = bool(res[0]), str(res[1] or ""), str(res[2] or "")
            else:
                ok = bool(res[0])
                segundo = str(res[1] or "") if len(res) > 1 else ""
                pubkey, motivo = (segundo, "") if ok else ("", segundo)
        else:
            ok = bool(getattr(res, "ok", False))
            pubkey = str(getattr(res, "pubkey", "") or "")
            motivo = str(getattr(res, "motivo", "") or getattr(res, "erro", "") or "")

        if not ok:
            motivo = motivo or "Assinatura Nostr recusada."
            if "não autorizada" in motivo:
                # Dizer QUAL chave assinou é o que permite resolver: o Amber pode
                # ter várias contas e assinar com outra. É chave pública — mostrar
                # não expõe nada; e só aparece para quem acabou de assinar.
                pub = evento.get("pubkey") if isinstance(evento, dict) else None
                try:
                    motivo += f" Quem assinou: {mod.codificar_npub(pub)}."
                except (TypeError, ValueError):
                    pass
            return None, "", motivo

        sessao = secrets.token_urlsafe(32)
        self.sessoes.add(sessao)
        npub = pubkey if pubkey.startswith("npub1") else mod.codificar_npub(pubkey)
        return sessao, npub, ""

    def sessao_valida(self, cookie: str) -> bool:
        return any(hmac.compare_digest(cookie or "", s) for s in self.sessoes)

    # `ThreadingHTTPServer` atende em paralelo, e o memo do acervo é um dict
    # compartilhado. A leitura em si é barata; serializar evita duas threads
    # relerem o mesmo arquivo e brigarem pelo `del` do que foi apagado.
    def links(self):
        with self._trava:
            return self.acervo.links()

    def _links_e_leitura(self) -> tuple[list, dict]:
        with self._trava:
            entradas = self.acervo.links()
            leitura = dict(vars(self.acervo.ultima))
        return entradas, leitura

    def resumo_de(self, entradas: list, versao_tupla: tuple[int, int] | None = None) -> dict:
        """Resumo do acervo memorizado pela versão `(n, max_mtime_ns)` — ZERO TTL."""
        v = versao_tupla if versao_tupla is not None else painel_dados.versao(entradas)
        with self._trava:
            if self._resumo_versao == v and self._resumo_cache is not None:
                return self._resumo_cache
        calc = resumo(entradas)
        with self._trava:
            self._resumo_versao = v
            self._resumo_cache = calc
        return calc

    def heartbeats(self) -> dict:
        state = Path(self.cfg.state_dir)
        return {
            "sync": _idade(state / "heartbeat"),
            "responder": _idade(state / "heartbeat-responder"),
        }

    def cursores(self) -> list[dict]:
        """Um por canal configurado, com o que o cursor sabe.

        Lê pelo `Store` em vez de abrir o JSON à mão para o painel nunca
        discordar da CLI sobre o formato do estado.
        """
        from .state import Store

        store = Store(Path(self.cfg.state_dir))
        saida = []
        for channel_id in self.cfg.channel_ids:
            st = store.load(channel_id)
            saida.append(
                {
                    "canal": channel_id,
                    "nome": self.cfg.channel_names.get(channel_id) or st.channel_name or "",
                    "ultima_mensagem": st.last_message_id,
                    "ultimo_run": st.last_run,
                    "backfill_cursor": st.backfill_after,
                    "backfill_concluido": st.backfill_done,
                }
            )
        return saida

    def execucoes(
        self,
        limite: int | None = 30,
        comando: str | None = None,
        idx: dict | None = None,
    ) -> list[dict]:
        fonte = idx if idx is not None else journal.indice(self.cfg.state_dir)
        runs = fonte["runs"]
        if comando is not None:
            runs = [r for r in runs if r.get("comando") == comando]
        return list(runs[:limite]) if limite is not None else list(runs)

    # Os quatro comandos do ciclo do agendador. O painel mostra "última vez" de
    # cada um porque três deles não escrevem heartbeat nenhum — sem isto, um
    # backfill que falha todo dia falharia em silêncio.
    CICLO = ("sync", "backfill", "sintese", "ressurgir")

    def ultimos(self, idx: dict | None = None) -> dict:
        fonte = idx if idx is not None else journal.indice(self.cfg.state_dir)
        ult = fonte["ultimos"]
        return {cmd: ult.get(cmd) for cmd in self.CICLO}

    def lock(self) -> dict | None:
        return journal.dono(self.cfg.state_dir, "canais")

    def instantaneo(self) -> Instantaneo:
        """Captura única por requisição: evita listagens repetidas de `runs/` e `.env`."""
        entradas, leitura = self._links_e_leitura()
        v_tupla = painel_dados.versao(entradas)
        v_str = f"{v_tupla[0]}-{v_tupla[1]}"
        return Instantaneo(
            entradas=entradas,
            leitura=leitura,
            versao_tupla=v_tupla,
            versao_acervo=v_str,
            resumo_acervo=self.resumo_de(entradas, v_tupla),
            heartbeats=self.heartbeats(),
            indice_runs=journal.indice(self.cfg.state_dir),
            lock=self.lock(),
            env=env_io.ler_memo(self.cfg.env_path),
            cursores=self.cursores(),
        )

    def agenda(self) -> dict:
        """A grade, com as duas colunas: o que o `.env` diz e o que o container tem.

        `restart` não relê o `.env` (commit `4ee85aa`), então as duas podem
        discordar — e quem manda é o container. Mostrar só o arquivo seria o
        painel mentir sobre a grade, que é o risco número 1 desta tela.
        """
        do_arquivo = env_io.ler_memo(self.cfg.env_path)
        inspecao = compose.inspecionar()
        ativo, fonte = compose.ambiente_ativo(do_arquivo, inspecao)
        dados = agenda.visao(ativo)
        dados.update(
            {
                "fonte": fonte,
                "container": inspecao,
                "divergencias": compose.divergencias(do_arquivo, (inspecao or {}).get("env"), agenda.CHAVES),
                "arquivo": {k: do_arquivo.get(k, "") for k in agenda.CHAVES},
                "env_path": str(self.cfg.env_path),
                "duplicadas": env_io.duplicadas(self.cfg.env_path),
                "ultimos": self.ultimos(),
            }
        )
        return dados

    def visao_geral(self, snap: Instantaneo | None = None) -> dict:
        s = snap if snap is not None else self.instantaneo()
        return {
            "gerado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "vault": str(self.cfg.vault_path),
            "state_dir": str(self.cfg.state_dir),
            "heartbeats": s.heartbeats,
            "tolerancia_s": {
                "sync": self.cfg.health_tolerance,
                "responder": self.cfg.responder_health_tolerance,
            },
            "acervo": s.resumo_acervo,
            "leitura": s.leitura,
            "cursores": s.cursores,
            "ultimas_execucoes": self.execucoes(limite=10, idx=s.indice_runs),
            "ultimos": self.ultimos(idx=s.indice_runs),
            "lock": s.lock,
        }

    def config(self) -> dict:
        """A configuração como a tela precisa: valor atual, pendência e schema.

        `pendentes` é a lista de chaves em que o `.env` já mudou e o container
        ainda não sabe. É o estado de produto **salvo ≠ aplicado**, e ele não é
        cosmético: `restart` não relê o `.env`, então sem esta lista você teria
        de adivinhar se o valor que digitou está valendo.
        """
        do_arquivo = env_io.ler_memo(self.cfg.env_path)
        inspecao = compose.inspecionar()
        no_container = (inspecao or {}).get("env")
        # Chave que só o painel lê não entra na comparação com o container:
        # mostrá-la como pendente mandaria recriar o container por causa de uma
        # configuração que ele não usa. Ela vale ao reiniciar o painel.
        chaves = tuple(
            campo.chave
            for campo in painel_schema.CONFIG_SCHEMA
            if campo.onde_vale != "painel"
        )
        pendentes = compose.divergencias(do_arquivo, no_container, chaves)

        # Segredo é write-only, e isso vale para a API igual à tela: o valor sai
        # do dicionário aqui, no único lugar que monta os dois. Redigir só na
        # renderização deixaria `/api/config` vazando o token do Discord — foi o
        # que o teste pegou.
        visiveis = dict(do_arquivo)
        preenchidos = {}
        for campo in painel_schema.CONFIG_SCHEMA:
            if campo.segredo:
                preenchidos[campo.chave] = bool(visiveis.get(campo.chave))
                visiveis.pop(campo.chave, None)

        return {
            "env_path": str(self.cfg.env_path),
            "valores": visiveis,
            "segredos_preenchidos": preenchidos,
            "duplicadas": env_io.duplicadas(self.cfg.env_path),
            "container": inspecao,
            "pendentes": pendentes,
            "tem_backup": bool(env_io.tem_backup(self.cfg.env_path)),
        }

    def diagnostico_config(self, do_arquivo: dict[str, str] | None = None) -> list[dict]:
        """O que impede este painel de servir para algo, lido do disco agora.

        Existe porque o painel **abre** com configuração incompleta (é o editor
        dela; ver `Config.from_env`). Abrir sem dizer o que falta seria trocar uma
        recusa que nomeia a variável por uma tela silenciosamente inútil — o pior
        dos dois. Então a regra é: abre, e diz.

        O vocabulário é o mesmo dos alertas do gestor (`nivel`, `titulo`,
        `evidencia`, `acao`) para reusar `_ALERTA` em vez de inventar um segundo
        jeito de desenhar faixa.

        Os três estados são distintos, e a diferença é o que fazer:

        1. **falta no arquivo** — preencher. Ninguém roda nada até lá;
        2. **arquivo já tem, este processo subiu sem** — o comando disparado da
           tela já funciona (subprocess relê o arquivo), mas as telas deste painel
           seguem com a configuração de quando ele subiu. É reiniciar;
        3. **vault inexistente ou incompleto** — o acervo aparece vazio, e vazio
           por caminho errado é idêntico a vazio por acervo novo. Sem esta faixa,
           a única saída seria desconfiar.

        Usa `env_io.ler_memo` (chaveado por `(mtime_ns, size, ino)`): invalida
        instantaneamente assim que o `.env` é salvo.
        """
        faixas: list[dict] = []

        lido = do_arquivo if do_arquivo is not None else env_io.ler_memo(self.cfg.env_path)
        faltam = [
            campo.chave
            for campo in painel_schema.CONFIG_SCHEMA
            if campo.obrigatorio and not (lido.get(campo.chave) or "").strip()
        ]
        if faltam:
            # Arquivo inexistente e arquivo incompleto pedem passos diferentes, e o
            # primeiro é o caso do clone novo. Mandar "preencha o .env" quando o
            # .env não existe é a instrução que faz alguém procurar o que não está
            # lá — salvar na tela **cria** o arquivo (ver `env_io.escrever`).
            existe = Path(self.cfg.env_path).is_file()
            faixas.append(
                {
                    "nivel": "alerta",
                    "titulo": "Configuração incompleta — o painel abre, o pipeline não roda",
                    "evidencia": (
                        f"{self.cfg.env_path} não define: {', '.join(faltam)}."
                        if existe
                        else f"{self.cfg.env_path} ainda não existe. "
                             f"Falta definir: {', '.join(faltam)}."
                    ),
                    "acao": (
                        "Preencha em Configuração e salve. Até lá, sync, backfill, "
                        "síntese e ressurgir saem com código 2."
                        if existe
                        else "Preencha em Configuração e salve — o arquivo é criado no "
                             "primeiro salvamento. Até lá, sync, backfill, síntese e "
                             "ressurgir saem com código 2."
                    ),
                }
            )
        elif self.cfg.faltando:
            faixas.append(
                {
                    "nivel": "atencao",
                    "titulo": "Configuração salva — este painel ainda está com a de antes",
                    "evidencia": f"O processo subiu sem {', '.join(self.cfg.faltando)}; "
                                 "o arquivo já tem.",
                    "acao": "Comando disparado daqui já usa o valor novo, porque roda em "
                            "subprocess e relê o arquivo. As telas deste painel, só "
                            "depois de reiniciar: systemctl --user restart dlb-painel.",
                }
            )

        try:
            self.cfg.validate_vault()
        except ConfigError as exc:
            faixas.append(
                {
                    "nivel": "atencao",
                    "titulo": "Vault não encontrado — o acervo vai aparecer vazio",
                    "evidencia": str(exc),
                    "acao": "Corrija OBSIDIAN_VAULT em Configuração. O painel está lendo "
                            f"{self.cfg.vault_path}.",
                }
            )
        return faixas

    def pegar_aviso(self) -> Raw:
        """Devolve e **limpa** a faixa do último POST.

        Consumir na leitura é o que faz o POST-redirect-GET funcionar: a mensagem
        aparece uma vez, na tela para onde a ação levou, e não fica grudada.
        """
        aviso, self.ultimo_aviso = self.ultimo_aviso, Raw("")
        return aviso

    def dashboard(self, snap: Instantaneo | None = None) -> dict:
        """Tudo que o dashboard mostra, num dicionário — a tela e a API leem o mesmo.

        Uma fonte para as duas saídas: se a API e o HTML calculassem separado,
        divergiriam no dia em que alguém mexesse num só.
        """
        s = snap if snap is not None else self.instantaneo()
        agregado = self.agregado.de(s.entradas, tz=self.cfg.timezone)
        ultimos = self.ultimos(idx=s.indice_runs)
        visao = {
            "gerado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "vault": str(self.cfg.vault_path),
            "heartbeats": s.heartbeats,
            "tolerancia_s": {
                "sync": self.cfg.health_tolerance,
                "responder": self.cfg.responder_health_tolerance,
            },
            "acervo": s.resumo_acervo,
            "cursores": s.cursores,
            "ultimas_execucoes": self.execucoes(limite=24, idx=s.indice_runs),
            "ultimos": ultimos,
            "lock": s.lock,
        }
        visao["alertas"] = [a.como_dict() for a in gestor.avaliar(visao)]
        visao["agregado"] = agregado
        visao["pendencias"] = painel_dados.pendencias(agregado, s.cursores, ultimos)
        visao["leitura"] = s.leitura
        visao["custo"] = self.agregado.estatisticas()
        visao["painel_de_pe_s"] = round(time.time() - self.subiu_em)
        visao["agenda"] = self._agenda_curta(do_arquivo=s.env)
        return visao

    def _agenda_curta(self, do_arquivo: dict[str, str] | None = None) -> dict:
        """Só o que o dashboard precisa da agenda: modo e próximo disparo.

        Não chama `docker inspect` — aqui o dado vem do arquivo. O `docker inspect`
        custa dezenas de milissegundos e é decisão certa na tela de Agenda, que é
        sobre exatidão; num dashboard que atualiza sozinho, seria um subprocess por
        tick.
        """
        lido = do_arquivo if do_arquivo is not None else env_io.ler_memo(self.cfg.env_path)
        modo = agenda.modo_de(lido)
        proximo = agenda.proximo(lido, datetime.now(agenda.fuso(lido)))
        return {
            "modo": modo.nome,
            "detalhe": modo.detalhe,
            "proximo": proximo.isoformat(timespec="seconds") if proximo else None,
            "avisos": modo.avisos,
        }

    def versao_do_acervo(self) -> str:
        """Assinatura curta do estado visível, para o cliente saber se vale recarregar."""
        entradas = self.links()
        quantos, mtime = painel_dados.versao(entradas)
        return f"{quantos}-{mtime}"

    def _assinatura_hb(self, bat: dict) -> str:
        state = Path(self.cfg.state_dir)
        m_sync = _mtime_ns(state / "heartbeat")
        m_resp = _mtime_ns(state / "heartbeat-responder")
        t_sync = _tom_heartbeat(bat["sync"], self.cfg.health_tolerance)
        t_resp = _tom_heartbeat(bat["responder"], self.cfg.responder_health_tolerance)
        return f"{m_sync}:{t_sync}:{m_resp}:{t_resp}"

    def versoes_dominio(self, snap: Instantaneo | None = None) -> dict[str, str]:
        """Versões por domínio (`acervo`, `runs`, `lock`, `env`, `hb`) para SSE parcial."""
        if snap is not None:
            versao_acervo = snap.versao_acervo
            runs_v = snap.indice_runs["versao"]
            lock_cmd = (snap.lock or {}).get("comando") or ""
            bat = snap.heartbeats
        else:
            versao_acervo = self.versao_do_acervo()
            runs_v = journal.indice(self.cfg.state_dir)["versao"]
            lock_cmd = (self.lock() or {}).get("comando") or ""
            bat = self.heartbeats()
        return {
            "acervo": versao_acervo,
            "runs": runs_v,
            "lock": lock_cmd,
            "env": env_io.assinatura(self.cfg.env_path),
            "hb": self._assinatura_hb(bat),
        }

    def pulso(self, forcar: bool = False) -> dict:
        """Pulso SSE compartilhado sob `threading.Lock` entre clientes simultâneos."""
        with self._trava_pulso:
            agora = time.monotonic()
            if (
                not forcar
                and self._ultimo_pulso is not None
                and (agora - self._ultimo_pulso_em) < self.PULSO_JANELA_S
            ):
                return dict(self._ultimo_pulso)

            versao_acervo = self.versao_do_acervo()
            idx = journal.indice(self.cfg.state_dir)
            bat = self.heartbeats()
            lock_cmd = (self.lock() or {}).get("comando")
            versoes = {
                "acervo": versao_acervo,
                "runs": idx["versao"],
                "lock": lock_cmd or "",
                "env": env_io.assinatura(self.cfg.env_path),
                "hb": self._assinatura_hb(bat),
            }
            dados = {
                "versao": versao_acervo,
                "hb_sync": bat["sync"],
                "hb_responder": bat["responder"],
                "lock": lock_cmd,
                "chat_ocupado": self.chat.ocupado,
                "versoes": versoes,
            }
            self._ultimo_pulso = dados
            self._ultimo_pulso_em = agora
            return dict(dados)

    def com_alertas(self, snap: Instantaneo | None = None) -> dict:
        """A visão mais o que as oito regras do gestor concluíram sobre ela.

        As regras são função pura sobre este dicionário — recebem exatamente o que
        a tela recebe, e por isso podem ser testadas fabricando estado.
        """
        visao = self.visao_geral(snap=snap)
        visao["alertas"] = [a.como_dict() for a in gestor.avaliar(visao)]
        return visao


# ------------------------------------------------------------------------ HTML


REGIOES_DASHBOARD = (
    "saude-faixa",
    "atencao",
    "status",
    "ritmo",
    "triagem",
    "categorias",
    "dominios",
    "execucoes",
    "pendencias",
)

REGIOES_CORPO_DASHBOARD = (
    "atencao",
    "status",
    "ritmo",
    "triagem",
    "categorias",
    "dominios",
    "execucoes",
    "pendencias",
)


_CARTAO = """<article class="sub-kpi cartao $tom">
  <span class="sub-kpi-label">$titulo</span>
  <span class="sub-kpi-val numero">$valor</span>
  <span class="sub-kpi-det detalhe">$detalhe</span>
</article>"""


def _cartao(titulo: str, valor: object, detalhe: str = "", tom: str = "") -> Raw:
    return substituir(_CARTAO, titulo=titulo, valor=valor, detalhe=detalhe, tom=tom)


_ALERTA = """<article class="gestor-bar nivel-$nivel faixa faixa-$nivel">
  <div class="gestor-copy">
    <div class="gestor-head">
      <h3 class="gestor-titulo">$titulo</h3>
    </div>
    <p class="gestor-evidencia evidencia">$evidencia</p>
    <p class="gestor-acao acao">$acao</p>
  </div>
</article>"""


def _cta_alerta(alerta: dict) -> tuple[str, str]:
    chave = str(alerta.get("chave") or "")
    if "triagem" in chave or "inbox" in chave:
        return "/acervo?triagem=inbox", "Abrir triagem"
    if "backfill" in chave or "agenda" in chave:
        return "/agenda", "Ver agenda"
    if "run" in chave or "falha" in chave:
        return "/execucoes", "Ver execuções"
    return "/estado", "Ver estado"


def _alertas(lista_alertas: list[dict], com_cta: bool = False) -> Raw:
    """Os alertas do gestor, mais grave primeiro.

    Silêncio é resposta: quando nada pede ação, a tela diz isso em uma linha em
    vez de mostrar oito verdinhos. Painel que sempre tem o que mostrar ensina a
    não olhar.
    """
    pedem_acao = [a for a in lista_alertas if a["nivel"] in {"alerta", "atencao"}]
    if not lista_alertas:
        if com_cta:
            return Raw(
                '<div class="gestor-bar nivel-ok faixa faixa-info">'
                '<div class="gestor-copy">'
                '<div class="gestor-head"><span class="gestor-kicker">GESTOR</span>'
                '<h2 class="gestor-titulo">Tudo sob controle</h2></div>'
                '<p class="gestor-evidencia">Nada pedindo atenção — as oito regras do gestor passaram.</p>'
                '</div>'
                '<a href="/estado" class="gestor-cta">Ver estado →</a>'
                "</div>"
            )
        return Raw('<p class=quieto>Nada pedindo atenção — as oito regras do gestor passaram.</p>')

    cabecalho = (
        Raw("")
        if pedem_acao
        else Raw('<p class=quieto>Nada quebrado. O que segue é trabalho disponível, não problema.</p>')
    )
    blocos = [cabecalho]
    for a in lista_alertas:
        nivel = a["nivel"] if a["nivel"] in {"alerta", "atencao", "info"} else "info"
        if com_cta:
            href, rotulo_cta = _cta_alerta(a)
            blocos.append(
                substituir(
                    """<article class="gestor-bar nivel-$nivel_bar faixa faixa-$nivel">
  <div class="gestor-copy">
    <div class="gestor-head">
      <span class="gestor-kicker">GESTOR</span>
      <h2 class="gestor-titulo">$titulo</h2>
    </div>
    <p class="gestor-evidencia evidencia">$evidencia</p>
    <p class="gestor-acao acao">$acao</p>
  </div>
  <a href="$href" class="gestor-cta">$rotulo_cta →</a>
</article>""",
                    nivel=nivel,
                    nivel_bar="ok" if nivel == "info" else nivel,
                    titulo=a["titulo"],
                    evidencia=a["evidencia"],
                    acao=a["acao"],
                    href=href,
                    rotulo_cta=rotulo_cta,
                )
            )
        else:
            blocos.append(
                substituir(
                    _ALERTA,
                    nivel=nivel,
                    titulo=a["titulo"],
                    evidencia=a["evidencia"],
                    acao=a["acao"],
                )
            )
    return juntar(blocos, "")


def _health_ribbon(
    estado: Estado,
    bat: dict | None = None,
    lock: dict | None = None,
    ag_curta: dict | None = None,
    alertas: list[dict] | None = None,
    env: dict[str, str] | None = None,
) -> Raw:
    """Faixa contínua de telemetria ao vivo (`.health-ribbon`), compartilhada entre telas."""
    hb = bat if bat is not None else estado.heartbeats()
    lk = lock if lock is not None else estado.lock()
    ag_c = ag_curta if ag_curta is not None else estado._agenda_curta(do_arquivo=env)
    build = info_build()

    tom_sync = _tom_heartbeat(hb["sync"], estado.cfg.health_tolerance)
    tom_resp = _tom_heartbeat(hb["responder"], estado.cfg.responder_health_tolerance)

    niveis = {a.get("nivel") for a in (alertas or ())}
    if "alerta" in niveis or tom_sync == "alerta":
        chip_classe, chip_rotulo = "alerta", "Alerta"
    elif "atencao" in niveis or tom_resp == "alerta":
        chip_classe, chip_rotulo = "atencao", "Atenção"
    else:
        chip_classe, chip_rotulo = "ok", "Saudável"

    base_sync = Raw(f' data-base-s="{int(hb["sync"])}"') if hb["sync"] is not None else Raw("")
    base_resp = Raw(f' data-base-s="{int(hb["responder"])}"') if hb["responder"] is not None else Raw("")

    proximo = ag_c.get("proximo") or ""
    proximo_txt = proximo[11:16] if proximo else "não ancorado"

    lock_chip = (
        substituir(
            '<span class="status-chip rodando">◌ $cmd em andamento</span>',
            cmd=lk.get("comando") or "job",
        )
        if lk
        else Raw("")
    )

    return substituir(
        """<div class="health-ribbon" data-regiao="saude-faixa" data-trigger="hb, lock">
  <span class="vivo vivo-frio vivo-badge"><span class="vivo-pulso" aria-hidden="true"></span>AO VIVO</span>
  <span class="status-chip $chip_classe">● $chip_rotulo</span>
  <span class="health-metric">Agendador <strong data-vivo="hb-sync"$base_sync>$hb_sync</strong></span>
  <span class="health-metric">Responder <strong data-vivo="hb-resp"$base_resp>$hb_resp</strong></span>
  <span class="health-metric">Próximo ciclo <strong data-vivo="proximo" data-alvo="$proximo_iso">$proximo_txt</strong></span>
  $lock_chip
  <div class="health-right"><span class="build-tag" title="Build $build_em">$build_rotulo</span></div>
</div>""",
        chip_classe=chip_classe,
        chip_rotulo=chip_rotulo,
        base_sync=base_sync,
        hb_sync=_humano(hb["sync"]),
        base_resp=base_resp,
        hb_resp=_humano(hb["responder"]),
        proximo_iso=proximo,
        proximo_txt=proximo_txt,
        lock_chip=lock_chip,
        build_em=build["build_em"] or "local",
        build_rotulo=build["rotulo"],
    )


def _pagina(
    estado: Estado,
    titulo: str,
    corpo: Raw,
    ativo: str,
    rodape: Raw = Raw(""),
    env: dict[str, str] | None = None,
    saude: Raw | None = None,
) -> str:
    """`render.pagina` já sabendo o vault, telemetria e o diagnóstico deste painel.

    Toda tela autenticada passa por aqui, e é isso que faz a faixa de configuração
    aparecer onde quer que a aba tenha sido aberta. A tela de **login** chama
    `pagina` direto, de propósito: antes de autenticar, o painel não conta o que
    falta na configuração de quem hospeda.
    """
    build = info_build()
    selo_build = substituir(
        ' <span class="build-tag" title="Build $build_em">$rotulo</span>',
        build_em=build["build_em"] or "local",
        rotulo=build["rotulo"],
    )
    rodape_final = juntar([rodape, selo_build], "") if rodape else selo_build
    do_env = env if env is not None else env_io.ler_memo(estado.cfg.env_path)
    faixa_saude = saude if saude is not None else _health_ribbon(estado, env=do_env)
    return pagina(
        titulo,
        corpo,
        ativo=ativo,
        vault=str(estado.cfg.vault_path),
        rodape=rodape_final,
        faixa=_alertas_config(estado, do_arquivo=do_env),
        saude=faixa_saude,
    )


def _alertas_config(estado: Estado, do_arquivo: dict[str, str] | None = None) -> Raw:
    """As faixas de configuração, ou nada. Silêncio quando está tudo no lugar."""
    diagnostico = estado.diagnostico_config(do_arquivo=do_arquivo)
    if not diagnostico:
        return Raw("")
    return substituir(
        '<div class="alertas alertas-config">$faixas</div>',
        faixas=juntar(
            [
                substituir(
                    _ALERTA,
                    nivel=d["nivel"],
                    titulo=d["titulo"],
                    evidencia=d["evidencia"],
                    acao=d["acao"],
                )
                for d in diagnostico
            ],
            "",
        ),
    )


def _selo(status: str) -> Raw:
    """Status como `<span>` com classe — a única célula que carrega marcação."""
    return substituir(
        '<span class="selo selo-$classe">$texto</span>',
        classe=status if status in {"ok", "falha", "erro", "rodando", "recusado"} else "outro",
        texto=status,
    )


def _tom_heartbeat(idade: float | None, tolerancia: int) -> str:
    if idade is None:
        return "alerta"
    return "ok" if idade <= tolerancia else "alerta"


def _linha_execucao(dados: dict) -> list[object]:
    contadores = dados.get("contadores") or {}
    resumo_contadores = ", ".join(f"{k}: {v}" for k, v in contadores.items()) or "—"
    # Processo que fica de pé por desenho não é job em andamento. Mostrar
    # "rodando" para o painel faria a tela parecer ter um sync travado desde
    # ontem — e é o próprio painel.
    estado_run = dados.get("status") or "?"
    if estado_run == "rodando" and dados.get("longevo"):
        estado_run = "de pé"
    return [
        (dados.get("inicio") or "")[:19].replace("T", " "),
        dados.get("comando") or "?",
        _selo(estado_run),
        "—" if dados.get("duracao_s") is None else f"{dados['duracao_s']:.1f} s",
        resumo_contadores,
        dados.get("erro") or "",
    ]


def _tabela_execucoes(runs: list[dict]) -> Raw:
    return tabela(
        ["início (UTC)", "comando", "status", "duração", "contadores", "erro"],
        [_linha_execucao(r) for r in runs],
        vazio="Nenhuma execução registrada ainda. O histórico começa no próximo run.",
    )


def _view_painel(estado: Estado) -> str:
    snap = estado.instantaneo()
    dados = estado.com_alertas(snap=snap)
    bat, tol = dados["heartbeats"], dados["tolerancia_s"]
    acervo = dados["acervo"]
    triagem = acervo["por_triagem"]

    cartoes = juntar(
        [
            _cartao(
                "Agendador",
                _humano(bat["sync"]),
                f"último sync com sucesso · tolera {_humano(tol['sync'])}",
                _tom_heartbeat(bat["sync"], tol["sync"]),
            ),
            _cartao(
                "Responder",
                _humano(bat["responder"]),
                f"última volta do bot · tolera {_humano(tol['responder'])}",
                _tom_heartbeat(bat["responder"], tol["responder"]),
            ),
            _cartao(
                "Acervo",
                acervo["total"],
                f"de {acervo['primeiro_dia'] or '—'} a {acervo['ultimo_dia'] or '—'}",
            ),
            _cartao(
                "Fila de triagem",
                triagem.get("inbox", 0),
                "notas em `inbox` — se só cresce, a triagem não está acontecendo",
                "alerta" if triagem.get("inbox", 0) > 40 else "",
            ),
        ],
        "",
    )

    lock = dados["lock"]
    aviso_lock = (
        substituir(
            '<p class="aviso">$comando está rodando agora (pid $pid, desde $desde).</p>',
            comando=lock.get("comando"),
            pid=lock.get("pid"),
            desde=lock.get("desde"),
        )
        if lock
        else Raw("")
    )

    bloco_kpis = bento_card(
        "Resumo operacional",
        substituir('<div class="sub-kpis sub-kpis-4 cartoes">$cartoes</div>', cartoes=cartoes),
        nota="conferência número a número",
    )
    bloco_gestor = bento_card(
        "Gestor",
        substituir('<div class="alertas">$alertas</div>', alertas=_alertas(dados["alertas"])),
        nota="oito regras ativas",
    )
    bloco_ciclo = bento_card(
        "O ciclo",
        rolagem(
            tabela(
                ["comando", "última vez", "status", "duração", "contadores"],
                [
                    [
                        comando,
                        "nunca" if not run else (run.get("inicio") or "")[:19].replace("T", " "),
                        _selo((run or {}).get("status") or "sem registro"),
                        "—" if not run or run.get("duracao_s") is None else f"{run['duracao_s']:.1f} s",
                        ", ".join(f"{k}: {v}" for k, v in ((run or {}).get("contadores") or {}).items()) or "—",
                    ]
                    for comando, run in dados["ultimos"].items()
                ],
                vazio="Nenhum comando do ciclo registrado ainda.",
            )
        ),
        nota="quatro comandos",
    )
    bloco_canais = bento_card(
        "Canais",
        rolagem(
            tabela(
                ["canal", "nome", "última mensagem", "último run", "histórico"],
                [
                    [
                        c["canal"],
                        c["nome"] or "—",
                        c["ultima_mensagem"] or "—",
                        (c["ultimo_run"] or "—")[:19].replace("T", " "),
                        "concluído" if c["backfill_concluido"] else (c["backfill_cursor"] or "não começou"),
                    ]
                    for c in dados["cursores"]
                ],
                vazio="Nenhum canal configurado em DISCORD_CHANNEL_IDS.",
            )
        ),
        nota="cursores em .state/",
    )
    bloco_execucoes = bento_card(
        "Últimas execuções",
        juntar(
            [
                rolagem(_tabela_execucoes(dados["ultimas_execucoes"][:5])),
                Raw('<p><a href="/execucoes" class="pend-btn">todas as execuções →</a></p>'),
            ],
            "\n",
        ),
        nota="5 mais recentes",
    )
    leitura_txt = (
        f"{dados['leitura']['total']} notas · "
        f"{dados['leitura']['lidos_do_disco']} lidas do disco, "
        f"{dados['leitura']['reusados_do_memo']} reusadas do memo"
        + (
            f" · {dados['leitura']['ilegiveis']} ilegível(is)"
            if dados["leitura"]["ilegiveis"]
            else ""
        )
    )
    bloco_leitura = bento_card(
        "Leitura do acervo",
        substituir('<p class="detalhe">$leitura</p>', leitura=leitura_txt),
        nota="memo por assinatura de disco",
    )

    corpo = substituir(
        """<div class="page-stack">
  <div class="page-head">
    <h1>Painel</h1>
    <p class="detalhe">Visão tabular detalhada do estado operacional.</p>
  </div>
  $aviso_lock
  $bloco_kpis
  $bloco_gestor
  $bloco_ciclo
  $bloco_canais
  $bloco_execucoes
  $bloco_leitura
</div>""",
        aviso_lock=aviso_lock,
        bloco_kpis=bloco_kpis,
        bloco_gestor=bloco_gestor,
        bloco_ciclo=bloco_ciclo,
        bloco_canais=bloco_canais,
        bloco_execucoes=bloco_execucoes,
        bloco_leitura=bloco_leitura,
    )
    saude = _health_ribbon(
        estado,
        bat=bat,
        lock=lock,
        alertas=dados["alertas"],
        env=snap.env,
    )
    return _pagina(estado, "Painel", corpo, ativo="/estado", env=snap.env, saude=saude)


def _delta(n: int) -> str:
    if n > 0:
        return f"↑ {n} vs. os 7 dias anteriores"
    if n < 0:
        return f"↓ {abs(n)} vs. os 7 dias anteriores"
    return "igual aos 7 dias anteriores"


def _pendencia_item_html(item: dict) -> Raw:
    onde = str(item.get("onde") or "")
    de_quem = str(item.get("de_quem") or "")
    nivel = "atencao" if de_quem == "você" else "info"
    if onde.startswith("/"):
        acao = substituir('<a href="$onde" class="pend-btn">Abrir →</a>', onde=onde)
        detalhe = onde
    else:
        acao = Raw("")
        detalhe = onde
    return substituir(
        """<div class="pend-item nivel-$nivel">
  <span class="pend-num">$quantos</span>
  <div class="pend-body">
    <p class="pend-title">$o_que</p>
    <p class="pend-desc">$detalhe</p>
  </div>
  $acao
</div>""",
        nivel=nivel,
        quantos=item.get("quantos", 0),
        o_que=item.get("o_que", ""),
        detalhe=detalhe,
        acao=acao,
    )


def _regioes_dashboard(
    estado: Estado,
    quais: tuple[str, ...] | list[str] | None = None,
    snap: Instantaneo | None = None,
    d: dict | None = None,
) -> tuple[dict[str, Raw], dict, Instantaneo]:
    """Monta as regiões HTML parciais do Cockpit Operacional (`/` e `/api/painel/fragmentos`)."""
    s = snap if snap is not None else estado.instantaneo()
    dados = d if d is not None else estado.dashboard(snap=s)
    pedidas = set(quais) if quais is not None else set(REGIOES_DASHBOARD)
    ag = dados["agregado"]
    saida: dict[str, Raw] = {}

    if "saude-faixa" in pedidas:
        saida["saude-faixa"] = _health_ribbon(
            estado,
            bat=dados["heartbeats"],
            lock=dados["lock"],
            ag_curta=dados["agenda"],
            alertas=dados["alertas"],
            env=s.env,
        )

    if "atencao" in pedidas:
        saida["atencao"] = substituir(
            """<section class="area-atencao" data-regiao="atencao" data-trigger="acervo, runs, hb" aria-live="polite">
  <div class="alertas">$alertas</div>
</section>""",
            alertas=_alertas(dados["alertas"], com_cta=True),
        )

    if "status" in pedidas:
        total = ag["total"]
        pct_triado = round(ag["triados"] / total * 100) if total else 0
        periodo = (
            f"de {ag['primeiro_dia']} a {ag['ultimo_dia']} · {ag['dias_com_captura']} dias ativos"
            if ag["primeiro_dia"]
            else "nenhuma nota capturada ainda"
        )
        aviso_lock = (
            substituir(
                '<p class="aviso">$comando está rodando agora (pid $pid, desde $desde).</p>',
                comando=(dados["lock"] or {}).get("comando"),
                pid=(dados["lock"] or {}).get("pid"),
                desde=(dados["lock"] or {}).get("desde"),
            )
            if dados["lock"]
            else Raw("")
        )
        leitura_nota = (
            f"{dados['custo']['ultimo_custo_ms']} ms · "
            f"{dados['leitura']['lidos_do_disco']}/{dados['leitura']['total']} disco"
        )
        hero_corpo = substituir(
            """<div class="hero-stack">
  <div>
    <p class="hero-number" data-vivo="total">$total</p>
    <p class="hero-meta">$periodo</p>
    $aviso_lock
  </div>
  <div class="sub-kpis">
    <div class="sub-kpi" title="$delta7">
      <span class="sub-kpi-label">7 dias</span>
      <span class="sub-kpi-val">$ultimos7</span>
    </div>
    <div class="sub-kpi" title="média de $media_dia/dia na semana">
      <span class="sub-kpi-label">Hoje</span>
      <span class="sub-kpi-val">$hoje</span>
    </div>
    <div class="sub-kpi" title="$triados de $total triadas">
      <span class="sub-kpi-label">Triado</span>
      <span class="sub-kpi-val">$pct_triado%</span>
    </div>
  </div>
</div>""",
            total=total,
            periodo=periodo,
            aviso_lock=aviso_lock,
            delta7=_delta(ag["delta7"]),
            ultimos7=ag["ultimos7"],
            media_dia=ag["media_dia"],
            hoje=ag["hoje"],
            triados=ag["triados"],
            pct_triado=pct_triado,
        )
        saida["status"] = bento_card(
            "Acervo Total",
            hero_corpo,
            nota=leitura_nota,
            classe="area-status",
            regiao="status",
            trigger="acervo, hb, lock",
        )

    if "ritmo" in pedidas:
        serie = [
            svg.Fatia(
                rotulo=x["dia"][5:],
                valor=x["quantos"],
                dica=f"{x['dia']}: {x['quantos']} nota(s)",
            )
            for x in ag["serie"]
        ]
        na_janela = sum(x["quantos"] for x in ag["serie"])
        pill = substituir(
            '<span class="delta-pill">$texto</span>',
            texto=f"{na_janela} na janela · {_delta(ag['delta7'])}",
        )
        saida["ritmo"] = bento_card(
            "Ritmo de Captura · 30 dias",
            svg.colunas(serie),
            nota=pill,
            classe="area-ritmo",
            regiao="ritmo",
            trigger="acervo",
        )

    if "triagem" in pedidas:
        fatias_tri = [
            svg.Fatia(rotulo=k, valor=v, dica=f"{k}: {v} nota(s)")
            for k, v in ag["por_triagem"].items()
        ]
        corpo_tri = juntar(
            [
                svg.empilhada(fatias_tri),
                svg.legenda_ordinal(fatias_tri),
                substituir(
                    '<div class="medidor-wrap">$med</div>',
                    med=svg.medidor(ag["triados"], ag["total"], "Cobertura triada"),
                ),
            ],
            "\n",
        )
        saida["triagem"] = bento_card(
            "Triagem",
            corpo_tri,
            nota="rampa ordinal · 4 etapas",
            classe="area-triagem",
            regiao="triagem",
            trigger="acervo",
        )

    if "categorias" in pedidas:
        saida["categorias"] = bento_card(
            "Categorias",
            svg.barras(
                [svg.Fatia(rotulo=x["rotulo"], valor=x["quantos"]) for x in ag["por_categoria"]]
            ),
            nota="o que você mais guarda",
            classe="area-categorias",
            regiao="categorias",
            trigger="acervo",
        )

    if "dominios" in pedidas:
        saida["dominios"] = bento_card(
            "Domínios",
            svg.barras(
                [svg.Fatia(rotulo=x["rotulo"], valor=x["quantos"]) for x in ag["por_dominio"]]
            ),
            nota="fontes principais",
            classe="area-dominios",
            regiao="dominios",
            trigger="acervo",
        )

    if "execucoes" in pedidas:
        execucoes = list(reversed(dados["ultimas_execucoes"]))
        estados = [
            (
                r.get("status") or "?",
                f"{(r.get('inicio') or '')[:19].replace('T', ' ')} · {r.get('comando')} · {r.get('status')}",
            )
            for r in execucoes
        ]
        contagem: dict[str, int] = {}
        for e, _ in estados:
            contagem[e] = contagem.get(e, 0) + 1
        saida["execucoes"] = bento_card(
            "Execuções Recentes",
            juntar([svg.faixa_status(estados), svg.legenda_status(contagem)], "\n"),
            nota=f"{len(estados)} runs · mais antigo à esquerda",
            classe="area-execucoes",
            regiao="execucoes",
            trigger="runs",
        )

    if "pendencias" in pedidas:
        pend = dados["pendencias"]
        de_voce = [x for x in pend if x.get("de_quem") == "você"]
        do_pipeline = [x for x in pend if x.get("de_quem") != "você"]

        lista_voce = (
            substituir(
                '<div class="pend-list">$itens</div>',
                itens=juntar([_pendencia_item_html(x) for x in de_voce], "\n"),
            )
            if de_voce
            else Raw('<p class="vazio">Nada esperando você agora.</p>')
        )
        lista_pipe = (
            substituir(
                '<div class="pend-list">$itens</div>',
                itens=juntar([_pendencia_item_html(x) for x in do_pipeline], "\n"),
            )
            if do_pipeline
            else Raw('<p class="vazio">Pipeline sem pendências abertas.</p>')
        )

        card_voce = bento_card("Esperando você", lista_voce, nota="decisões humanas")
        card_pipe = bento_card(
            "Esperando o pipeline", lista_pipe, nota="automação & infraestrutura"
        )
        saida["pendencias"] = substituir(
            """<section class="area-pendencias pendencias-grid" data-regiao="pendencias" data-trigger="acervo, runs, env">
  $card_voce
  $card_pipe
</section>""",
            card_voce=card_voce,
            card_pipe=card_pipe,
        )

    return saida, dados, s


def _view_dashboard(estado: Estado) -> str:
    regioes, d, snap = _regioes_dashboard(estado)
    corpo = substituir(
        """<div class="cockpit-grid">
$atencao
$status
$ritmo
$triagem
$categorias
$dominios
$execucoes
$pendencias
</div>""",
        atencao=regioes["atencao"],
        status=regioes["status"],
        ritmo=regioes["ritmo"],
        triagem=regioes["triagem"],
        categorias=regioes["categorias"],
        dominios=regioes["dominios"],
        execucoes=regioes["execucoes"],
        pendencias=regioes["pendencias"],
    )
    rodape = substituir(
        '<span>Uptime do painel: <strong data-vivo="uptime">$uptime</strong></span>'
        '<span>agregado $calculos× calc · $reusos× cache · $custo_ms ms · $modo</span>',
        uptime=_humano(d["painel_de_pe_s"]),
        calculos=d["custo"]["calculos"],
        reusos=d["custo"]["reusos"],
        custo_ms=d["custo"]["ultimo_custo_ms"],
        modo=d["agenda"]["modo"],
    )
    return _pagina(
        estado,
        "Painel",
        corpo,
        ativo="/",
        rodape=rodape,
        env=snap.env,
        saude=regioes["saude-faixa"],
    )


def _view_execucoes(estado: Estado, consulta: dict) -> str:
    comando = (consulta.get("comando") or [""])[0] or None
    runs = estado.execucoes(limite=200, comando=comando)
    filtros = juntar(
        [
            substituir(
                '<a href="$href" class="seg-btn $classe">$rotulo</a>',
                href="/execucoes" if not c else f"/execucoes?comando={c}",
                classe="ativo is-active" if (comando or "") == c else "",
                rotulo=c or "todos",
            )
            for c in ("", "sync", "backfill", "sintese", "ressurgir", "responder")
        ],
        " ",
    )
    botoes = juntar(
        [
            substituir(
                """<form method=post action="/executar">
  <input type=hidden name=csrf value="$csrf">
  <input type=hidden name=comando value="$comando">
  <input type=hidden name=volta value="/execucoes">
  <button type=submit class="secundario" title="$ajuda">$comando</button>
</form>""",
                csrf=estado.csrf,
                comando=nome,
                ajuda=ajuda,
            )
            for nome, ajuda in acoes.COMANDOS.items()
        ],
        "",
    )
    card_rodar = bento_card(
        "Rodar agora",
        substituir(
            """<p class="detalhe">Dispara <code>python3 -m dlb &lt;comando&gt;</code> — o mesmo caminho
do container, então passa pelo mesmo lock. Se outra execução estiver no ar, a sua é
recusada em vez de corromper o cursor.</p>
<div class="acoes">$botoes</div>""",
            botoes=botoes,
        ),
        nota="protegido por flock + CSRF",
    )
    card_historico = bento_card(
        "Histórico de execuções",
        substituir(
            """<nav class="filtros seg-group" aria-label="Filtrar por comando">$filtros</nav>
$tabela""",
            filtros=filtros,
            tabela=rolagem(_tabela_execucoes(runs)),
        ),
        nota=f"{len(runs)} run(s)",
    )
    corpo = substituir(
        """<div class="page-stack">
  <div class="page-head">
    <h1>Execuções</h1>
    <p class="detalhe">Uma linha por run, do mais recente para o mais antigo. Vem de
    <code>.state/runs/</code> — não do log do Docker, que rotaciona.</p>
  </div>
  $aviso
  $card_rodar
  $card_historico
</div>""",
        aviso=estado.pegar_aviso(),
        card_rodar=card_rodar,
        card_historico=card_historico,
    )
    return _pagina(estado, "Execuções", corpo, ativo="/execucoes")


_LOGIN = """<div class="login-wrap">
  <section class="bento-card login-card">
    <div class="login-head">
      <span class="brand-lockup"><span class="brand-dot" aria-hidden="true"></span><strong>LINKBRAIN</strong><span class="brand-sub">/ OPERAÇÕES · Acesso ao Painel</span></span>
    </div>
    <p class="detalhe login-motivo">$motivo</p>
    <div id="nostr-auth-box" class="nostr-auth-box" data-nostr-ativo="$nostr_ativo">
      <div class="card-head">
        <h2 class="card-title">Amber / Nostr</h2>
        <span class="card-note">$nostr_badge</span>
      </div>
      $nostr_nota
      <div class="nostr-actions">
        <button type="button" id="btn-amber-nip55" class="btn-primario"$nostr_dis>Assinar com Amber (Android · NIP-55)</button>
        <button type="button" id="btn-nostr-nip07" class="btn-secundario"$nostr_dis>Entrar com Extensão Nostr (NIP-07)</button>
      </div>
      <div class="nostr-connect">
        <button type="button" id="btn-nostr-connect" class="btn-secundario"$nostr_dis>Mostrar QR para o Amber (Nostr Connect · NIP-46)</button>
        <div id="nostr-connect-area" class="nostr-connect-area" hidden>
          <img id="nostr-connect-qr" class="nostr-connect-qr" alt="QR Code de conexão Nostr Connect — toque para ampliar" title="Toque para ampliar" width="360" height="360">
          <div class="nostr-connect-ajuda">
            <p class="detalhe">No Amber, toque em <strong>+</strong> / <strong>Conectar app</strong> e leia o QR. Depois aprove a assinatura do login. O celular precisa alcançar este painel (mesma rede). Se a câmera não ler, <strong>toque no QR para ampliar</strong>.</p>
            <p class="detalhe"><a id="nostr-connect-link" href="#">Abrir no app deste aparelho</a> · <button type="button" id="btn-nostr-connect-copiar" class="btn-link">Copiar link</button></p>
          </div>
        </div>
      </div>
      <details class="amber-manual">
        <summary>Desktop → Celular: assinar manualmente no Amber</summary>
        <div class="amber-manual-body">
          <button type="button" id="btn-gerar-desafio" class="btn-secundario"$nostr_dis>Gerar desafio Nostr</button>
          <label class="campo">
            <span class="rotulo">Desafio Nostr (JSON para assinar no Amber)</span>
            <textarea id="nostr-desafio-json" rows="4" readonly placeholder="Clique em Gerar desafio Nostr"></textarea>
          </label>
          <form method="post" action="/api/auth/nostr/entrar" id="form-nostr-colar" class="amber-colar-form">
            <label class="campo">
              <span class="rotulo">Evento assinado retornado pelo Amber</span>
              <textarea name="evento" id="nostr-evento-json" rows="4" placeholder="Cole aqui o JSON assinado pelo Amber"></textarea>
            </label>
            <button type="submit" class="btn-primario"$nostr_dis>Entrar com evento assinado</button>
          </form>
        </div>
      </details>
      <p class="auth-status" id="nostr-status" aria-live="polite"></p>
    </div>
    <div class="login-divider"><span>ou use o token do painel</span></div>
    <form method=post action="/entrar" class="busca login-token-form">
      <input type=password name=token placeholder="token do painel" autofocus>
      <button type=submit>entrar</button>
    </form>
  </section>
</div>"""


def _view_login(estado: Estado, motivo: str = "") -> str:
    nostr_ativo = estado.nostr_habilitado
    nostr_nota = (
        Raw(
            '<p class="detalhe">Chave pública autorizada via <code>PAINEL_NOSTR_NPUBS</code>. '
            "Assine o desafio único para abrir sessão.</p>"
        )
        if nostr_ativo
        else Raw(
            '<p class="detalhe">Login por Nostr/Amber ainda não configurado. '
            "Defina seu <code>npub1...</code> em <code>PAINEL_NOSTR_NPUBS</code> no <code>.env</code> "
            "e reinicie o painel para habilitar.</p>"
        )
    )
    motivo_padrao = (
        "Autentique com Amber / Nostr ou com o token do painel (`PAINEL_TOKEN` no `.env`). "
        "A sessão vale até o painel ser reiniciado."
    )
    return pagina(
        "Entrar",
        substituir(
            _LOGIN,
            motivo=motivo or motivo_padrao,
            nostr_ativo="1" if nostr_ativo else "0",
            nostr_badge="habilitado" if nostr_ativo else "não configurado",
            nostr_nota=nostr_nota,
            nostr_dis=Raw("") if nostr_ativo else Raw(" disabled"),
        ),
        ativo="",
        vault=str(estado.cfg.vault_path),
    )


def _view_agenda(estado: Estado) -> str:
    dados = estado.agenda()
    inspecao = dados["container"]

    if dados["fonte"] == "container":
        origem = substituir(
            '<article class="gestor-bar nivel-ok faixa faixa-info"><div class="gestor-copy">'
            "<p class=gestor-evidencia>Os números abaixo vêm do <strong>container</strong> "
            "($container, $status$saude) — é ele que manda. O que o arquivo diz está "
            "na tabela de divergências.</p></div></article>",
            container=inspecao["container"],
            status=inspecao["status"],
            saude=f", saúde {inspecao['saude']}" if inspecao.get("saude") else "",
        )
    else:
        motivo = (
            "o container não está no ar"
            if inspecao
            else "não consegui falar com o docker (ou o container nunca foi criado)"
        )
        origem = substituir(
            '<article class="gestor-bar nivel-atencao faixa faixa-atencao aviso"><div class="gestor-copy">'
            "<p class=gestor-evidencia>Mostrando o que <strong>$arquivo</strong> diz, porque $motivo. "
            "Se o container subir com outro valor, é o dele que vale — `restart` não relê o "
            "`.env`, só `up`.</p></div></article>",
            arquivo=dados["env_path"],
            motivo=motivo,
        )

    avisos = juntar(
        [
            substituir(
                '<article class="gestor-bar nivel-atencao faixa faixa-atencao">'
                '<div class="gestor-copy"><p class="gestor-evidencia">$texto</p></div></article>',
                texto=a,
            )
            for a in dados["avisos"]
        ],
        "",
    ) or Raw("")

    duplicadas = dados["duplicadas"]
    aviso_dup = (
        substituir(
            '<article class="gestor-bar nivel-alerta faixa faixa-alerta"><div class="gestor-copy">'
            "<p class=gestor-evidencia>Chave repetida no `.env`: $quais. "
            "A <strong>primeira</strong> ocorrência é a que vale — `load_dotenv` usa "
            "`setdefault`.</p></div></article>",
            quais=", ".join(f"{k} (linhas {', '.join(map(str, v))})" for k, v in duplicadas.items()),
        )
        if duplicadas
        else Raw("")
    )

    ultimos = dados["ultimos"]
    linhas_slots = []
    for slot in dados["slots"]:
        run = ultimos.get(slot["comando"])
        linhas_slots.append(
            [
                slot["comando"],
                Raw("<span class='selo selo-ok'>ativo</span>")
                if slot["ativo"]
                else Raw("<span class=selo>desligado</span>"),
                slot["porque"],
                (slot["proximo"] or "—").replace("T", " ")[:16],
                "nunca" if not run else (run.get("inicio") or "")[:16].replace("T", " "),
                slot["observacao"] or "—",
            ]
        )

    divergencias = tabela(
        ["chave", "no .env", "no container"],
        [[d["chave"], d["arquivo"] or "(vazio)", d["container"] or "(vazio)"] for d in dados["divergencias"]],
        vazio="Nenhuma: o arquivo e o container dizem a mesma coisa.",
    )

    cartoes = juntar(
        [
            _cartao("Modo", dados["modo"], dados["detalhe"]),
            _cartao(
                "Próximo disparo",
                (dados["slots"][0]["proximo"] or "não ancorado")[11:16]
                if dados["slots"][0]["proximo"]
                else "depende",
                (dados["slots"][0]["proximo"] or "")[:10]
                or "modo intervalo conta do fim do último ciclo",
            ),
            _cartao("Fuso do agendador", dados["fuso"], f"agora {dados['agora'][11:19]}"),
            _cartao(
                "Ao subir",
                "roda na hora" if dados["roda_ao_subir"] else "espera o slot",
                "DLB_RUN_ON_START",
            ),
        ],
        "",
    )
    card_resumo = bento_card(
        "Resumo da agenda",
        substituir('<div class="sub-kpis sub-kpis-4 cartoes">$cartoes</div>', cartoes=cartoes),
        nota=f"fonte: {dados['fonte']}",
    )
    card_slots = bento_card(
        "Os quatro comandos do ciclo",
        juntar(
            [
                Raw(
                    '<p class="detalhe">O laço roda os quatro em sequência a cada disparo, nesta ordem. '
                    'Cada um decide sozinho se tem trabalho — daí "ativo" não significar "vai fazer algo".</p>'
                ),
                rolagem(
                    tabela(
                        ["comando", "estado", "por quê", "próximo", "última vez", "observação"],
                        linhas_slots,
                        vazio="—",
                    )
                ),
            ],
            "\n",
        ),
        nota="ordem de execução",
    )
    card_div = bento_card(
        ".env contra container",
        juntar(
            [
                Raw(
                    '<p class="detalhe">Aplicar mudança de agenda é <code>./dlb.sh prod up</code>, que '
                    "recria o container. <code>restart</code> reaproveita o antigo e o `.env` novo não "
                    "entra — sem erro nenhum.</p>"
                ),
                rolagem(divergencias),
            ],
            "\n",
        ),
        nota=f"{len(dados['divergencias'])} divergência(s)",
    )

    corpo = substituir(
        """<div class="page-stack">
  <div class="page-head">
    <h1>Agenda</h1>
  </div>
  $origem
  $aviso_dup
  $avisos
  $card_resumo
  $card_slots
  $card_div
</div>""",
        origem=origem,
        aviso_dup=aviso_dup,
        avisos=avisos,
        card_resumo=card_resumo,
        card_slots=card_slots,
        card_div=card_div,
    )
    return _pagina(estado, "Agenda", corpo, ativo="/agenda")


_CHAT_ITEM = """<article class="troca bento-card $classe">
  <p class=pergunta>$pergunta</p>
  <p class=resposta>$texto</p>
  <p class=detalhe>$rodape</p>
  $usados
</article>"""


def _troca(registro: dict) -> Raw:
    """Uma pergunta e sua resposta. Os links vêm do acervo, nunca do modelo."""
    usados = registro.get("usados") or []
    lista_usados = (
        Raw("")
        if not usados
        else Raw(
            "<ul class=usados>"
            + str(
                juntar(
                    [
                        substituir(
                            '<li><a href="$url" rel="noreferrer noopener">$titulo</a> '
                            "<span class=detalhe>· $dia</span></li>",
                            url=u.get("url"),
                            titulo=u.get("titulo") or u.get("nome"),
                            dia=u.get("dia"),
                        )
                        for u in usados
                    ],
                    "",
                )
            )
            + "</ul>"
        )
    )
    erro = registro.get("erro")
    rodape = (
        f"confiança {registro.get('confianca')} · {registro.get('considerados')} item(ns) "
        f"considerados · {registro.get('duracao_s')}s"
        + (f" · esperou {registro['esperou_s']}s na fila" if registro.get("esperou_s") else "")
        + (" · prompt truncado pelo orçamento" if registro.get("truncado") else "")
    )
    return substituir(
        _CHAT_ITEM,
        classe="troca-erro" if erro else "",
        pergunta=registro.get("pergunta"),
        texto=erro or registro.get("texto") or "(resposta vazia)",
        rodape="não chamou o modelo" if erro else rodape,
        usados=lista_usados,
    )


def _propostas_html(estado: Estado, registro) -> Raw:
    """O que o chat oferece depois de responder. Cada oferta é um formulário.

    Formulário, e não link: a ação escreve, então passa pela mesma fronteira de
    mutação do resto — CSRF, origem, 303. E o rótulo diz o que vai acontecer, em
    vez de um botão "aplicar" genérico.
    """
    ofertas = acoes.propostas(registro.pergunta, registro.texto, registro.usados)
    if not ofertas:
        return Raw("")
    blocos = []
    for oferta in ofertas:
        if oferta["tipo"] == "triagem":
            blocos.append(
                substituir(
                    """<form method=post action="/acervo/triar" class=proposta>
  <input type=hidden name=csrf value="$csrf">
  <input type=hidden name=nota value="$nota">
  <input type=hidden name=volta value="/chat">
  <span>$rotulo</span>
  <select name=para>$opcoes</select>
  <button type=submit class=secundario>marcar</button>
</form>""",
                    csrf=estado.csrf,
                    nota=oferta["nota"],
                    rotulo=oferta["rotulo"],
                    opcoes=juntar(
                        [substituir("<option value=\"$v\">$v</option>", v=o) for o in oferta["opcoes"]],
                        "",
                    ),
                )
            )
        else:
            blocos.append(
                substituir(
                    """<form method=post action="/executar" class=proposta>
  <input type=hidden name=csrf value="$csrf">
  <input type=hidden name=comando value="$comando">
  <input type=hidden name=volta value="/chat">
  <span>$rotulo</span>
  <button type=submit class=secundario>rodar $comando</button>
</form>""",
                    csrf=estado.csrf,
                    comando=oferta["comando"],
                    rotulo=oferta["rotulo"],
                )
            )
    return Raw("<div class=propostas>" + str(juntar(blocos, "")) + "</div>")


def _view_chat(estado: Estado, consulta: dict, pergunta: str = "") -> str:
    situacao = estado.chat.situacao()
    situacao_txt = (
        f"{situacao['chamadas_na_hora']} de {situacao['teto_por_hora']} chamadas na última hora"
        + (" · uma pergunta rodando agora" if situacao["ocupado"] else "")
        + " · uma chamada de modelo por vez no painel inteiro"
    )
    badge = substituir(
        '<span class="delta-pill">$backend · $usadas/$teto h</span>',
        backend=situacao["backend"],
        usadas=situacao["chamadas_na_hora"],
        teto=situacao["teto_por_hora"],
    )
    card_chat = bento_card(
        "Chat sobre o acervo",
        substituir(
            """<p class="detalhe">A mesma função que <code>dlb buscar</code> usa, com o mesmo acervo:
a resposta aqui e no terminal são a mesma. O modelo é <code>$backend</code>, rodando
por binário local — sem chave de API.</p>
<form method=get action="/chat" class="busca">
  <input type=search name=q value="$pergunta" placeholder="o que você quer saber do que já passou por você?" autofocus>
  <button type=submit>perguntar</button>
</form>
<p class="detalhe">$situacao</p>""",
            backend=situacao["backend"],
            pergunta=pergunta,
            situacao=situacao_txt,
        ),
        nota=badge,
    )
    trocas = (
        juntar(
            [
                Raw(
                    str(_troca(r.como_dict()))
                    # As ofertas acompanham só a resposta mais recente: repetir
                    # botão em toda troca antiga transformaria a tela num painel
                    # de botões em vez de uma conversa.
                    + (str(_propostas_html(estado, r)) if i == 0 and not r.erro else "")
                )
                for i, r in enumerate(estado.chat.historico)
            ],
            "",
        )
        or Raw('<p class="vazio">Nenhuma pergunta ainda nesta sessão do painel.</p>')
    )
    corpo = substituir(
        """<div class="page-stack">
  <div class="page-head">
    <h1>Chat sobre o acervo</h1>
  </div>
  $aviso
  $card_chat
  <section class="trocas">$trocas</section>
</div>""",
        aviso=estado.pegar_aviso(),
        card_chat=card_chat,
        trocas=trocas,
    )
    return _pagina(estado, "Chat", corpo, ativo="/chat")


_CAMPO_TEXTO = """<label class=campo>
  <span class=rotulo>$rotulo <code>$chave</code></span>
  <input type="$html_tipo" name="$chave" value="$valor" placeholder="$placeholder">
  <span class=ajuda>$ajuda</span>
</label>"""

_CAMPO_ESCOLHA = """<label class=campo>
  <span class=rotulo>$rotulo <code>$chave</code></span>
  <select name="$chave">$opcoes</select>
  <span class=ajuda>$ajuda</span>
</label>"""


def _placeholder(campo, guardado: bool) -> str:
    if not campo.segredo:
        return ""
    return "(guardado — deixe em branco para manter)" if guardado else "(vazio)"


def _campo_html(campo, valor: str, pendente: bool, guardado: bool = False) -> Raw:
    """Um controle por chave. Segredo nunca volta preenchido."""
    ajuda = campo.ajuda
    if campo.onde_vale == "agendador":
        ajuda = (ajuda + " " if ajuda else "") + "Só vale depois de aplicar (recriar o container)."
    elif campo.onde_vale == "painel":
        ajuda = (ajuda + " " if ajuda else "") + "Vale ao reiniciar o painel — o container não usa."
    if pendente:
        ajuda = (ajuda + " " if ajuda else "") + "⚠ salvo no .env, ainda não aplicado."

    if campo.tipo == "escolha" or campo.tipo == "booleano":
        opcoes = ("0", "1") if campo.tipo == "booleano" else campo.opcoes
        rotulos = {"0": "0 — desligado", "1": "1 — ligado"} if campo.tipo == "booleano" else {}
        return substituir(
            _CAMPO_ESCOLHA,
            rotulo=campo.rotulo,
            chave=campo.chave,
            ajuda=ajuda,
            opcoes=juntar(
                [
                    substituir(
                        '<option value="$v"$sel>$rotulo</option>',
                        v=o,
                        sel=Raw(" selected") if o == valor else "",
                        rotulo=rotulos.get(o, o),
                    )
                    for o in opcoes
                ],
                "",
            ),
        )
    return substituir(
        _CAMPO_TEXTO,
        rotulo=campo.rotulo,
        chave=campo.chave,
        ajuda=ajuda,
        html_tipo="password" if campo.segredo else ("number" if campo.tipo == "numero" else "text"),
        valor="" if campo.segredo else valor,
        placeholder=_placeholder(campo, guardado),
    )


def _efeito_do_aplicar(dados: dict) -> str:
    """Avisa que recriar o container **dispara um ciclo na hora**.

    Descoberto aplicando de verdade: com `DLB_RUN_ON_START=1` — que é o padrão — o
    container recém-criado roda sync, backfill, síntese e ressurgir imediatamente.
    Num teste de três aplicares seguidos isso mastigou nove dias de histórico e
    gastou chamadas de modelo que ninguém agendou.

    O aviso lê o ambiente do container, não o arquivo: o que decide é o que está
    valendo agora.
    """
    ambiente = ((dados.get("container") or {}).get("env")) or {}
    if (ambiente.get("DLB_RUN_ON_START") or "1").strip() != "1":
        return ""
    liga = [
        nome
        for chave, nome in (
            ("DLB_BACKFILL", "backfill"),
            ("DLB_SINTESE", "síntese"),
            ("DLB_RESSURGIR", "ressurgir"),
        )
        if (ambiente.get(chave) or "0").strip() == "1"
    ]
    extra = f" — e {', '.join(liga)} junto" if liga else ""
    return (
        f" · atenção: DLB_RUN_ON_START=1, então recriar dispara um sync na hora{extra}, "
        "gastando chamada de modelo"
    )


def _view_config(estado: Estado, aviso: Raw = Raw(""), erros: tuple = ()) -> str:
    dados = estado.config()
    valores = dados["valores"]
    pendentes = {d["chave"] for d in dados["pendentes"]}

    grupos = []
    for grupo in painel_schema.GRUPOS:
        campos = [c for c in painel_schema.CONFIG_SCHEMA if c.grupo == grupo]
        grupos.append(
            substituir(
                '<fieldset class="bento-card config-group">'
                "<legend>$grupo</legend>"
                '<div class="config-grid">$campos</div>'
                "</fieldset>",
                grupo=grupo,
                campos=juntar(
                    [
                        _campo_html(
                            c,
                            valores.get(c.chave, ""),
                            c.chave in pendentes,
                            dados["segredos_preenchidos"].get(c.chave, False),
                        )
                        for c in campos
                    ],
                    "",
                ),
            )
        )

    faixa_pendente = (
        Raw("")
        if not dados["pendentes"]
        else substituir(
            """<article class="gestor-bar nivel-atencao faixa faixa-atencao">
  <div class="gestor-copy">
    <div class="gestor-head"><h3 class="gestor-titulo">Salvo, ainda não aplicado</h3></div>
    <p class="gestor-evidencia evidencia">$quais</p>
    <p class="gestor-acao acao">Aplicar recria o container com <code>./dlb.sh prod up</code>.
    <code>restart</code> não relê o `.env` — por isso não existe esse botão aqui.</p>
  </div>
</article>""",
            quais=", ".join(
                d["chave"]
                if painel_schema.POR_CHAVE[d["chave"]].segredo
                else f"{d['chave']}: arquivo {d['arquivo'] or '(vazio)'} × container {d['container'] or '(vazio)'}"
                for d in dados["pendentes"]
            ),
        )
    )

    faixa_erros = (
        Raw("")
        if not erros
        else substituir(
            '<article class="gestor-bar nivel-alerta faixa faixa-alerta">'
            '<div class="gestor-copy"><h3 class="gestor-titulo">Nada foi salvo</h3>$lista</div></article>',
            lista=lista(erros),
        )
    )

    faixa_dup = (
        Raw("")
        if not dados["duplicadas"]
        else substituir(
            '<article class="gestor-bar nivel-alerta faixa faixa-alerta"><div class="gestor-copy">'
            "<p class=gestor-evidencia>Chave repetida no arquivo: $quais. "
            "A primeira ocorrência é a que vale; salvar aqui remove a duplicata.</p></div></article>",
            quais=", ".join(
                f"{k} (linhas {', '.join(map(str, v))})" for k, v in dados["duplicadas"].items()
            ),
        )
    )

    desfazer = (
        Raw("")
        if not dados["tem_backup"]
        else substituir(
            """<form method=post action="/config/desfazer" class="acoes">
  <input type=hidden name=csrf value="$csrf">
  <button type=submit class="secundario">desfazer (volta o .env do backup)</button>
</form>""",
            csrf=estado.csrf,
        )
    )

    card_acoes_container = bento_card(
        "Aplicar & Backup",
        substituir(
            """<form method=post action="/config/aplicar" class="acoes">
  <input type=hidden name=csrf value="$csrf">
  <button type=submit $desabilitado>aplicar (recria o container)</button>
  <span class="ajuda">$quantas$efeito</span>
</form>
$desfazer""",
            csrf=estado.csrf,
            desabilitado=Raw("") if dados["pendentes"] else Raw("disabled"),
            quantas=(
                f"{len(dados['pendentes'])} chave(s) esperando"
                if dados["pendentes"]
                else "nada pendente"
            ),
            efeito=_efeito_do_aplicar(dados),
            desfazer=desfazer,
        ),
        nota="salvo ≠ aplicado",
        classe="config-actions",
    )

    corpo = substituir(
        """<div class="page-stack">
  <div class="page-head">
    <h1>Configuração</h1>
    <p class="detalhe">Escrevendo em <code>$env_path</code>. O arquivo é a intenção; o
    container é o que está valendo. Segredo é write-only: some da tela e não volta.</p>
  </div>
  $aviso
  $faixa_erros
  $faixa_dup
  $faixa_pendente
  <form method=post action="/config/salvar" class="page-stack">
    <input type=hidden name=csrf value="$csrf">
    $grupos
    <section class="bento-card config-actions">
      <div class="card-head"><h3 class="card-title">Salvar alterações</h3><span class="card-note">escrita atômica + backup .env.bak</span></div>
      <div class="acoes">
        <button type=submit>salvar no .env</button>
      </div>
    </section>
  </form>
  $card_acoes_container
</div>""",
        env_path=dados["env_path"],
        aviso=aviso,
        faixa_erros=faixa_erros,
        faixa_dup=faixa_dup,
        faixa_pendente=faixa_pendente,
        csrf=estado.csrf,
        grupos=juntar(grupos, ""),
        card_acoes_container=card_acoes_container,
    )
    return _pagina(estado, "Configuração", corpo, ativo="/config")


_TRIAR = """<form method=post action="/acervo/triar" class=triar>
  <input type=hidden name=csrf value="$csrf">
  <input type=hidden name=nota value="$nota">
  <input type=hidden name=volta value="$volta">
  <select name=para aria-label="triagem de $nota">$opcoes</select>
  <button type=submit>ok</button>
</form>"""


def _form_triagem(estado: Estado, nome: str, atual: str, volta: str) -> Raw:
    """O controle que grava julgamento humano — o único que escreve no vault.

    As quatro opções vêm de `models.TRIAGENS`, que é o vocabulário do `ESQUEMA` do
    vault. A atual aparece selecionada, e mandar a mesma é recusado com mensagem em
    vez de reescrever o arquivo por nada.
    """
    return substituir(
        _TRIAR,
        csrf=estado.csrf,
        nota=nome,
        volta=volta,
        opcoes=juntar(
            [
                substituir(
                    '<option value="$v"$sel>$v</option>',
                    v=opcao,
                    sel=Raw(" selected") if opcao == (atual or "inbox") else "",
                )
                for opcao in TRIAGENS
            ],
            "",
        ),
    )


def _view_acervo(estado: Estado, consulta: dict) -> str:
    def um(nome: str) -> str:
        return (consulta.get(nome) or [""])[0].strip()

    termo, triagem, categoria = um("q"), um("triagem"), um("categoria")
    entradas = estado.links()
    dados = estado.resumo_de(entradas)
    achados = filtrar(entradas, termo=termo, triagem=triagem, categoria=categoria)

    facetas = juntar(
        [
            substituir(
                '<a href="$href" class="seg-btn $classe">$rotulo ($n)</a>',
                href=f"/acervo?triagem={t}" if t else "/acervo",
                classe="ativo is-active" if triagem == t else "",
                rotulo=t or "todas",
                n=n,
            )
            for t, n in [("", dados["total"])] + list(dados["por_triagem"].items())
        ],
        " ",
    )

    volta = "/acervo" + (f"?q={termo}" if termo else "") + (
        ("&" if termo else "?") + f"triagem={triagem}" if triagem else ""
    )
    linhas = [
        [
            e.dia or "—",
            substituir('<a href="$url" rel="noreferrer noopener">$titulo</a>', url=e.url, titulo=e.titulo or e.nome),
            e.dominio,
            e.categoria,
            _form_triagem(estado, e.nome, e.triagem, volta),
            "—" if e.nota is None else e.nota,
        ]
        for e in reversed(achados[-300:])
    ]

    quantos = (
        f"{len(achados)} nota(s) no filtro"
        + (" · mostrando as 300 mais recentes" if len(achados) > 300 else "")
    )
    card_busca = bento_card(
        "Busca e facetas",
        substituir(
            """<form method=get action="/acervo" class="busca">
  <input type=search name=q value="$termo" placeholder="título, resumo, domínio, conceito…">
  <input type=hidden name=triagem value="$triagem">
  <button type=submit>buscar</button>
</form>
<div class="acervo-bar">
  <nav class="filtros seg-group" aria-label="Filtrar por triagem">$facetas</nav>
  <a href="/app/" class="pend-btn">Abrir no Explorador /app/ ↗</a>
</div>""",
            termo=termo,
            triagem=triagem,
            facetas=facetas,
        ),
        nota=f"{dados['total']} notas em 50_LINKS/",
    )
    card_notas = bento_card(
        "Notas do acervo",
        rolagem(
            tabela(
                ["dia", "título", "domínio", "categoria", "triagem (edita)", "nota"],
                linhas,
                vazio="Nenhuma nota com esse filtro.",
            )
        ),
        nota=quantos,
    )

    corpo = substituir(
        """<div class="page-stack">
  <div class="page-head">
    <h1>Acervo</h1>
    <p class="detalhe">$total notas em <code>50_LINKS/</code>. O vault é a verdade: isto
    é leitura sob demanda, sem índice em banco.</p>
  </div>
  $aviso
  $card_busca
  $card_notas
</div>""",
        total=dados["total"],
        aviso=estado.pegar_aviso(),
        card_busca=card_busca,
        card_notas=card_notas,
    )
    return _pagina(estado, "Acervo", corpo, ativo="/acervo")


# ---------------------------------------------------------------------- rotas


class Handler(BaseHTTPRequestHandler):
    """Rotas do painel. Somente leitura nesta fase."""

    server_version = "dlb-painel"
    sys_version = ""            # não anuncia a versão do Python
    protocol_version = "HTTP/1.1"

    @property
    def estado(self) -> Estado:
        return self.server.estado  # type: ignore[attr-defined]

    # `BaseHTTPRequestHandler` loga em stderr uma linha por requisição, com
    # formato próprio. Passa pelo `_log` do projeto para o painel rodando em
    # systemd ter a mesma cara do resto.
    def log_message(self, formato: str, *args) -> None:
        if getattr(self.server, "silencioso", False):
            return
        print(f"[painel] {self.address_string()} {formato % args}")

    def do_GET(self) -> None:
        self._despachar(corpo=True)

    def do_HEAD(self) -> None:
        self._despachar(corpo=False)

    def _metodo_nao_permitido(self) -> None:
        self._responder(
            405,
            b'{"erro":"metodo nao suportado neste painel"}',
            "application/json; charset=utf-8",
            extras={"Allow": "GET, HEAD, POST"},
        )

    do_PUT = do_DELETE = do_PATCH = _metodo_nao_permitido

    # ------------------------------------------------------------- mutação

    def do_POST(self) -> None:
        """As três únicas rotas que escrevem. Fronteira antes de qualquer efeito.

        A ordem importa: limite de corpo, origem, CSRF, e só então a ação. Validar
        depois de ler um corpo sem teto já teria deixado alguém prender memória.
        """
        rota = urlparse(self.path).path.rstrip("/") or "/"
        if not self._host_esperado():
            self._json({"erro": "Host não atendido por este painel"}, True, codigo=421)
            return
        if rota == "/entrar":
            # Login vem antes de tudo: não há sessão para checar, e o CSRF token
            # da tela de login existe, mas exigi-lo aqui só criaria um caminho em
            # que ninguém consegue entrar depois de reiniciar o painel.
            try:
                corpo_bruto = self._ler_corpo()
            except ValueError as exc:
                self._json({"erro": str(exc)}, True, codigo=413)
                return
            if not self._origem_confiavel():
                self._json(self._diagnostico_de_origem(), True, codigo=403)
                return
            self._entrar(
                {k: v[0] if v else "" for k, v in parse_qs(corpo_bruto, keep_blank_values=True).items()}
            )
            return
        if rota == "/api/auth/nostr/entrar":
            try:
                corpo_bruto = self._ler_corpo()
            except ValueError as exc:
                self._json({"ok": False, "erro": str(exc)}, True, codigo=413)
                return
            if not self._origem_confiavel():
                self._json(self._diagnostico_de_origem(), True, codigo=403)
                return
            self._entrar_nostr_post(corpo_bruto)
            return
        if not self._autorizado():
            self._json({"erro": "não autenticado"}, True, codigo=401)
            return
        rotas_api = {
            "/api/acervo/triar",
            "/api/acervo/avaliar",
            "/api/acervo/notas",
            "/api/acervo/reclassificar",
            "/api/acervo/lote",
            "/api/executar",
        }
        if rota not in {
            "/config/salvar",
            "/config/aplicar",
            "/config/desfazer",
            "/acervo/triar",
            "/executar",
            *rotas_api,
        }:
            self._metodo_nao_permitido()
            return
        try:
            corpo = self._ler_corpo()
        except ValueError as exc:
            self._json({"erro": str(exc)}, True, codigo=413)
            return
        if not self._origem_confiavel():
            self._json(self._diagnostico_de_origem(), True, codigo=403)
            return
        content_type = (self.headers.get("Content-Type") or "").lower()
        bruto_json: dict | None = None
        form_qs: dict[str, list[str]] | None = None
        if rota in rotas_api and "application/json" in content_type:
            try:
                bruto = json.loads(corpo or "{}")
            except json.JSONDecodeError:
                self._json({"ok": False, "erro": "JSON inválido"}, True, codigo=400)
                return
            if not isinstance(bruto, dict):
                self._json({"ok": False, "erro": "JSON deve ser objeto"}, True, codigo=400)
                return
            bruto_json = bruto
            campos = {str(k): v for k, v in bruto.items()}
        else:
            form_qs = parse_qs(corpo, keep_blank_values=True)
            campos = {k: v[0] if v else "" for k, v in form_qs.items()}
        csrf_campo = campos.get("csrf")
        csrf_recebido = (
            csrf_campo
            if isinstance(csrf_campo, str) and csrf_campo
            else (self.headers.get("X-CSRF-Token") or "")
        )
        if not secrets.compare_digest(csrf_recebido, self.estado.csrf):
            self._json({"erro": "token de formulário inválido — recarregue a página"}, True, codigo=403)
            return
        campos.pop("csrf", None)
        if rota in rotas_api:
            self._api_acervo_mutacao(rota, campos, bruto_json, form_qs)
            return
        try:
            if rota == "/config/salvar":
                self._salvar(campos)
            elif rota == "/config/aplicar":
                self._aplicar()
            elif rota == "/config/desfazer":
                self._desfazer()
            elif rota == "/acervo/triar":
                self._triar(campos)
                self._redirecionar(campos.get("volta") or "/acervo")
                return
            else:
                self._executar(campos)
                self._redirecionar(campos.get("volta") or "/execucoes")
                return
        except acoes.Recusado as exc:
            # Recusa é resposta, não erro: nome de nota que não existe, triagem
            # que já é a atual, comando fora da lista branca.
            self.estado.ultimo_aviso = substituir(
                "<article class='faixa faixa-atencao'><p>$erro</p></article>", erro=str(exc)
            )
            self._redirecionar(campos.get("volta") or "/acervo")
            return
        except Exception as exc:  # noqa: BLE001
            self.log_message("erro em %s: %s: %s", rota, type(exc).__name__, exc)
            self.estado.ultimo_aviso = substituir(
                "<article class='faixa faixa-alerta'><h3>Falhou</h3><p>$erro</p></article>",
                erro=f"{type(exc).__name__}: {exc}",
            )
        self._redirecionar("/config")

    def _ler_corpo(self) -> str:
        tamanho = self.headers.get("Content-Length")
        try:
            n = int(tamanho or 0)
        except ValueError:
            raise ValueError("Content-Length inválido") from None
        if n > CORPO_MAXIMO:
            raise ValueError(f"corpo de {n} bytes passa do teto de {CORPO_MAXIMO}")
        return self.rfile.read(n).decode("utf-8", errors="replace")

    def _host_esperado(self) -> bool:
        """O `Host` da requisição tem de ser um nome que este painel atende.

        Sem isto existe caminho de **DNS rebinding**: uma página em `evil.com`
        aponta o domínio para `127.0.0.1`, e o navegador manda
        `Host: evil.com:8765` com `Origin: http://evil.com`. Os dois batem entre
        si, então a checagem de origem passa — e, sendo mesma origem para o
        navegador, a página **lê a resposta** e com ela o token de CSRF.

        Comparar contra a lista do que o servidor atende quebra a cadeia no
        primeiro elo. É a defesa padrão para servidor local, e custa dez linhas.
        """
        bruto = (self.headers.get("Host") or "").strip().lower()
        if not bruto:
            # HTTP/1.1 exige `Host`. Ausente é cliente estranho, não navegador.
            return False
        nome = bruto.rsplit(":", 1)[0].strip("[]") if ":" in bruto else bruto
        # Ponto final é FQDN absoluto e legal no `Host`; `maquina.ts.net.` e
        # `maquina.ts.net` são o mesmo nome, e tratá-los como diferentes daria 421
        # em navegador que manda a forma absoluta.
        nome = nome.rstrip(".")
        porta = bruto.rsplit(":", 1)[1] if ":" in bruto else ""
        if porta and porta != str(self.server.server_port):   # type: ignore[attr-defined]
            return False
        return nome in self.estado.hosts_aceitos(
            getattr(self.server, "server_address", ("", 0))[0]
        )

    def _origem_confiavel(self) -> bool:
        """`Origin` (ou `Referer`) tem de ser um nome que este painel atende.

        A primeira versão comparava `Origin` com o `Host` **da própria
        requisição**, e isso quebra na hora em que existe proxy na frente: o
        navegador manda `Origin: https://maquina.SEU-TAILNET.ts.net` e o proxy
        reescreve o `Host` para `127.0.0.1:8765`. Os dois deixam de bater, e o
        painel recusava um login perfeitamente legítimo com "origem cruzada
        recusada" — foi o que aconteceu de verdade.

        Comparar com a **lista de nomes aceitos** (`hosts_aceitos`, que o operador
        declara em `PAINEL_HOSTS`) resolve os dois lados: não depende de cabeçalho
        que proxy reescreve, e continua recusando origem estranha.

        Compara só o nome, sem porta: atrás de proxy a porta pública (443) não é a
        interna. Isso deixa passar um POST vindo de outro serviço no **mesmo**
        nome, em outra porta — e aí quem barra é o token de CSRF, que aquela
        origem não consegue ler por causa da política de mesma origem.

        Ausência de `Origin` e de `Referer` é cliente que não é navegador (curl),
        e aí o CSRF token — que ele não tem como adivinhar — é quem barra.
        """
        origem = self.headers.get("Origin") or ""
        if origem.strip().lower() == "null":
            # Origem opaca: `file://`, iframe com sandbox, ou política de
            # referrer restritiva. Não é "origem hostil" nem "mesma origem" — é
            # ausência de informação, e o que decide nesse caso é o token de CSRF,
            # que uma página de outra origem não consegue ler (política de mesma
            # origem impede ler a resposta que o traz).
            origem = ""
        origem = origem or self.headers.get("Referer") or ""
        if not origem:
            return True
        try:
            nome = urlparse(origem).hostname or ""
        except ValueError:
            return False
        if not nome:
            return False
        return nome.strip().lower().rstrip(".") in self.estado.hosts_aceitos(
            getattr(self.server, "server_address", ("", 0))[0]
        )

    def _diagnostico_de_origem(self) -> dict:
        """A recusa diz **o que viu e o que aceita**, não só que recusou.

        "origem cruzada recusada" sozinho custou uma ida e volta de adivinhação
        em campo: sem o valor do `Origin`, ninguém sabia se era
        proxy, nome diferente ou processo velho. Estes campos são cabeçalhos do
        próprio navegador dele — não há segredo em devolvê-los, e há um dia de
        diferença em ter ou não.
        """
        return {
            "erro": "origem cruzada recusada",
            "origin_recebido": self.headers.get("Origin"),
            "referer_recebido": self.headers.get("Referer"),
            "host_recebido": self.headers.get("Host"),
            "nomes_aceitos": sorted(
                self.estado.hosts_aceitos(
                    getattr(self.server, "server_address", ("", 0))[0]
                )
            ),
            "como_resolver": "acrescente o nome em PAINEL_HOSTS no .env e reinicie o painel",
        }

    def _redirecionar(self, para: str) -> None:
        """303 depois de POST: recarregar a página não reenvia o formulário."""
        self.send_response(303)
        self.send_header("Location", para)
        self.send_header("Content-Length", "0")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def _salvar(self, campos: dict) -> None:
        estado = self.estado
        # Segredo em branco significa "mantenha o que está lá" — write-only. Sem
        # isto, abrir a tela e salvar apagaria o DISCORD_TOKEN.
        for campo in painel_schema.CONFIG_SCHEMA:
            if campo.segredo and not (campos.get(campo.chave) or "").strip():
                campos.pop(campo.chave, None)

        limpos, erros = painel_schema.validar_tudo(campos)
        if erros:
            # Nada é escrito: aplicar metade de um formulário deixaria o `.env`
            # num estado que ninguém pediu.
            estado.ultimo_aviso = substituir(
                "<article class='faixa faixa-alerta'><h3>Nada foi salvo</h3>$lista</article>",
                lista=lista(erros),
            )
            return
        resultado = env_io.escrever(estado.cfg.env_path, limpos)
        if not resultado.mudadas:
            estado.ultimo_aviso = Raw(
                "<article class='faixa faixa-info'><p>Nada mudou — os valores já eram esses.</p></article>"
            )
            return
        estado.ultimo_aviso = substituir(
            """<article class='faixa faixa-info'>
  <h3>Salvo em $arquivo</h3>
  <p class=evidencia>$quais</p>
  <p class=acao>Backup em $backup. Para o container passar a usar, clique em aplicar.</p>
</article>""",
            arquivo=str(estado.cfg.env_path),
            quais=", ".join(sorted(resultado.mudadas)),
            backup=str(resultado.backup) if resultado.backup else "(não havia arquivo antes)",
        )

    def _aplicar(self) -> None:
        estado = self.estado
        # Recriar o container é job: entra no histórico como qualquer outro, para
        # "por que o painel ficou fora do ar às 3h" ter resposta.
        with journal.registrar(estado.cfg.state_dir, "aplicar", ["config", "aplicar"]) as run:
            resultado = compose.aplicar(estado.cfg.env_path.parent)
            run.contar("ok" if resultado["ok"] else "falha")
            run.fechar(exit_code=0 if resultado["ok"] else 1, erro=None if resultado["ok"] else resultado["saida"][:300])
        estado.ultimo_aviso = substituir(
            """<article class='faixa faixa-$tom'>
  <h3>$titulo</h3>
  <p class=evidencia><code>$comando</code> → código $codigo</p>
  <pre class=saida>$saida</pre>
</article>""",
            tom="info" if resultado["ok"] else "alerta",
            titulo="Container recriado com o .env atual" if resultado["ok"] else "O aplicar falhou",
            comando=resultado["comando"],
            codigo="—" if resultado["codigo"] is None else resultado["codigo"],
            saida=resultado["saida"] or "(sem saída)",
        )

    def _desfazer(self) -> None:
        estado = self.estado
        voltou = env_io.restaurar(estado.cfg.env_path)
        estado.ultimo_aviso = Raw(
            "<article class='faixa faixa-info'><p>O <code>.env</code> voltou ao backup, "
            "byte a byte. O container segue com o que tinha até você aplicar.</p></article>"
        )
        if not voltou:
            estado.ultimo_aviso = Raw(
                "<article class='faixa faixa-alerta'><p>Não havia backup para voltar.</p></article>"
            )

    # ---------------------------------------------------------- autenticação

    def _cookie_sessao(self) -> str:
        """O valor do cookie de sessão, se houver. Parse à mão e sem tolerância.

        `http.cookies` resolveria, mas o formato aqui é um par só e o parser da
        stdlib tolera coisa que navegador não manda — menos superfície é melhor
        numa checagem de acesso.
        """
        bruto = self.headers.get("Cookie") or ""
        for pedaco in bruto.split(";"):
            nome, _, valor = pedaco.strip().partition("=")
            if nome == COOKIE:
                return valor.strip()
        return ""

    def _autorizado(self) -> bool:
        estado = self.estado
        if not estado.exige_token:
            # Sem token configurado o painel só sobe em loopback (ver `construir`),
            # então quem alcança a porta já está na máquina.
            return True
        return estado.sessao_valida(self._cookie_sessao())

    def _enviar_cookie_redirect(self, sessao: str, destino: str = "/") -> None:
        self.send_response(303)
        self.send_header("Location", destino)
        self.send_header(
            "Set-Cookie",
            # `HttpOnly`: JavaScript não lê, então um XSS não rouba a sessão.
            # `SameSite=Strict`: navegador não manda o cookie em requisição vinda
            # de outro site, o que fecha o CSRF por baixo do token de formulário.
            f"{COOKIE}={sessao}; HttpOnly; SameSite=Strict; Path=/",
        )
        self.send_header("Content-Length", "0")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def _entrar(self, campos: dict) -> None:
        sessao = self.estado.entrar(campos.get("token", ""))
        if sessao is None:
            # Sem dizer se o token existe ou está errado, e sem tela de "tente
            # de novo" que conte tentativas: são dados que só ajudam quem adivinha.
            self._html(_view_login(self.estado, "Token não aceito."), True, codigo=401)
            return
        self._enviar_cookie_redirect(sessao, "/")

    def _api_auth_nostr_desafio(self, corpo: bool) -> None:
        host = self.headers.get("Host") or ""
        desafio = self.estado.criar_desafio_nostr(host=host)
        if desafio is None:
            self._json(
                {
                    "ok": False,
                    "habilitado": False,
                    "erro": "Módulo nostr_auth indisponível neste servidor.",
                },
                corpo,
                codigo=503,
            )
            return
        self._json(
            {
                "ok": True,
                "habilitado": self.estado.nostr_habilitado,
                "challenge": desafio["challenge"],
                "ttl_s": desafio["ttl_s"],
                "evento": desafio["evento"],
                "callback_path": "/entrar/amber",
            },
            corpo,
        )

    def _entrar_nostr_post(self, corpo_bruto: str) -> None:
        content_type = (self.headers.get("Content-Type") or "").lower()
        eh_json = "application/json" in content_type
        evento = None
        if eh_json:
            try:
                bruto = json.loads(corpo_bruto or "{}")
            except json.JSONDecodeError:
                self._json({"ok": False, "erro": "JSON inválido"}, True, codigo=400)
                return
            if isinstance(bruto, dict):
                ev = bruto.get("evento")
                if ev is None:
                    ev = bruto.get("event")
                if ev is None and {"pubkey", "sig", "kind"}.issubset(bruto.keys()):
                    ev = bruto
                if isinstance(ev, str):
                    try:
                        ev = json.loads(ev)
                    except json.JSONDecodeError:
                        ev = None
                if isinstance(ev, dict):
                    evento = ev
        else:
            campos = {
                k: v[0] if v else ""
                for k, v in parse_qs(corpo_bruto, keep_blank_values=True).items()
            }
            ev_txt = (campos.get("evento") or campos.get("event") or "").strip()
            if ev_txt:
                try:
                    ev = json.loads(ev_txt)
                    if isinstance(ev, dict):
                        evento = ev
                except json.JSONDecodeError:
                    evento = None

        if not isinstance(evento, dict):
            motivo = "Evento Nostr ausente ou JSON inválido."
            if eh_json:
                self._json({"ok": False, "erro": motivo}, True, codigo=401)
            else:
                self._html(_view_login(self.estado, motivo), True, codigo=401)
            return

        sessao, npub, motivo = self.estado.entrar_nostr(
            evento, host=self.headers.get("Host") or ""
        )
        if sessao is None:
            if eh_json:
                self._json({"ok": False, "erro": motivo}, True, codigo=401)
            else:
                self._html(_view_login(self.estado, motivo), True, codigo=401)
            return

        if eh_json:
            cookie_hdr = f"{COOKIE}={sessao}; HttpOnly; SameSite=Strict; Path=/"
            self._json(
                {"ok": True, "npub": npub},
                True,
                codigo=200,
                extras={"Set-Cookie": cookie_hdr},
            )
        else:
            self._enviar_cookie_redirect(sessao, "/")

    def _entrar_amber(self, consulta: dict, corpo: bool) -> None:
        ev_txt = (
            (consulta.get("event") or consulta.get("evento") or [""])[0].strip()
        )
        evento = None
        if ev_txt:
            try:
                parsed = json.loads(ev_txt)
                if isinstance(parsed, dict):
                    evento = parsed
            except json.JSONDecodeError:
                evento = None
        if evento is None:
            self._html(
                _view_login(self.estado, "Evento retornado pelo Amber ausente ou inválido."),
                corpo,
                codigo=401,
            )
            return
        sessao, _npub, motivo = self.estado.entrar_nostr(
            evento, host=self.headers.get("Host") or ""
        )
        if sessao is None:
            self._html(_view_login(self.estado, motivo), corpo, codigo=401)
            return
        self._enviar_cookie_redirect(sessao, "/")

    # ------------------------------------------------ Nostr Connect (NIP-46)

    def _url_relay(self) -> str:
        """Endereço do relay embutido, como o celular vai enxergar.

        Usa o `Host` que o navegador mandou (já validado por `_host_esperado`):
        se o navegador alcança o painel por esse nome, o celular na mesma rede
        também alcança. Atrás de proxy TLS (`X-Forwarded-Proto: https`) vira wss.
        """
        host = (self.headers.get("Host") or "").strip()
        esquema = "wss" if (self.headers.get("X-Forwarded-Proto") or "").lower() == "https" else "ws"
        return f"{esquema}://{host}/nostr-relay"

    def _api_connect_novo(self, corpo: bool) -> None:
        if not self.estado.nostr_habilitado:
            self._json(
                {"ok": False, "habilitado": False,
                 "erro": "Login por Nostr não configurado (defina PAINEL_NOSTR_NPUBS no .env)."},
                corpo,
                codigo=503,
            )
            return
        sessao = self.estado.connect.criar(self.headers.get("Host") or "", self._url_relay())
        self._json({"ok": True, **sessao}, corpo)

    def _api_connect_estado(self, consulta: dict, corpo: bool) -> None:
        sid = (consulta.get("id") or [""])[0]
        estado = self.estado.connect.consultar(sid)
        cookie = estado.pop("cookie", "")
        if cookie:
            self._json(
                {"ok": True, **estado},
                corpo,
                extras={"Set-Cookie": f"{COOKIE}={cookie}; HttpOnly; SameSite=Strict; Path=/"},
            )
            return
        self._json({"ok": estado["fase"] not in ("erro", "expirado"), **estado}, corpo)

    def _relay_nostr(self, corpo: bool) -> None:
        """Relay Nostr embutido (WebSocket) — só para o login por QR.

        Público por necessidade: quem conecta é o Amber, que não tem cookie do
        painel. O que segura a porta aberta é o filtro do relay
        (`nostr_connect.Relay._validar`: só kind 24133 endereçado a uma sessão de
        login viva), o teto de conexões e o tempo de vida de cada uma.
        """
        if not self.estado.nostr_habilitado:
            self._json({"erro": "Login por Nostr não configurado"}, corpo, codigo=404)
            return
        chave = ws.pedido_valido(self.headers)
        if chave is None:
            # GET comum (ou HEAD): uma descrição curta, no espírito do NIP-11.
            self._json(
                {"name": "LinkBrain Painel (relay de login)", "supported_nips": [1, 46],
                 "description": "Relay embutido: aceita só kind 24133 das sessões de login por QR."},
                corpo,
            )
            return
        with self.server.trava_relay:                       # type: ignore[attr-defined]
            if self.server.relay_abertos >= RELAY_MAXIMO:   # type: ignore[attr-defined]
                self._json({"erro": f"máximo de {RELAY_MAXIMO} conexões no relay"}, True, codigo=503)
                return
            self.server.relay_abertos += 1                  # type: ignore[attr-defined]
        try:
            self.send_response(101, "Switching Protocols")
            self.send_header("Upgrade", "websocket")
            self.send_header("Connection", "Upgrade")
            self.send_header("Sec-WebSocket-Accept", ws.chave_aceite(chave))
            self.end_headers()
            self.wfile.flush()
            self.close_connection = True
            self._laco_relay()
        finally:
            with self.server.trava_relay:                   # type: ignore[attr-defined]
                self.server.relay_abertos -= 1              # type: ignore[attr-defined]

    def _laco_relay(self) -> None:
        conexao_ws = ws.ConexaoWS(self.rfile, self.wfile)
        relay = self.estado.connect.relay
        conexao = relay.abrir(conexao_ws.enviar_texto)
        inicio = ultima = time.monotonic()
        fim = threading.Event()

        def vigia() -> None:
            # Leitura bloqueante sem timeout (timeout no socket deixa o arquivo
            # do `http.server` inutilizável); quem encerra conexão parada ou
            # velha é esta thread, derrubando o socket por baixo da leitura.
            while not fim.wait(RELAY_PING_S):
                agora = time.monotonic()
                if agora - ultima > RELAY_OCIOSO_S or agora - inicio > RELAY_VIDA_S:
                    conexao_ws.fechar(1001)
                    try:
                        self.connection.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
                    return
                try:
                    conexao_ws.ping()
                except OSError:
                    return

        threading.Thread(target=vigia, daemon=True).start()
        try:
            while True:
                texto = conexao_ws.ler_mensagem()
                ultima = time.monotonic()
                relay.tratar(conexao, texto)
        except ws.WSFechado as exc:
            conexao_ws.fechar(exc.codigo if exc.codigo != 1006 else 1000)
        except (OSError, ValueError):
            pass
        finally:
            fim.set()
            relay.fechar(conexao)

    def _api_painel_fragmentos(self, consulta: dict, corpo: bool) -> None:
        bruto_r = (consulta.get("r") or [""])[0].strip()
        if bruto_r:
            pedidas = [p.strip() for p in bruto_r.split(",") if p.strip()]
            invalidas = [p for p in pedidas if p not in REGIOES_DASHBOARD]
            if invalidas:
                self._json(
                    {
                        "erro": f"região inválida: {', '.join(invalidas)}",
                        "regioes_validas": list(REGIOES_DASHBOARD),
                    },
                    corpo,
                    codigo=400,
                )
                return
        else:
            pedidas = list(REGIOES_CORPO_DASHBOARD)

        snap = self.estado.instantaneo()
        versoes = self.estado.versoes_dominio(snap=snap)
        chave_etag = json.dumps(
            {"r": pedidas, "v": versoes}, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        etag = f'"{hashlib.sha256(chave_etag).hexdigest()[:16]}"'
        if _etag_bate(self.headers.get("If-None-Match") or "", etag):
            self._responder(
                304,
                b"",
                "application/json; charset=utf-8",
                corpo=False,
                extras={"ETag": etag},
                cache_control="no-store",
            )
            return

        regioes_raw, _d, _s = _regioes_dashboard(self.estado, quais=pedidas, snap=snap)
        payload = {
            "versoes": versoes,
            "regioes": {nome: str(regioes_raw[nome]) for nome in pedidas if nome in regioes_raw},
        }
        bruto = json.dumps(payload, ensure_ascii=False, indent=2, default=str).encode("utf-8")
        self._responder(
            200,
            bruto,
            "application/json; charset=utf-8",
            corpo,
            extras={"ETag": etag},
            cache_control="no-store",
        )

    def _despachar(self, corpo: bool) -> None:
        alvo = urlparse(self.path)
        rota, consulta = alvo.path.rstrip("/") or "/", parse_qs(alvo.query)
        if not self._host_esperado():
            self._json(
                {"erro": "Host não atendido por este painel", "host": self.headers.get("Host")},
                corpo,
                codigo=421,
            )
            return
        # O CSS, o JS e os endpoints públicos de desafio/callback Nostr ficam abertos
        # antes da sessão existir.
        rota_aberta = (
            rota.startswith("/static/")
            or rota in {
                "/api/auth/nostr/desafio",
                "/entrar/amber",
                "/nostr-relay",
                "/api/auth/nostr/connect/novo",
                "/api/auth/nostr/connect/estado",
            }
        )
        if not rota_aberta and not self._autorizado():
            if rota.startswith("/api/"):
                self._json({"erro": "não autenticado"}, corpo, codigo=401)
            else:
                self._html(_view_login(self.estado), corpo, codigo=401)
            return
        try:
            if rota == "/":
                self._html(_view_dashboard(self.estado), corpo)
            elif rota == "/estado":
                # A tela anterior, tabular, continua existindo: o dashboard é para
                # olhar todo dia, esta é para conferir número por número.
                self._html(_view_painel(self.estado), corpo)
            elif rota == "/api/dashboard":
                self._json(self.estado.dashboard(), corpo)
            elif rota == "/api/painel/fragmentos":
                self._api_painel_fragmentos(consulta, corpo)
            elif rota == "/api/auth/nostr/desafio":
                self._api_auth_nostr_desafio(corpo)
            elif rota == "/entrar/amber":
                self._entrar_amber(consulta, corpo)
            elif rota == "/nostr-relay":
                self._relay_nostr(corpo)
            elif rota == "/api/auth/nostr/connect/novo":
                self._api_connect_novo(corpo)
            elif rota == "/api/auth/nostr/connect/estado":
                self._api_connect_estado(consulta, corpo)
            elif rota == "/api/ao-vivo":
                self._ao_vivo()
            elif rota == "/execucoes":
                self._html(_view_execucoes(self.estado, consulta), corpo)
            elif rota == "/agenda":
                self._html(_view_agenda(self.estado), corpo)
            elif rota == "/config":
                self._html(_view_config(self.estado, aviso=self.estado.pegar_aviso()), corpo)
            elif rota == "/api/config":
                self._json(self.estado.config(), corpo)
            elif rota == "/chat":
                self._chat(consulta, corpo, html=True)
            elif rota == "/acervo":
                self._html(_view_acervo(self.estado, consulta), corpo)
            elif rota == "/api/estado":
                self._json(self.estado.com_alertas(), corpo)
            elif rota == "/api/execucoes":
                self._json(
                    {"execucoes": self.estado.execucoes(limite=_inteiro(consulta, "limite", 100))},
                    corpo,
                )
            elif rota == "/api/agenda":
                self._json(self.estado.agenda(), corpo)
            elif rota == "/api/chat":
                self._chat(consulta, corpo, html=False)
            elif rota == "/api/acervo":
                self._api_acervo(consulta, corpo)
            elif rota == "/api/meta":
                self._json(
                    {
                        "csrf": self.estado.csrf,
                        "vault": str(self.estado.cfg.vault_path),
                        "vault_nome": Path(self.estado.cfg.vault_path).name,
                        "categorias": list(CATEGORIAS),
                        "areas": list(AREAS),
                        "triagens": list(TRIAGENS),
                        "exige_token": self.estado.exige_token,
                        "nostr_habilitado": self.estado.nostr_habilitado,
                        "build": info_build(),
                    },
                    corpo,
                )
            elif rota == "/api/temas":
                self._api_temas(consulta, corpo)
            elif rota == "/api/ressurgir":
                self._api_ressurgir(consulta, corpo)
            elif rota == "/api/sinteses":
                self._json(sintese_mod.ler_sinteses(self.estado.cfg.vault_path), corpo)
            elif rota == "/app":
                if alvo.path == "/app":
                    self.send_response(302)
                    self.send_header("Location", "/app/")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                self._frontend("index.html", corpo)
            elif rota.startswith("/app/"):
                self._frontend(rota[len("/app/"):], corpo)
            elif rota.startswith("/static/"):
                self._estatico(rota[len("/static/"):], corpo)
            else:
                self._json({"erro": "rota inexistente", "rota": rota}, corpo, codigo=404)
        except BrokenPipeError:
            pass    # aba fechada no meio do download; não é erro do painel
        except Exception as exc:  # noqa: BLE001
            # Uma tela que estoura não pode derrubar o servidor: o painel é
            # justamente o que se abre quando algo já está errado.
            self.log_message("erro em %s: %s: %s", rota, type(exc).__name__, exc)
            self._json({"erro": f"{type(exc).__name__}: {exc}"}, corpo, codigo=500)

    def _chat(self, consulta: dict, corpo: bool, html: bool) -> None:
        """A única rota que gasta modelo. Recusa requisição vinda de outro site.

        `Sec-Fetch-Site` é enviado pelo navegador e diz de onde a requisição
        partiu. Sem esta guarda, uma página hostil aberta na mesma máquina
        poderia queimar a janela de uso com `<img src="/chat?q=...">` — pedido que
        não manda `Origin` nenhum, então checar `Origin` não pegaria. Cliente que
        não manda o cabeçalho (curl, script) passa: a guarda é contra navegador,
        que é quem tem o problema.
        """
        origem = (self.headers.get("Sec-Fetch-Site") or "").strip().lower()
        if origem and origem not in {"same-origin", "none"}:
            self._json(
                {"erro": "requisição de outro site não pode gastar modelo", "sec_fetch_site": origem},
                corpo,
                codigo=403,
            )
            return

        pergunta = (consulta.get("q") or [""])[0].strip()
        if pergunta:
            registro = self.estado.chat.perguntar(pergunta)
        else:
            registro = None
        if html:
            self._html(_view_chat(self.estado, consulta, pergunta), corpo)
            return
        self._json(
            {
                "situacao": self.estado.chat.situacao(),
                "resposta": registro.como_dict() if registro else None,
            },
            corpo,
        )

    def _ao_vivo(self) -> None:
        """Fluxo de eventos com os números que mudam sozinhos.

        O que **não** vai por aqui: SVG. Gráfico só muda quando o acervo muda, e aí o
        cliente recarrega a página inteira — uma vez por captura, algumas vezes ao
        dia. Mandar SVG a cada tick seria pagar kilobytes por uma imagem idêntica.

        O que vai: um punhado de números e a **versão do acervo**. O cliente compara
        a versão com a que ele tem e decide recarregar. Custo medido por tick, com o
        cache do agregado quente: **0,3 ms** de servidor.

        Teto de clientes porque `ThreadingHTTPServer` gasta uma thread por conexão
        aberta, e conexão de SSE não fecha. Num painel de um usuário, quatro abas é
        folga; sem teto, uma aba recarregada mil vezes viraria mil threads.
        """
        with self.server.trava_sse:                    # type: ignore[attr-defined]
            if self.server.sse_abertos >= SSE_MAXIMO:  # type: ignore[attr-defined]
                self._json({"erro": f"máximo de {SSE_MAXIMO} clientes ao vivo"}, True, codigo=503)
                return
            self.server.sse_abertos += 1               # type: ignore[attr-defined]
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            while True:
                dados = self._pulso()
                self.wfile.write(f"data: {json.dumps(dados, ensure_ascii=False)}\n\n".encode())
                self.wfile.flush()
                time.sleep(SSE_INTERVALO_S)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass    # aba fechada; é o fim normal de um SSE, não erro
        finally:
            with self.server.trava_sse:                # type: ignore[attr-defined]
                self.server.sse_abertos -= 1           # type: ignore[attr-defined]

    def _pulso(self) -> dict:
        return self.estado.pulso()

    def _triar(self, campos: dict) -> None:
        estado = self.estado
        resultado = acoes.triar(estado.cfg, campos.get("nota", ""), campos.get("para", ""))
        # O memo do acervo é por `(mtime_ns, size)`: a nota mudou, então a próxima
        # leitura relê **só ela**. Não precisa invalidar nada à mão.
        estado.ultimo_aviso = substituir(
            "<article class='faixa faixa-info'><p><strong>$nota</strong>: "
            "triagem <code>$de</code> → <code>$para</code>. Já está no arquivo do vault; "
            "recarregue no Obsidian para ver.</p></article>",
            nota=resultado.nota,
            de=resultado.de,
            para=resultado.para,
        )

    def _executar(self, campos: dict) -> None:
        estado = self.estado
        comando = (campos.get("comando") or "").strip()
        resultado = acoes.rodar(estado.cfg, comando)
        tom = "info" if resultado.ok else ("atencao" if resultado.recusado else "alerta")
        titulo = (
            f"{comando} terminou"
            if resultado.ok
            else (f"{comando} foi recusado — outra execução está com o lock"
                  if resultado.recusado
                  else f"{comando} falhou")
        )
        estado.ultimo_aviso = substituir(
            """<article class='faixa faixa-$tom'>
  <h3>$titulo</h3>
  <p class=evidencia>código $codigo</p>
  <pre class=saida>$saida</pre>
</article>""",
            tom=tom,
            titulo=titulo,
            codigo="—" if resultado.codigo is None else resultado.codigo,
            saida=resultado.saida,
        )

    @staticmethod
    def _serializar_link(e) -> dict:
        return {
            "nome": e.nome,
            "url": e.url,
            "titulo": e.titulo,
            "dia": e.dia,
            "semana": e.semana,
            "dominio": e.dominio,
            "categoria": e.categoria,
            "area": e.area,
            "triagem": e.triagem,
            "nota": e.nota,
            "resumo": e.resumo,
            "porque_importa": e.porque_importa,
            "autor": e.autor,
            "fonte": e.fonte,
            "conceitos": e.conceitos,
            "sem_pagina": e.sem_pagina,
            "minhas_notas": e.minhas_notas,
        }

    def _api_acervo_mutacao(
        self,
        rota: str,
        campos: dict,
        bruto_json: dict | None,
        form_qs: dict[str, list[str]] | None = None,
    ) -> None:
        """Executa mutações JSON/form da API já autenticadas e com CSRF validado."""
        def _texto(chave: str) -> str:
            valor = campos.get(chave)
            if valor is None:
                return ""
            return valor if isinstance(valor, str) else str(valor)

        try:
            if rota == "/api/acervo/triar":
                res = acoes.triar(
                    self.estado.cfg, _texto("nota"), _texto("para")
                )
                payload = {"ok": True, "nota": res.nota, "de": res.de, "para": res.para}
            elif rota == "/api/acervo/avaliar":
                if bruto_json is not None:
                    valor_bruto = bruto_json.get("valor")
                else:
                    valor_bruto = campos.get("valor", "")
                valor = _parse_valor_avaliacao(valor_bruto)
                res = acoes.avaliar(self.estado.cfg, _texto("nota"), valor)
                payload = {"ok": True, "nota": res.nota, "de": res.de, "para": res.para}
            elif rota == "/api/acervo/notas":
                if bruto_json is not None:
                    texto_bruto = bruto_json.get("texto", "")
                    texto_notas = "" if texto_bruto is None else texto_bruto
                else:
                    texto_notas = _texto("texto")
                res = acoes.salvar_notas(
                    self.estado.cfg, _texto("nota"), texto_notas
                )
                payload = {"ok": True, "nota": res.nota, "texto": res.texto}
            elif rota == "/api/acervo/reclassificar":
                nota_bruta = bruto_json.get("nota") if bruto_json is not None else campos.get("nota", "")
                if nota_bruta is None:
                    nota = ""
                elif isinstance(nota_bruta, str):
                    nota = nota_bruta
                else:
                    raise acoes.Recusado("nome de nota inválido.")

                cat_bruta = bruto_json.get("categoria") if bruto_json is not None else campos.get("categoria")
                if cat_bruta is None:
                    categoria = None
                elif isinstance(cat_bruta, str):
                    categoria = cat_bruta.strip() or None
                else:
                    raise acoes.Recusado("categoria inválida.")

                area_bruta = bruto_json.get("area") if bruto_json is not None else campos.get("area")
                if area_bruta is None:
                    area = None
                elif isinstance(area_bruta, str):
                    area = area_bruta.strip() or None
                else:
                    raise acoes.Recusado("área inválida.")

                res = acoes.reclassificar(
                    self.estado.cfg, nota, categoria=categoria, area=area
                )
                payload = {
                    "ok": True,
                    "nota": res.nota,
                    "categoria": res.categoria_para,
                    "area": res.area_para,
                }
            elif rota == "/api/acervo/lote":
                if bruto_json is not None:
                    notas = bruto_json.get("notas")
                    para = bruto_json.get("para")
                else:
                    notas = form_qs.get("notas") if form_qs else None
                    para = campos.get("para", "")

                if not isinstance(notas, list) or len(notas) == 0:
                    raise acoes.Recusado("informe ao menos uma nota em 'notas'.")
                if len(notas) > 200:
                    raise acoes.Recusado("o limite do lote é de 200 notas por vez.")
                if any(not isinstance(n, str) for n in notas):
                    raise acoes.Recusado("todos os itens de 'notas' devem ser texto.")
                if not isinstance(para, str) or para not in TRIAGENS:
                    raise acoes.Recusado(
                        f"triagem '{para}' não existe. Use: {', '.join(TRIAGENS)}."
                    )

                atualizadas: list[str] = []
                ignoradas: list[dict] = []
                for n in notas:
                    try:
                        acoes.triar(self.estado.cfg, n, para)
                        atualizadas.append(n)
                    except acoes.Recusado as exc:
                        ignoradas.append({"nota": n, "motivo": str(exc)})
                payload = {
                    "ok": True,
                    "para": para,
                    "atualizadas": atualizadas,
                    "ignoradas": ignoradas,
                }
            else:
                cmd_bruto = (
                    bruto_json.get("comando")
                    if bruto_json is not None
                    else campos.get("comando", "")
                )
                comando = cmd_bruto.strip() if isinstance(cmd_bruto, str) else ""
                if comando not in acoes.COMANDOS:
                    raise acoes.Recusado(
                        f"comando '{comando}' não é permitido pelo painel."
                    )
                res = acoes.rodar(self.estado.cfg, comando)
                payload = {
                    "ok": res.ok,
                    "comando": res.comando,
                    "codigo": res.codigo,
                    "recusado": res.recusado,
                    "saida": res.saida,
                }
        except acoes.Recusado as exc:
            self._json({"ok": False, "erro": str(exc)}, True, codigo=400)
            return
        except Exception as exc:  # noqa: BLE001
            self.log_message("erro em %s: %s: %s", rota, type(exc).__name__, exc)
            self._json({"ok": False, "erro": f"{type(exc).__name__}: {exc}"}, True, codigo=500)
            return
        self._json(payload, True, codigo=200)

    def _api_acervo(self, consulta: dict, corpo: bool) -> None:
        def um(nome: str) -> str:
            return (consulta.get(nome) or [""])[0].strip()

        entradas = self.estado.links()
        achados = filtrar(
            entradas,
            termo=um("q"),
            triagem=um("triagem"),
            categoria=um("categoria"),
            area=um("area"),
        )
        limite = _inteiro(consulta, "limite", 0)
        recortado = achados[-limite:] if limite else achados
        self._json(
            {
                "total": len(entradas),
                "no_filtro": len(achados),
                "resumo": self.estado.resumo_de(entradas),
                "links": [self._serializar_link(e) for e in recortado],
            },
            corpo,
        )

    def _api_ressurgir(self, consulta: dict, corpo: bool) -> None:
        """Prévia somente-leitura de links antigos para redescobrir no painel.

        Lê `.state/ressurgir.json` apenas para respeitar a carência do que já foi
        postado — nunca grava o histórico e nunca posta no Discord.
        """
        cfg = self.estado.cfg
        dias = _inteiro_faixa(consulta, "dias", cfg.ressurgir_dias, 1, 3650)
        n = _inteiro_faixa(consulta, "n", cfg.ressurgir_n, 1, 12)
        seed_param = (consulta.get("seed") or [""])[0].strip()
        semente = seed_param or str(cfg.vault_path)
        semente_exibida = seed_param

        hoje = painel_dados._hoje(cfg.timezone).isoformat()
        hoje_data = date.fromisoformat(hoje)
        entradas = self.estado.links()
        candidatos = ressurgir_mod.elegiveis(entradas, hoje, dias)
        historico = ressurgir_mod.Historico.carregar(Path(cfg.state_dir))
        escolhidos = ressurgir_mod.escolher(candidatos, historico, hoje, n, semente)

        itens = []
        for e in escolhidos:
            item = self._serializar_link(e)
            try:
                item["idade_dias"] = (hoje_data - date.fromisoformat(e.dia)).days
            except ValueError:
                item["idade_dias"] = 0
            itens.append(item)

        self._json(
            {
                "hoje": hoje,
                "dias": dias,
                "seed": semente_exibida,
                "elegiveis": len(candidatos),
                "itens": itens,
            },
            corpo,
        )

    def _api_temas(self, consulta: dict, corpo: bool) -> None:
        limiar = max(1, _inteiro(consulta, "limiar", 3) or 3)
        entradas = self.estado.links()
        rel = temas_mod.levantar(self.estado.cfg.vault_path, entradas, limiar=limiar)

        def serializar(t) -> dict:
            return {
                "nome": t.nome,
                "total": t.total,
                "dias": t.dias,
                "primeiro": t.primeiro,
                "ultimo": t.ultimo,
                "tem_pagina": t.tem_pagina,
                "variantes": sorted(t.variantes),
                "links": [e.nome for e in t.links],
            }

        self._json(
            {
                "limiar": rel.limiar,
                "maduros": [serializar(t) for t in rel.maduros],
                "chegando": [serializar(t) for t in rel.chegando],
                "resto": rel.resto,
                "descartados": [{"nome": n, "total": c} for n, c in rel.descartados],
            },
            corpo,
        )

    # ------------------------------------------------------------- respostas

    def _responder(
        self,
        codigo: int,
        dados: bytes,
        tipo: str,
        corpo: bool = True,
        extras: dict | None = None,
        cache_control: str = "no-store",
    ) -> None:
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(dados)))
        # O painel mostra estado agora. Cache aqui produz tela mentindo.
        self.send_header("Cache-Control", cache_control)
        self.send_header("X-Content-Type-Options", "nosniff")
        # `same-origin`, não `no-referrer`. A diferença não é estética: com
        # `no-referrer` o navegador não manda `Referer` **e** serializa a origem
        # como opaca, mandando `Origin: null` no POST do formulário. O painel
        # recusava o próprio formulário por causa de um cabeçalho que eu tinha
        # posto por higiene — e nenhum teste pegou, porque teste manda os
        # cabeçalhos que o teste quer, não os que o navegador decide mandar.
        #
        # `same-origin` mantém a privacidade que interessa (nada vaza para
        # terceiro) e devolve `Origin` e `Referer` nas requisições do próprio
        # painel.
        self.send_header("Referrer-Policy", "same-origin")
        # Nada de externo: sem CDN, sem fonte remota, sem inline. Fecha o
        # caminho fácil de um XSS virar exfiltração.
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; style-src 'self'; script-src 'self'; img-src 'self' data:; connect-src 'self'; form-action 'self'",
        )
        for chave, valor in (extras or {}).items():
            self.send_header(chave, valor)
        self.end_headers()
        if corpo and codigo != 304:
            self.wfile.write(dados)

    def _html(self, texto: str, corpo: bool, codigo: int = 200) -> None:
        self._responder(codigo, texto.encode("utf-8"), "text/html; charset=utf-8", corpo)

    def _json(
        self,
        dados: object,
        corpo: bool,
        codigo: int = 200,
        extras: dict | None = None,
    ) -> None:
        bruto = json.dumps(dados, ensure_ascii=False, indent=2, default=str).encode("utf-8")
        self._responder(
            codigo, bruto, "application/json; charset=utf-8", corpo, extras=extras
        )

    def _estatico(self, nome: str, corpo: bool) -> None:
        tipo = ARQUIVOS_ESTATICOS.get(nome)
        if tipo is None:
            self._json({"erro": "arquivo inexistente", "arquivo": nome}, corpo, codigo=404)
            return
        dados = (ESTATICOS / nome).read_bytes()
        etag = f'"{hashlib.sha256(dados).hexdigest()[:16]}"'
        if _etag_bate(self.headers.get("If-None-Match") or "", etag):
            self._responder(
                304,
                b"",
                tipo,
                corpo=False,
                extras={"ETag": etag},
                cache_control="no-cache",
            )
            return
        self._responder(
            200,
            dados,
            tipo,
            corpo,
            extras={"ETag": etag},
            cache_control="no-cache",
        )

    def _frontend(self, nome: str, corpo: bool) -> None:
        tipo = ARQUIVOS_FRONTEND.get(nome)
        if tipo is None:
            self._json({"erro": "arquivo inexistente", "arquivo": nome}, corpo, codigo=404)
            return
        caminho = FRONTEND_DIR / nome
        if not caminho.is_file():
            self._json({"erro": "frontend indisponível", "arquivo": nome}, corpo, codigo=404)
            return
        self._responder(200, caminho.read_bytes(), tipo, corpo)


def _etag_bate(if_none_match: str, etag: str) -> bool:
    if not if_none_match:
        return False
    alvo = etag.strip()
    if alvo.startswith("W/"):
        alvo = alvo[2:].strip()
    for parte in if_none_match.split(","):
        limpo = parte.strip()
        if limpo == "*":
            return True
        if limpo.startswith("W/"):
            limpo = limpo[2:].strip()
        if limpo == alvo:
            return True
    return False


def _inteiro(consulta: dict, nome: str, padrao: int) -> int:
    try:
        return max(0, int((consulta.get(nome) or [""])[0]))
    except (TypeError, ValueError):
        return padrao


def _inteiro_faixa(
    consulta: dict, nome: str, padrao: int, minimo: int, maximo: int
) -> int:
    bruto = (consulta.get(nome) or [""])[0].strip()
    if not bruto:
        valor = padrao
    else:
        try:
            valor = int(bruto)
        except (TypeError, ValueError):
            valor = padrao
    return max(minimo, min(maximo, valor))


def _parse_valor_avaliacao(valor_bruto):
    """Normaliza o campo `valor` de `/api/acervo/avaliar`, preservando recusa a `bool`."""
    if valor_bruto is None:
        return None
    if isinstance(valor_bruto, bool):
        return valor_bruto
    if isinstance(valor_bruto, int):
        return valor_bruto
    if isinstance(valor_bruto, str):
        limpo = valor_bruto.strip()
        if not limpo:
            return None
        if re.fullmatch(r"-?[0-9]+", limpo):
            return int(limpo)
        raise acoes.Recusado("a nota deve ser um inteiro de 1 a 5 (ou vazia para limpar).")
    return valor_bruto


# ------------------------------------------------------------------- servidor


def construir(cfg: Config, host: str = "127.0.0.1", porta: int = 8765, silencioso: bool = False):
    """Cria o servidor sem subir o laço — é o que o teste usa.

    Fora de loopback **exige** `PAINEL_TOKEN`. Sem token, qualquer um que alcance a
    porta entra, e `http.server` não tem timeout de leitura nem teto de conexão:
    seria um servidor de borda sem autenticação e sem defesa contra conexão lenta.
    Com token ainda falta TLS, e o aviso na subida diz isso — token em HTTP puro só
    é aceitável dentro de rede já criptografada, como uma tailnet.
    """
    tem_auth = bool(cfg.painel_token or getattr(cfg, "painel_nostr_npubs", ()))
    if host not in LOOPBACK and not tem_auth:
        raise Erro(
            f"host {host!r} não é loopback e `PAINEL_TOKEN` (nem `PAINEL_NOSTR_NPUBS`) está definido. "
            "Sem autenticação, quem alcança a porta entra. Defina PAINEL_TOKEN ou "
            "PAINEL_NOSTR_NPUBS no .env, ou use `ssh -N -L 8765:127.0.0.1:8765` e continue em loopback."
        )
    servidor = ThreadingHTTPServer((host, porta), Handler)
    servidor.estado = Estado(cfg)          # type: ignore[attr-defined]
    servidor.sse_abertos = 0               # type: ignore[attr-defined]
    servidor.trava_sse = threading.Lock()  # type: ignore[attr-defined]
    servidor.relay_abertos = 0             # type: ignore[attr-defined]
    servidor.trava_relay = threading.Lock()  # type: ignore[attr-defined]
    servidor.silencioso = silencioso       # type: ignore[attr-defined]
    servidor.daemon_threads = True
    return servidor


def servir(cfg: Config, host: str = "127.0.0.1", porta: int = 8765) -> int:
    servidor = construir(cfg, host, porta)
    endereco = f"http://{host}:{servidor.server_port}"
    print(f"Painel em {endereco} — vault {cfg.vault_path}")
    nostr_npubs = getattr(cfg, "painel_nostr_npubs", ())
    if cfg.painel_token or nostr_npubs:
        modos = []
        if cfg.painel_token:
            modos.append("PAINEL_TOKEN")
        if nostr_npubs:
            modos.append(f"PAINEL_NOSTR_NPUBS ({len(nostr_npubs)} chave(s))")
        print(f"Autenticação: {' + '.join(modos)} — o painel vai pedir login.")
        if host not in LOOPBACK and cfg.painel_token:
            print(
                "AVISO: sem TLS o token viaja em texto puro. Só faça isso dentro de "
                "rede criptografada (tailnet) ou atrás de um proxy com TLS."
            )
    else:
        print("Sem autenticação (PAINEL_TOKEN e PAINEL_NOSTR_NPUBS vazios) — por isso só em loopback.")
    print("Ctrl-C para parar.")

    # SIGTERM é como o systemd para o serviço, e sinal **não é exceção**: sem este
    # tratador, `systemctl stop` deixaria o run do painel eternamente "rodando" no
    # journal. Descoberto matando o painel à mão durante os testes.
    def parar(_sinal, _quadro):
        raise KeyboardInterrupt

    try:
        signal.signal(signal.SIGTERM, parar)
    except ValueError:
        # Não é a thread principal (acontece em teste). Não é motivo para não subir.
        pass

    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\nParando.")
    finally:
        servidor.server_close()
    return 0
