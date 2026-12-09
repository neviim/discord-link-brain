"""Gerador de QR Code (ISO/IEC 18004) em Python puro, saída em SVG.

Existe para a tela de login mostrar o `nostrconnect://` sem trazer dependência
nova (o projeto roda sem pip além de `requests`/`PyYAML`) e sem CDN (a CSP do
painel proíbe recurso externo). Escopo deliberadamente estreito:

- só modo **byte** (a URI é ASCII; não vale a pena o modo alfanumérico);
- só níveis de correção **L** e **M**, versões 1 a 20 (até ~660 bytes em M —
  a URI do Nostr Connect tem ~220);
- máscara escolhida pela penalidade padrão, ou forçada (os testes forçam para
  comparar módulo a módulo com a biblioteca de referência `qrcode`).

As tabelas de blocos e de alinhamento vêm da norma (conferidas contra a
biblioteca `qrcode`, que os testes usam como oráculo quando está instalada).
"""

from __future__ import annotations

# (blocos, total, dados)… por versão, níveis L e M.
_BLOCOS = {
    "L": [
        (1, 26, 19), (1, 44, 34), (1, 70, 55), (1, 100, 80), (1, 134, 108),
        (2, 86, 68), (2, 98, 78), (2, 121, 97), (2, 146, 116), (2, 86, 68, 2, 87, 69),
        (4, 101, 81), (2, 116, 92, 2, 117, 93), (4, 133, 107), (3, 145, 115, 1, 146, 116),
        (5, 109, 87, 1, 110, 88), (5, 122, 98, 1, 123, 99), (1, 135, 107, 5, 136, 108),
        (5, 150, 120, 1, 151, 121), (3, 141, 113, 4, 142, 114), (3, 135, 107, 5, 136, 108),
    ],
    "M": [
        (1, 26, 16), (1, 44, 28), (1, 70, 44), (2, 50, 32), (2, 67, 43),
        (4, 43, 27), (4, 49, 31), (2, 60, 38, 2, 61, 39), (3, 58, 36, 2, 59, 37),
        (4, 69, 43, 1, 70, 44), (1, 80, 50, 4, 81, 51), (6, 58, 36, 2, 59, 37),
        (8, 59, 37, 1, 60, 38), (4, 64, 40, 5, 65, 41), (5, 65, 41, 5, 66, 42),
        (7, 73, 45, 3, 74, 46), (10, 74, 46, 1, 75, 47), (9, 69, 43, 4, 70, 44),
        (3, 70, 44, 11, 71, 45), (3, 67, 41, 13, 68, 42),
    ],
}

_ALINHAMENTO = [
    [], [6, 18], [6, 22], [6, 26], [6, 30], [6, 34], [6, 22, 38], [6, 24, 42],
    [6, 26, 46], [6, 28, 50], [6, 30, 54], [6, 32, 58], [6, 34, 62], [6, 26, 46, 66],
    [6, 26, 48, 70], [6, 26, 50, 74], [6, 30, 54, 78], [6, 30, 56, 82],
    [6, 30, 58, 86], [6, 34, 62, 90],
]

# Indicador de nível no format info (norma: L=01, M=00).
_NIVEL_BITS = {"L": 1, "M": 0}
VERSAO_MAX = 20


class QRErro(ValueError):
    pass


# ------------------------------------------------------------------ GF(256) / RS

_EXP = [0] * 512
_LOG = [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i] = _x
    _LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _EXP[_LOG[a] + _LOG[b]]


def _gerador(grau: int) -> list[int]:
    g = [1]
    for i in range(grau):
        novo = [0] * (len(g) + 1)
        for j, coef in enumerate(g):
            novo[j] ^= coef
            novo[j + 1] ^= _gf_mul(coef, _EXP[i])
        g = novo
    return g


def _correcao(dados: list[int], n_ec: int) -> list[int]:
    gen = _gerador(n_ec)
    resto = list(dados) + [0] * n_ec
    for i in range(len(dados)):
        coef = resto[i]
        if coef:
            for j in range(1, len(gen)):
                resto[i + j] ^= _gf_mul(gen[j], coef)
    return resto[len(dados):]


# ---------------------------------------------------------------- codificação


def _blocos(versao: int, nivel: str) -> list[tuple[int, int]]:
    t = _BLOCOS[nivel][versao - 1]
    saida = []
    for i in range(0, len(t), 3):
        saida += [(t[i + 1], t[i + 2])] * t[i]
    return saida


