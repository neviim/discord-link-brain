"""WebSocket mínimo (RFC 6455, lado servidor) sobre o socket do `http.server`.

Só o que o relay embutido do Nostr Connect precisa: handshake, quadros de texto
(com fragmentação), ping/pong e close. Sem extensões (nada de
`permessage-deflate`), sem subprotocolo, quadro binário recusado.

Limites explícitos porque a rota é pública (o Amber não tem sessão do painel):
tamanho máximo de mensagem e leitura com timeout, cobrado pelo chamador.
"""

from __future__ import annotations

import base64
import hashlib
import struct
import threading

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
MAX_MENSAGEM = 64 * 1024

OP_CONT, OP_TEXTO, OP_BINARIO, OP_CLOSE, OP_PING, OP_PONG = 0x0, 0x1, 0x2, 0x8, 0x9, 0xA


class WSFechado(Exception):
    """O cliente fechou, mandou algo fora do protocolo, ou estourou um limite."""

    def __init__(self, codigo: int = 1000, motivo: str = "") -> None:
        super().__init__(motivo or f"websocket fechado ({codigo})")
        self.codigo = codigo
        self.motivo = motivo


def chave_aceite(chave_cliente: str) -> str:
    return base64.b64encode(hashlib.sha1((chave_cliente + GUID).encode("ascii")).digest()).decode()


def pedido_valido(headers) -> str | None:
    """Devolve a `Sec-WebSocket-Key` se o pedido é um upgrade válido, senão `None`."""
    upgrade = (headers.get("Upgrade") or "").lower()
    conexao = (headers.get("Connection") or "").lower()
    versao = (headers.get("Sec-WebSocket-Version") or "").strip()
    chave = (headers.get("Sec-WebSocket-Key") or "").strip()
    if upgrade != "websocket" or "upgrade" not in conexao or versao != "13" or not chave:
        return None
    try:
        if len(base64.b64decode(chave, validate=True)) != 16:
            return None
    except ValueError:
        return None
    return chave


class ConexaoWS:
    """Um cliente conectado. `ler_mensagem` numa thread; `enviar_texto` de qualquer uma."""

    def __init__(self, rfile, wfile, max_mensagem: int = MAX_MENSAGEM) -> None:
        self._r = rfile
        self._w = wfile
        self._max = max_mensagem
        self._trava_envio = threading.Lock()
        self.fechada = False

    def _ler_exato(self, n: int) -> bytes:
        dados = self._r.read(n)
        if dados is None or len(dados) != n:
            raise WSFechado(1006, "conexão interrompida")
        return dados

    def _ler_quadro(self) -> tuple[bool, int, bytes]:
        b0, b1 = self._ler_exato(2)
        fin, opcode = bool(b0 & 0x80), b0 & 0x0F
        if b0 & 0x70:
            raise WSFechado(1002, "bits reservados ligados")
        if not b1 & 0x80:
            raise WSFechado(1002, "quadro do cliente sem máscara")
        tamanho = b1 & 0x7F
        if tamanho == 126:
            tamanho = struct.unpack(">H", self._ler_exato(2))[0]
        elif tamanho == 127:
            tamanho = struct.unpack(">Q", self._ler_exato(8))[0]
        if opcode >= 0x8 and (tamanho > 125 or not fin):
            raise WSFechado(1002, "quadro de controle inválido")
        if tamanho > self._max:
            raise WSFechado(1009, "mensagem grande demais")
        mascara = self._ler_exato(4)
        bruto = self._ler_exato(tamanho)
        dados = bytes(b ^ mascara[i % 4] for i, b in enumerate(bruto))
        return fin, opcode, dados

    def ler_mensagem(self) -> str:
        """Próxima mensagem de texto. Responde ping sozinho; levanta `WSFechado` no close."""
        partes: list[bytes] = []
        total = 0
        em_fragmento = False
        while True:
            fin, opcode, dados = self._ler_quadro()
            if opcode == OP_PING:
                self._enviar(OP_PONG, dados)
                continue
            if opcode == OP_PONG:
                continue
            if opcode == OP_CLOSE:
                codigo = struct.unpack(">H", dados[:2])[0] if len(dados) >= 2 else 1000
                self.fechar(codigo)
                raise WSFechado(codigo, "cliente fechou")
            if opcode == OP_BINARIO:
                self.fechar(1003)
                raise WSFechado(1003, "quadro binário não suportado")
            if opcode == OP_TEXTO:
                if em_fragmento:
                    raise WSFechado(1002, "texto novo no meio de fragmentação")
                em_fragmento = True
            elif opcode == OP_CONT:
                if not em_fragmento:
                    raise WSFechado(1002, "continuação sem início")
            else:
                raise WSFechado(1002, f"opcode desconhecido {opcode}")
            total += len(dados)
            if total > self._max:
                raise WSFechado(1009, "mensagem grande demais")
            partes.append(dados)
            if fin:
                try:
                    return b"".join(partes).decode("utf-8")
                except UnicodeDecodeError:
                    raise WSFechado(1007, "texto não é UTF-8") from None

    def _enviar(self, opcode: int, dados: bytes) -> None:
        cab = bytes([0x80 | opcode])
        n = len(dados)
        if n < 126:
            cab += bytes([n])
        elif n < 65536:
            cab += bytes([126]) + struct.pack(">H", n)
        else:
            cab += bytes([127]) + struct.pack(">Q", n)
        with self._trava_envio:
            if self.fechada and opcode != OP_CLOSE:
                return
            self._w.write(cab + dados)
            self._w.flush()

    def enviar_texto(self, texto: str) -> None:
        try:
            self._enviar(OP_TEXTO, texto.encode("utf-8"))
        except OSError:
            self.fechada = True

    def ping(self) -> None:
        self._enviar(OP_PING, b"")

    def fechar(self, codigo: int = 1000) -> None:
        if self.fechada:
            return
        try:
            self._enviar(OP_CLOSE, struct.pack(">H", codigo))
        except OSError:
            pass
        self.fechada = True
