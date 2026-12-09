"""Rode com: python3 -m unittest tests/test_painel_v2.py

Testes de guarda da reestruturação do painel operacional (/):
1. Guarda CSP (zero style=, zero on*=, zero <script> inline nas 8 telas SSR).
2. Padronização visual (.cockpit-topbar, .health-ribbon, .bento-card, .card-head,
   ativo="/estado" corrigido e /login com Amber Nostr sem alertas-config).
3. Eficiência de rede e servidor (ETag/304 em /static/* e /api/painel/fragmentos,
   no-store preservado em /, pulso SSE compartilhado com versoes).
4. Fluxo HTTP completo de autenticação Amber Nostr (desafio, POST JSON BIP-340,
   anti-replay, pubkey não autorizada, callback GET /entrar/amber NIP-55 e
   coexistência com PAINEL_TOKEN).
"""

from __future__ import annotations

import http.client
import json
import re
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import quote

from dlb import env_io, journal, nostr_auth, painel, render
from tests.test_painel import PainelCase

SEM_INLINE_RE = re.compile(r"(?:\sstyle=|\son[a-z]+=|<script(?![^>]*\bsrc=))", re.I)


def _assinar_evento_desafio(privkey_int: int, template: dict) -> dict:
    """Assina um evento de desafio usando BIP-340 stdlib para testes."""
    pub_hex, _ = nostr_auth.assinar_schnorr_teste(privkey_int, b"\x00" * 32)
    evento = {
        "pubkey": pub_hex,
        "created_at": template["created_at"],
        "kind": template["kind"],
        "tags": template["tags"],
        "content": template["content"],
    }
    ev_id = nostr_auth.evento_id(evento)
    _, sig_hex = nostr_auth.assinar_schnorr_teste(privkey_int, bytes.fromhex(ev_id))
    evento["id"] = ev_id
    evento["sig"] = sig_hex
    return evento


def _http_req(porta: int, metodo: str, caminho: str, body: bytes | None = None, headers: dict | None = None):
    conn = http.client.HTTPConnection("127.0.0.1", porta, timeout=5)
    try:
        conn.request(metodo, caminho, body=body, headers=dict(headers or {}))
        resp = conn.getresponse()
        return resp.status, dict(resp.getheaders()), resp.read()
    finally:
        conn.close()


class TestPadronizacaoECSP(PainelCase):
    def test_todas_as_oito_telas_passam_na_guarda_csp_sem_inline(self):
        rotas = [href for href, _ in render.MENU]
        for rota in rotas:
            with self.subTest(rota=rota):
                codigo, cabecalhos, html = self.pegar(rota)
                self.assertEqual(codigo, 200)
                self.assertIn("default-src 'none'", cabecalhos.get("Content-Security-Policy", ""))
                achados = SEM_INLINE_RE.findall(html)
                self.assertEqual(achados, [], f"Inline proibido em {rota}: {achados}")

        html_login = painel._view_login(self.servidor.estado)
        self.assertEqual(SEM_INLINE_RE.findall(html_login), [])

    def test_todas_as_telas_autenticadas_seguem_o_padrao_cockpit(self):
        for rota, _ in render.MENU:
            with self.subTest(rota=rota):
                codigo, _, html = self.pegar(rota)
                self.assertEqual(codigo, 200)
                for marcador in (
                    'class="cockpit-topbar"',
                    'class="health-ribbon"',
                    "bento-card",
                    "card-head",
                    'id="btn-tema"',
                    'href="/app/"',
                    f'href="{rota}" class="ativo"',
                ):
                    self.assertIn(marcador, html, f"Faltou {marcador!r} em {rota}")

    def test_tela_de_login_usa_bento_card_amber_e_nao_vaza_alertas_config(self):
        html = painel._view_login(self.servidor.estado)
        for marcador in (
            "login-card",
            "bento-card",
            'id="nostr-auth-box"',
            'id="btn-amber-nip55"',
            'id="btn-nostr-nip07"',
            'action="/entrar"',
        ):
            self.assertIn(marcador, html)
        self.assertNotIn("alertas-config", html)