def _capacidade(versao: int, nivel: str) -> int:
    return sum(d for _, d in _blocos(versao, nivel))


def _bits_contagem(versao: int) -> int:
    return 8 if versao <= 9 else 16


def _escolher_versao(n_bytes: int, nivel: str) -> int:
    for v in range(1, VERSAO_MAX + 1):
        if 4 + _bits_contagem(v) + 8 * n_bytes <= 8 * _capacidade(v, nivel):
            return v
    raise QRErro(f"texto grande demais para QR versão {VERSAO_MAX} nível {nivel}.")


def _codewords(dados: bytes, versao: int, nivel: str) -> list[int]:
    bits: list[int] = []

    def por(valor: int, n: int) -> None:
        bits.extend((valor >> (n - 1 - i)) & 1 for i in range(n))

    por(0b0100, 4)
    por(len(dados), _bits_contagem(versao))
    for b in dados:
        por(b, 8)
    limite = 8 * _capacidade(versao, nivel)
    bits.extend([0] * min(4, limite - len(bits)))
    if len(bits) % 8:
        bits.extend([0] * (8 - len(bits) % 8))
    palavras = [int("".join(map(str, bits[i : i + 8])), 2) for i in range(0, len(bits), 8)]
    enchimento = (0xEC, 0x11)
    i = 0
    while len(palavras) < limite // 8:
        palavras.append(enchimento[i % 2])
        i += 1

    blocos_dados, blocos_ec, pos = [], [], 0
    for total, n_dados in _blocos(versao, nivel):
        bloco = palavras[pos : pos + n_dados]
        pos += n_dados
        blocos_dados.append(bloco)
        blocos_ec.append(_correcao(bloco, total - n_dados))

    saida = []
    for i in range(max(len(b) for b in blocos_dados)):
        saida += [b[i] for b in blocos_dados if i < len(b)]
    for i in range(max(len(b) for b in blocos_ec)):
        saida += [b[i] for b in blocos_ec if i < len(b)]
    return saida


# ------------------------------------------------------------------- matriz


def _bch(dados: int, gerador: int, grau_total: int) -> int:
    grau_gen = gerador.bit_length() - 1
    resto = dados << grau_gen
    while resto.bit_length() - 1 >= grau_gen:
        resto ^= gerador << (resto.bit_length() - 1 - grau_gen)
    return (dados << grau_gen) | resto


def _bits_formato(nivel: str, mascara: int) -> int:
    return _bch((_NIVEL_BITS[nivel] << 3) | mascara, 0x537, 15) ^ 0x5412


def _bits_versao(versao: int) -> int:
    return _bch(versao, 0x1F25, 18)


