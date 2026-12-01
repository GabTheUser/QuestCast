"""Video framing shared by both sources (scrcpy server over USB, QuestCast headset app over Wi-Fi).

Stream layout: u32 codec id, then 12-byte headers, each either
  * a session packet: MSB set, then u32 width, u32 height (new video size)
  * a media packet: u64 (pts | flags), u32 size, followed by `size` bytes of Annex-B data
"""
from __future__ import annotations

import socket
import struct
from dataclasses import dataclass
from typing import Callable

from .i18n import tr

CODEC_IDS = {0x68323634: "h264", 0x68323635: "h265", 0x00617631: "av1"}
FLAG_SESSION = 1 << 63
FLAG_CONFIG = 1 << 62
FLAG_KEY = 1 << 61
PTS_MASK = FLAG_KEY - 1


class StreamError(Exception):
    """A problem worth showing to the user (bad code, headset refused, ...).
    fatal=True means retrying can't help (e.g. wrong code), so the worker stops."""

    def __init__(self, message: str, fatal: bool = False):
        super().__init__(message)
        self.fatal = fatal


@dataclass
class Packet:
    data: bytes          # Annex-B; config (SPS/PPS) prepended when it just arrived
    raw: bytes           # the packet as sent, without merged config
    pts: int
    key: bool


def recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray(n)
    view = memoryview(buf)
    got = 0
    while got < n:
        k = sock.recv_into(view[got:])
        if k == 0:
            raise EOFError("connection closed")
        got += k
    return bytes(buf)


def recv_line(sock: socket.socket, limit: int = 65536) -> str:
    out = bytearray()
    while not out.endswith(b"\n"):
        b = sock.recv(1)
        if not b:
            raise EOFError("connection closed")
        out += b
        if len(out) > limit:
            raise StreamError("reply too long")
    return out.decode("utf-8").strip()


class FramedReader:
    """Parses the framed stream; remembers codec, size and the last config packet."""

    def __init__(self, sock: socket.socket):
        self.sock = sock
        self.codec = "h264"
        self.size = (0, 0)
        self.config = b""

    def read_codec(self) -> str:
        codec_id = struct.unpack(">I", recv_exact(self.sock, 4))[0]
        if codec_id in (0, 1):
            raise StreamError(tr("The headset refused to start video capture."))
        self.codec = CODEC_IDS.get(codec_id, "h264")
        return self.codec

    def run(self, on_packet: Callable[[Packet], None], on_session: Callable[[int, int], None],
            stopped: Callable[[], bool]) -> None:
        pending = b""
        while not stopped():
            header = recv_exact(self.sock, 12)
            head64, size = struct.unpack(">QI", header)
            if head64 & FLAG_SESSION:
                w, h = struct.unpack(">II", header[4:])
                self.size = (w, h)
                on_session(w, h)
                continue
            data = recv_exact(self.sock, size)
            if head64 & FLAG_CONFIG:
                self.config = pending = data
                continue
            merged = pending + data if pending else data
            pending = b""
            on_packet(Packet(merged, data, head64 & PTS_MASK, bool(head64 & FLAG_KEY)))
