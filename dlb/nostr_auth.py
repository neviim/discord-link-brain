"""Autenticação Nostr (NIP-07 / NIP-55) em Python puro (stdlib apenas).

Implementa:
- Verificação criptográfica BIP-340 Schnorr sobre a curva secp256k1.
- Assinatura BIP-340 determinística para testes (sem dependências externas).
- Codificação e decodificação Bech32 (BIP-173 / NIP-19) para chaves `npub1...`.
- Cálculo de ID canônico de eventos NIP-01.
- Gerenciamento thread-safe de desafios efêmeros (kind 22242) com proteção contra replay.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import threading
import time
from typing import Any

# Parâmetros da curva secp256k1
P = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEFFFFFC2F
N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
Gx = 0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798
Gy = 0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8
G: tuple[int, int] = (Gx, Gy)

_BECH32_CHARSET = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"
_BECH32_CHARSET_MAP = {ch: idx for idx, ch in enumerate(_BECH32_CHARSET)}

_HEX64_RE = re.compile(r"[0-9a-fA-F]{64}")
_HEX128_RE = re.compile(r"[0-9a-fA-F]{128}")


# ---------------------------------------------------------------------------
# Aritmética secp256k1 e BIP-340 Schnorr
# ---------------------------------------------------------------------------

def _tagged_hash(tag: str, msg: bytes) -> bytes:
    tag_hash = hashlib.sha256(tag.encode("utf-8")).digest()
    return hashlib.sha256(tag_hash + tag_hash + msg).digest()


def _bytes_from_int(x: int) -> bytes:
    return x.to_bytes(32, "big")


def _int_from_bytes(b: bytes) -> int:
    return int.from_bytes(b, "big")


def _has_even_y(point: tuple[int, int]) -> bool:
    return (point[1] & 1) == 0


def _lift_x(x: int) -> tuple[int, int] | None:
    if x < 0 or x >= P:
        return None
    c = (pow(x, 3, P) + 7) % P
    y = pow(c, (P + 1) // 4, P)
    if (y * y) % P != c:
        return None
    return (x, y if (y & 1) == 0 else P - y)


def _jac_double(
    x1: int, y1: int, z1: int
) -> tuple[int, int, int] | None:
    if y1 == 0 or z1 == 0:
        return None
    y1_2 = (y1 * y1) % P
    s = (4 * x1 * y1_2) % P
    m = (3 * x1 * x1) % P
    x3 = (m * m - 2 * s) % P
    y1_4 = (y1_2 * y1_2) % P
    y3 = (m * (s - x3) - 8 * y1_4) % P
    z3 = (2 * y1 * z1) % P
    return (x3, y3, z3)


def _jac_add(
    p1: tuple[int, int, int] | None,
    p2: tuple[int, int, int] | None,
) -> tuple[int, int, int] | None:
    if p1 is None:
        return p2
    if p2 is None:
        return p1
    x1, y1, z1 = p1
    x2, y2, z2 = p2
    z1_2 = (z1 * z1) % P
    z2_2 = (z2 * z2) % P
    u1 = (x1 * z2_2) % P
    u2 = (x2 * z1_2) % P
    s1 = (y1 * z2 * z2_2) % P
    s2 = (y2 * z1 * z1_2) % P
    if u1 == u2:
        if s1 != s2:
            return None
        return _jac_double(x1, y1, z1)
    h = (u2 - u1) % P
    r = (s2 - s1) % P
    h2 = (h * h) % P
    h3 = (h * h2) % P
    u1_h2 = (u1 * h2) % P
    x3 = (r * r - h3 - 2 * u1_h2) % P
    y3 = (r * (u1_h2 - x3) - s1 * h3) % P
    z3 = (h * z1 * z2) % P
    return (x3, y3, z3)


def _jac_to_affine(
    pt: tuple[int, int, int] | None,
) -> tuple[int, int] | None:
    if pt is None:
        return None
    x, y, z = pt
    if z == 0:
        return None
    z_inv = pow(z, -1, P)
    z_inv2 = (z_inv * z_inv) % P
    z_inv3 = (z_inv2 * z_inv) % P
    return ((x * z_inv2) % P, (y * z_inv3) % P)


def _point_add(
    p1: tuple[int, int] | None,
    p2: tuple[int, int] | None,
) -> tuple[int, int] | None:
    if p1 is None:
        return p2
    if p2 is None:
        return p1
    x1, y1 = p1
    x2, y2 = p2
    if x1 == x2:
        if y1 != y2 or y1 == 0:
            return None
        lam = (3 * x1 * x1 * pow(2 * y1, -1, P)) % P
    else:
        lam = ((y2 - y1) * pow((x2 - x1) % P, -1, P)) % P
    x3 = (lam * lam - x1 - x2) % P
    y3 = (lam * (x1 - x3) - y1) % P
    return (x3, y3)


def _point_mul(
    k: int, point: tuple[int, int] | None
) -> tuple[int, int] | None:
    k %= N
    if k == 0 or point is None:
        return None
    addend: tuple[int, int, int] | None = (point[0], point[1], 1)
    result: tuple[int, int, int] | None = None
    while k:
        if k & 1:
            result = _jac_add(result, addend)
        if addend is not None:
            addend = _jac_double(*addend)
        k >>= 1
    return _jac_to_affine(result)


def verificar_schnorr(pubkey_hex: str, msg32: bytes, sig_hex: str) -> bool:
    """Verifica uma assinatura BIP-340 Schnorr sobre secp256k1."""
    if not isinstance(msg32, (bytes, bytearray)) or len(msg32) != 32:
        return False
    if not isinstance(pubkey_hex, str) or not _HEX64_RE.fullmatch(pubkey_hex):
        return False
    if not isinstance(sig_hex, str) or not _HEX128_RE.fullmatch(sig_hex):
        return False

    pk_bytes = bytes.fromhex(pubkey_hex)
    sig_bytes = bytes.fromhex(sig_hex)

    pt_p = _lift_x(_int_from_bytes(pk_bytes))
    if pt_p is None:
        return False

    r = _int_from_bytes(sig_bytes[:32])
    s = _int_from_bytes(sig_bytes[32:])
    if r >= P or s >= N:
        return False

    e = (
        _int_from_bytes(
            _tagged_hash("BIP0340/challenge", sig_bytes[:32] + pk_bytes + bytes(msg32))
        )
        % N
    )
    pt_r = _point_add(_point_mul(s, G), _point_mul((N - e) % N, pt_p))
    if pt_r is None or not _has_even_y(pt_r) or pt_r[0] != r:
        return False
    return True


def assinar_schnorr(privkey_int: int, msg32: bytes) -> tuple[str, str]:
    """Assinatura BIP-340 para uso real: `aux_rand` vem do CSPRNG.

    Usada pelo Nostr Connect (`nostr_connect.py`), em que o painel assina os
    próprios pedidos kind 24133 com uma chave efêmera.
    """
    return assinar_schnorr_teste(privkey_int, msg32, secrets.token_bytes(32))


def assinar_schnorr_teste(
    privkey_int: int,
    msg32: bytes,
    aux_rand: bytes = b"\x00" * 32,
) -> tuple[str, str]:
    """Assina `msg32` seguindo BIP-340 para uso em testes.

    Retorna `(pubkey_hex, sig_hex)` em minúsculas.
    """
    if not isinstance(privkey_int, int) or not (1 <= privkey_int < N):
        raise ValueError("Chave privada deve ser inteiro em [1, N - 1].")
    if not isinstance(msg32, (bytes, bytearray)) or len(msg32) != 32:
        raise ValueError("msg32 deve ter exatamente 32 bytes.")
    if not isinstance(aux_rand, (bytes, bytearray)) or len(aux_rand) != 32:
        raise ValueError("aux_rand deve ter exatamente 32 bytes.")

    pt_p = _point_mul(privkey_int, G)
    if pt_p is None:
        raise ValueError("Chave privada inválida.")

    d = privkey_int if _has_even_y(pt_p) else (N - privkey_int)
    p_bytes = _bytes_from_int(pt_p[0])

    aux_hash = _tagged_hash("BIP0340/aux", bytes(aux_rand))
    t = bytes(a ^ b for a, b in zip(_bytes_from_int(d), aux_hash))
    rand = _tagged_hash("BIP0340/nonce", t + p_bytes + bytes(msg32))
    k0 = _int_from_bytes(rand) % N
    if k0 == 0:
        raise ValueError("Nonce nulo gerado durante assinatura BIP-340.")

    pt_r = _point_mul(k0, G)
    if pt_r is None:
        raise ValueError("Ponto R inválido.")
    k = k0 if _has_even_y(pt_r) else (N - k0)
    r_bytes = _bytes_from_int(pt_r[0])

    e = (
        _int_from_bytes(
            _tagged_hash("BIP0340/challenge", r_bytes + p_bytes + bytes(msg32))
        )
        % N
    )
    s = (k + e * d) % N
    sig_bytes = r_bytes + _bytes_from_int(s)
    return (p_bytes.hex(), sig_bytes.hex())


# ---------------------------------------------------------------------------
# Bech32 (BIP-173 / NIP-19 `npub1...`)
# ---------------------------------------------------------------------------

def _bech32_polymod(values: list[int]) -> int:
    gen = (0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3)
    chk = 1
    for v in values:
        b = chk >> 25
        chk = ((chk & 0x1FFFFFF) << 5) ^ v
        for i in range(5):
            if (b >> i) & 1:
                chk ^= gen[i]
    return chk


def _bech32_hrp_expand(hrp: str) -> list[int]:
    return [ord(x) >> 5 for x in hrp] + [0] + [ord(x) & 31 for x in hrp]


def _bech32_verify_checksum(hrp: str, data: list[int]) -> bool:
    return _bech32_polymod(_bech32_hrp_expand(hrp) + data) == 1


def _bech32_create_checksum(hrp: str, data: list[int]) -> list[int]:
    values = _bech32_hrp_expand(hrp) + data
    polymod = _bech32_polymod(values + [0, 0, 0, 0, 0, 0]) ^ 1
    return [(polymod >> 5 * (5 - i)) & 31 for i in range(6)]


def _convertbits(
    data: bytes | list[int], frombits: int, tobits: int, pad: bool = True
) -> list[int]:
    acc = 0
    bits = 0
    ret: list[int] = []
    maxv = (1 << tobits) - 1
    max_acc = (1 << (frombits + tobits - 1)) - 1
    for value in data:
        if value < 0 or (value >> frombits):
            raise ValueError("Valor fora do intervalo na conversão de bits Bech32.")
        acc = ((acc << frombits) | value) & max_acc
        bits += frombits
        while bits >= tobits:
            bits -= tobits
            ret.append((acc >> bits) & maxv)
    if pad:
        if bits:
            ret.append((acc << (tobits - bits)) & maxv)
    elif bits >= frombits or ((acc << (tobits - bits)) & maxv):
        raise ValueError("Padding inválido na decodificação Bech32.")
    return ret


def _bech32_decode(bech: str) -> tuple[str, list[int]]:
    if any(ord(x) < 33 or ord(x) > 126 for x in bech):
        raise ValueError("Caracteres inválidos na string Bech32.")
    if bech.lower() != bech and bech.upper() != bech:
        raise ValueError("Bech32 não pode misturar maiúsculas e minúsculas.")
    bech = bech.lower()
    pos = bech.rfind("1")
    if pos < 1 or pos + 7 > len(bech):
        raise ValueError("Estrutura Bech32 inválida.")
    hrp = bech[:pos]
    data_part = bech[pos + 1 :]
    try:
        data = [_BECH32_CHARSET_MAP[c] for c in data_part]
    except KeyError as exc:
        raise ValueError(f"Caractere inválido em Bech32: {exc.args[0]!r}.") from None
    if not _bech32_verify_checksum(hrp, data):
        raise ValueError("Checksum Bech32 inválido.")
    return hrp, data[:-6]


def codificar_npub(pubkey_hex: str) -> str:
    """Converte uma chave pública hex de 64 caracteres em `npub1...` (NIP-19)."""
    limpo = (pubkey_hex or "").strip()
    if not _HEX64_RE.fullmatch(limpo):
        raise ValueError("pubkey_hex deve conter exatamente 64 caracteres hexadecimais.")
    raw = bytes.fromhex(limpo)
    data = _convertbits(raw, 8, 5, pad=True)
    combined = data + _bech32_create_checksum("npub", data)
    return "npub1" + "".join(_BECH32_CHARSET[d] for d in combined)


def decodificar_npub(valor: str) -> str:
    """Decodifica `npub1...` (Bech32) ou hex de 64 chars para hex minúsculo de 64 chars.

    Rejeita explicitamente `nsec1...` (chave privada) com orientação clara.
    """
    bruto = (valor or "").strip()
    if not bruto:
        raise ValueError("Chave pública Nostr vazia.")
    if bruto.lower().startswith("nsec1"):
        raise ValueError(
            "Chave privada (nsec) não permitida: use apenas a chave pública (npub1... ou hex de 64 caracteres)."
        )
    if _HEX64_RE.fullmatch(bruto):
        return bruto.lower()
    if bruto.lower().startswith("npub1"):
        hrp, data = _bech32_decode(bruto)
        if hrp != "npub":
            raise ValueError(f"Prefixo Bech32 esperado 'npub', recebido '{hrp}'.")
        raw = bytes(_convertbits(data, 5, 8, pad=False))
        if len(raw) != 32:
            raise ValueError(
                f"npub decodificado deve ter 32 bytes, recebido {len(raw)}."
            )
        return raw.hex()
    raise ValueError(
        f"Chave pública Nostr inválida: '{bruto}'. Informe npub1... ou hex de 64 caracteres."
    )


def normalizar_lista_npubs(bruto: str) -> tuple[str, ...]:
    """Separa por vírgula, ponto-e-vírgula ou espaço, decodifica e remove duplicatas preservando ordem."""
    texto = (bruto or "").strip()
    if not texto:
        return ()
    itens = [item for item in re.split(r"[,;\s]+", texto) if item]
    decodificados = [decodificar_npub(item) for item in itens]
    return tuple(dict.fromkeys(decodificados))


# ---------------------------------------------------------------------------
# NIP-01 e Gerenciador de Desafios (kind 22242)
# ---------------------------------------------------------------------------

def evento_id(evento: dict[str, Any]) -> str:
    """Calcula o ID canônico NIP-01 (SHA-256 hex) de um evento Nostr."""
    serializado = json.dumps(
        [
            0,
            evento["pubkey"],
            evento["created_at"],
            evento["kind"],
            evento["tags"],
            evento["content"],
        ],
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(serializado.encode("utf-8")).hexdigest()


class GerenciadorDesafios:
    """Gera e valida desafios efêmeros de login Nostr (kind 22242) com proteção contra replay."""

    def __init__(self, max_desafios: int = 256, janela_tempo_s: int = 300) -> None:
        self._lock = threading.Lock()
        self._desafios: dict[str, dict[str, Any]] = {}
        self._max_desafios = max(1, int(max_desafios))
        self._janela_tempo_s = max(1, int(janela_tempo_s))

    def _limpar_expirados_unlocked(self, agora: float) -> None:
        expirados = [
            nonce
            for nonce, dados in self._desafios.items()
            if dados["expira_em"] <= agora
        ]
        for nonce in expirados:
            self._desafios.pop(nonce, None)

    def criar(self, host: str, ttl_s: int = 300) -> dict[str, Any]:
        """Cria um novo desafio efêmero de login para `host`."""
        agora = time.time()
        ttl = max(1, int(ttl_s))
        expira_em = int(agora + ttl)
        nonce = secrets.token_hex(32)
        host_limpo = (host or "").strip()

        with self._lock:
            self._limpar_expirados_unlocked(agora)
            while len(self._desafios) >= self._max_desafios:
                mais_antigo = next(iter(self._desafios))
                self._desafios.pop(mais_antigo, None)
            self._desafios[nonce] = {
                "expira_em": agora + ttl,
                "host": host_limpo,
            }

        return {
            "challenge": nonce,
            "expira_em": expira_em,
            "ttl_s": ttl,
            "evento": {
                "kind": 22242,
                "created_at": int(agora),
                "tags": [
                    ["challenge", nonce],
                    ["domain", host_limpo],
                    ["action", "dlb-painel-login"],
                ],
                "content": f"Entrar no LinkBrain Painel ({host_limpo})",
            },
        }

    def validar_e_consumir(
        self,
        evento: dict[str, Any],
        pubkeys_autorizados: tuple[str, ...],
        host_esperado: str = "",
    ) -> tuple[bool, str, str]:
        """Valida um evento Nostr assinado (kind 22242) e consome o desafio se válido.

        Retorna `(ok, pubkey_hex_ou_vazio, motivo_pt)`.
        """
        # 1. Verifica se há pubkeys autorizados configurados
        if not pubkeys_autorizados:
            return (False, "", "Nenhum npub configurado em PAINEL_NOSTR_NPUBS.")

        # 2. Valida estrutura do evento
        if not isinstance(evento, dict):
            return (False, "", "Evento Nostr inválido: objeto esperado.")

        kind = evento.get("kind")
        if not isinstance(kind, int) or isinstance(kind, bool) or kind != 22242:
            return (False, "", "Evento Nostr inválido: kind deve ser 22242.")

        pubkey = evento.get("pubkey")
        if not isinstance(pubkey, str) or not _HEX64_RE.fullmatch(pubkey):
            return (False, "", "Evento Nostr inválido: pubkey deve ter 64 caracteres hex.")

        ev_id = evento.get("id")
        if not isinstance(ev_id, str) or not _HEX64_RE.fullmatch(ev_id):
            return (False, "", "Evento Nostr inválido: id deve ter 64 caracteres hex.")

        sig = evento.get("sig")
        if not isinstance(sig, str) or not _HEX128_RE.fullmatch(sig):
            return (False, "", "Evento Nostr inválido: sig deve ter 128 caracteres hex.")

        created_at = evento.get("created_at")
        if not isinstance(created_at, int) or isinstance(created_at, bool):
            return (False, "", "Evento Nostr inválido: created_at deve ser inteiro.")

        tags = evento.get("tags")
        if not isinstance(tags, list) or not all(
            isinstance(t, list) and all(isinstance(x, str) for x in t) for t in tags
        ):
            return (False, "", "Evento Nostr inválido: tags deve ser lista de listas de strings.")

        content = evento.get("content")
        if not isinstance(content, str):
            return (False, "", "Evento Nostr inválido: content deve ser texto.")

        # 3. Janela temporal
        agora = time.time()
        if abs(agora - created_at) > self._janela_tempo_s:
            return (False, "", "Evento Nostr fora da janela temporal permitida.")

        # 4. Extrai challenge e verifica existência/expiração/host
        nonce: str | None = None
        domain_tag: str | None = None
        for tag in tags:
            if len(tag) >= 2:
                if tag[0] == "challenge" and nonce is None:
                    nonce = tag[1]
                elif tag[0] == "domain" and domain_tag is None:
                    domain_tag = tag[1]

        if not nonce:
            return (False, "", "Evento Nostr sem tag challenge.")

        with self._lock:
            reg = self._desafios.get(nonce)
            if reg is None:
                return (False, "", "Desafio Nostr inválido, já usado ou expirado.")
            if reg["expira_em"] <= agora:
                self._desafios.pop(nonce, None)
                return (False, "", "Desafio Nostr expirado.")
            host_salvo = reg["host"]

        host_esp = (host_esperado or "").strip()
        if host_esp:
            if host_salvo and host_salvo.lower() != host_esp.lower():
                return (False, "", "Domínio do desafio Nostr não corresponde ao host esperado.")
            if domain_tag is not None and domain_tag.strip().lower() != host_esp.lower():
                return (False, "", "Tag domain do evento Nostr não corresponde ao host esperado.")

        # 5. Verifica ID canônico NIP-01
        id_calculado = evento_id(evento)
        if not hmac.compare_digest(id_calculado, ev_id.lower()):
            return (False, "", "ID do evento Nostr não confere com o conteúdo.")

        # 6. Verifica assinatura BIP-340 Schnorr
        if not verificar_schnorr(pubkey, bytes.fromhex(id_calculado), sig):
            return (False, "", "Assinatura Schnorr (BIP-340) inválida.")

        # 7. Verifica autorização da chave pública
        pubkey_l = pubkey.lower()
        if not any(hmac.compare_digest(pubkey_l, p.lower()) for p in pubkeys_autorizados):
            return (False, "", "Chave pública Nostr não autorizada.")

        # 8. Consome o desafio atomicamente para impedir replay
        with self._lock:
            consumido = self._desafios.pop(nonce, None)
            if consumido is None or consumido["expira_em"] <= time.time():
                return (False, "", "Desafio Nostr inválido, já usado ou expirado.")

        return (True, pubkey_l, "Autenticado via Nostr.")
