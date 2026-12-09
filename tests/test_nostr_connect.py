"""Login por Nostr Connect (NIP-46): relay embutido, sessões e o fluxo HTTP + WebSocket.

O "Amber" aqui é um assinante falso que faz exatamente o que o app faz: lê a URI
do QR, conecta no relay por WebSocket, publica a resposta `connect` com o segredo,
recebe o pedido `sign_event` e devolve o evento assinado.
"""

from __future__ import annotations

import base64
import json
import os
import socket
import struct
import threading
import time
import unittest
from urllib.parse import parse_qs, urlparse

from dlb import nip44, nostr_auth, nostr_connect, painel
from tests.test_painel import PainelCase

PRIV_USUARIO = 0x1F2E3D4C5B6A79881F2E3D4C5B6A79881F2E3D4C5B6A79881F2E3D4C5B6A7988
PRIV_INTRUSO = 0x2A2A2A2A2A2A2A2A2A2A2A2A2A2A2A2A2A2A2A2A2A2A2A2A2A2A2A2A2A2A2A2A


def _assinar(priv: int, kind: int, tags: list, content: str, created_at: int | None = None) -> dict:
    ev = {
        "pubkey": nip44.chave_publica(priv),
        "created_at": int(time.time()) if created_at is None else created_at,
        "kind": kind,
        "tags": tags,
        "content": content,
    }
    ev["id"] = nostr_auth.evento_id(ev)
    _, ev["sig"] = nostr_auth.assinar_schnorr(priv, bytes.fromhex(ev["id"]))
    return ev


def _ler_uri(uri: str) -> tuple[str, dict]:
    alvo = urlparse(uri)
    assert alvo.scheme == "nostrconnect"
    return alvo.netloc, {k: v[0] for k, v in parse_qs(alvo.query).items()}


class AmberFalso:
    """Assinante remoto mínimo. `priv` faz papel de remote-signer e de usuário."""

    def __init__(self, uri: str, priv: int = PRIV_USUARIO) -> None:
        self.priv = priv
        self.pub = nip44.chave_publica(priv)
        self.cliente, self.params = _ler_uri(uri)
        self.conversa = nip44.chave_conversa(priv, self.cliente)

    def resposta_connect(self, segredo: str | None = None) -> dict:
        corpo = {"id": "c1", "result": self.params["secret"] if segredo is None else segredo}
        return _assinar(self.priv, 24133, [["p", self.cliente]], nip44.cifrar(json.dumps(corpo), self.conversa))

    def responder_pedido(self, evento_pedido: dict, priv_assinatura: int | None = None) -> dict:
        pedido = json.loads(nip44.decifrar(evento_pedido["content"], self.conversa))
        assert pedido["method"] == "sign_event"
        modelo = json.loads(pedido["params"][0])
        assinado = _assinar(
            priv_assinatura or self.priv, modelo["kind"], modelo["tags"], modelo["content"], modelo["created_at"]
        )
        corpo = {"id": pedido["id"], "result": json.dumps(assinado)}
        return _assinar(self.priv, 24133, [["p", self.cliente]], nip44.cifrar(json.dumps(corpo), self.conversa))


# ------------------------------------------------------------- unidade (sem rede)


