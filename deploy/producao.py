#!/usr/bin/env python3
"""Coloca e atualiza o discord-link-brain inteiro em produção num único comando.

    ./deploy/producao.py                  fluxo completo (7 módulos)
    ./deploy/producao.py --seco           ensaio completo, sem alterar GitHub nem servidor
    ./deploy/producao.py --status         painel colorido da saúde atual da produção
    ./deploy/producao.py --sem-testes     pula a suíte local para deploy rápido
    ./deploy/producao.py --forcar-rebuild reconstrói containers mesmo sem commit novo
    ./deploy/producao.py --help           todas as opções

Zero dependências externas (apenas biblioteca padrão do Python 3).
Segue o mesmo padrão visual de `./testar.py` (caixas Unicode, cores ANSI com
degradação automática quando redirecionado ou com `NO_COLOR`).

Segurança: NUNCA lê, imprime ou trafega valores de segredos do `.env` remoto.
Se `PAINEL_TOKEN` faltar no servidor, é gerado e gravado lá dentro com `0600`.
"""

from __future__ import annotations

import argparse
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


# ------------------------------------------------------------------ aparência


class Cor:
    """Escapes ANSI que desligam automaticamente fora de terminal ou com NO_COLOR."""

    def __init__(self, ativo: bool):
        def faz(codigo: str) -> str:
            return f"\033[{codigo}m" if ativo else ""

        self.ativo = ativo
        self.zero = faz("0")
        self.forte = faz("1")
        self.fraco = faz("2")
        self.verde = faz("32")
        self.vermelho = faz("31")
        self.amarelo = faz("33")
        self.ciano = faz("36")
        self.azul = faz("34")
        self.roxo = faz("35")


def decidir_cor(modo: str) -> bool:
    if modo == "sempre":
        return True
    if modo == "nunca":
        return False
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("TERM") == "dumb":
        return False
    return sys.stdout.isatty()


def _limpar_ansi(texto: str) -> str:
    return re.sub(r"\033\[[0-9;]*m", "", texto)


class Tela:
    """Apresentação estruturada por módulos, no padrão visual do projeto."""

    def __init__(self, cor: Cor):
        self.c = cor
        self.w = min(shutil.get_terminal_size((88, 24)).columns, 96)

    def caixa(self, titulo: str, linhas: list[str], tom: str = "") -> None:
        c = self.c
        borda = tom or c.ciano
        interno = self.w - 4

        def linha_pad(conteudo: str) -> str:
            vis = len(_limpar_ansi(conteudo))
            pad = max(0, interno - vis)
            return f"{borda}│{c.zero} {conteudo}{' ' * pad} {borda}│{c.zero}"

        print(f"{borda}╭{'─' * (self.w - 2)}╮{c.zero}")
        print(linha_pad(f"{c.forte}{titulo}{c.zero}"))
        if linhas:
            print(f"{borda}├{'─' * (self.w - 2)}┤{c.zero}")
            for ln in linhas:
                print(linha_pad(ln))
        print(f"{borda}╰{'─' * (self.w - 2)}╯{c.zero}")

    def modulo(self, idx: int, total: int, nome: str) -> None:
        c = self.c
        etiqueta = f" [{idx}/{total}] {nome} "
        traco = max(4, self.w - len(etiqueta) - 3)
        print()
        print(f"{c.ciano}{c.forte}──{etiqueta}{c.zero}{c.fraco}{'─' * traco}{c.zero}")

    def rodando(self, texto: str) -> None:
        c = self.c
        print(f"  {c.ciano}•{c.zero} {texto}", flush=True)

    def ok(self, texto: str, detalhe: str = "", duracao: float | None = None) -> None:
        c = self.c
        sufixo = f" {c.fraco}({detalhe}){c.zero}" if detalhe else ""
        tempo = f" {c.fraco}{duracao:.1f}s{c.zero}" if duracao is not None else ""
        print(f"  {c.verde}✔{c.zero} {texto}{sufixo}{tempo}", flush=True)

    def aviso(self, texto: str, detalhe: str = "") -> None:
        c = self.c
        sufixo = f" {c.fraco}— {detalhe}{c.zero}" if detalhe else ""
        print(f"  {c.amarelo}⚠{c.zero} {texto}{sufixo}", flush=True)

    def erro(self, texto: str, detalhe: str = "") -> None:
        c = self.c
        print(f"  {c.vermelho}✘{c.zero} {c.forte}{texto}{c.zero}", flush=True)
        if detalhe:
            for ln in detalhe.strip().splitlines()[:12]:
                print(f"    {c.fraco}{ln}{c.zero}", flush=True)

    def info(self, texto: str) -> None:
        c = self.c
        print(f"    {c.fraco}{texto}{c.zero}", flush=True)


