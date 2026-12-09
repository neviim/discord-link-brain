"""Testes unitários de autenticação Nostr (BIP-340, Bech32 npub, NIP-01, desafios e schema)."""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
import unittest
from unittest import mock

import dlb.config as mod_config
from dlb import nostr_auth
from dlb.config import Config, ConfigError
from dlb.painel_schema import Invalido, POR_CHAVE


# Vetor oficial NIP-19 (chave pública de exemplo da especificação)
NIP19_HEX = "3bf0c63fcb93463407af97a5e5ee64fa883d107ef9e558472c4eb9aaaefa459d"
NIP19_NPUB = "npub180cvv07tjdrrgpa0j7j7tmnyl2yr6yr7l8j4s3evf6u64th6gkwsyjh6w6"


def _montar_evento_assinado(
    privkey_int: int,
    desafio: dict,
    *,
    kind: int | None = None,
    created_at: int | None = None,
    tags: list[list[str]] | None = None,
    content: str | None = None,
) -> dict:
    """Constrói e assina um evento NIP-01 completo a partir do payload de desafio."""
    base = desafio["evento"]
    pt_p = nostr_auth._point_mul(privkey_int, nostr_auth.G)
    assert pt_p is not None
    pubkey_hex = pt_p[0].to_bytes(32, "big").hex()

    evento = {
        "pubkey": pubkey_hex,
        "created_at": base["created_at"] if created_at is None else created_at,
        "kind": base["kind"] if kind is None else kind,
        "tags": [list(t) for t in (base["tags"] if tags is None else tags)],
        "content": base["content"] if content is None else content,
    }
    ev_id = nostr_auth.evento_id(evento)
    pk_assinado, sig_hex = nostr_auth.assinar_schnorr_teste(
        privkey_int, bytes.fromhex(ev_id)
    )
    assert pk_assinado == pubkey_hex
    evento["id"] = ev_id
    evento["sig"] = sig_hex
    return evento


