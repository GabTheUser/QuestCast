"""USB source: runs scrcpy's server (capture + hardware encode) on the headset through adb.

No headset app needed, only Developer Mode + USB debugging. Protocol reference:
https://github.com/Genymobile/scrcpy/blob/master/doc/develop.md#protocol
"""
from __future__ import annotations

import random
import socket
import subprocess
import threading
import time
from typing import Callable

from . import adb as adbmod
from .i18n import tr
from .protocol import FramedReader, Packet, StreamError

DEVICE_SERVER_PATH = "/data/local/tmp/questcast-server.jar"


class ScrcpySource:
    kind = "usb"
    live_reconfigure = False     # crop changes need a restart

    def __init__(self, adb: str, serial: str, server_jar: str, server_version: str,
                 crop: tuple[int, int, int, int], codec: str, bit_rate: int, max_fps: int,
                 max_size: int = 0, log: Callable[[str], None] = print):
        self.adb, self.serial = adb, serial
        self.server_jar, self.server_version = server_jar, server_version
        self.crop, self.codec, self.bit_rate = crop, codec, bit_rate
        self.max_fps, self.max_size = max_fps, max_size
        self.log = log
        self.scid = random.randrange(1, 0x7FFFFFFF)
        self.port: int | None = None
        self.proc: subprocess.Popen | None = None
        self.sock: socket.socket | None = None
        self.reader: FramedReader | None = None
        self._stopped = threading.Event()

    def start(self) -> None:
        adbmod.run(self.adb, "-s", self.serial, "push", self.server_jar, DEVICE_SERVER_PATH, timeout=60)
        name = f"localabstract:scrcpy_{self.scid:08x}"
        self.port = int(adbmod.run(self.adb, "-s", self.serial, "forward", "tcp:0", name).strip())
        x, y, w, h = self.crop
        opts = [
            f"scid={self.scid:08x}", "log_level=info", "tunnel_forward=true",
            "audio=false", "control=false", "cleanup=true",
            f"video_codec={self.codec}", f"video_bit_rate={self.bit_rate}",
            f"max_fps={self.max_fps}", f"max_size={self.max_size}",
            f"crop={w}:{h}:{x}:{y}",
            "send_device_meta=false", "send_dummy_byte=true",
            "send_stream_meta=true", "send_frame_meta=true",
        ]
        cmd = [self.adb, "-s", self.serial, "shell", f"CLASSPATH={DEVICE_SERVER_PATH}",
               "app_process", "/", "com.genymobile.scrcpy.Server", self.server_version, *opts]
        self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     creationflags=adbmod.NO_WINDOW)
        threading.Thread(target=self._pump_log, daemon=True).start()
        self._connect()
        self.reader = FramedReader(self.sock)
        self.reader.read_codec()

    def _pump_log(self) -> None:
        assert self.proc and self.proc.stdout
        for line in self.proc.stdout:
            text = line.decode("utf-8", "replace").rstrip()
            if text:
                self.log(f"[headset] {text}")

    def _connect(self) -> None:
        # With a forward tunnel, connect() succeeds once adb listens, even before the server
        # is up; the server's dummy byte proves it is really there.
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and not self._stopped.is_set():
            if self.proc and self.proc.poll() is not None:
                raise StreamError(tr("The capture server on the headset stopped during startup."))
            s = socket.create_connection(("127.0.0.1", self.port), timeout=5)
            try:
                if s.recv(1):
                    s.settimeout(None)
                    s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                    self.sock = s
                    return
            except OSError:
                pass
            s.close()
            time.sleep(0.1)
        raise StreamError(tr("Timed out starting capture on the headset."))

    def run(self, on_packet: Callable[[Packet], None], on_session: Callable[[int, int], None]) -> None:
        assert self.reader
        self.reader.run(on_packet, on_session, self._stopped.is_set)

    def set_config(self, crop: tuple[int, int, int, int] | None = None, **_) -> bool:
        """The scrcpy server can't change crop live: store it and ask for a restart (False)."""
        if crop is not None:
            self.crop = crop
        return False

    @property
    def crop_px(self) -> tuple[int, int, int, int]:
        return self.crop

    @property
    def codec_name(self) -> str:
        return self.reader.codec if self.reader else self.codec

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
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
        if self.port:
            subprocess.run([self.adb, "-s", self.serial, "forward", "--remove", f"tcp:{self.port}"],
                           capture_output=True, creationflags=adbmod.NO_WINDOW)