# ------------------------------------------------------------------ execução


@dataclass
class Alvo:
    host: str
    user: str
    key: str
    deploy_dir: str
    branch: str
    porta: int
    seco: bool
    sem_testes: bool
    forcar_rebuild: bool


class FalhaDeploy(RuntimeError):
    def __init__(self, modulo: str, motivo: str, detalhe: str = ""):
        super().__init__(motivo)
        self.modulo = modulo
        self.detalhe = detalhe


def rodar_local(cmd: list[str], cwd: Path = RAIZ, timeout: int = 300) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def ssh_cmd(alvo: Alvo, comando_remoto: str) -> list[str]:
    base = [
        "ssh",
        "-o", "BatchMode=yes",
        "-o", "ConnectTimeout=8",
    ]
    if alvo.key and Path(alvo.key).is_file():
        base += ["-i", alvo.key]
    base += [f"{alvo.user}@{alvo.host}", comando_remoto]
    return base


def rodar_remoto(alvo: Alvo, script: str, timeout: int = 300) -> subprocess.CompletedProcess:
    return subprocess.run(
        ssh_cmd(alvo, "bash -s"),
        input=script,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def _eh_local_no_servidor(alvo: Alvo) -> bool:
    try:
        return RAIZ.resolve() == Path(alvo.deploy_dir).resolve()
    except OSError:
        return False


def executar_no_alvo(alvo: Alvo, script: str, timeout: int = 300) -> subprocess.CompletedProcess:
    if _eh_local_no_servidor(alvo):
        return subprocess.run(
            ["bash", "-s"],
            input=script,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    return rodar_remoto(alvo, script, timeout=timeout)


# ------------------------------------------------------------------ módulos


def modulo_1_prevoo_local(tela: Tela, alvo: Alvo) -> dict:
    tela.modulo(1, 7, "Pré-voo Local (Git, Frontend & Testes)")

    # 1.1 Branch e commit local
    t0 = time.monotonic()
    r_branch = rodar_local(["git", "rev-parse", "--abbrev-ref", "HEAD"])
    r_hash = rodar_local(["git", "rev-parse", "--short", "HEAD"])
    r_status = rodar_local(["git", "status", "--porcelain"])
    if r_branch.returncode != 0 or r_hash.returncode != 0:
        raise FalhaDeploy("Pré-voo Local", "Este diretório não parece ser um repositório Git válido.")

    branch_atual = r_branch.stdout.strip()
    commit_local = r_hash.stdout.strip()
    sujos = [
        ln for ln in r_status.stdout.splitlines()
        if ln.strip() and not ln.strip().endswith("graphify-out/")
    ]
    if branch_atual != alvo.branch:
        tela.aviso(f"Branch atual é '{branch_atual}' (destino configurado: '{alvo.branch}')")
    else:
        tela.ok(f"Git pronto na branch {branch_atual}", f"commit {commit_local}", time.monotonic() - t0)

    if sujos:
        tela.aviso(
            f"Há {len(sujos)} arquivo(s) local(is) modificado(s)/não rastreado(s)",
            "o servidor receberá apenas o que estiver commitado no GitHub",
        )

    # 1.2 Validação do frontend (sintaxe JS + guarda CSP zero inline styles)
    t0 = time.monotonic()
    frontend_dir = RAIZ / "frontend"
    if frontend_dir.is_dir():
        js_files = sorted(frontend_dir.rglob("*.js")) + sorted(frontend_dir.rglob("*.mjs"))
        node_bin = shutil.which("node")
        if node_bin and js_files:
            for js in js_files:
                chk = rodar_local([node_bin, "--check", str(js)])
                if chk.returncode != 0:
                    raise FalhaDeploy(
                        "Pré-voo Local",
                        f"Erro de sintaxe JavaScript em {js.relative_to(RAIZ)}",
                        chk.stderr or chk.stdout,
                    )
            tela.ok(f"Sintaxe JS validada ({len(js_files)} arquivos)", "node --check", time.monotonic() - t0)
        else:
            tela.aviso("Node.js não encontrado localmente", "pulando node --check")

        # Checagem CSP: zero inline styles em frontend/
        t0 = time.monotonic()
        violacoes: list[str] = []
        for arq in [frontend_dir / "index.html", *sorted((frontend_dir / "src").rglob("*.js"))]:
            if arq.is_file() and "style=" in arq.read_text(encoding="utf-8", errors="ignore"):
                violacoes.append(str(arq.relative_to(RAIZ)))
        if violacoes:
            raise FalhaDeploy(
                "Pré-voo Local",
                "Encontrados atributos style= inline no frontend (viola CSP do painel)",
                ", ".join(violacoes),
            )
        tela.ok("Guarda CSP do Observatório OK", "zero inline styles", time.monotonic() - t0)

    # 1.3 Suíte de testes
    if alvo.sem_testes:
        tela.aviso("Suíte de testes pulada (--sem-testes)")
    else:
        tela.rodando("Rodando suíte automatizada completa (unittest)...")
        t0 = time.monotonic()
        r_test = rodar_local([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-t", "."], timeout=180)
        dur = time.monotonic() - t0
        if r_test.returncode != 0:
            raise FalhaDeploy(
                "Pré-voo Local",
                "A suíte de testes falhou — deploy bloqueado por segurança.",
                (r_test.stderr or r_test.stdout)[-1200:],
            )
        m = re.search(r"Ran (\d+) tests", r_test.stderr or r_test.stdout)
        qtd = m.group(1) if m else "todos"
        tela.ok(f"Suíte de testes aprovada ({qtd} testes, 0 falhas)", "unittest", dur)

    return {"commit_local": commit_local, "branch_atual": branch_atual}


def modulo_2_sincronizar_github(tela: Tela, alvo: Alvo) -> None:
    tela.modulo(2, 7, f"Sincronização com GitHub (origin/{alvo.branch})")

    t0 = time.monotonic()
    r_fetch = rodar_local(["git", "fetch", "origin", alvo.branch], timeout=60)
    if r_fetch.returncode != 0:
        raise FalhaDeploy("GitHub", "Não foi possível consultar origin.", r_fetch.stderr or r_fetch.stdout)

    r_ahead = rodar_local(["git", "rev-list", "--count", f"origin/{alvo.branch}..HEAD"])
    ahead = int((r_ahead.stdout or "0").strip() or "0")

    if ahead == 0:
        tela.ok(f"GitHub já está sincronizado com HEAD", f"origin/{alvo.branch}", time.monotonic() - t0)
        return

    if alvo.seco:
        tela.aviso(f"{ahead} commit(s) local(is) aguardando push", "--seco: não enviado")
        return

    tela.rodando(f"Enviando {ahead} commit(s) para origin/{alvo.branch}...")
    t0 = time.monotonic()
    r_push = rodar_local(["git", "push", "origin", alvo.branch], timeout=90)
    if r_push.returncode != 0:
        raise FalhaDeploy("GitHub", "Falha ao executar git push.", r_push.stderr or r_push.stdout)
    tela.ok(f"{ahead} commit(s) enviado(s) para origin/{alvo.branch}", "git push", time.monotonic() - t0)


def modulo_3_verificar_servidor(tela: Tela, alvo: Alvo) -> dict:
    tela.modulo(3, 7, f"Conexão & Pré-requisitos no Servidor ({alvo.host})")

    t0 = time.monotonic()
    script = f"""
set -euo pipefail
DEPLOY_DIR={shlex.quote(alvo.deploy_dir)}
echo "HOST=$(hostname)"
test -d "$DEPLOY_DIR/.git" || {{ echo "ERR=NO_REPO"; exit 11; }}
cd "$DEPLOY_DIR"
if [[ -z "${{DOCKER_CONFIG:-}}" && -e "$HOME/.docker" && ! -r "$HOME/.docker" ]]; then
    export DOCKER_CONFIG="$PWD/.docker-cli"; mkdir -p "$DOCKER_CONFIG"
fi
docker compose version >/dev/null 2>&1 || {{ echo "ERR=NO_COMPOSE"; exit 12; }}
test -f .env || {{ echo "ERR=NO_ENV"; exit 13; }}
DIRTY="$(git status --porcelain)"
if [[ -n "$DIRTY" ]]; then
    echo "ERR=DIRTY_REPO"
    exit 14
fi
echo "COMMIT=$(git rev-parse --short HEAD)"
echo "OK=1"
"""
    res = executar_no_alvo(alvo, script, timeout=30)
    dur = time.monotonic() - t0
    if res.returncode != 0:
        mapa = {
            11: f"Pasta {alvo.deploy_dir} não existe no servidor — rode deploy/bootstrap-servidor.sh antes.",
            12: "Docker Compose v2 não está disponível no servidor.",
            13: f"Arquivo .env não existe em {alvo.deploy_dir}.",
            14: f"Há alterações não commitadas em {alvo.deploy_dir} no servidor.",
        }
        motivo = mapa.get(res.returncode, f"Não foi possível conectar via SSH em {alvo.user}@{alvo.host}.")
        raise FalhaDeploy("Servidor Remoto", motivo, res.stderr or res.stdout)

    kv = dict(ln.split("=", 1) for ln in res.stdout.splitlines() if "=" in ln)
    tela.ok(
        f"SSH conectado em {kv.get('HOST', alvo.host)}",
        f"commit atual {kv.get('COMMIT', '?')}",
        dur,
    )
    tela.ok("Repositório remoto limpo, .env presente e Docker Compose v2 OK")
    return kv


def modulo_4_configurar_painel_remoto(tela: Tela, alvo: Alvo) -> None:
    tela.modulo(4, 7, "Segurança do Painel & Observatório (.env remoto)")

    t0 = time.monotonic()
    seco_py = "True" if alvo.seco else "False"
    hosts_padrao = f"{alvo.host},zimacube"
    script = f"""
set -euo pipefail
cd {shlex.quote(alvo.deploy_dir)}
python3 - <<'PY'
import secrets
from pathlib import Path
from dlb import env_io

seco = {seco_py}
p = Path(".env")
atual = env_io.ler(p)
faltam = []
alteracoes = {{}}

if not (atual.get("PAINEL_TOKEN") or "").strip():
    faltam.append("PAINEL_TOKEN")
    alteracoes["PAINEL_TOKEN"] = secrets.token_urlsafe(32)
if not (atual.get("PAINEL_HOSTS") or "").strip():
    faltam.append("PAINEL_HOSTS")
    alteracoes["PAINEL_HOSTS"] = {hosts_padrao!r}

if not faltam:
    print("STATUS=OK")
elif seco:
    print("STATUS=FALTA:" + ",".join(faltam))
else:
    env_io.escrever(p, alteracoes)
    print("STATUS=GRAVADO:" + ",".join(faltam))
PY
"""
    res = executar_no_alvo(alvo, script, timeout=30)
    dur = time.monotonic() - t0
    if res.returncode != 0:
        raise FalhaDeploy("Segurança do Painel", "Falha ao conferir .env remoto.", res.stderr or res.stdout)

    saida = (res.stdout or "").strip()
    if "STATUS=OK" in saida:
        tela.ok("PAINEL_TOKEN e PAINEL_HOSTS já configurados no servidor", "nenhum segredo exibido", dur)
    elif "STATUS=GRAVADO:" in saida:
        chaves = saida.split("STATUS=GRAVADO:", 1)[1].strip()
        tela.ok(f"Chaves configuradas com segurança no servidor: {chaves}", "permissão 0600 · valor oculto", dur)
    elif "STATUS=FALTA:" in saida:
        chaves = saida.split("STATUS=FALTA:", 1)[1].strip()
        tela.aviso(f"Seriam geradas automaticamente no servidor: {chaves}", "--seco")
    else:
        tela.ok("Configuração verificada", "", dur)


def modulo_5_atualizar_e_build(tela: Tela, alvo: Alvo) -> dict:
    tela.modulo(5, 7, "Atualização de Código & Build Docker (prod · responder · painel)")

    t0 = time.monotonic()
    forcar = "1" if alvo.forcar_rebuild else "0"
    seco = "1" if alvo.seco else "0"
    script = f"""
set -euo pipefail
cd {shlex.quote(alvo.deploy_dir)}
if [[ -z "${{DOCKER_CONFIG:-}}" && -e "$HOME/.docker" && ! -r "$HOME/.docker" ]]; then
    export DOCKER_CONFIG="$PWD/.docker-cli"; mkdir -p "$DOCKER_CONFIG"
fi

exec 9>.deploy.lock
flock -n 9 || {{ echo "LOCKED=1"; exit 21; }}

git fetch origin {shlex.quote(alvo.branch)}
PREV="$(git rev-parse HEAD)"
NEW="$(git rev-parse origin/{shlex.quote(alvo.branch)})"
echo "PREV=${{PREV:0:7}}"
echo "NEW=${{NEW:0:7}}"

ALL_RUNNING=1
for c in dlb-prod dlb-responder dlb-painel; do
    running="$(docker inspect --format '{{{{.State.Running}}}}' "$c" 2>/dev/null || echo false)"
    [[ "$running" == true ]] || ALL_RUNNING=0
done
echo "ALL_RUNNING=$ALL_RUNNING"

if [[ "$PREV" == "$NEW" && "$ALL_RUNNING" == 1 && "{forcar}" == "0" ]]; then
    echo "ACTION=NOOP"
    exit 0
fi

if [[ "{seco}" == "1" ]]; then
    echo "ACTION=DRYRUN"
    git log --oneline "$PREV..$NEW" | sed 's/^/COMMIT_DIFF=/'
    exit 0
fi

if [[ "$PREV" != "$NEW" ]]; then
    git checkout {shlex.quote(alvo.branch)} >/dev/null 2>&1
    git merge --ff-only "origin/{shlex.quote(alvo.branch)}" >/dev/null
fi

./dlb.sh prod up
echo "ACTION=DEPLOYED"
"""
    tela.rodando("Sincronizando código e reconstruindo imagens (dlb-prod, dlb-responder, dlb-painel)...")
    res = executar_no_alvo(alvo, script, timeout=300)
    dur = time.monotonic() - t0

    if res.returncode == 21:
        raise FalhaDeploy("Build Docker", "Outro deploy já está em andamento no servidor (.deploy.lock).")
    if res.returncode != 0:
        raise FalhaDeploy("Build Docker", "Falha ao atualizar código ou subir os containers.", (res.stderr or res.stdout)[-1500:])

    kv = {}
    diffs = []
    for ln in res.stdout.splitlines():
        if ln.startswith("COMMIT_DIFF="):
            diffs.append(ln.split("=", 1)[1])
        elif "=" in ln:
            k, v = ln.split("=", 1)
            kv[k] = v

    action = kv.get("ACTION", "DEPLOYED")
    prev = kv.get("PREV", "?")
    new = kv.get("NEW", "?")

    if action == "NOOP":
        tela.ok(f"Servidor já está no commit {new} com os 3 containers ativos", "nada a reconstruir", dur)
    elif action == "DRYRUN":
        tela.aviso(f"Atualizaria {prev} → {new} e reconstruiria os 3 containers", "--seco")
        for d in diffs[:8]:
            tela.info(d)
    else:
        if prev != new:
            tela.ok(f"Código atualizado no servidor ({prev} → {new})", "fast-forward")
        else:
            tela.ok(f"Commit {new} mantido com rebuild completo", "forçado / recuperação")
        tela.ok("Imagens construídas e containers recriados", "dlb-prod · dlb-responder · dlb-painel", dur)

    return {"prev": prev, "new": new, "action": action}


def _reverter_remoto(tela: Tela, alvo: Alvo, prev_commit: str) -> None:
    if not prev_commit or prev_commit == "?":
        return
    tela.aviso(f"Executando rollback automático para {prev_commit}...")
    script = f"""
set -euo pipefail
cd {shlex.quote(alvo.deploy_dir)}
if [[ -z "${{DOCKER_CONFIG:-}}" && -e "$HOME/.docker" && ! -r "$HOME/.docker" ]]; then
    export DOCKER_CONFIG="$PWD/.docker-cli"; mkdir -p "$DOCKER_CONFIG"
fi
git checkout {shlex.quote(alvo.branch)} >/dev/null 2>&1
git reset --hard {shlex.quote(prev_commit)} >/dev/null
./dlb.sh prod up >/dev/null
"""
    res = executar_no_alvo(alvo, script, timeout=240)
    if res.returncode == 0:
        tela.ok(f"Rollback concluído para {prev_commit}")
    else:
        tela.erro("Rollback automático também falhou — verifique o servidor manualmente.", res.stderr or res.stdout)


def modulo_6_saude_containers(tela: Tela, alvo: Alvo, build_info: dict) -> dict:
    tela.modulo(6, 7, "Verificação de Saúde dos Containers (Healthcheck)")

    if alvo.seco:
        tela.aviso("Healthcheck em tempo real pulado", "--seco")
        return {}

    containers = [
        ("dlb-prod", "Agendador do pipeline (sync/backfill/síntese)"),
        ("dlb-responder", "Bot ?buscar no Discord"),
        ("dlb-painel", f"Painel + Observatório (porta {alvo.porta})"),
    ]
    t0 = time.monotonic()
    estados: dict[str, str] = {}

    for tentativa in range(1, 16):
        script = f"""
cd {shlex.quote(alvo.deploy_dir)}
if [[ -z "${{DOCKER_CONFIG:-}}" && -e "$HOME/.docker" && ! -r "$HOME/.docker" ]]; then
    export DOCKER_CONFIG="$PWD/.docker-cli"; mkdir -p "$DOCKER_CONFIG"
fi
for c in dlb-prod dlb-responder dlb-painel; do
    st="$(docker inspect --format '{{{{.State.Status}}}}|{{{{if .State.Health}}}}{{{{.State.Health.Status}}}}{{{{else}}}}sem-hc{{{{end}}}}' "$c" 2>/dev/null || echo 'ausente|ausente')"
    echo "$c=$st"
done
"""
        res = executar_no_alvo(alvo, script, timeout=20)
        estados = {}
        for ln in res.stdout.splitlines():
            if "=" in ln:
                k, v = ln.split("=", 1)
                estados[k.strip()] = v.strip()

        todos_ok = True
        for nome, _ in containers:
            st = estados.get(nome, "ausente|ausente")
            run_st, hc_st = (st.split("|", 1) + ["?"])[:2]
            if run_st != "running" or hc_st not in {"healthy", "sem-hc"}:
                todos_ok = False
        if todos_ok:
            break
        time.sleep(3)
    else:
        for nome, desc in containers:
            tela.erro(f"{nome} ({desc})", f"estado final: {estados.get(nome, '?')}")
        if build_info.get("action") == "DEPLOYED" and build_info.get("prev") != build_info.get("new"):
            _reverter_remoto(tela, alvo, build_info["prev"])
        raise FalhaDeploy("Saúde dos Containers", "Nem todos os containers atingiram status healthy no prazo.")

    dur = time.monotonic() - t0
    for nome, desc in containers:
        st = estados.get(nome, "running|healthy")
        tela.ok(f"{nome:<15} {desc}", st.replace("|", " · "), dur if nome == "dlb-painel" else None)

    return estados


def modulo_7_validacao_http(tela: Tela, alvo: Alvo) -> None:
    tela.modulo(7, 7, f"Validação HTTP do Observatório (http://{alvo.host}:{alvo.porta})")

    if alvo.seco:
        tela.aviso("Teste HTTP pós-deploy pulado", "--seco")
        return

    base = f"http://{alvo.host}:{alvo.porta}"
    testes = [
        ("/static/painel.css", {200}, "CSS unificado do Cockpit respondendo", False),
        ("/static/painel.js", {200}, "JS do Cockpit e Auth Amber respondendo", False),
        ("/api/auth/nostr/desafio", {200}, "Endpoint de desafio Nostr/Amber ativo", False),
        ("/", {200, 401}, "Painel Operacional (/) ativo com CSP estrita", True),
        ("/app/", {200, 401}, "Observatório (/app/) ativo e protegido por login", False),
    ]
    for rota, aceitos, desc, checar_csp in testes:
        t0 = time.monotonic()
        codigo = 0
        csp = ""
        corpo = ""
        try:
            with urllib.request.urlopen(base + rota, timeout=8) as r:
                codigo = r.status
                csp = r.headers.get("Content-Security-Policy", "")
                if checar_csp:
                    corpo = r.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as err:
            codigo = err.code
            csp = err.headers.get("Content-Security-Policy", "") if err.headers else ""
            if checar_csp:
                corpo = err.read().decode("utf-8", errors="replace")
        except Exception as exc:  # noqa: BLE001
            raise FalhaDeploy("Validação HTTP", f"Falha ao acessar {base}{rota}", str(exc)) from exc

        if codigo not in aceitos:
            raise FalhaDeploy(
                "Validação HTTP",
                f"{base}{rota} respondeu HTTP {codigo} (esperado: {sorted(aceitos)})",
            )
        if checar_csp:
            if "default-src 'none'" not in csp:
                raise FalhaDeploy("Validação HTTP", f"{base}{rota} sem cabeçalho Content-Security-Policy esperado")
            if " style=" in corpo.lower():
                raise FalhaDeploy("Validação HTTP", f"{base}{rota} contém atributo style= inline proibido pela CSP")
        rotulo = "autenticação ativa (401)" if codigo == 401 else f"HTTP {codigo}"
        tela.ok(desc, rotulo, time.monotonic() - t0)


def modo_status(tela: Tela, alvo: Alvo) -> int:
    c = tela.c
    tela.caixa(
        "discord-link-brain · status de produção",
        [
            f"{c.fraco}servidor{c.zero}  {alvo.user}@{alvo.host}:{alvo.deploy_dir}",
            f"{c.fraco}acesso  {c.zero}  http://{alvo.host}:{alvo.porta}/app/",
        ],
    )
    kv = modulo_3_verificar_servidor(tela, alvo)
    modulo_6_saude_containers(tela, alvo, {"action": "NOOP"})
    modulo_7_validacao_http(tela, alvo)
    print()
    tela.caixa(
        f"{c.verde}✔  PRODUÇÃO SAUDÁVEL{c.zero}",
        [f"Commit ativo: {c.forte}{kv.get('COMMIT', '?')}{c.zero}  ·  Observatório em http://{alvo.host}:{alvo.porta}/app/"],
        tom=c.verde,
    )
    return 0


# ------------------------------------------------------------------ CLI


def parse_args(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Deploy completo e colorido em produção para o discord-link-brain (7 módulos)."
    )
    p.add_argument("--seco", action="store_true", help="Simula todos os passos sem alterar GitHub nem servidor.")
    p.add_argument("--status", action="store_true", help="Mostra apenas a saúde atual dos 3 containers e do HTTP.")
    p.add_argument("--sem-testes", action="store_true", help="Pula a suíte local de testes (deploy rápido).")
    p.add_argument("--forcar-rebuild", action="store_true", help="Reconstrói imagens mesmo sem commit novo.")
    p.add_argument("--host", default=os.environ.get("DLB_SSH_HOST", "192.168.15.10"), help="IP/host de produção.")
    p.add_argument("--user", default=os.environ.get("DLB_SSH_USER", "neviim"), help="Usuário SSH.")
    p.add_argument("--dir", dest="deploy_dir", default=os.environ.get("DLB_DEPLOY_DIR", "/DATA/AppData/discord-link-brain"), help="Pasta remota.")
    p.add_argument("--branch", default=os.environ.get("DLB_DEPLOY_BRANCH", "master"), help="Branch de produção.")
    p.add_argument("--porta", type=int, default=int(os.environ.get("PAINEL_PORT", "8765")), help="Porta do Painel/Observatório.")
    p.add_argument("--cor", choices=("auto", "sempre", "nunca"), default="auto", help="Controle de cores ANSI.")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv if argv is not None else sys.argv[1:])
    cor = Cor(decidir_cor(args.cor))
    tela = Tela(cor)
    c = cor

    key_default = os.environ.get("DLB_SSH_KEY", str(Path.home() / ".ssh" / "ytr_deploy"))
    alvo = Alvo(
        host=args.host,
        user=args.user,
        key=key_default,
        deploy_dir=args.deploy_dir,
        branch=args.branch,
        porta=args.porta,
        seco=args.seco,
        sem_testes=args.sem_testes,
        forcar_rebuild=args.forcar_rebuild,
    )

    inicio = time.monotonic()

    try:
        if args.status:
            return modo_status(tela, alvo)

        modo_desc = "ensaio (--seco)" if alvo.seco else ("rápido (--sem-testes)" if alvo.sem_testes else "completo (7 módulos)")
        tela.caixa(
            "discord-link-brain · deploy em produção",
            [
                f"{c.fraco}destino {c.zero}  {alvo.user}@{alvo.host}:{alvo.deploy_dir}",
                f"{c.fraco}branch  {c.zero}  {alvo.branch}  ·  {c.fraco}modo{c.zero}  {modo_desc}",
                f"{c.fraco}serviços{c.zero}  dlb-prod · dlb-responder · dlb-painel (:{alvo.porta})",
            ],
        )

        info_local = modulo_1_prevoo_local(tela, alvo)
        modulo_2_sincronizar_github(tela, alvo)
        modulo_3_verificar_servidor(tela, alvo)
        modulo_4_configurar_painel_remoto(tela, alvo)
        build_info = modulo_5_atualizar_e_build(tela, alvo)
        modulo_6_saude_containers(tela, alvo, build_info)
        modulo_7_validacao_http(tela, alvo)

        total_s = time.monotonic() - inicio
        print()
        if alvo.seco:
            tela.caixa(
                f"{c.amarelo}⚠  ENSAIO CONCLUÍDO (--seco){c.zero}",
                [
                    f"Nada foi alterado no GitHub nem no servidor · {total_s:.1f}s",
                    "Rode sem --seco para publicar de verdade: ./deploy/producao.py",
                ],
                tom=c.amarelo,
            )
        else:
            commit_final = build_info.get("new") or info_local.get("commit_local") or "?"
            tela.caixa(
                f"{c.verde}✔  PRODUÇÃO NO AR{c.zero}",
                [
                    f"{c.fraco}commit      {c.zero} {c.forte}{commit_final}{c.zero}  ·  tempo total: {total_s:.1f}s",
                    f"{c.fraco}observatório{c.zero} {c.ciano}http://{alvo.host}:{alvo.porta}/app/{c.zero}",
                    f"{c.fraco}painel      {c.zero} http://{alvo.host}:{alvo.porta}/",
                    f"{c.fraco}ver token   {c.zero} ssh {alvo.user}@{alvo.host} 'grep \"^PAINEL_TOKEN\\b\" {alvo.deploy_dir}/.env'",
                ],
                tom=c.verde,
            )
        return 0

    except FalhaDeploy as exc:
        total_s = time.monotonic() - inicio
        tela.erro(f"Falha no módulo [{exc.modulo}]: {exc}", exc.detalhe)
        print()
        tela.caixa(
            f"{c.vermelho}✘  DEPLOY INTERROMPIDO{c.zero}",
            [f"Módulo: {exc.modulo}  ·  tempo decorrido: {total_s:.1f}s"],
            tom=c.vermelho,
        )
        return 1
    except KeyboardInterrupt:
        print()
        tela.aviso("Cancelado pelo usuário (Ctrl-C).")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