class TestGerenciador(unittest.TestCase):
    def setUp(self):
        self.desafios = nostr_auth.GerenciadorDesafios()
        self.autorizados = (nip44.chave_publica(PRIV_USUARIO),)

        def entrar(evento, host):
            ok, pub, motivo = self.desafios.validar_e_consumir(evento, self.autorizados, host_esperado=host)
            return ("cookie-xyz", nostr_auth.codificar_npub(pub), "") if ok else (None, "", motivo)

        self.g = nostr_connect.GerenciadorConnect(lambda h: self.desafios.criar(host=h), entrar)
        self.saida: list = []
        self.conexao = self.g.relay.abrir(lambda t: self.saida.append(json.loads(t)))

    def _enviar(self, msg):
        self.g.relay.tratar(self.conexao, json.dumps(msg))

    def _assinar_req(self, amber: AmberFalso):
        self._enviar(["REQ", "s1", {"kinds": [24133], "#p": [amber.pub]}])

    def _pedidos(self):
        return [m[2] for m in self.saida if m[0] == "EVENT" and m[1] == "s1"]

    def test_uri_tem_relay_segredo_e_permissao(self):
        s = self.g.criar("painel:8765", "ws://painel:8765/nostr-relay")
        cliente, params = _ler_uri(s["uri"])
        self.assertEqual(len(cliente), 64)
        self.assertEqual(params["relay"], "ws://painel:8765/nostr-relay")
        self.assertEqual(params["perms"], "sign_event:22242")
        self.assertEqual(len(params["secret"]), 16)
        self.assertTrue(s["qr"].startswith("data:image/svg+xml;base64,"))
        self.assertIn(b"<svg", base64.b64decode(s["qr"].split(",", 1)[1]))

    def test_fluxo_completo_entrega_cookie_uma_vez(self):
        s = self.g.criar("painel:8765", "ws://painel:8765/nostr-relay")
        amber = AmberFalso(s["uri"])
        self._assinar_req(amber)
        self._enviar(["EVENT", amber.resposta_connect()])
        self.assertEqual(self.g.consultar(s["id"])["fase"], "conectado")
        pedidos = self._pedidos()
        self.assertEqual(len(pedidos), 1)
        self._enviar(["EVENT", amber.responder_pedido(pedidos[0])])
        r = self.g.consultar(s["id"])
        self.assertEqual(r["fase"], "ok")
        self.assertEqual(r["cookie"], "cookie-xyz")
        self.assertEqual(self.g.consultar(s["id"])["fase"], "expirado")

    def test_pedido_publicado_antes_do_req_e_entregue_no_req(self):
        s = self.g.criar("h", "ws://h/nostr-relay")
        amber = AmberFalso(s["uri"])
        self._enviar(["EVENT", amber.resposta_connect()])
        self._assinar_req(amber)
        self.assertEqual(len(self._pedidos()), 1)
        self.assertIn(["EOSE", "s1"], self.saida)

    def test_segredo_errado_e_ignorado(self):
        s = self.g.criar("h", "ws://h/nostr-relay")
        amber = AmberFalso(s["uri"])
        self._enviar(["EVENT", amber.resposta_connect(segredo="errado")])
        self.assertEqual(self.g.consultar(s["id"])["fase"], "aguardando")

    def test_chave_nao_autorizada_termina_em_erro(self):
        s = self.g.criar("h", "ws://h/nostr-relay")
        amber = AmberFalso(s["uri"])
        self._assinar_req(amber)
        self._enviar(["EVENT", amber.resposta_connect()])
        self._enviar(["EVENT", amber.responder_pedido(self._pedidos()[0], priv_assinatura=PRIV_INTRUSO)])
        r = self.g.consultar(s["id"])
        self.assertEqual(r["fase"], "erro")
        self.assertIn("não autorizada", r["erro"])

    def test_relay_recusa_o_que_nao_e_login(self):
        s = self.g.criar("h", "ws://h/nostr-relay")
        cliente, _ = _ler_uri(s["uri"])
        casos = {
            "kind errado": _assinar(PRIV_USUARIO, 1, [["p", cliente]], "oi"),
            "sem destino ativo": _assinar(PRIV_USUARIO, 24133, [["p", "ab" * 32]], "x"),
            "fora da janela": _assinar(PRIV_USUARIO, 24133, [["p", cliente]], "x", created_at=1),
        }
        adulterado = _assinar(PRIV_USUARIO, 24133, [["p", cliente]], "x")
        adulterado["content"] = "y"
        casos["id adulterado"] = adulterado
        for nome, ev in casos.items():
            with self.subTest(nome):
                self.saida.clear()
                self._enviar(["EVENT", ev])
                self.assertEqual(self.saida[-1][0], "OK")
                self.assertFalse(self.saida[-1][2])

    def test_sessao_expira(self):
        g = nostr_connect.GerenciadorConnect(lambda h: None, lambda e, h: (None, "", ""), ttl_s=0)
        s = g.criar("h", "ws://h/nostr-relay")
        time.sleep(0.01)
        self.assertEqual(g.consultar(s["id"])["fase"], "expirado")
        self.assertEqual(g.chaves_ativas(), set())


