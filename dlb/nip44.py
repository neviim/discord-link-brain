"""NIP-44 v2 (cifra de payload Nostr) em Python puro, stdlib apenas.

É a cifra que o Nostr Connect (NIP-46) usa entre o painel e o Amber. O resto do
projeto já evita dependência criptográfica externa (`nostr_auth.py` faz BIP-340 à
mão), e aqui vale o mesmo: são quatro primitivas pequenas — ECDH secp256k1,
HKDF-SHA256, ChaCha20 (RFC 8439) e HMAC-SHA256 — e o conjunto é conferido contra
os vetores oficiais de `paulmillr/nip44` em `tests/test_nip44.py`.

Desempenho não importa: as mensagens do login têm centenas de bytes, e o ChaCha20
em Python puro cifra isso em microssegundos.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct

from . import nostr_auth

VERSAO = 2
MIN_PLAINTEXT = 1
MAX_PLAINTEXT = 0xFFFFFFFF
LIMIAR_PREFIXO_ESTENDIDO = 65536


class Nip44Erro(ValueError):
    """Payload inválido, versão desconhecida ou MAC que não confere."""


# --------------------------------------------------------------------- ChaCha20


def _rotl32(v: int, c: int) -> int:
    return ((v << c) & 0xFFFFFFFF) | (v >> (32 - c))


def _quarter(s: list[int], a: int, b: int, c: int, d: int) -> None:
    s[a] = (s[a] + s[b]) & 0xFFFFFFFF
    s[d] = _rotl32(s[d] ^ s[a], 16)
    s[c] = (s[c] + s[d]) & 0xFFFFFFFF
    s[b] = _rotl32(s[b] ^ s[c], 12)
    s[a] = (s[a] + s[b]) & 0xFFFFFFFF
    s[d] = _rotl32(s[d] ^ s[a], 8)
    s[c] = (s[c] + s[d]) & 0xFFFFFFFF
    s[b] = _rotl32(s[b] ^ s[c], 7)


def _bloco_chacha(chave: bytes, contador: int, nonce: bytes) -> bytes:
    estado = [0x61707865, 0x3320646E, 0x79622D32, 0x6B206574]
    estado += list(struct.unpack("<8L", chave))
    estado += [contador & 0xFFFFFFFF]
    estado += list(struct.unpack("<3L", nonce))
    trabalho = estado[:]
    for _ in range(10):
        _quarter(trabalho, 0, 4, 8, 12)
        _quarter(trabalho, 1, 5, 9, 13)
        _quarter(trabalho, 2, 6, 10, 14)
        _quarter(trabalho, 3, 7, 11, 15)
        _quarter(trabalho, 0, 5, 10, 15)
        _quarter(trabalho, 1, 6, 11, 12)
        _quarter(trabalho, 2, 7, 8, 13)
        _quarter(trabalho, 3, 4, 9, 14)
    return struct.pack("<16L", *((trabalho[i] + estado[i]) & 0xFFFFFFFF for i in range(16)))


def chacha20(chave: bytes, nonce: bytes, dados: bytes, contador: int = 0) -> bytes:
    """ChaCha20 da RFC 8439 (chave 32 bytes, nonce 12 bytes). Cifra = decifra."""
    if len(chave) != 32 or len(nonce) != 12:
        raise Nip44Erro("ChaCha20 exige chave de 32 bytes e nonce de 12 bytes.")
    saida = bytearray(len(dados))
    for desloc in range(0, len(dados), 64):
        fluxo = _bloco_chacha(chave, contador + desloc // 64, nonce)
        pedaco = dados[desloc : desloc + 64]
        for i, byte in enumerate(pedaco):
            saida[desloc + i] = byte ^ fluxo[i]
    return bytes(saida)


# ------------------------------------------------------------------------- HKDF


def hkdf_extract(ikm: bytes, salt: bytes) -> bytes:
    return hmac.new(salt, ikm, hashlib.sha256).digest()


def hkdf_expand(prk: bytes, info: bytes, tamanho: int) -> bytes:
    saida, bloco, i = b"", b"", 1
    while len(saida) < tamanho:
        bloco = hmac.new(prk, bloco + info + bytes([i]), hashlib.sha256).digest()
        saida += bloco
        i += 1
    return saida[:tamanho]


# ------------------------------------------------------------------ chaves NIP-44


def chave_publica(priv: int) -> str:
    """Chave pública x-only (hex) de uma privada secp256k1."""
    if not isinstance(priv, int) or not (1 <= priv < nostr_auth.N):
        raise Nip44Erro("Chave privada fora do intervalo [1, N-1].")
    ponto = nostr_auth._point_mul(priv, nostr_auth.G)
    assert ponto is not None
    return ponto[0].to_bytes(32, "big").hex()


def gerar_privada() -> int:
    while True:
        k = int.from_bytes(secrets.token_bytes(32), "big")
        if 1 <= k < nostr_auth.N:
            return k


def chave_conversa(priv: int, pub_hex: str) -> bytes:
    """`conversation_key` = HKDF-extract(salt='nip44-v2', IKM = x de priv·Pub)."""
    if not isinstance(priv, int) or not (1 <= priv < nostr_auth.N):
        raise Nip44Erro("Chave privada fora do intervalo [1, N-1].")
    if not isinstance(pub_hex, str) or len(pub_hex) != 64:
        raise Nip44Erro("Chave pública deve ter 64 caracteres hex.")
    try:
        x = int(pub_hex, 16)
    except ValueError:
        raise Nip44Erro("Chave pública não é hex.") from None
    ponto = nostr_auth._lift_x(x)
    if ponto is None:
        raise Nip44Erro("Chave pública não é ponto válido da curva.")
    compartilhado = nostr_auth._point_mul(priv, ponto)
    if compartilhado is None:
        raise Nip44Erro("ECDH resultou no ponto no infinito.")
    return hkdf_extract(compartilhado[0].to_bytes(32, "big"), b"nip44-v2")


def chaves_mensagem(conversa: bytes, nonce: bytes) -> tuple[bytes, bytes, bytes]:
    if len(conversa) != 32:
        raise Nip44Erro("conversation_key deve ter 32 bytes.")
    if len(nonce) != 32:
        raise Nip44Erro("nonce deve ter 32 bytes.")
    k = hkdf_expand(conversa, nonce, 76)
    return k[0:32], k[32:44], k[44:76]


# ---------------------------------------------------------------------- padding


def tamanho_com_padding(n: int) -> int:
    if n <= 32:
        return 32
    proxima = 1 << ((n - 1).bit_length())
    bloco = 32 if proxima <= 256 else proxima // 8
    return bloco * ((n - 1) // bloco + 1)


def _pad(texto: str) -> bytes:
    bruto = texto.encode("utf-8")
    n = len(bruto)
    if n < MIN_PLAINTEXT or n > MAX_PLAINTEXT:
        raise Nip44Erro("Tamanho de texto inválido para NIP-44.")
    prefixo = b"\x00\x00" + struct.pack(">I", n) if n >= LIMIAR_PREFIXO_ESTENDIDO else struct.pack(">H", n)
    return prefixo + bruto + b"\x00" * (tamanho_com_padding(n) - n)


def _unpad(preenchido: bytes) -> str:
    if len(preenchido) < 2:
        raise Nip44Erro("Padding inválido.")
    n = struct.unpack(">H", preenchido[:2])[0]
    inicio = 2
    if n == 0:
        if len(preenchido) < 6:
            raise Nip44Erro("Padding inválido.")
        n = struct.unpack(">I", preenchido[2:6])[0]
        inicio = 6
        if n < LIMIAR_PREFIXO_ESTENDIDO:
            raise Nip44Erro("Prefixo estendido usado para texto curto.")
    texto = preenchido[inicio : inicio + n]
    if n < MIN_PLAINTEXT or len(texto) != n or len(preenchido) != inicio + tamanho_com_padding(n):
        raise Nip44Erro("Padding inválido.")
    try:
        return texto.decode("utf-8")
    except UnicodeDecodeError:
        raise Nip44Erro("Texto decifrado não é UTF-8.") from None


# --------------------------------------------------------------- cifrar/decifrar


def cifrar(texto: str, conversa: bytes, nonce: bytes | None = None) -> str:
    """Cifra `texto` com a conversation key. `nonce` só é passado por teste."""
    nonce = secrets.token_bytes(32) if nonce is None else nonce
    k_chacha, n_chacha, k_hmac = chaves_mensagem(conversa, nonce)
    cifrado = chacha20(k_chacha, n_chacha, _pad(texto))
    mac = hmac.new(k_hmac, nonce + cifrado, hashlib.sha256).digest()
    return base64.b64encode(bytes([VERSAO]) + nonce + cifrado + mac).decode("ascii")


def decifrar(payload: str, conversa: bytes, max_payload: int = 1 << 20) -> str:
    """Decifra um payload NIP-44 v2. Recusa versão desconhecida e MAC errado.

    `max_payload` limita o tamanho **antes** do base64 (a especificação pede
    esse teto para não abrir DoS no decodificador).
    """
    if not isinstance(payload, str) or not payload:
        raise Nip44Erro("Payload vazio.")
    if payload[0] == "#":
        raise Nip44Erro("Versão de cifra NIP-44 não suportada.")
    if len(payload) < 132 or len(payload) > max_payload:
        raise Nip44Erro("Tamanho de payload inválido.")
    try:
        dados = base64.b64decode(payload, validate=True)
    except (ValueError, base64.binascii.Error):
        raise Nip44Erro("Base64 inválido.") from None
    if len(dados) < 99:
        raise Nip44Erro("Payload decodificado curto demais.")
    if dados[0] != VERSAO:
        raise Nip44Erro(f"Versão de cifra NIP-44 desconhecida: {dados[0]}.")
    nonce, cifrado, mac = dados[1:33], dados[33:-32], dados[-32:]
    k_chacha, n_chacha, k_hmac = chaves_mensagem(conversa, nonce)
    esperado = hmac.new(k_hmac, nonce + cifrado, hashlib.sha256).digest()
    if not hmac.compare_digest(esperado, mac):
        raise Nip44Erro("MAC inválido.")
    return _unpad(chacha20(k_chacha, n_chacha, cifrado))