class TestBIP340Schnorr(unittest.TestCase):
    def test_vetor_oficial_bip340_0(self):
        privkey = 3
        pubkey_esperada = (
            "f9308a019258c31049344f85f89d5229b531c845836f99b08601f113bce036f9"
        )
        msg = bytes.fromhex("00" * 32)
        aux = bytes.fromhex("00" * 32)
        sig_esperada = (
            "e907831f80848d1069a5371b402410364bdf1c5f8307b0084c55f1ce2dca8215"
            "25f66a4a85ea8b71e482a74f382d2ce5ebeee8fdb2172f477df4900d310536c0"
        )

        pk, sig = nostr_auth.assinar_schnorr_teste(privkey, msg, aux)
        self.assertEqual(pk, pubkey_esperada)
        self.assertEqual(sig, sig_esperada)
        self.assertTrue(nostr_auth.verificar_schnorr(pk, msg, sig))

    def test_vetor_oficial_bip340_1_chave_y_impar(self):
        privkey = 0xB7E151628AED2A6ABF7158809CF4F3C762E7160F38B4DA56A784D9045190CFEF
        pubkey_esperada = (
            "dff1d77f2a671c5f36183726db2341be58feae1da2deced843240f7b502ba659"
        )
        aux = bytes.fromhex(
            "0000000000000000000000000000000000000000000000000000000000000001"
        )
        msg = bytes.fromhex(
            "243f6a8885a308d313198a2e03707344a4093822299f31d0082efa98ec4e6c89"
        )
        sig_esperada = (
            "6896bd60eeae296db48a229ff71dfe071bde413e6d43f917dc8dcf8c78de3341"
            "8906d11ac976abccb20b091292bff4ea897efcb639ea871cfa95f6de339e4b0a"
        )

        pk, sig = nostr_auth.assinar_schnorr_teste(privkey, msg, aux)
        self.assertEqual(pk, pubkey_esperada)
        self.assertEqual(sig, sig_esperada)
        self.assertTrue(nostr_auth.verificar_schnorr(pk, msg, sig))

    def test_assinatura_rejeita_adulteracoes(self):
        msg = hashlib.sha256(b"linkbrain-nostr-teste").digest()
        pk, sig = nostr_auth.assinar_schnorr_teste(42, msg)
        self.assertTrue(nostr_auth.verificar_schnorr(pk, msg, sig))

        # Mensagem adulterada
        msg_alterada = bytes([msg[0] ^ 0x01]) + msg[1:]
        self.assertFalse(nostr_auth.verificar_schnorr(pk, msg_alterada, sig))

        # Parte r adulterada
        sig_bytes = bytearray(bytes.fromhex(sig))
        sig_bytes[0] ^= 0x01
        self.assertFalse(nostr_auth.verificar_schnorr(pk, msg, sig_bytes.hex()))

        # Parte s adulterada
        sig_bytes = bytearray(bytes.fromhex(sig))
        sig_bytes[-1] ^= 0x01
        self.assertFalse(nostr_auth.verificar_schnorr(pk, msg, sig_bytes.hex()))

        # Pubkey diferente
        pk2, _ = nostr_auth.assinar_schnorr_teste(43, msg)
        self.assertFalse(nostr_auth.verificar_schnorr(pk2, msg, sig))

    def test_verificar_schnorr_limites_e_entradas_invalidas(self):
        msg = b"\x11" * 32
        pk, sig = nostr_auth.assinar_schnorr_teste(7, msg)

        # Tamanhos inválidos
        self.assertFalse(nostr_auth.verificar_schnorr(pk, b"curta", sig))
        self.assertFalse(nostr_auth.verificar_schnorr("abc", msg, sig))
        self.assertFalse(nostr_auth.verificar_schnorr(pk, msg, "def"))

        # r >= P
        r_invalido = nostr_auth.P.to_bytes(32, "big").hex()
        self.assertFalse(nostr_auth.verificar_schnorr(pk, msg, r_invalido + sig[64:]))

        # s >= N
        s_invalido = nostr_auth.N.to_bytes(32, "big").hex()
        self.assertFalse(nostr_auth.verificar_schnorr(pk, msg, sig[:64] + s_invalido))

        # x >= P na pubkey
        pk_invalida = nostr_auth.P.to_bytes(32, "big").hex()
        self.assertFalse(nostr_auth.verificar_schnorr(pk_invalida, msg, sig))

    def test_assinar_schnorr_teste_valida_parametros(self):
        msg = b"\x00" * 32
        with self.assertRaises(ValueError):
            nostr_auth.assinar_schnorr_teste(0, msg)
        with self.assertRaises(ValueError):
            nostr_auth.assinar_schnorr_teste(nostr_auth.N, msg)
        with self.assertRaises(ValueError):
            nostr_auth.assinar_schnorr_teste(1, b"curta")
        with self.assertRaises(ValueError):
            nostr_auth.assinar_schnorr_teste(1, msg, aux_rand=b"curta")


