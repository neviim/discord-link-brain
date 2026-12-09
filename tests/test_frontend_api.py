"""Rode com: python3 -m unittest discover -s tests -t .

Testes do explorador frontend servido em `/app/` e das extensões JSON da API
(`/api/meta`, `/api/temas`, `/api/acervo/triar`, `/api/acervo/avaliar`,
`/api/acervo/notas`, `/api/ressurgir`, `/api/sinteses` e campos extras de `/api/acervo`).
"""

from datetime import datetime
import json
import urllib.error
import urllib.request

from dlb import acoes, painel_dados
from dlb.painel import ARQUIVOS_FRONTEND
from tests.test_painel import PainelCase
from tests.test_vault import TZ, note


class TestFrontendEApi(PainelCase):
    def post_json(self, rota, payload, cabecalhos=None):
        corpo = json.dumps(payload).encode("utf-8")
        headers = {"Content-Type": "application/json", **(cabecalhos or {})}
        pedido = urllib.request.Request(self.base + rota, data=corpo, method="POST", headers=headers)
        try:
            with urllib.request.urlopen(pedido, timeout=10) as resp:
                return resp.status, dict(resp.headers), json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            return err.code, dict(err.headers), json.loads(err.read().decode("utf-8"))

    def escrever_em_dia(self, dia_iso, url, titulo, conceitos=(), hhmm="09:12"):
        ano, mes, dia = (int(p) for p in dia_iso.split("-"))
        hora, minuto = (int(p) for p in hhmm.split(":"))
        item = note(url, titulo, list(conceitos), hhmm)
        item.hit.posted_at = datetime(ano, mes, dia, hora, minuto, tzinfo=TZ)
        return self.vault.write_link_note("estudos", item)

    def test_rota_app_serve_frontend_e_todos_os_assets_da_whitelist(self):
        codigo, cab, html = self.pegar("/app/")
        self.assertEqual(codigo, 200)
        self.assertTrue(cab["Content-Type"].startswith("text/html"))
        self.assertIn("LINKBRAIN", html)
        self.assertIn("connect-src 'self'", cab["Content-Security-Policy"])

        self.assertIn("src/state/urlPresets.js", ARQUIVOS_FRONTEND)
        self.assertIn("src/components/triageAndRediscover.js", ARQUIVOS_FRONTEND)

        for arquivo in ARQUIVOS_FRONTEND:
            c, _, _ = self.pegar(f"/app/{arquivo}")
            self.assertEqual(c, 200, f"asset falhou: {arquivo}")

    def test_rota_app_bloqueia_arquivos_fora_da_whitelist_e_traversal(self):
        for tentativa in (
            "/app/server.mjs",
            "/app/package.json",
            "/app/../.env",
            "/app/..%2f..%2fetc%2fpasswd",
        ):
            codigo, _, _ = self.pegar(tentativa)
            self.assertEqual(codigo, 404, f"nao bloqueou {tentativa}")

    def test_api_meta_expoe_csrf_e_vocabulario_oficial(self):
        dados = self.json_de("/api/meta")
        self.assertTrue(dados["csrf"])
        self.assertIn("artigo", dados["categorias"])
        self.assertIn("video", dados["categorias"])
        self.assertIn("area/ia", dados["areas"])
        self.assertEqual(dados["triagens"], ["inbox", "lido", "aplicado", "descartado"])

    def test_api_acervo_inclui_porque_importa_autor_e_fonte(self):
        self.escrever("https://obsidian.md/cli", "Obsidian CLI", ["Obsidian"])
        dados = self.json_de("/api/acervo")
        self.assertEqual(dados["total"], 1)
        item = dados["links"][0]
        self.assertIn("porque_importa", item)
        self.assertIn("autor", item)
        self.assertIn("fonte", item)

    def test_api_temas_agrupa_conceitos_recorrentes(self):
        self.escrever("https://ex.com/1", "Agentes 1", ["Agentes de IA"], hhmm="09:00")
        self.escrever("https://ex.com/2", "Agentes 2", ["Agentes de IA"], hhmm="10:00")
        dados = self.json_de("/api/temas?limiar=2")
        self.assertEqual(dados["limiar"], 2)
        nomes = [t["nome"] for t in dados["maduros"]]
        self.assertIn("Agentes de IA", nomes)

    def test_api_triar_json_altera_triagem_com_csrf_valido(self):
        res = self.escrever("https://ex.com/triar", "Nota para triar", ["PKM"])
        csrf = self.json_de("/api/meta")["csrf"]

        codigo, _, resp = self.post_json(
            "/api/acervo/triar",
            {"nota": res.path.stem, "para": "aplicado", "csrf": csrf},
        )
        self.assertEqual(codigo, 200)
        self.assertTrue(resp["ok"])
        self.assertEqual(resp["de"], "inbox")
        self.assertEqual(resp["para"], "aplicado")

        # Confirma que a releitura do acervo reflete a mudança no arquivo
        acervo = self.json_de("/api/acervo")
        self.assertEqual(acervo["links"][0]["triagem"], "aplicado")

    def test_api_triar_json_recusa_sem_csrf_e_com_triagem_invalida(self):
        res = self.escrever("https://ex.com/guarda", "Nota protegida", [])
        codigo, _, _ = self.post_json(
            "/api/acervo/triar",
            {"nota": res.path.stem, "para": "lido"},
        )
        self.assertEqual(codigo, 403)

        csrf = self.json_de("/api/meta")["csrf"]
        codigo2, _, resp2 = self.post_json(
            "/api/acervo/triar",
            {"nota": res.path.stem, "para": "inexistente", "csrf": csrf},
        )
        self.assertEqual(codigo2, 400)
        self.assertFalse(resp2["ok"])

    def test_painel_classico_oferece_link_para_explorador(self):
        codigo, _, html = self.pegar("/")
        self.assertEqual(codigo, 200)
        self.assertIn('href="/app/"', html)

    def test_api_avaliar_json_grava_limpa_recusa_bool_e_exige_csrf(self):
        res = self.escrever("https://ex.com/estrelas", "Nota avaliada", ["PKM"])
        nome = res.path.stem

        # Sem CSRF -> 403
        codigo_sem_csrf, _, _ = self.post_json(
            "/api/acervo/avaliar",
            {"nota": nome, "valor": 5},
        )
        self.assertEqual(codigo_sem_csrf, 403)

        csrf = self.json_de("/api/meta")["csrf"]

        # Grava estrela 1..5
        codigo, _, resp = self.post_json(
            "/api/acervo/avaliar",
            {"nota": nome, "valor": 5, "csrf": csrf},
        )
        self.assertEqual(codigo, 200)
        self.assertTrue(resp["ok"])
        self.assertIsNone(resp["de"])
        self.assertEqual(resp["para"], 5)
        self.assertEqual(self.json_de("/api/acervo")["links"][0]["nota"], 5)

        # Recusa bool -> 400
        for booleano in (True, False):
            with self.subTest(booleano=booleano):
                cod_bool, _, resp_bool = self.post_json(
                    "/api/acervo/avaliar",
                    {"nota": nome, "valor": booleano, "csrf": csrf},
                )
                self.assertEqual(cod_bool, 400)
                self.assertFalse(resp_bool["ok"])

        # Limpa com null -> 200
        cod_limpar, _, resp_limpar = self.post_json(
            "/api/acervo/avaliar",
            {"nota": nome, "valor": None, "csrf": csrf},
        )
        self.assertEqual(cod_limpar, 200)
        self.assertTrue(resp_limpar["ok"])
        self.assertEqual(resp_limpar["de"], 5)
        self.assertIsNone(resp_limpar["para"])
        self.assertIsNone(self.json_de("/api/acervo")["links"][0]["nota"])

    def test_api_notas_json_salva_minhas_notas_e_exige_csrf(self):
        res = self.escrever("https://ex.com/notas", "Nota com anotações", ["Nostr"])
        nome = res.path.stem

        # Sem CSRF -> 403
        codigo_sem_csrf, _, _ = self.post_json(
            "/api/acervo/notas",
            {"nota": nome, "texto": "Sem token"},
        )
        self.assertEqual(codigo_sem_csrf, 403)

        csrf = self.json_de("/api/meta")["csrf"]
        texto = "Anotação salva pelo painel.\n\n- [ ] revisar na sexta"
        codigo, _, resp = self.post_json(
            "/api/acervo/notas",
            {"nota": nome, "texto": texto, "csrf": csrf},
        )
        self.assertEqual(codigo, 200)
        self.assertTrue(resp["ok"])
        self.assertEqual(resp["nota"], nome)
        self.assertEqual(resp["texto"], texto)

        acervo = self.json_de("/api/acervo")
        self.assertEqual(acervo["links"][0]["minhas_notas"], texto)

    def test_api_ressurgir_retorna_antigos_aceita_seed_e_nao_toca_no_estado(self):
        # Cria 8 links antigos elegíveis, 1 antigo descartado e 1 link de hoje.
        for i in range(1, 9):
            self.escrever_em_dia(
                f"2024-05-0{i}",
                f"https://antigo.ex/{i}",
                f"Link antigo {i}",
                ["Nostr"],
            )
        descartado = self.escrever_em_dia(
            "2024-05-09",
            "https://antigo.ex/descartado",
            "Link descartado",
            ["Nostr"],
        )
        acoes.triar(self.cfg, descartado.path.stem, "descartado")

        hoje = painel_dados._hoje(self.cfg.timezone).isoformat()
        self.escrever_em_dia(hoje, "https://hoje.ex/novo", "Link de hoje", ["Nostr"])

        arquivo_estado = self.state / "ressurgir.json"
        self.assertFalse(arquivo_estado.exists())

        dados = self.json_de("/api/ressurgir?dias=30&n=2&seed=alfa")
        self.assertEqual(dados["dias"], 30)
        self.assertEqual(dados["seed"], "alfa")
        self.assertEqual(dados["elegiveis"], 8)
        self.assertEqual(len(dados["itens"]), 2)
        for item in dados["itens"]:
            self.assertGreaterEqual(item["idade_dias"], 30)
            self.assertNotEqual(item["triagem"], "descartado")
            self.assertNotEqual(item["dia"], hoje)

        # Seeds diferentes produzem sorteios diferentes (e não escrevem estado).
        sorteios = {
            tuple(i["nome"] for i in self.json_de(f"/api/ressurgir?dias=30&n=2&seed={s}")["itens"])
            for s in ("alfa", "beta", "gama", "delta", "epsilon")
        }
        self.assertGreater(len(sorteios), 1)
        self.assertFalse(arquivo_estado.exists())

        # Mesmo quando `.state/ressurgir.json` já existe, a rota nunca o modifica.
        self.state.mkdir(parents=True, exist_ok=True)
        conteudo_previo = '{"ultima_execucao": "2025-01-01", "postados": {}}\n'
        arquivo_estado.write_text(conteudo_previo, encoding="utf-8")
        antes = arquivo_estado.read_bytes()

        self.json_de("/api/ressurgir?dias=30&n=2&seed=zeta")
        self.assertEqual(arquivo_estado.read_bytes(), antes)

    def test_api_sinteses_vazio_e_parseado_do_diario(self):
        vazio = self.json_de("/api/sinteses")
        self.assertEqual(vazio, {"mensais": [], "semanais": []})

        diario = self.root / "40_DIARIO"
        (diario / "Mensal 2026-11.md").write_text(
            "---\n"
            "tipo: sintese\n"
            "status: maduro\n"
            "atualizado: 2026-12-01\n"
            "---\n\n"
            "# Mensal 2026-11\n\n"
            "<!-- dlb:sintese periodo=2026-11 n=14 -->\n\n"
            "Novembro concentrou leituras sobre agentes e busca local.\n\n"
            "### Temas\n\n"
            "**Agentes locais**\n\n"
            "Evolução de pipelines offline.\n"
            "- [[2026-11-10 Agente Local]] — resumo curto\n\n"
            "### Conexões\n\n"
            "- Memória em markdown conecta [[2026-11-10 Agente Local]] com [[Obsidian]].\n\n"
            "### Perguntas em aberto\n\n"
            "- Vale manter índice separado? #acao/revisar\n\n"
            "## Minhas notas\n\n"
            "Segredo humano que não deve vazar.\n",
            encoding="utf-8",
        )
        (diario / "Semanal 2026-W48.md").write_text(
            "---\n"
            "tipo: sintese\n"
            "status: crescendo\n"
            "atualizado: 2026-11-30\n"
            "---\n\n"
            "# Semanal 2026-W48\n\n"
            "<!-- dlb:sintese periodo=2026-W48 n=5 -->\n\n"
            "Semana focada em triagem e redescoberta.\n\n"
            "### Curadoria ativa\n\n"
            "Reduzir fricção para revisar inbox.\n"
            "- [[2026-11-24 Inbox Zero]] — guia\n\n"
            "### Conexões\n\n"
            "- Triagem rápida alimenta [[2026-11-24 Inbox Zero]].\n\n"
            "### Perguntas em aberto\n\n"
            "- Qual a cadência ideal de revisão? #acao/revisar\n",
            encoding="utf-8",
        )

        dados = self.json_de("/api/sinteses")
        self.assertEqual(len(dados["mensais"]), 1)
        self.assertEqual(len(dados["semanais"]), 1)

        mensal = dados["mensais"][0]
        self.assertEqual(mensal["rotulo"], "2026-11")
        self.assertEqual(mensal["n_itens"], 14)
        self.assertIn("agentes e busca local", mensal["panorama"])
        self.assertEqual(len(mensal["temas"]), 1)
        self.assertEqual(mensal["temas"][0]["nome"], "Agentes locais")
        self.assertEqual(mensal["temas"][0]["links"], ["2026-11-10 Agente Local"])
        self.assertEqual(len(mensal["conexoes"]), 1)
        self.assertIn("Obsidian", mensal["conexoes"][0]["links"])
        self.assertEqual(mensal["perguntas"], ["Vale manter índice separado?"])
        self.assertNotIn("Segredo humano", json.dumps(mensal))

        semanal = dados["semanais"][0]
        self.assertEqual(semanal["rotulo"], "2026-W48")
        self.assertEqual(semanal["mes"], "2026-11")
        self.assertEqual(semanal["n_itens"], 5)
        self.assertIn("triagem e redescoberta", semanal["panorama"])
        self.assertEqual(semanal["temas"][0]["nome"], "Curadoria ativa")
        self.assertEqual(semanal["temas"][0]["links"], ["2026-11-24 Inbox Zero"])
        self.assertEqual(semanal["conexoes"][0]["links"], ["2026-11-24 Inbox Zero"])
        self.assertEqual(semanal["perguntas"], ["Qual a cadência ideal de revisão?"])

    def test_api_meta_inclui_vault_nome_e_whitelist_inclui_omnibox_status(self):
        self.assertIn("src/components/omniboxAndStatus.js", ARQUIVOS_FRONTEND)
        c, _, _ = self.pegar("/app/src/components/omniboxAndStatus.js")
        self.assertEqual(c, 200)
        meta = self.json_de("/api/meta")
        self.assertEqual(meta["vault_nome"], self.root.name)
        self.assertIn("build", meta)
        self.assertTrue(meta["build"]["versao"])
        self.assertTrue(meta["build"]["commit"])
        self.assertIn(meta["build"]["versao"], meta["build"]["rotulo"])

    def test_api_reclassificar_json_altera_categoria_e_area_com_csrf(self):
        res = self.escrever("https://ex.com/rec", "Nota para reclassificar", ["Obsidian"])
        nome = res.path.stem
        self.assertEqual(
            self.post_json("/api/acervo/reclassificar", {"nota": nome, "categoria": "video"})[0],
            403,
        )
        csrf = self.json_de("/api/meta")["csrf"]
        cod, _, resp = self.post_json(
            "/api/acervo/reclassificar",
            {"nota": nome, "categoria": "repositorio", "area": "area/pkm", "csrf": csrf},
        )
        self.assertEqual(cod, 200)
        self.assertTrue(resp["ok"])
        self.assertEqual(resp["categoria"], "repositorio")
        self.assertEqual(resp["area"], "area/pkm")

        item = self.json_de("/api/acervo")["links"][0]
        self.assertEqual(item["categoria"], "repositorio")
        self.assertEqual(item["area"], "area/pkm")

    def test_api_lote_tria_varias_notas_e_reporta_ignoradas(self):
        r1 = self.escrever("https://ex.com/l1", "Lote 1", [], hhmm="09:00")
        r2 = self.escrever("https://ex.com/l2", "Lote 2", [], hhmm="09:01")
        csrf = self.json_de("/api/meta")["csrf"]

        cod, _, resp = self.post_json(
            "/api/acervo/lote",
            {"notas": [r1.path.stem, r2.path.stem, "nao-existe"], "para": "aplicado", "csrf": csrf},
        )
        self.assertEqual(cod, 200)
        self.assertTrue(resp["ok"])
        self.assertEqual(resp["atualizadas"], [r1.path.stem, r2.path.stem])
        self.assertEqual(len(resp["ignoradas"]), 1)
        self.assertEqual(resp["ignoradas"][0]["nota"], "nao-existe")

        acervo = self.json_de("/api/acervo")
        self.assertTrue(all(l["triagem"] == "aplicado" for l in acervo["links"]))

    def test_api_executar_json_respeita_lista_branca_e_csrf(self):
        csrf = self.json_de("/api/meta")["csrf"]
        self.assertEqual(self.post_json("/api/executar", {"comando": "temas"})[0], 403)
        cod_invalido, _, resp_inv = self.post_json(
            "/api/executar", {"comando": "ressurgir", "csrf": csrf}
        )
        self.assertEqual(cod_invalido, 400)
        self.assertFalse(resp_inv["ok"])

        original = acoes.rodar
        acoes.rodar = lambda cfg, cmd: acoes.Execucao(cmd, True, 0, "ok-simulado", False)
        try:
            cod, _, resp = self.post_json(
                "/api/executar", {"comando": "temas", "csrf": csrf}
            )
            self.assertEqual(cod, 200)
            self.assertTrue(resp["ok"])
            self.assertEqual(resp["comando"], "temas")
            self.assertEqual(resp["saida"], "ok-simulado")
        finally:
            acoes.rodar = original