# ------------------------------------------------- integração (HTTP + WebSocket)


class ClienteWS:
    def __init__(self, porta: int, host_hdr: str) -> None:
        self.s = socket.create_connection(("127.0.0.1", porta), timeout=5)
        chave = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall(
            (
                f"GET /nostr-relay HTTP/1.1\r\nHost: {host_hdr}\r\nUpgrade: websocket\r\n"
                f"Connection: Upgrade\r\nSec-WebSocket-Key: {chave}\r\nSec-WebSocket-Version: 13\r\n\r\n"
            ).encode()
        )
        cab = b""
        while b"\r\n\r\n" not in cab:
            cab += self.s.recv(1)
        self.status = int(cab.split(b" ", 2)[1])
        self.aceite = ""
        for linha in cab.decode().split("\r\n"):
            if linha.lower().startswith("sec-websocket-accept:"):
                self.aceite = linha.split(":", 1)[1].strip()
        self.chave = chave

    def enviar(self, msg) -> None:
        dados = json.dumps(msg).encode()
        mascara = os.urandom(4)
        n = len(dados)
        cab = bytes([0x81]) + (bytes([0x80 | n]) if n < 126 else bytes([0x80 | 126]) + struct.pack(">H", n))
        self.s.sendall(cab + mascara + bytes(b ^ mascara[i % 4] for i, b in enumerate(dados)))

    def _exato(self, n: int) -> bytes:
        buf = b""
        while len(buf) < n:
            parte = self.s.recv(n - len(buf))
            if not parte:
                raise ConnectionError("fechado")
            buf += parte
        return buf

    def receber(self):
        while True:
            b0, b1 = self._exato(2)
            n = b1 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._exato(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._exato(8))[0]
            dados = self._exato(n)
            if b0 & 0x0F == 0x1:
                return json.loads(dados.decode())

    def esperar(self, cond, limite=50):
        for _ in range(limite):
            msg = self.receber()
            if cond(msg):
                return msg
        raise AssertionError("mensagem esperada não chegou")

    def fechar(self):
        self.s.close()


def _http(porta, caminho, headers=None):
    import http.client

    c = http.client.HTTPConnection("127.0.0.1", porta, timeout=5)
    c.request("GET", caminho, headers=headers or {})
    r = c.getresponse()
    corpo = r.read()
    cab = dict(r.getheaders())
    c.close()
    return r.status, cab, corpo


