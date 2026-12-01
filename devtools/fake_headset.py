"""Simulated QuestCast headset app, for testing the PC app without a headset.

Speaks the same protocol as headset-app (discovery on UDP 50555, code-checked TCP 50556) and
streams a synthetic stereo, lens-distorted test pattern (or a flat one with --flat).

    python devtools/fake_headset.py --code 1234
"""
from __future__ import annotations

import argparse
import json
import math
import socket
import struct
import sys
import threading
import time
from fractions import Fraction
from pathlib import Path

import av
import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from questcast import lens  # noqa: E402

CODEC = {"h264": (0x68323634, "libx264"), "h265": (0x68323635, "libx265")}
FLAG_SESSION = 1 << 63
FLAG_KEY = 1 << 61


def make_panel(w: int, h: int, flat: bool) -> np.ndarray:
    """Build a test picture: a grid with coloured bands, seen through the Quest lens model."""
    if flat:
        ys, xs = np.mgrid[0:h, 0:w]
        tx, ty = (xs / w - 0.5) * 2, (ys / h - 0.5) * 2 * h / w
        return pattern(tx, ty)
    eye_w = w // 2
    params = lens.defaults_for("Quest 3")
    tmax = math.radians(params.tmax_deg)
    thetas = np.linspace(0, tmax * 1.15, 4096)
    radii = np.array([lens.radial(t, params) for t in thetas])
    out = np.zeros((h, w, 3), np.uint8)
    ys, xs = np.mgrid[0:h, 0:eye_w].astype(np.float32)
    for e in range(2):
        dx, dy = (xs - eye_w / 2) / (eye_w / 2), (ys - h / 2) / (eye_w / 2)
        rd = np.sqrt(dx * dx + dy * dy)
        theta = np.interp(rd, radii, thetas)
        ru = np.tan(theta)
        s = np.where(rd > 1e-6, ru / np.maximum(rd, 1e-6), 1.0)
        # like a real Quest 3, each eye's picture is drawn rolled (left +roll, right -roll here,
        # which the viewer undoes by sampling left at -roll and right at +roll)
        a = math.radians(params.roll_deg) * (1 if e == 0 else -1)
        px, py = dx * s, dy * s
        img = pattern(px * math.cos(a) - py * math.sin(a), px * math.sin(a) + py * math.cos(a))
        img[rd > 0.97] = 0                      # lens vignette -> black corners
        out[:, e * eye_w:(e + 1) * eye_w] = img
    return out


def pattern(tx: np.ndarray, ty: np.ndarray) -> np.ndarray:
    """Straight grid lines in tangent space (they must look straight after correction)."""
    img = np.zeros(tx.shape + (3,), np.float32)
    img[..., 0] = 40 + 60 * (tx + 1)
    img[..., 1] = 50 + 40 * (ty + 1)
    img[..., 2] = 120
    gx = np.abs(((tx * 5) % 1) - 0.5) > 0.47
    gy = np.abs(((ty * 5) % 1) - 0.5) > 0.47
    img[gx | gy] = (235, 235, 235)
    return np.clip(img, 0, 255).astype(np.uint8)