class TestBech32Npub(unittest.TestCase):
    def test_vetor_oficial_nip19(self):
        self.assertEqual(nostr_auth.codificar_npub(NIP19_HEX), NIP19_NPUB)
        self.assertEqual(nostr_auth.decodificar_npub(NIP19_NPUB), NIP19_HEX)

    def test_aceita_maiusculas_e_hex(self):
        self.assertEqual(nostr_auth.decodificar_npub(NIP19_NPUB.upper()), NIP19_HEX)
        self.assertEqual(nostr_auth.decodificar_npub(NIP19_HEX.upper()), NIP19_HEX)
        self.assertEqual(nostr_auth.decodificar_npub(f"  {NIP19_NPUB}  "), NIP19_HEX)

    def test_roundtrip_chave_gerada(self):
        pk, _ = nostr_auth.assinar_schnorr_teste(99, b"\x02" * 32)
        npub = nostr_auth.codificar_npub(pk)
        self.assertTrue(npub.startswith("npub1"))
        self.assertEqual(nostr_auth.decodificar_npub(npub), pk)

    def test_rejeita_nsec_com_mensagem_clara(self):
        with self.assertRaises(ValueError) as ctx:
            nostr_auth.decodificar_npub("nsec1invalido")
        msg = str(ctx.exception).lower()
        self.assertIn("npub", msg)
        self.assertIn("privada", msg)

    def test_rejeita_entradas_invalidas(self):
        # Checksum adulterado
        npub_ruim = NIP19_NPUB[:-1] + ("q" if NIP19_NPUB[-1] != "q" else "p")
        # Mistura de caixa em Bech32
        npub_misto = "Npub1" + NIP19_NPUB[5:]
        casos = [
            "",
            "   ",
            npub_ruim,
            npub_misto,
            "npub1curto",
            "note180cvv07tjdrrgpa0j7j7tmnyl2yr6yr7l8j4s3evf6u64th6gkwsyjh6w6",
            "abcd" * 15,   # 60 hex
            "zzzz" * 16,   # não hex
        ]
        for caso in casos:
            with self.subTest(caso=caso):
                with self.assertRaises(ValueError):
                    nostr_auth.decodificar_npub(caso)

    def test_codificar_npub_rejeita_hex_invalido(self):
        with self.assertRaises(ValueError):
            nostr_auth.codificar_npub("abc")
        with self.assertRaises(ValueError):
            nostr_auth.codificar_npub("g" * 64)

    def test_normalizar_lista_npubs(self):
        pk2, _ = nostr_auth.assinar_schnorr_teste(101, b"\x03" * 32)
        npub2 = nostr_auth.codificar_npub(pk2)

        self.assertEqual(nostr_auth.normalizar_lista_npubs(""), ())
        self.assertEqual(nostr_auth.normalizar_lista_npubs("   "), ())

        entrada = f" {NIP19_NPUB} , {pk2.upper()} ; {NIP19_HEX}   {npub2} "
        resultado = nostr_auth.normalizar_lista_npubs(entrada)
        self.assertEqual(resultado, (NIP19_HEX, pk2))

        with self.assertRaises(ValueError):
            nostr_auth.normalizar_lista_npubs(f"{NIP19_NPUB}, nsec1invalido")