class TestEficienciaEFragmentos(PainelCase):
    def test_estaticos_respondem_etag_no_cache_e_304(self):
        porta = self.servidor.server_port
        for caminho in ("/static/painel.css", "/static/painel.js"):
            with self.subTest(caminho=caminho):
                codigo, cab, corpo = _http_req(porta, "GET", caminho)
                self.assertEqual(codigo, 200)
                self.assertTrue(len(corpo) > 0)
                etag = cab.get("ETag")
                self.assertTrue(etag)
                self.assertEqual(cab.get("Cache-Control"), "no-cache")

                c2, _, corpo2 = _http_req(porta, "GET", caminho, headers={"If-None-Match": etag})
                self.assertEqual(c2, 304)
                self.assertEqual(corpo2, b"")

        # HTML principal continua estritamente no-store
        _, cab_home, _ = _http_req(porta, "GET", "/")
        self.assertEqual(cab_home.get("Cache-Control"), "no-store")

    def test_fragmentos_retornam_regioes_etag_304_e_400_para_invalida(self):
        porta = self.servidor.server_port
        codigo, cab, corpo = _http_req(porta, "GET", "/api/painel/fragmentos?r=status,ritmo")
        self.assertEqual(codigo, 200)
        self.assertEqual(cab.get("Cache-Control"), "no-store")
        etag = cab.get("ETag")
        self.assertTrue(etag)
        dados = json.loads(corpo.decode("utf-8"))
        self.assertIn("versoes", dados)
        self.assertEqual(set(dados["regioes"].keys()), {"status", "ritmo"})
        self.assertIn("Acervo Total", dados["regioes"]["status"])

        c304, _, corpo304 = _http_req(
            porta,
            "GET",
            "/api/painel/fragmentos?r=status,ritmo",
            headers={"If-None-Match": etag},
        )
        self.assertEqual(c304, 304)
        self.assertEqual(corpo304, b"")

        c400, _, _ = _http_req(porta, "GET", "/api/painel/fragmentos?r=regiao_inexistente")
        self.assertEqual(c400, 400)

    def test_pulso_sse_compartilhado_expoe_versoes_por_dominio(self):
        p1 = self.servidor.estado.pulso()
        p2 = self.servidor.estado.pulso()
        self.assertIn("versao", p1)
        self.assertIn("versoes", p1)
        for chave in ("acervo", "runs", "lock", "env", "hb"):
            self.assertIn(chave, p1["versoes"])
        self.assertEqual(p1["versoes"], p2["versoes"])

    def test_env_io_ler_memo_invalida_ao_salvar(self):
        env_path = self.root / ".env"
        env_path.write_text("PAINEL_HOSTS=alfa\n", encoding="utf-8")
        self.assertEqual(env_io.ler_memo(env_path).get("PAINEL_HOSTS"), "alfa")
        env_io.escrever(env_path, {"PAINEL_HOSTS": "beta"})
        self.assertEqual(env_io.ler_memo(env_path).get("PAINEL_HOSTS"), "beta")

    def test_journal_indice_invalida_com_novo_run(self):
        idx1 = journal.indice(self.state)
        self.assertEqual(idx1["runs"], [])
        with journal.registrar(self.state, "sync", ["sync"]) as run:
            journal.contar("links_novos", 2)
            run.fechar(exit_code=0)
        idx2 = journal.indice(self.state)
        self.assertEqual(len(idx2["runs"]), 1)
        self.assertEqual(idx2["ultimos"]["sync"]["status"], "ok")

    def test_get_home_faz_no_maximo_uma_leitura_de_runs(self):
        with journal.registrar(self.state, "sync", ["sync"]) as run:
            run.fechar(exit_code=0)
        journal.indice(self.state)
        with patch.object(Path, "iterdir", wraps=Path.iterdir) as spy:
            codigo, _, _ = self.pegar("/")
            self.assertEqual(codigo, 200)
            self.assertLessEqual(len(spy.call_args_list), 2)


