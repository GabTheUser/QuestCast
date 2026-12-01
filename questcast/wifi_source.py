"""Wi-Fi source: talks to the QuestCast app running on the headset.

Discovery: broadcast "QUESTCAST_DISCOVER" on UDP 50555; headsets answer with JSON.
Session: TCP 50556, JSON hello with the 4-digit code, then the framed video stream.
(Protocol details: headset-app/src/com/questcast/app/Proto.java)
"""
from __future__ import annotations

import ipaddress
import json
import socket
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

from .i18n import tr
from .protocol import FramedReader, Packet, StreamError, recv_line

DISCOVERY_PORT = 50555
STREAM_PORT = 50556
DISCOVER_MAGIC = b"QUESTCAST_DISCOVER"

ERRORS = {   # translated with tr() when raised
    "wrong_code": "That code isn't right. Check the code shown in the headset.",
    "busy": "This headset is already streaming to another PC.",
}


@dataclass
class WifiHeadset:
    host: str
    name: str
    model: str
    port: int = STREAM_PORT
    busy: bool = False
    version: str = ""
    last_seen: float = field(default_factory=time.monotonic)


def _broadcast_addresses() -> list[str]:
    addrs = {"255.255.255.255"}
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith("127."):
                # Assume a /24 home network; the global broadcast covers the rest.
                addrs.add(str(ipaddress.ip_network(f"{ip}/24", strict=False).broadcast_address))
    except OSError:
        pass
    return sorted(addrs)


class Discovery(threading.Thread):
    """Periodically asks the LAN for QuestCast headsets. Calls on_change(list) when the set changes."""

    def __init__(self, on_change: Callable[[list[WifiHeadset]], None], interval: float = 2.0):
        super().__init__(daemon=True)
        self.on_change = on_change
        self.interval = interval
        self.found: dict[str, WifiHeadset] = {}
        self._stop = threading.Event()

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.bind(("0.0.0.0", 0))
        sock.settimeout(0.25)
        last_sent = 0.0
        last_reported: list[tuple] = []
        while not self._stop.is_set():
            now = time.monotonic()
            if now - last_sent >= self.interval:
                for addr in _broadcast_addresses():
                    try:
                        sock.sendto(DISCOVER_MAGIC, (addr, DISCOVERY_PORT))
                    except OSError:
                        pass
                last_sent = now
            try:
                data, (host, _) = sock.recvfrom(2048)
                info = json.loads(data.decode("utf-8"))
                if info.get("type") == "questcast":
                    self.found[host] = WifiHeadset(host, info.get("name") or info.get("model", "Quest"),
                                                   info.get("model", "Quest"), int(info.get("port", STREAM_PORT)),
                                                   bool(info.get("busy")), str(info.get("version", "")))
            except (socket.timeout, ValueError, OSError):
                pass
            # Forget headsets that stopped answering.
            for host in [h for h, v in self.found.items() if time.monotonic() - v.last_seen > 3 * self.interval + 1]:
                del self.found[host]
            snapshot = sorted((v.host, v.name, v.busy) for v in self.found.values())
            if snapshot != last_reported:
                last_reported = snapshot
                self.on_change(sorted(self.found.values(), key=lambda v: v.name))
        sock.close()


class WifiSource:
    kind = "wifi"
    live_reconfigure = True

    def __init__(self, host: str, code: str, client_name: str, config: dict, port: int = STREAM_PORT,
                 log: Callable[[str], None] = print):
        self.host, self.port, self.code = host, port, code
        self.client_name = client_name
        self.config = dict(config)
        self.log = log
        self.sock: socket.socket | None = None
        self.reader: FramedReader | None = None
        self.info: dict = {}
        self._stopped = threading.Event()
        self._send_lock = threading.Lock()

    def start(self) -> None:
        try:
            s = socket.create_connection((self.host, self.port), timeout=5)
        except OSError as e:
            raise StreamError(tr("Couldn't reach the headset at {host}. Is QuestCast open in the headset "
                                 "and are both on the same network?", host=self.host)) from e
        s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.sock = s
        self._send({"type": "hello", "code": self.code, "client": self.client_name, "config": self.config})
        try:
            reply = json.loads(recv_line(s))
        except (EOFError, OSError, ValueError) as e:
            raise StreamError(tr("The headset closed the connection.")) from e
        if not reply.get("ok"):
            err = reply.get("error", "refused")
            msg = tr(ERRORS[err]) if err in ERRORS else tr("The headset refused the connection ({error}).", error=err)
            raise StreamError(msg, fatal=True)
        self.info = reply
        s.settimeout(None)
        self.reader = FramedReader(s)
        self.reader.read_codec()

    @property
    def capture_size(self) -> tuple[int, int]:
        return int(self.info.get("captureWidth", 0)), int(self.info.get("captureHeight", 0))

    def to_px(self, crop: list[float]) -> tuple[int, int, int, int]:
        cw, ch = self.capture_size
        x, y, w, h = crop
        return int(round(x * cw)), int(round(y * ch)), int(round(w * cw)), int(round(h * ch))

    @property
    def crop_px(self) -> tuple[int, int, int, int]:
        return self.to_px(self.config.get("crop", [0, 0, 1, 1]))

    def _send(self, obj: dict) -> None:
        assert self.sock
        with self._send_lock:
            self.sock.sendall((json.dumps(obj) + "\n").encode("utf-8"))

    def run(self, on_packet: Callable[[Packet], None], on_session: Callable[[int, int], None]) -> None:
        assert self.reader
        self.reader.run(on_packet, on_session, self._stopped.is_set)

    def set_config(self, **changes) -> bool:
        """Change crop/quality on the fly (no reconnect). Returns True when sent."""
        self.config.update(changes)
        try:
            self._send({"type": "config", "config": self.config})
            return True
        except OSError:
            return False

    @property
    def codec_name(self) -> str:
        return self.reader.codec if self.reader else self.config.get("codec", "h264")

    @property
    def config_packet(self) -> bytes:
        return self.reader.config if self.reader else b""

    @property
    def video_size(self) -> tuple[int, int]:
        return self.reader.size if self.reader else (0, 0)

    def stop(self) -> None:
        self._stopped.set()
        if self.sock:
            try:
                self.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            self.sock.close()