class TestEventoNip01EDesafios(unittest.TestCase):
    def test_evento_id_canonico_preserva_utf8(self):
        ev = {
            "pubkey": NIP19_HEX,
            "created_at": 1700000000,
            "kind": 22242,
            "tags": [["challenge", "abc"], ["action", "dlb-painel-login"]],
            "content": "Olá ação 🔒",
        }
        esperado_json = json.dumps(
            [0, ev["pubkey"], ev["created_at"], ev["kind"], ev["tags"], ev["content"]],
            separators=(",", ":"),
            ensure_ascii=False,
        )
        esperado = hashlib.sha256(esperado_json.encode("utf-8")).hexdigest()
        self.assertEqual(nostr_auth.evento_id(ev), esperado)

    def test_fluxo_completo_e_protecao_contra_replay(self):
        gestor = nostr_auth.GerenciadorDesafios()
        desafio = gestor.criar("localhost:8080", ttl_s=300)

        self.assertEqual(desafio["ttl_s"], 300)
        self.assertEqual(len(desafio["challenge"]), 64)
        self.assertEqual(desafio["evento"]["kind"], 22242)
        self.assertIn(["challenge", desafio["challenge"]], desafio["evento"]["tags"])
        self.assertIn(["domain", "localhost:8080"], desafio["evento"]["tags"])
        self.assertIn(["action", "dlb-painel-login"], desafio["evento"]["tags"])

        ev = _montar_evento_assinado(77, desafio)
        autorizados = (ev["pubkey"],)

        ok, pk, motivo = gestor.validar_e_consumir(
            ev, autorizados, host_esperado="LOCALHOST:8080"
        )
        self.assertTrue(ok, motivo)
        self.assertEqual(pk, ev["pubkey"])

        # Replay do mesmo evento deve falhar
        ok2, pk2, motivo2 = gestor.validar_e_consumir(
            ev, autorizados, host_esperado="localhost:8080"
        )
        self.assertFalse(ok2)
        self.assertEqual(pk2, "")
        self.assertIn("usado", motivo2.lower())

    def test_concorrencia_impede_consumo_duplo(self):
        gestor = nostr_auth.GerenciadorDesafios()
        desafio = gestor.criar("127.0.0.1:8080")
        ev = _montar_evento_assinado(88, desafio)
        autorizados = (ev["pubkey"],)

        barreira = threading.Barrier(8)
        resultados: list[bool] = []
        lock = threading.Lock()

        def worker():
            barreira.wait()
            ok, _, _ = gestor.validar_e_consumir(ev, autorizados, host_esperado="127.0.0.1:8080")
            with lock:
                resultados.append(ok)

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(resultados.count(True), 1)
        self.assertEqual(resultados.count(False), 7)

    def test_rejeita_sem_npubs_configurados(self):
        gestor = nostr_auth.GerenciadorDesafios()
        desafio = gestor.criar("localhost:8080")
        ev = _montar_evento_assinado(15, desafio)

        ok, pk, motivo = gestor.validar_e_consumir(ev, ())
        self.assertFalse(ok)
        self.assertEqual(pk, "")
        self.assertEqual(motivo, "Nenhum npub configurado em PAINEL_NOSTR_NPUBS.")

    def test_rejeita_pubkey_nao_autorizada_sem_queimar_desafio(self):
        gestor = nostr_auth.GerenciadorDesafios()
        desafio = gestor.criar("localhost:8080")

        ev_intruso = _montar_evento_assinado(11, desafio)
        ev_dono = _montar_evento_assinado(22, desafio)

        ok, pk, motivo = gestor.validar_e_consumir(ev_intruso, (ev_dono["pubkey"],))
        self.assertFalse(ok)
        self.assertEqual(pk, "")
        self.assertIn("não autorizada", motivo.lower())

        # O dono legítimo ainda consegue usar o desafio
        ok_dono, pk_dono, _ = gestor.validar_e_consumir(ev_dono, (ev_dono["pubkey"],))
        self.assertTrue(ok_dono)
        self.assertEqual(pk_dono, ev_dono["pubkey"])

    def test_rejeita_desafio_expirado(self):
        gestor = nostr_auth.GerenciadorDesafios()
        agora_base = 1700000000.0
        with mock.patch("dlb.nostr_auth.time.time", return_value=agora_base):
            desafio = gestor.criar("localhost:8080", ttl_s=10)
            ev = _montar_evento_assinado(31, desafio)

        with mock.patch("dlb.nostr_auth.time.time", return_value=agora_base + 11):
            ok, pk, motivo = gestor.validar_e_consumir(ev, (ev["pubkey"],))
        self.assertFalse(ok)
        self.assertEqual(pk, "")
        self.assertIn("expirado", motivo.lower())

    def test_rejeita_created_at_fora_da_janela(self):
        gestor = nostr_auth.GerenciadorDesafios()
        desafio = gestor.criar("localhost:8080")
        ev_antigo = _montar_evento_assinado(
            33, desafio, created_at=int(time.time()) - 400
        )
        ok, _, motivo = gestor.validar_e_consumir(ev_antigo, (ev_antigo["pubkey"],))
        self.assertFalse(ok)
        self.assertIn("janela", motivo.lower())

        ev_futuro = _montar_evento_assinado(
            33, desafio, created_at=int(time.time()) + 400
        )
        ok2, _, motivo2 = gestor.validar_e_consumir(ev_futuro, (ev_futuro["pubkey"],))
        self.assertFalse(ok2)
        self.assertIn("janela", motivo2.lower())

    def test_rejeita_host_divergente(self):
        gestor = nostr_auth.GerenciadorDesafios()
        desafio = gestor.criar("painel.exemplo.local")
        ev = _montar_evento_assinado(44, desafio)

        ok, _, motivo = gestor.validar_e_consumir(
            ev, (ev["pubkey"],), host_esperado="outro.exemplo.local"
        )
        self.assertFalse(ok)
        self.assertIn("domínio", motivo.lower())

    def test_rejeita_estrutura_id_e_assinatura_invalidos(self):
        gestor = nostr_auth.GerenciadorDesafios()
        desafio = gestor.criar("localhost:8080")
        ev = _montar_evento_assinado(55, desafio)
        autorizados = (ev["pubkey"],)

        # Não é dict
        ok, _, _ = gestor.validar_e_consumir("nao-dict", autorizados)  # type: ignore[arg-type]
        self.assertFalse(ok)

        # Kind errado
        ev_kind = _montar_evento_assinado(55, desafio, kind=1)
        ok, _, _ = gestor.validar_e_consumir(ev_kind, autorizados)
        self.assertFalse(ok)

        # Sem tag challenge
        ev_sem_tag = _montar_evento_assinado(55, desafio, tags=[["domain", "localhost:8080"]])
        ok, _, _ = gestor.validar_e_consumir(ev_sem_tag, autorizados)
        self.assertFalse(ok)

        # ID adulterado
        ev_id_ruim = dict(ev, id=("0" if ev["id"][0] != "0" else "1") + ev["id"][1:])
        ok, _, motivo = gestor.validar_e_consumir(ev_id_ruim, autorizados)
        self.assertFalse(ok)
        self.assertIn("id", motivo.lower())

        # Assinatura adulterada
        ev_sig_ruim = dict(ev, sig=("0" if ev["sig"][0] != "0" else "1") + ev["sig"][1:])
        ok, _, motivo = gestor.validar_e_consumir(ev_sig_ruim, autorizados)
        self.assertFalse(ok)
        self.assertIn("assinatura", motivo.lower())

    def test_limite_maximo_em_memoria_descarta_mais_antigo(self):
        gestor = nostr_auth.GerenciadorDesafios(max_desafios=3)
        d1 = gestor.criar("localhost:8080")
        gestor.criar("localhost:8080")
        gestor.criar("localhost:8080")
        d4 = gestor.criar("localhost:8080")

        ev1 = _montar_evento_assinado(66, d1)
        ev4 = _montar_evento_assinado(66, d4)
        autorizados = (ev1["pubkey"],)

        # d1 foi descartado por limite de capacidade
        ok1, _, _ = gestor.validar_e_consumir(ev1, autorizados)
        self.assertFalse(ok1)

        # d4 continua válido
        ok4, _, _ = gestor.validar_e_consumir(ev4, autorizados)
        self.assertTrue(ok4)


