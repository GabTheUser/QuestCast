"""Decoding, recording and the reconnecting stream worker (shared by USB and Wi-Fi)."""
from __future__ import annotations

import io
import threading
import time
from fractions import Fraction
from pathlib import Path
from typing import Callable, Protocol

import av
import numpy as np

from .i18n import tr
from .protocol import Packet, StreamError


class Source(Protocol):
    kind: str
    live_reconfigure: bool
    codec_name: str
    config_packet: bytes
    video_size: tuple[int, int]

    def start(self) -> None: ...
    def run(self, on_packet: Callable[[Packet], None], on_session: Callable[[int, int], None]) -> None: ...
    def set_config(self, **changes) -> bool: ...
    def stop(self) -> None: ...


# ---------------------------------------------------------------- frames

class FrameSlot:
    """Latest decoded frame, handed from the worker thread to the UI thread."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.frame: tuple | None = None
        self.seq = 0

    def put(self, frame: tuple) -> None:
        with self.lock:
            self.frame = frame
            self.seq += 1

    def get(self) -> tuple[int, tuple | None]:
        with self.lock:
            return self.seq, self.frame

    def clear(self) -> None:
        with self.lock:
            self.frame = None
            self.seq += 1


def frame_planes(frame: av.VideoFrame) -> tuple:
    """(w, h, Y, U, V, full_range, bt709) as tightly packed numpy planes."""
    fmt = frame.format.name
    if fmt not in ("yuv420p", "yuvj420p"):
        frame = frame.reformat(format="yuv420p")
        fmt = "yuv420p"
    w, h = frame.width, frame.height
    cw, ch = (w + 1) // 2, (h + 1) // 2

    def plane(i: int, pw: int, ph: int) -> np.ndarray:
        p = frame.planes[i]
        a = np.frombuffer(p, np.uint8)
        return np.ascontiguousarray(a[: p.line_size * ph].reshape(ph, p.line_size)[:, :pw])

    full = fmt == "yuvj420p" or getattr(frame, "color_range", 0) == 2
    bt709 = getattr(frame, "colorspace", 0) == 1
    return w, h, plane(0, w, h), plane(1, cw, ch), plane(2, cw, ch), full, bt709


def detect_layout(y: np.ndarray) -> str | None:
    """'stereo' if this looks like the raw lens-distorted panel (black corners and a black seam
    between the eyes), 'flat' if it clearly isn't, None if the picture is too dark to tell."""
    h, w = y.shape
    ph, pw = max(2, h // 30), max(2, w // 60)

    def mean(x0: float, y0: float) -> float:
        xi, yi = int(x0 * (w - pw)), int(y0 * (h - ph))
        return float(y[yi:yi + ph, xi:xi + pw].mean())

    content = max(mean(0.25, 0.5), mean(0.75, 0.5), mean(0.5, 0.5))
    if content < 30:
        return None
    dark = [mean(0, 0), mean(1, 0), mean(0, 1), mean(1, 1), mean(0.5, 0.0), mean(0.5, 1.0)]
    return "stereo" if max(dark) < 24 else "flat"


# ---------------------------------------------------------------- recording

class Recorder:
    """Writes the received H.264/H.265 packets to an .mp4 without re-encoding."""

    def __init__(self, path: Path, log: Callable[[str], None] = print) -> None:
        self.path = path
        self.log = log
        self.container = None
        self.stream = None
        self.t0 = 0
        self.last_ts = -1
        self.lock = threading.Lock()

    def write(self, pkt: Packet, codec: str) -> None:
        with self.lock:
            if self.container is None:
                if not pkt.key:
                    return
                self.path.parent.mkdir(parents=True, exist_ok=True)
                # Probe the key frame (with SPS/PPS) as an elementary stream and use it as a
                # template: copies the real codec parameters without opening an encoder.
                probe = av.open(io.BytesIO(pkt.data), format="hevc" if codec == "h265" else "h264")
                self.container = av.open(str(self.path), "w")
                self.stream = self.container.add_stream_from_template(probe.streams.video[0])
                self.stream.time_base = Fraction(1, 1_000_000)
                probe.close()
                self.t0 = pkt.pts
                self.log(f"Recording to {self.path}")
            p = av.Packet(pkt.data if pkt.key else pkt.raw)
            # The muxer needs strictly increasing timestamps; encoders occasionally repeat one.
            ts = max(0, pkt.pts - self.t0, self.last_ts + 1)
            self.last_ts = ts
            p.pts = p.dts = ts
            p.time_base = Fraction(1, 1_000_000)
            p.is_keyframe = pkt.key
            p.stream = self.stream
            self.container.mux(p)

    def close(self) -> None:
        with self.lock:
            if self.container is not None:
                try:
                    self.container.close()
                except Exception as e:  # noqa: BLE001 - never let recording kill the stream
                    self.log(f"Recording close failed: {e}")
            self.container = None


# ---------------------------------------------------------------- worker

class StreamWorker(threading.Thread):
    """Connects a source, decodes into a FrameSlot, reconnects after drops.

    on_event(name, value): 'status' (connecting|live|reconnecting|stopped), 'error' (message,
    fatal), 'session' ((w, h)), 'layout' ('stereo'|'flat'), 'source' (the started source).
    """

    def __init__(self, make_source: Callable[[], Source], slot: FrameSlot,
                 on_event: Callable[[str, object], None], detect: bool = False,
                 log: Callable[[str], None] = print):
        super().__init__(daemon=True)
        self.make_source = make_source
        self.slot = slot
        self.on_event = on_event
        self.detect = detect
        self.log = log
        self.quit = threading.Event()
        self.restart = threading.Event()
        self.source: Source | None = None
        self.fps = 0.0
        self.mbps = 0.0
        self.last_frame = 0.0
        self.recorder: Recorder | None = None
        self.gop: list[Packet] = []           # packets since the last key frame (recording starts here)
        self.ever_live = False
        self.layout_votes: list[str] = []
        self.frames_seen = 0
        # Which capture rectangle the frames show. A live config change takes effect at the
        # next session packet, so queued crops are applied there (exact, frame by frame).
        self.active_crop: tuple[int, int, int, int] | None = None
        self.pending_crops: list[tuple[int, int, int, int]] = []

    def queue_crop(self, crop: tuple[int, int, int, int]) -> None:
        self.pending_crops.append(crop)

    def _on_session(self, w: int, h: int) -> None:
        if self.pending_crops:
            self.active_crop = self.pending_crops.pop(0)
        self.on_event("session", (w, h))

    # ---- control (any thread) ----
    def stop(self) -> None:
        self.quit.set()
        if self.source:
            self.source.stop()

    def request_restart(self) -> None:
        self.restart.set()
        if self.source:
            self.source.stop()

    def start_recording(self, path: Path) -> None:
        rec = Recorder(path, self.log)
        codec = self.source.codec_name if self.source else "h264"
        for p in list(self.gop):
            rec.write(p, codec)
        self.recorder = rec

    def stop_recording(self) -> Path | None:
        rec, self.recorder = self.recorder, None
        if rec:
            rec.close()
            return rec.path
        return None

    # ---- thread ----
    def run(self) -> None:
        attempts = 0
        while not self.quit.is_set():
            source = self.make_source()
            self.source = source
            decoder = None
            frames, nbytes, t_last = 0, 0, time.monotonic()
            try:
                self.on_event("status", "connecting" if not self.ever_live else "reconnecting")
                source.start()
                self.active_crop = getattr(source, "crop_px", None)
                self.pending_crops = []
                self.on_event("source", source)
                self.on_event("status", "live")
                self.ever_live = True
                attempts = 0
                decoder = av.CodecContext.create("hevc" if source.codec_name == "h265" else "h264", "r")
                decoder.thread_type = "SLICE"   # frame threading would add frames of latency
                self.gop = []

                def on_packet(pkt: Packet) -> None:
                    nonlocal frames, nbytes, t_last
                    if pkt.key or len(self.gop) > 1500:
                        self.gop = []
                    self.gop.append(pkt)
                    rec = self.recorder
                    if rec:
                        try:
                            rec.write(pkt, source.codec_name)
                        except Exception as e:  # noqa: BLE001
                            self.log(f"Recording failed: {e}")
                            self.recorder = None
                            self.on_event("error", (tr("Recording stopped: {error}", error=e), False))
                    nbytes += len(pkt.raw)
                    try:
                        decoded = decoder.decode(av.Packet(pkt.data))
                    except av.error.InvalidDataError:
                        return
                    for f in decoded:
                        planes = frame_planes(f)
                        self.slot.put(planes + (self.active_crop,))
                        self.last_frame = time.monotonic()
                        frames += 1
                        self.frames_seen += 1
                        if self.detect:
                            self._vote(planes[2])
                    now = time.monotonic()
                    if now - t_last >= 1.0:
                        self.fps = frames / (now - t_last)
                        self.mbps = nbytes * 8 / (now - t_last) / 1e6
                        frames, nbytes, t_last = 0, 0, now

                source.run(on_packet, self._on_session)
            except StreamError as e:
                if not self.quit.is_set() and not self.restart.is_set():
                    fatal = not self.ever_live or e.fatal
                    self.on_event("error", (str(e), fatal))
                    if fatal:
                        break
            except (EOFError, OSError) as e:
                if not self.quit.is_set() and not self.restart.is_set():
                    attempts += 1
                    if not self.ever_live:
                        self.on_event("error", (tr("Couldn't connect: {error}", error=e), True))
                        break
                    self.log(f"Connection lost ({e}); reconnecting...")
            except Exception as e:  # noqa: BLE001
                if not self.quit.is_set():
                    self.log(f"Stream error: {e!r}")
                    attempts += 1
            finally:
                source.stop()
                self.fps = self.mbps = 0.0
            if self.restart.is_set():
                self.restart.clear()
                continue
            if self.quit.is_set():
                break
            self.on_event("status", "reconnecting")
            self.quit.wait(min(5.0, 1.0 + attempts))
        if self.recorder:
            self.stop_recording()
        self.on_event("status", "stopped")

    def _vote(self, y: np.ndarray) -> None:
        if self.frames_seen % 10:
            return
        guess = detect_layout(y)
        if guess:
            self.layout_votes.append(guess)
        if len(self.layout_votes) >= 3 or self.frames_seen > 300:
            votes = self.layout_votes or ["flat"]
            self.detect = False
            self.on_event("layout", max(set(votes), key=votes.count))