class TestAuthAmberNostrHTTP(PainelCase):
    PRIV_OK = 0x112233445566778899AABBCCDDEEFF00112233445566778899AABBCCDDEEFF01
    PRIV_OUTRO = 0x2233445566778899AABBCCDDEEFF00112233445566778899AABBCCDDEEFF0002

    def setUp(self):
        super().setUp()
        self.pub_ok, _ = nostr_auth.assinar_schnorr_teste(self.PRIV_OK, b"\x00" * 32)
        self.npub_ok = nostr_auth.codificar_npub(self.pub_ok)
        self.cfg.painel_token = "segredo"
        self.cfg.painel_nostr_npubs = (self.pub_ok,)
        self.srv_auth = painel.construir(self.cfg, porta=0, silencioso=True)
        self.porta_auth = self.srv_auth.server_port
        self.thread_auth = threading.Thread(
            target=self.srv_auth.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True
        )
        self.thread_auth.start()

    def tearDown(self):
        self.srv_auth.shutdown()
        self.srv_auth.server_close()
        self.thread_auth.join(timeout=5)
        super().tearDown()

    def _origem(self) -> str:
        return f"http://127.0.0.1:{self.porta_auth}"

    def test_fluxo_completo_nostr_json_e_anti_replay(self):
        # 1. Sem cookie: / devolve 401 com tela de login Amber
        c0, _, corpo0 = _http_req(self.porta_auth, "GET", "/")
        self.assertEqual(c0, 401)
        self.assertIn(b"btn-amber-nip55", corpo0)

        # 2. Desafio público acessível sem sessão
        cd, _, corpod = _http_req(self.porta_auth, "GET", "/api/auth/nostr/desafio")
        self.assertEqual(cd, 200)
        desafio = json.loads(corpod.decode("utf-8"))
        self.assertTrue(desafio["habilitado"])
        self.assertEqual(desafio["evento"]["kind"], 22242)

        # 3. Evento assinado por pubkey não autorizada -> 401
        ev_invalido = _assinar_evento_desafio(self.PRIV_OUTRO, desafio["evento"])
        ci, _, _ = _http_req(
            self.porta_auth,
            "POST",
            "/api/auth/nostr/entrar",
            body=json.dumps({"evento": ev_invalido}).encode("utf-8"),
            headers={"Content-Type": "application/json", "Origin": self._origem()},
        )
        self.assertEqual(ci, 401)

        # 4. Evento assinado pela pubkey autorizada -> 200 + cookie HttpOnly
        ev_ok = _assinar_evento_desafio(self.PRIV_OK, desafio["evento"])
        cok, cab_ok, corpo_ok = _http_req(
            self.porta_auth,
            "POST",
            "/api/auth/nostr/entrar",
            body=json.dumps({"evento": ev_ok}).encode("utf-8"),
            headers={"Content-Type": "application/json", "Origin": self._origem()},
        )
        self.assertEqual(cok, 200)
        res = json.loads(corpo_ok.decode("utf-8"))
        self.assertTrue(res["ok"])
        self.assertEqual(res["npub"], self.npub_ok)
        cookie = cab_ok.get("Set-Cookie", "")
        self.assertIn("dlb_painel=", cookie)
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Strict", cookie)

        # 5. Cookie libera acesso a / e a /api/painel/fragmentos
        cookie_par = cookie.split(";", 1)[0]
        c_home, _, _ = _http_req(self.porta_auth, "GET", "/", headers={"Cookie": cookie_par})
        self.assertEqual(c_home, 200)
        c_frag, _, _ = _http_req(
            self.porta_auth, "GET", "/api/painel/fragmentos?r=status", headers={"Cookie": cookie_par}
        )
        self.assertEqual(c_frag, 200)

        # 6. Replay do mesmo evento assinado -> 401
        crep, _, _ = _http_req(
            self.porta_auth,
            "POST",
            "/api/auth/nostr/entrar",
            body=json.dumps({"evento": ev_ok}).encode("utf-8"),
            headers={"Content-Type": "application/json", "Origin": self._origem()},
        )
        self.assertEqual(crep, 401)

    def test_callback_amber_nip55_autentica_e_redireciona(self):
        cd, _, corpod = _http_req(self.porta_auth, "GET", "/api/auth/nostr/desafio")
        self.assertEqual(cd, 200)
        desafio = json.loads(corpod.decode("utf-8"))
        ev_ok = _assinar_evento_desafio(self.PRIV_OK, desafio["evento"])

        caminho = "/entrar/amber?event=" + quote(json.dumps(ev_ok, separators=(",", ":")))
        c, cab, _ = _http_req(self.porta_auth, "GET", caminho)
        self.assertEqual(c, 303)
        self.assertEqual(cab.get("Location"), "/")
        cookie = cab.get("Set-Cookie", "")
        self.assertIn("dlb_painel=", cookie)

        c_home, _, _ = _http_req(self.porta_auth, "GET", "/", headers={"Cookie": cookie.split(";", 1)[0]})
        self.assertEqual(c_home, 200)

    def test_somente_nostr_sem_painel_token_protege_o_painel(self):
        self.cfg.painel_token = ""
        self.assertTrue(self.srv_auth.estado.exige_token)
        c, _, _ = _http_req(self.porta_auth, "GET", "/")
        self.assertEqual(c, 401)
        c_api, _, _ = _http_req(self.porta_auth, "GET", "/api/painel/fragmentos?r=status")
        self.assertEqual(c_api, 401)


if __name__ == "__main__":
    unittest.main()