_MASCARAS = [
    lambda i, j: (i + j) % 2 == 0,
    lambda i, j: i % 2 == 0,
    lambda i, j: j % 3 == 0,
    lambda i, j: (i + j) % 3 == 0,
    lambda i, j: (i // 2 + j // 3) % 2 == 0,
    lambda i, j: (i * j) % 2 + (i * j) % 3 == 0,
    lambda i, j: ((i * j) % 2 + (i * j) % 3) % 2 == 0,
    lambda i, j: ((i * j) % 3 + (i + j) % 2) % 2 == 0,
]


def _montar(versao: int, nivel: str, palavras: list[int], mascara: int) -> list[list[bool]]:
    n = 4 * versao + 17
    m: list[list[bool | None]] = [[None] * n for _ in range(n)]

    for lin0, col0 in ((0, 0), (n - 7, 0), (0, n - 7)):
        for r in range(-1, 8):
            if not 0 <= lin0 + r < n:
                continue
            for c in range(-1, 8):
                if not 0 <= col0 + c < n:
                    continue
                m[lin0 + r][col0 + c] = (
                    (0 <= r <= 6 and c in (0, 6))
                    or (0 <= c <= 6 and r in (0, 6))
                    or (2 <= r <= 4 and 2 <= c <= 4)
                )

    pos = _ALINHAMENTO[versao - 1]
    for lin in pos:
        for col in pos:
            if m[lin][col] is not None:
                continue
            for r in range(-2, 3):
                for c in range(-2, 3):
                    m[lin + r][col + c] = r in (-2, 2) or c in (-2, 2) or (r == 0 and c == 0)

    for i in range(8, n - 8):
        if m[i][6] is None:
            m[i][6] = i % 2 == 0
        if m[6][i] is None:
            m[6][i] = i % 2 == 0

    fmt = _bits_formato(nivel, mascara)
    for i in range(15):
        bit = bool((fmt >> i) & 1)
        if i < 6:
            m[i][8] = bit
        elif i < 8:
            m[i + 1][8] = bit
        else:
            m[n - 15 + i][8] = bit
        if i < 8:
            m[8][n - i - 1] = bit
        elif i < 9:
            m[8][15 - i] = bit
        else:
            m[8][15 - i - 1] = bit
    m[n - 8][8] = True   # módulo escuro fixo

    if versao >= 7:
        ver = _bits_versao(versao)
        for i in range(18):
            bit = bool((ver >> i) & 1)
            m[i // 3][i % 3 + n - 11] = bit
            m[i % 3 + n - 11][i // 3] = bit

    func = _MASCARAS[mascara]
    inc, lin, bit_i, byte_i = -1, n - 1, 7, 0
    for col in range(n - 1, 0, -2):
        if col <= 6:
            col -= 1
        while True:
            for c in (col, col - 1):
                if m[lin][c] is None:
                    escuro = byte_i < len(palavras) and bool((palavras[byte_i] >> bit_i) & 1)
                    if func(lin, c):
                        escuro = not escuro
                    m[lin][c] = escuro
                    bit_i -= 1
                    if bit_i == -1:
                        byte_i += 1
                        bit_i = 7
            lin += inc
            if lin < 0 or lin >= n:
                lin -= inc
                inc = -inc
                break
    return [[bool(x) for x in linha] for linha in m]


def _penalidade(m: list[list[bool]]) -> int:
    n = len(m)
    pontos = 0
    # Regra 1: sequências de 5+ módulos iguais em linha/coluna.
    for linhas in (m, [list(c) for c in zip(*m)]):
        for linha in linhas:
            run, ant = 0, None
            for v in linha:
                if v == ant:
                    run += 1
                else:
                    if run >= 5:
                        pontos += 3 + run - 5
                    run, ant = 1, v
            if run >= 5:
                pontos += 3 + run - 5
    # Regra 2: blocos 2x2 da mesma cor.
    for i in range(n - 1):
        for j in range(n - 1):
            if m[i][j] == m[i + 1][j] == m[i][j + 1] == m[i + 1][j + 1]:
                pontos += 3
    # Regra 3: padrão parecido com localizador.
    padroes = ([1, 0, 1, 1, 1, 0, 1, 0, 0, 0, 0], [0, 0, 0, 0, 1, 0, 1, 1, 1, 0, 1])
    for linhas in (m, [list(c) for c in zip(*m)]):
        for linha in linhas:
            bits = [int(v) for v in linha]
            for j in range(n - 10):
                if bits[j : j + 11] in padroes:
                    pontos += 40
    # Regra 4: proporção de escuros.
    escuros = sum(sum(linha) for linha in m)
    pontos += abs(escuros * 20 - n * n * 10) // (n * n) * 10
    return pontos


def matriz(texto: str | bytes, nivel: str = "M", mascara: int | None = None) -> list[list[bool]]:
    """Matriz de módulos (True = escuro), sem a zona de silêncio."""
    if nivel not in _BLOCOS:
        raise QRErro("nível de correção deve ser 'L' ou 'M'.")
    dados = texto.encode("utf-8") if isinstance(texto, str) else bytes(texto)
    versao = _escolher_versao(len(dados), nivel)
    palavras = _codewords(dados, versao, nivel)
    if mascara is not None:
        return _montar(versao, nivel, palavras, mascara)
    candidatas = [_montar(versao, nivel, palavras, k) for k in range(8)]
    return min(candidatas, key=_penalidade)


def svg(texto: str | bytes, nivel: str = "M", borda: int = 4) -> str:
    """QR em SVG mínimo: fundo branco e um único `<path>` com os módulos escuros.

    Sem atributo `style` (a CSP do painel recusa estilo inline) — só atributos de
    apresentação, que a CSP não alcança.
    """
    m = matriz(texto, nivel)
    n = len(m)
    lado = n + 2 * borda
    partes = []
    for i, linha in enumerate(m):
        j = 0
        while j < n:
            if linha[j]:
                k = j
                while k < n and linha[k]:
                    k += 1
                partes.append(f"M{j + borda} {i + borda}h{k - j}v1h-{k - j}z")
                j = k
            else:
                j += 1
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {lado} {lado}" '
        f'shape-rendering="crispEdges"><rect width="{lado}" height="{lado}" fill="#fff"/>'
        f'<path fill="#000" d="{"".join(partes)}"/></svg>'
    )
