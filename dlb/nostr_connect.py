"""Login por Nostr Connect (NIP-46) com QR, e o relay embutido que o sustenta.

O fluxo, do ponto de vista do painel (o *client* do NIP-46):

1. O navegador pede uma sessão. O painel gera uma chave **efêmera** (vive só na
   memória, morre com a sessão) e um segredo, e devolve o QR de
   `nostrconnect://<pub-efêmera>?relay=ws://<painel>/nostr-relay&secret=…`.
2. O Amber lê o QR, conecta no relay — que é **o próprio painel** — e publica a
   resposta `connect` (kind 24133, cifrada em NIP-44) com o segredo.
3. O painel confere o segredo, gera um desafio kind 22242 (o mesmo do login
   NIP-07/NIP-55, `nostr_auth.GerenciadorDesafios`) e pede `sign_event` ao Amber.
4. O Amber devolve o evento assinado pela chave do usuário; o painel valida pelo
   caminho de sempre (`Estado.entrar_nostr`: assinatura, desafio de uso único,
   domínio e `PAINEL_NOSTR_NPUBS`) e guarda o cookie de sessão para o navegador
   buscar uma única vez.

Por que relay embutido e não um relay público: nada sai da rede de casa, nenhum
serviço externo vê chaves nem horários, e não há container a mais. O custo é que
o celular precisa alcançar o painel (mesma rede ou tailnet).

O relay **não é um relay de uso geral**: só aceita kind 24133 endereçado (tag
`p`) à chave efêmera de uma sessão viva, guarda na memória por poucos minutos e
serve só isso de volta. Qualquer outra coisa é recusada antes de gastar CPU com
verificação de assinatura.
"""

from __future__ import annotations

import base64
import json
import re
import secrets
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable
from urllib.parse import quote, urlencode

from . import nip44, nostr_auth, qr

KIND_NIP46 = 24133
TTL_SESSAO_S = 300
MAX_SESSOES = 32
MAX_EVENTOS = 512
JANELA_EVENTO_S = 600
MAX_CONTEUDO = 32 * 1024
MAX_ASSINATURAS_POR_CONEXAO = 8
NOME_CLIENTE = "LinkBrain"
PERMISSOES = "sign_event:22242"

_HEX64 = re.compile(r"[0-9a-f]{64}")
_HEX128 = re.compile(r"[0-9a-f]{128}")


# ------------------------------------------------------------------- sessões


@dataclass
class Sessao:
    id: str
    priv: int
    pub: str
    segredo: str
    host: str
    relay_url: str
    expira: float
    fase: str = "aguardando"          # aguardando → conectado → ok | erro
    assinante: str = ""
    pedido_id: str = ""
    cookie: str = ""
    npub: str = ""
    erro: str = ""

    @property
    def uri(self) -> str:
        consulta = urlencode(
            {"relay": self.relay_url, "secret": self.segredo, "perms": PERMISSOES, "name": NOME_CLIENTE},
            quote_via=quote,
        )
        return f"nostrconnect://{self.pub}?{consulta}"


CriarDesafio = Callable[[str], "dict | None"]
Entrar = Callable[[dict, str], "tuple[str | None, str, str]"]