class TestSchemaEConfigNostr(unittest.TestCase):
    CHAVES = ("DISCORD_TOKEN", "DISCORD_CHANNEL_IDS", "PAINEL_NOSTR_NPUBS")

    def setUp(self):
        self._salvo = {k: os.environ.pop(k, None) for k in self.CHAVES}
        self._load_real = mod_config.load_dotenv
        mod_config.load_dotenv = lambda path=None: None

    def tearDown(self):
        mod_config.load_dotenv = self._load_real
        for k, v in self._salvo.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v

    def test_schema_painel_nostr_npubs(self):
        campo = POR_CHAVE["PAINEL_NOSTR_NPUBS"]
        self.assertEqual(campo.grupo, "Painel")
        self.assertEqual(campo.onde_vale, "painel")
        self.assertEqual(campo.validar(""), "")
        self.assertEqual(campo.validar(NIP19_NPUB), NIP19_NPUB)
        self.assertEqual(campo.validar(NIP19_HEX), NIP19_NPUB)
        self.assertEqual(campo.validar(f"{NIP19_NPUB} {NIP19_HEX}"), NIP19_NPUB)

        with self.assertRaises(Invalido):
            campo.validar("nsec1invalido")
        with self.assertRaises(Invalido):
            campo.validar("valor-qualquer")
        with self.assertRaises(Invalido):
            campo.validar(f"{NIP19_NPUB}\n{NIP19_HEX}")

    def test_config_le_painel_nostr_npubs(self):
        os.environ.update(DISCORD_TOKEN="abc", DISCORD_CHANNEL_IDS="1")
        self.assertEqual(Config.from_env().painel_nostr_npubs, ())

        os.environ["PAINEL_NOSTR_NPUBS"] = f"{NIP19_NPUB}, {NIP19_HEX}"
        self.assertEqual(Config.from_env().painel_nostr_npubs, (NIP19_HEX,))

        os.environ["PAINEL_NOSTR_NPUBS"] = "nsec1invalido"
        with self.assertRaises(ConfigError):
            Config.from_env(estrito=True)
        self.assertEqual(Config.from_env(estrito=False).painel_nostr_npubs, ())


if __name__ == "__main__":
    unittest.main()
