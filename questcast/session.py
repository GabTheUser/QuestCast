"""One connection to one headset (USB or Wi-Fi): owns the worker, geometry and view state."""
from __future__ import annotations

import socket
from dataclasses import dataclass

from PySide6.QtCore import QObject, Signal, Slot

from . import adb as adbmod
from . import lens, paths
from .media import FrameSlot, StreamWorker
from .i18n import tr
from .protocol import StreamError
from .scrcpy_source import ScrcpySource
from .settings import Settings
from .wifi_source import WifiSource


@dataclass
class Target:
    kind: str                  # 'usb' | 'wifi'
    id: str                    # serial or host
    name: str
    model: str = "Quest"
    port: int = 0


class Session(QObject):
    # name, value: status | error | layout | geometry | session | log
    event = Signal(str, object)

    def __init__(self, target: Target, settings: Settings, slot: FrameSlot, code: str = ""):
        super().__init__()
        self.target = target
        self.settings = settings
        self.slot = slot
        self.code = code
        self.model = target.model
        self.eye = settings["eye"]
        self.geom: lens.EyeGeometry | None = None
        self.layout: str | None = "stereo" if target.kind == "usb" else None
        self.source = None
        self.wifi_config: dict | None = None
        self.adb = adbmod.find()
        self.display_kept_on = False
        self.worker = StreamWorker(self._make_source, slot, self._worker_event,
                                   detect=target.kind == "wifi", log=self._log)
        self.event.connect(self._on_event)

    # ---------------------------------------------------------------- lifecycle
    def start(self) -> None:
        self.worker.start()

    def stop(self) -> None:
        self.worker.stop()
        if self.display_kept_on and self.adb:
            adbmod.keep_display_on(self.adb, self.target.id, False)
            self.display_kept_on = False

    def _log(self, msg: str) -> None:
        print(msg, flush=True)
        self.event.emit("log", msg)

    def _worker_event(self, name: str, value: object) -> None:
        self.event.emit(name, value)     # crosses to the UI thread

    # ---------------------------------------------------------------- sources (worker thread)
    def _make_source(self):
        bit_rate, fps, max_size = self.settings.quality()
        if self.target.kind == "usb":
            if not self.adb:
                raise StreamError(tr("adb is missing from this installation."), fatal=True)
            server = paths.scrcpy_server()
            if not server:
                raise StreamError(tr("The USB capture server is missing from this installation."), fatal=True)
            if self.geom is None:
                w, h = adbmod.display_size(self.adb, self.target.id)
                self.model = adbmod.model(self.adb, self.target.id)
                self.geom = lens.EyeGeometry(w, h, self.eye, self.settings.lens_for(self.model))
                self.geom.compute_crop()
                self.event.emit("geometry", None)
                if self.settings["keepDisplayOn"]:
                    adbmod.keep_display_on(self.adb, self.target.id, True)
                    self.display_kept_on = True
            codec = "h265" if ":" in self.target.id else "h264"   # wireless adb: better quality per Mbit
            return ScrcpySource(self.adb, self.target.id, str(server[0]), server[1], self.geom.crop,
                                codec, bit_rate, fps, max_size, log=self._log)

        if self.wifi_config is None:
            # First connect: ask for the whole capture at low size, look at it, then pick the view.
            self.wifi_config = {"crop": [0, 0, 1, 1], "maxSize": 1280, "bitRate": bit_rate,
                                "maxFps": fps, "codec": "h265"}
        return WifiSource(self.target.id, self.code, socket.gethostname(), self.wifi_config,
                          port=self.target.port or 50556, log=self._log)

    # ---------------------------------------------------------------- events (UI thread)
    @Slot(str, object)
    def _on_event(self, name: str, value: object) -> None:
        if name == "source":
            self.source = value
            if self.target.kind == "wifi":
                self.model = value.info.get("model", self.model)
                self.target.name = value.info.get("name", self.target.name)
        elif name == "layout" and self.target.kind == "wifi":
            self._apply_wifi_layout(str(value))

    def _apply_wifi_layout(self, layout: str) -> None:
        src: WifiSource = self.source
        if src is None:
            return
        self.layout = layout
        _, _, max_size = self.settings.quality()
        cw, ch = src.capture_size
        if layout == "stereo" and cw and ch:
            self.geom = lens.EyeGeometry(cw, ch, self.eye, self.settings.lens_for(self.model))
            self._push_wifi_crop(max_size)
        else:
            self.geom = None
            self.worker.queue_crop((0, 0, cw, ch))
            src.set_config(crop=[0, 0, 1, 1], maxSize=max_size)
        self.wifi_config = dict(src.config)
        self.event.emit("geometry", None)

    def _push_wifi_crop(self, max_size: int | None = None) -> None:
        src: WifiSource = self.source
        x, y, w, h = self.geom.compute_crop()
        cw, ch = src.capture_size
        norm = [x / cw, y / ch, w / cw, h / ch]
        self.worker.queue_crop(self.geom.crop)
        changes = {"crop": norm}
        if max_size is not None:
            changes["maxSize"] = max_size
        src.set_config(**changes)
        self.wifi_config = dict(src.config)

    # ---------------------------------------------------------------- view changes
    def set_eye(self, eye: str) -> None:
        self.eye = eye
        if self.geom:
            self.geom.eye = eye
            self.refresh_crop(force=True)

    def set_lens(self, params: lens.LensParams) -> None:
        if self.geom:
            self.geom.params = params
            self.refresh_crop()

    def refresh_crop(self, force: bool = False) -> None:
        """Stream a bigger/different region if the current view no longer fits in it."""
        if not self.geom or (not force and self.geom.crop_covers_view()):
            return
        if self.target.kind == "usb":
            self.geom.compute_crop()
            self.worker.request_restart()
        elif self.source is not None:
            self._push_wifi_crop()

    def requality(self) -> None:
        bit_rate, fps, max_size = self.settings.quality()
        if self.target.kind == "wifi" and self.source is not None:
            self.source.set_config(bitRate=bit_rate, maxFps=fps,
                                   maxSize=max_size if self.layout else 1280)
            if self.geom:
                self.worker.queue_crop(self.geom.crop)
            elif self.layout == "flat":
                cw, ch = self.source.capture_size
                self.worker.queue_crop((0, 0, cw, ch))
            self.wifi_config = dict(self.source.config)
        else:
            self.worker.request_restart()