class GerenciadorConnect:
    """Sessões de login por QR + o relay em memória que elas usam."""

    def __init__(self, criar_desafio: CriarDesafio, entrar: Entrar, ttl_s: int = TTL_SESSAO_S) -> None:
        self._criar_desafio = criar_desafio
        self._entrar = entrar
        self._ttl = ttl_s
        self._trava = threading.RLock()
        self._sessoes: dict[str, Sessao] = {}
        self.relay = Relay(self)

    # -- consulta pelo relay ----------------------------------------------

    def chaves_ativas(self) -> set[str]:
        with self._trava:
            self._limpar()
            return {s.pub for s in self._sessoes.values() if s.fase in ("aguardando", "conectado")}

    def _por_chave(self, pub: str) -> Sessao | None:
        for s in self._sessoes.values():
            if s.pub == pub:
                return s
        return None

    def _limpar(self) -> None:
        agora = time.time()
        for sid in [sid for sid, s in self._sessoes.items() if s.expira <= agora]:
            self._sessoes.pop(sid, None)

    # -- API para o painel -------------------------------------------------

    def criar(self, host: str, relay_url: str) -> dict:
        priv = nip44.gerar_privada()
        sessao = Sessao(
            id=secrets.token_urlsafe(32),
            priv=priv,
            pub=nip44.chave_publica(priv),
            # 64 bits bastam para um segredo de 5 minutos, e cada caractere a
            # menos na URI deixa o QR menos denso — com 32 caracteres ele ficava
            # na versão 11 e a câmera do celular não lia na tela.
            segredo=secrets.token_hex(8),
            host=(host or "").strip(),
            relay_url=relay_url,
            expira=time.time() + self._ttl,
        )
        with self._trava:
            self._limpar()
            while len(self._sessoes) >= MAX_SESSOES:
                self._sessoes.pop(next(iter(self._sessoes)), None)
            self._sessoes[sessao.id] = sessao
        svg = qr.svg(sessao.uri, nivel="M")
        return {
            "id": sessao.id,
            "uri": sessao.uri,
            "relay": relay_url,
            "qr": "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode(),
            "ttl_s": self._ttl,
        }

    def consultar(self, sid: str) -> dict:
        """Estado para o navegador. Com `fase == ok`, entrega o cookie **uma vez**."""
        with self._trava:
            self._limpar()
            sessao = self._sessoes.get(sid or "")
            if sessao is None:
                return {"fase": "expirado"}
            resposta: dict[str, Any] = {"fase": sessao.fase, "expira_em": int(sessao.expira)}
            if sessao.fase == "erro":
                resposta["erro"] = sessao.erro
                self._sessoes.pop(sid, None)
            elif sessao.fase == "ok":
                resposta["cookie"] = sessao.cookie
                resposta["npub"] = sessao.npub
                self._sessoes.pop(sid, None)
            return resposta

    # -- mensagens vindas do Amber ----------------------------------------

    def processar(self, evento: dict) -> None:
        """Evento kind 24133 já validado pelo relay e endereçado a uma sessão viva."""
        with self._trava:
            alvos = {t[1] for t in evento["tags"] if len(t) >= 2 and t[0] == "p"}
            sessao = next((s for p in alvos if (s := self._por_chave(p))), None)
            if sessao is None or sessao.fase not in ("aguardando", "conectado"):
                return
            try:
                conversa = nip44.chave_conversa(sessao.priv, evento["pubkey"])
                msg = json.loads(nip44.decifrar(evento["content"], conversa, max_payload=MAX_CONTEUDO))
            except (nip44.Nip44Erro, json.JSONDecodeError, ValueError):
                return   # lixo ou cifra para outra chave: ignora, não derruba a sessão
            if not isinstance(msg, dict):
                return
            if sessao.fase == "aguardando":
                self._tratar_connect(sessao, evento["pubkey"], msg, conversa)
            elif evento["pubkey"] == sessao.assinante and msg.get("id") == sessao.pedido_id:
                self._tratar_assinatura(sessao, msg)

    def _tratar_connect(self, sessao: Sessao, autor: str, msg: dict, conversa: bytes) -> None:
        resultado = msg.get("result")
        if not isinstance(resultado, str) or not secrets.compare_digest(resultado, sessao.segredo):
            # Sem o segredo do QR não há prova de que quem responde leu este QR.
            return
        desafio = self._criar_desafio(sessao.host)
        if desafio is None:
            self._falhar(sessao, "Módulo de desafio Nostr indisponível neste servidor.")
            return
        modelo = {k: desafio["evento"][k] for k in ("kind", "content", "tags", "created_at")}
        sessao.assinante = autor
        sessao.pedido_id = secrets.token_hex(8)
        sessao.fase = "conectado"
        pedido = {"id": sessao.pedido_id, "method": "sign_event", "params": [json.dumps(modelo)]}
        self.relay.publicar(self._evento_para(sessao, json.dumps(pedido), conversa))

    def _tratar_assinatura(self, sessao: Sessao, msg: dict) -> None:
        erro, resultado = msg.get("error"), msg.get("result")
        if resultado == "auth_url":
            self._falhar(sessao, "O assinante pediu autorização por página externa; isso não é suportado aqui.")
            return
        if erro:
            self._falhar(sessao, f"O Amber recusou a assinatura: {str(erro)[:200]}")
            return
        try:
            assinado = json.loads(resultado) if isinstance(resultado, str) else None
        except json.JSONDecodeError:
            assinado = None
        if not isinstance(assinado, dict):
            self._falhar(sessao, "O Amber devolveu uma assinatura em formato inválido.")
            return
        cookie, npub, motivo = self._entrar(assinado, sessao.host)
        if cookie is None:
            self._falhar(sessao, motivo or "Assinatura Nostr recusada.")
            return
        sessao.cookie, sessao.npub, sessao.fase = cookie, npub, "ok"
        sessao.priv = 0   # a chave efêmera não serve mais para nada

    def _falhar(self, sessao: Sessao, motivo: str) -> None:
        sessao.fase, sessao.erro, sessao.priv = "erro", motivo, 0

    def _evento_para(self, sessao: Sessao, texto: str, conversa: bytes) -> dict:
        evento = {
            "pubkey": sessao.pub,
            "created_at": int(time.time()),
            "kind": KIND_NIP46,
            "tags": [["p", sessao.assinante]],
            "content": nip44.cifrar(texto, conversa),
        }
        evento["id"] = nostr_auth.evento_id(evento)
        _, evento["sig"] = nostr_auth.assinar_schnorr(sessao.priv, bytes.fromhex(evento["id"]))
        return evento


