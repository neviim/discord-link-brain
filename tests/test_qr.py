"""Gerador de QR (`dlb/qr.py`) conferido módulo a módulo contra a biblioteca `qrcode`.

A biblioteca não é dependência do projeto: quando não está instalada, os testes de
oráculo são pulados e ficam só os estruturais.
"""

from __future__ import annotations

import unittest

from dlb import qr

try:
    import qrcode
    from qrcode.constants import ERROR_CORRECT_L, ERROR_CORRECT_M
except ImportError:  # pragma: no cover - depende do ambiente
    qrcode = None

URI = (
    "nostrconnect://83f3b2ae6aa368e8275397b9c26cf550101d63ebaab900d19dd4a4429f5ad8f5"
    "?relay=ws%3A%2F%2F192.168.15.10%3A8765%2Fnostr-relay&secret=0123456789abcdef0123456789abcdef"
    "&perms=sign_event%3A22242&name=LinkBrain+Painel"
)
TEXTOS = ["a", "https://exemplo.org/", "x" * 100, URI, "ç✓ acentuação", "y" * 400]


def _referencia(texto: str, nivel: str, mascara: int) -> list[list[bool]]:
    q = qrcode.QRCode(
        error_correction={"L": ERROR_CORRECT_L, "M": ERROR_CORRECT_M}[nivel],
        border=0,
        mask_pattern=mascara,
    )
    q.add_data(texto.encode("utf-8"), optimize=0)
    q.make(fit=True)
    return [[bool(x) for x in linha] for linha in q.modules]


class TestEstrutura(unittest.TestCase):
    def test_tamanho_e_localizadores(self):
        m = qr.matriz(URI)
        n = len(m)
        self.assertEqual((n - 17) % 4, 0)
        for lin0, col0 in ((0, 0), (n - 7, 0), (0, n - 7)):
            self.assertTrue(all(m[lin0][col0 + c] for c in range(7)))
            self.assertTrue(m[lin0 + 3][col0 + 3])
            self.assertFalse(m[lin0 + 1][col0 + 1])

    def test_texto_grande_demais(self):
        with self.assertRaises(qr.QRErro):
            qr.matriz("z" * 2000)

    def test_svg_sem_style_inline(self):
        s = qr.svg(URI)
        self.assertTrue(s.startswith("<svg"))
        self.assertNotIn("style=", s)
        self.assertIn('fill="#000"', s)


@unittest.skipIf(qrcode is None, "biblioteca qrcode (oráculo) não instalada")
class TestOraculo(unittest.TestCase):
    def test_todas_as_mascaras_batem_com_a_referencia(self):
        for nivel in ("L", "M"):
            for texto in TEXTOS:
                for mascara in range(8):
                    with self.subTest(nivel=nivel, tamanho=len(texto), mascara=mascara):
                        self.assertEqual(
                            qr.matriz(texto, nivel, mascara), _referencia(texto, nivel, mascara)
                        )


if __name__ == "__main__":
    unittest.main()