class FakeHeadset:
    def __init__(self, code: str, flat: bool, port: int, image: str | None = None):
        self.code = code
        self.port = port
        self.cap_w, self.cap_h = (1920, 1080) if flat else (4128, 2208)
        if image:      # a real panel screenshot (adb exec-out screencap -p > frame.png)
            self.panel = Image.open(image).convert("RGB").resize((self.cap_w, self.cap_h))
        else:
            print(f"Rendering {'flat' if flat else 'stereo'} test panel {self.cap_w}x{self.cap_h} ...", flush=True)
            self.panel = Image.fromarray(make_panel(self.cap_w, self.cap_h, flat))
        self.busy = False

    def serve(self) -> None:
        threading.Thread(target=self.discovery, daemon=True).start()
        srv = socket.socket()
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("0.0.0.0", self.port))
        srv.listen(2)
        print(f"Fake headset ready. Code: {self.code}  (TCP {self.port}, discovery UDP 50555)", flush=True)
        while True:
            s, addr = srv.accept()
            threading.Thread(target=self.client, args=(s, addr), daemon=True).start()

    def discovery(self) -> None:
        u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        u.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        u.bind(("0.0.0.0", 50555))
        while True:
            data, addr = u.recvfrom(512)
            if data.startswith(b"QUESTCAST_DISCOVER"):
                reply = {"type": "questcast", "name": "Fake Quest", "model": "Quest 3", "port": self.port,
                         "version": "0.1", "busy": self.busy}
                u.sendto(json.dumps(reply).encode(), addr)

    def client(self, s: socket.socket, addr) -> None:
        f = s.makefile("rb")
        try:
            hello = json.loads(f.readline())
            if hello.get("code") != self.code:
                s.sendall(b'{"ok":false,"error":"wrong_code"}\n')
                print(f"{addr[0]}: wrong code {hello.get('code')!r}", flush=True)
                return
            if self.busy:
                s.sendall(b'{"ok":false,"error":"busy"}\n')
                return
            self.busy = True
            s.sendall((json.dumps({"ok": True, "model": "Quest 3", "name": "Fake Quest",
                                   "captureWidth": self.cap_w, "captureHeight": self.cap_h}) + "\n").encode())
            print(f"{addr[0]}: streaming to {hello.get('client')}", flush=True)
            cfg = hello.get("config", {})
            state = {"cfg": cfg, "changed": True}

            def reader():
                for line in f:
                    msg = json.loads(line)
                    if msg.get("type") == "config":
                        state["cfg"] = msg["config"]
                        state["changed"] = True
                        print("config:", msg["config"], flush=True)
            threading.Thread(target=reader, daemon=True).start()
            s.sendall(struct.pack(">I", CODEC[cfg.get("codec", "h264")][0]))
            self.stream(s, state)
        except (OSError, ValueError) as e:
            print(f"{addr[0]}: ended ({e})", flush=True)
        finally:
            self.busy = False
            s.close()

    def stream(self, s: socket.socket, state: dict) -> None:
        enc = None
        t0 = time.monotonic()
        n = 0
        while True:
            if state["changed"]:
                state["changed"] = False
                cfg = state["cfg"]
                x, y, w, h = cfg.get("crop", [0, 0, 1, 1])
                box = (int(x * self.cap_w), int(y * self.cap_h), int((x + w) * self.cap_w), int((y + h) * self.cap_h))
                cw, ch = box[2] - box[0], box[3] - box[1]
                ms = cfg.get("maxSize", 1920) or max(cw, ch)
                scale = min(1.0, ms / max(cw, ch))
                ow, oh = max(16, int(cw * scale) // 16 * 16), max(16, int(ch * scale) // 16 * 16)
                fps = int(cfg.get("maxFps", 60))
                enc = av.CodecContext.create(CODEC[cfg.get("codec", "h264")][1], "w")
                enc.width, enc.height, enc.pix_fmt = ow, oh, "yuv420p"
                enc.time_base = Fraction(1, 1_000_000)
                enc.framerate = Fraction(fps, 1)
                enc.bit_rate = int(cfg.get("bitRate", 8_000_000))
                enc.gop_size = fps * 2
                enc.options = {"preset": "ultrafast", "tune": "zerolatency"}
                base = self.panel.crop(box).resize((ow, oh), Image.BILINEAR)
                s.sendall(struct.pack(">III", FLAG_SESSION >> 32, ow, oh))
                print(f"encoding {ow}x{oh} from crop {box}", flush=True)
            img = base.copy()
            d = ImageDraw.Draw(img)
            t = time.monotonic() - t0
            cx = ow / 2 + ow * 0.3 * math.sin(t)
            d.ellipse([cx - 30, oh / 2 - 30, cx + 30, oh / 2 + 30], fill=(255, 80, 80))
            d.text((20, 20), f"frame {n}", fill=(255, 255, 0))
            frame = av.VideoFrame.from_ndarray(np.asarray(img), format="rgb24").reformat(format="yuv420p")
            frame.pts = int(t * 1_000_000)
            for pkt in enc.encode(frame):
                data = bytes(pkt)
                head = (pkt.pts or 0) | (FLAG_KEY if pkt.is_keyframe else 0)
                s.sendall(struct.pack(">QI", head, len(data)) + data)
            n += 1
            time.sleep(max(0.0, (n / fps) - (time.monotonic() - t0)) if not state["changed"] else 0)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--code", default="1234")
    ap.add_argument("--flat", action="store_true", help="simulate a flat (already undistorted) capture")
    ap.add_argument("--port", type=int, default=50556)
    ap.add_argument("--image", help="stream this real panel screenshot instead of the test pattern")
    a = ap.parse_args()
    FakeHeadset(a.code, a.flat, a.port, a.image).serve()