# --------------------------------------------------------------------- relay


@dataclass
class ConexaoRelay:
    enviar: Callable[[str], None]
    assinaturas: dict[str, list[dict]] = field(default_factory=dict)


def _casa(filtro: dict, ev: dict) -> bool:
    if not isinstance(filtro, dict):
        return False
    if "ids" in filtro and ev["id"] not in (filtro.get("ids") or []):
        return False
    if "authors" in filtro and ev["pubkey"] not in (filtro.get("authors") or []):
        return False
    if "kinds" in filtro and ev["kind"] not in (filtro.get("kinds") or []):
        return False
    since, until = filtro.get("since"), filtro.get("until")
    if isinstance(since, int) and ev["created_at"] < since:
        return False
    if isinstance(until, int) and ev["created_at"] > until:
        return False
    for chave, valores in filtro.items():
        if isinstance(chave, str) and chave.startswith("#") and len(chave) == 2:
            tags = {t[1] for t in ev["tags"] if len(t) >= 2 and t[0] == chave[1]}
            if not tags.intersection(valores or []):
                return False
    return True


class Relay:
    """Relay Nostr (NIP-01) mínimo, em memória, restrito às sessões de login."""

    def __init__(self, gerenciador: GerenciadorConnect) -> None:
        self._g = gerenciador
        self._trava = threading.Lock()
        self._eventos: list[tuple[float, dict]] = []
        self._conexoes: list[ConexaoRelay] = []

    def abrir(self, enviar: Callable[[str], None]) -> ConexaoRelay:
        conexao = ConexaoRelay(enviar)
        with self._trava:
            self._conexoes.append(conexao)
        return conexao

    def fechar(self, conexao: ConexaoRelay) -> None:
        with self._trava:
            if conexao in self._conexoes:
                self._conexoes.remove(conexao)

    def _vivos(self) -> list[dict]:
        limite = time.time() - JANELA_EVENTO_S
        self._eventos = [(t, e) for t, e in self._eventos if t >= limite][-MAX_EVENTOS:]
        return [e for _, e in self._eventos]

    def publicar(self, evento: dict) -> None:
        with self._trava:
            self._vivos()
            self._eventos.append((time.time(), evento))
            destinos = [
                (c, sid) for c in self._conexoes for sid, filtros in c.assinaturas.items()
                if any(_casa(f, evento) for f in filtros)
            ]
        for conexao, sid in destinos:
            conexao.enviar(json.dumps(["EVENT", sid, evento]))

    def tratar(self, conexao: ConexaoRelay, texto: str) -> None:
        try:
            msg = json.loads(texto)
        except json.JSONDecodeError:
            conexao.enviar(json.dumps(["NOTICE", "mensagem não é JSON"]))
            return
        if not isinstance(msg, list) or not msg or not isinstance(msg[0], str):
            conexao.enviar(json.dumps(["NOTICE", "mensagem fora do formato NIP-01"]))
            return
        tipo = msg[0]
        if tipo == "EVENT" and len(msg) >= 2:
            self._evento(conexao, msg[1])
        elif tipo == "REQ" and len(msg) >= 2 and isinstance(msg[1], str):
            self._req(conexao, msg[1][:64], [f for f in msg[2:] if isinstance(f, dict)])
        elif tipo == "CLOSE" and len(msg) >= 2 and isinstance(msg[1], str):
            with self._trava:
                conexao.assinaturas.pop(msg[1], None)
            conexao.enviar(json.dumps(["CLOSED", msg[1], ""]))
        else:
            conexao.enviar(json.dumps(["NOTICE", f"comando não suportado: {tipo[:20]}"]))

    def _req(self, conexao: ConexaoRelay, sid: str, filtros: list[dict]) -> None:
        with self._trava:
            if sid not in conexao.assinaturas and len(conexao.assinaturas) >= MAX_ASSINATURAS_POR_CONEXAO:
                aceitar = False
            else:
                conexao.assinaturas[sid] = filtros
                aceitar = True
            casados = [e for e in self._vivos() if any(_casa(f, e) for f in filtros)] if aceitar else []
        if not aceitar:
            conexao.enviar(json.dumps(["CLOSED", sid, "error: assinaturas demais nesta conexão"]))
            return
        for evento in casados:
            conexao.enviar(json.dumps(["EVENT", sid, evento]))
        conexao.enviar(json.dumps(["EOSE", sid]))

    def _evento(self, conexao: ConexaoRelay, evento: Any) -> None:
        ok, motivo = self._validar(evento)
        ev_id = evento.get("id", "") if isinstance(evento, dict) else ""
        if ok:
            with self._trava:
                duplicado = any(e["id"] == ev_id for e in self._vivos())
            if duplicado:
                conexao.enviar(json.dumps(["OK", ev_id, True, "duplicate: já recebido"]))
                return
        conexao.enviar(json.dumps(["OK", str(ev_id)[:64], ok, motivo]))
        if ok:
            self.publicar(evento)
            self._g.processar(evento)

    def _validar(self, ev: Any) -> tuple[bool, str]:
        if not isinstance(ev, dict):
            return False, "invalid: evento deve ser objeto"
        if ev.get("kind") != KIND_NIP46 or isinstance(ev.get("kind"), bool):
            return False, "blocked: este relay só aceita kind 24133 (Nostr Connect)"
        pub, ev_id, sig = ev.get("pubkey"), ev.get("id"), ev.get("sig")
        if not (isinstance(pub, str) and _HEX64.fullmatch(pub)):
            return False, "invalid: pubkey"
        if not (isinstance(ev_id, str) and _HEX64.fullmatch(ev_id)):
            return False, "invalid: id"
        if not (isinstance(sig, str) and _HEX128.fullmatch(sig)):
            return False, "invalid: sig"
        criado, tags, conteudo = ev.get("created_at"), ev.get("tags"), ev.get("content")
        if not isinstance(criado, int) or isinstance(criado, bool) or abs(time.time() - criado) > JANELA_EVENTO_S:
            return False, "invalid: created_at fora da janela"
        if not (isinstance(tags, list) and all(isinstance(t, list) and all(isinstance(x, str) for x in t) for t in tags)):
            return False, "invalid: tags"
        if not isinstance(conteudo, str) or len(conteudo) > MAX_CONTEUDO:
            return False, "invalid: content"
        # Barato antes de caro: endereçamento primeiro, assinatura (ms de CPU) depois.
        alvos = {t[1] for t in tags if len(t) >= 2 and t[0] == "p"}
        if not alvos & self._g.chaves_ativas():
            return False, "blocked: evento não endereçado a uma sessão de login ativa"
        if nostr_auth.evento_id(ev) != ev_id:
            return False, "invalid: id não confere com o conteúdo"
        if not nostr_auth.verificar_schnorr(pub, bytes.fromhex(ev_id), sig):
            return False, "invalid: assinatura"
        return True, ""
