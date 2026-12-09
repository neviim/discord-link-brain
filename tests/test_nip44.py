"""NIP-44 v2 conferido contra os vetores oficiais (paulmillr/nip44, `nip44.vectors.json`).

Os vetores ficam em `tests/fixtures/nip44.vectors.json`, copiados do repositório de
referência da especificação: https://github.com/paulmillr/nip44
"""

from __future__ import annotations

import hashlib
import json
import unittest
from pathlib import Path

from dlb import nip44

VETORES = json.loads(
    (Path(__file__).parent / "fixtures" / "nip44.vectors.json").read_text(encoding="utf-8")
)["v2"]


class TestChaCha20(unittest.TestCase):
    def test_vetor_rfc8439_2_4_2(self):
        chave = bytes(range(32))
        nonce = bytes.fromhex("000000000000004a00000000")
        texto = (
            b"Ladies and Gentlemen of the class of '99: If I could offer you only one tip "
            b"for the future, sunscreen would be it."
        )
        cifrado = nip44.chacha20(chave, nonce, texto, contador=1)
        self.assertEqual(
            cifrado[:16].hex(), "6e2e359a2568f98041ba0728dd0d6981"
        )
        self.assertEqual(nip44.chacha20(chave, nonce, cifrado, contador=1), texto)


class TestVetoresValidos(unittest.TestCase):
    def test_conversation_key(self):
        for v in VETORES["valid"]["get_conversation_key"]:
            with self.subTest(v=v):
                ck = nip44.chave_conversa(int(v["sec1"], 16), v["pub2"])
                self.assertEqual(ck.hex(), v["conversation_key"])

    def test_message_keys(self):
        bloco = VETORES["valid"]["get_message_keys"]
        ck = bytes.fromhex(bloco["conversation_key"])
        for v in bloco["keys"]:
            with self.subTest(nonce=v["nonce"]):
                k, n, h = nip44.chaves_mensagem(ck, bytes.fromhex(v["nonce"]))
                self.assertEqual(k.hex(), v["chacha_key"])
                self.assertEqual(n.hex(), v["chacha_nonce"])
                self.assertEqual(h.hex(), v["hmac_key"])

    def test_calc_padded_len(self):
        for n, esperado in VETORES["valid"]["calc_padded_len"]:
            with self.subTest(n=n):
                self.assertEqual(nip44.tamanho_com_padding(n), esperado)

    def test_encrypt_decrypt(self):
        for v in VETORES["valid"]["encrypt_decrypt"]:
            with self.subTest(plaintext=v["plaintext"][:20]):
                sec1, sec2 = int(v["sec1"], 16), int(v["sec2"], 16)
                ck = nip44.chave_conversa(sec1, nip44.chave_publica(sec2))
                self.assertEqual(ck.hex(), v["conversation_key"])
                # Simetria: conv(a, B) == conv(b, A)
                self.assertEqual(nip44.chave_conversa(sec2, nip44.chave_publica(sec1)), ck)
                payload = nip44.cifrar(v["plaintext"], ck, bytes.fromhex(v["nonce"]))
                self.assertEqual(payload, v["payload"])
                self.assertEqual(nip44.decifrar(v["payload"], ck), v["plaintext"])

    def test_encrypt_decrypt_mensagem_longa(self):
        for v in VETORES["valid"]["encrypt_decrypt_long_msg"]:
            texto = v["pattern"] * v["repeat"]
            with self.subTest(tamanho=len(texto)):
                self.assertEqual(hashlib.sha256(texto.encode()).hexdigest(), v["plaintext_sha256"])
                ck = bytes.fromhex(v["conversation_key"])
                payload = nip44.cifrar(texto, ck, bytes.fromhex(v["nonce"]))
                self.assertEqual(hashlib.sha256(payload.encode()).hexdigest(), v["payload_sha256"])
                self.assertEqual(nip44.decifrar(payload, ck, max_payload=1 << 24), texto)


class TestVetoresInvalidos(unittest.TestCase):
    def test_decrypt_recusa(self):
        for v in VETORES["invalid"]["decrypt"]:
            with self.subTest(nota=v["note"]):
                with self.assertRaises(nip44.Nip44Erro):
                    nip44.decifrar(v["payload"], bytes.fromhex(v["conversation_key"]))

    def test_conversation_key_recusa(self):
        for v in VETORES["invalid"]["get_conversation_key"]:
            with self.subTest(nota=v["note"]):
                with self.assertRaises(nip44.Nip44Erro):
                    nip44.chave_conversa(int(v["sec1"], 16), v["pub2"])

    def test_texto_vazio_recusado(self):
        with self.assertRaises(nip44.Nip44Erro):
            nip44.cifrar("", b"\x01" * 32)

    def test_ida_e_volta_com_nonce_aleatorio(self):
        a, b = nip44.gerar_privada(), nip44.gerar_privada()
        ck = nip44.chave_conversa(a, nip44.chave_publica(b))
        texto = json.dumps({"id": "x", "result": "olá, ação ✓"}, ensure_ascii=False)
        p1, p2 = nip44.cifrar(texto, ck), nip44.cifrar(texto, ck)
        self.assertNotEqual(p1, p2)
        self.assertEqual(nip44.decifrar(p1, nip44.chave_conversa(b, nip44.chave_publica(a))), texto)


if __name__ == "__main__":
    unittest.main()