class TestFluxoHTTP(PainelCase):
    def setUp(self):
        super().setUp()
        self.cfg.painel_token = "segredo"
        self.cfg.painel_nostr_npubs = (nip44.chave_publica(PRIV_USUARIO),)
        self.srv = painel.construir(self.cfg, porta=0, silencioso=True)
        self.porta = self.srv.server_port
        self.host = f"127.0.0.1:{self.porta}"
        self.th = threading.Thread(target=self.srv.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        self.th.start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.th.join(timeout=5)
        super().tearDown()

    def test_login_mostra_botao_do_qr(self):
        codigo, _, corpo = _http(self.porta, "/")
        self.assertEqual(codigo, 401)
        self.assertIn(b"btn-nostr-connect", corpo)

    def test_fluxo_completo_pelo_relay_websocket(self):
        codigo, _, corpo = _http(self.porta, "/api/auth/nostr/connect/novo")
        self.assertEqual(codigo, 200)
        sessao = json.loads(corpo)
        _, params = _ler_uri(sessao["uri"])
        self.assertEqual(params["relay"], f"ws://{self.host}/nostr-relay")

        amber = AmberFalso(sessao["uri"])
        ws_cli = ClienteWS(self.porta, self.host)
        try:
            self.assertEqual(ws_cli.status, 101)
            from dlb import ws as ws_mod

            self.assertEqual(ws_cli.aceite, ws_mod.chave_aceite(ws_cli.chave))
            ws_cli.enviar(["REQ", "amber", {"kinds": [24133], "#p": [amber.pub]}])
            ws_cli.esperar(lambda m: m[0] == "EOSE")
            connect = amber.resposta_connect()
            ws_cli.enviar(["EVENT", connect])
            ok = ws_cli.esperar(lambda m: m[0] == "OK")
            self.assertTrue(ok[2], ok)
            pedido = ws_cli.esperar(lambda m: m[0] == "EVENT" and m[1] == "amber")[2]
            ws_cli.enviar(["EVENT", amber.responder_pedido(pedido)])
            self.assertTrue(ws_cli.esperar(lambda m: m[0] == "OK")[2])
        finally:
            ws_cli.fechar()

        codigo, cab, corpo = _http(self.porta, f"/api/auth/nostr/connect/estado?id={sessao['id']}")
        estado = json.loads(corpo)
        self.assertEqual(estado["fase"], "ok", estado)
        self.assertNotIn("cookie", estado)
        cookie = cab.get("Set-Cookie", "")
        self.assertIn("HttpOnly", cookie)
        par = cookie.split(";", 1)[0]
        codigo_home, _, _ = _http(self.porta, "/", headers={"Cookie": par})
        self.assertEqual(codigo_home, 200)
        # Segunda consulta não entrega cookie de novo.
        _, cab2, corpo2 = _http(self.porta, f"/api/auth/nostr/connect/estado?id={sessao['id']}")
        self.assertEqual(json.loads(corpo2)["fase"], "expirado")
        self.assertNotIn("Set-Cookie", cab2)

    def test_chave_nao_autorizada_mostra_quem_assinou(self):
        _, _, corpo = _http(self.porta, "/api/auth/nostr/connect/novo")
        sessao = json.loads(corpo)
        amber = AmberFalso(sessao["uri"], priv=PRIV_INTRUSO)
        ws_cli = ClienteWS(self.porta, self.host)
        try:
            ws_cli.enviar(["REQ", "amber", {"kinds": [24133], "#p": [amber.pub]}])
            ws_cli.esperar(lambda m: m[0] == "EOSE")
            ws_cli.enviar(["EVENT", amber.resposta_connect()])
            pedido = ws_cli.esperar(lambda m: m[0] == "EVENT" and m[1] == "amber")[2]
            ws_cli.enviar(["EVENT", amber.responder_pedido(pedido)])
            ws_cli.esperar(lambda m: m[0] == "OK" and m[1] != pedido["id"])
        finally:
            ws_cli.fechar()
        _, cab, corpo = _http(self.porta, f"/api/auth/nostr/connect/estado?id={sessao['id']}")
        estado = json.loads(corpo)
        self.assertEqual(estado["fase"], "erro")
        self.assertIn("não autorizada", estado["erro"])
        self.assertIn(nostr_auth.codificar_npub(nip44.chave_publica(PRIV_INTRUSO)), estado["erro"])
        self.assertNotIn("Set-Cookie", cab)

    def test_relay_sem_upgrade_responde_descricao(self):
        codigo, _, corpo = _http(self.porta, "/nostr-relay")
        self.assertEqual(codigo, 200)
        self.assertIn(46, json.loads(corpo)["supported_nips"])

    def test_desligado_sem_npubs(self):
        self.cfg.painel_nostr_npubs = ()
        codigo, _, _ = _http(self.porta, "/api/auth/nostr/connect/novo")
        self.assertEqual(codigo, 503)
        codigo, _, _ = _http(self.porta, "/nostr-relay")
        self.assertEqual(codigo, 404)


if __name__ == "__main__":
    unittest.main()
