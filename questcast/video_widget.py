"""OpenGL view: YUV -> RGB on the GPU plus Quest lens-distortion correction."""
from __future__ import annotations

import math

import moderngl
import numpy as np
from PySide6.QtCore import QTimer, Signal
from PySide6.QtOpenGLWidgets import QOpenGLWidget

from . import lens
from .media import FrameSlot

VERT = """
#version 330
in vec2 pos;
out vec2 uv;
void main() { uv = pos * 0.5 + 0.5; gl_Position = vec4(pos, 0.0, 1.0); }
"""

FRAG = """
#version 330
uniform sampler2D ty;
uniform sampler2D tu;
uniform sampler2D tv;
uniform vec4 crop;        // x, y, w, h of the streamed region on the panel (px)
uniform vec2 center_l;    // lens centres on the panel (px)
uniform vec2 center_r;
uniform float radius;     // panel px that correspond to radial() == 1
uniform float tmax;
uniform float mixv;
uniform float tan_x;      // tan(horizontal half-FOV) of the output
uniform float aspect;     // output aspect per eye
uniform int both;
uniform int eye_right;
uniform float roll;       // per-eye image rotation on the panel (rad); left uses -roll, right +roll
uniform int flat_mode;    // 1: show the video as-is (already flat picture)
uniform int full_range;
uniform int bt709;
in vec2 uv;
out vec4 color;

float radial(float th) {
    float den = (1.0 - mixv) * tmax + mixv * tan(tmax);
    return ((1.0 - mixv) * th + mixv * tan(th)) / den;
}

void main() {
    vec2 st;
    if (flat_mode == 1) {
        st = vec2(uv.x, 1.0 - uv.y);
    } else {
        vec2 q = uv;
        bool right = eye_right == 1;
        if (both == 1) {
            right = q.x >= 0.5;
            q.x = right ? q.x * 2.0 - 1.0 : q.x * 2.0;
        }
        vec2 c = right ? center_r : center_l;
        // tangent-space direction of this output pixel (x right, y down)
        vec2 t = vec2(q.x * 2.0 - 1.0, (1.0 - q.y) * 2.0 - 1.0) * vec2(tan_x, tan_x / aspect);
        // undo the panel's per-eye roll (mirrored between the eyes)
        float a = right ? roll : -roll;
        t = vec2(t.x * cos(a) - t.y * sin(a), t.x * sin(a) + t.y * cos(a));
        float ru = length(t);
        vec2 p = c;
        if (ru > 1e-6) p = c + t / ru * radial(atan(ru)) * radius;
        st = (p - crop.xy) / crop.zw;
    }
    if (any(lessThan(st, vec2(0.0))) || any(greaterThan(st, vec2(1.0)))) {
        color = vec4(0.0, 0.0, 0.0, 1.0);
        return;
    }
    float Y = texture(ty, st).r;
    float U = texture(tu, st).r - 128.0 / 255.0;
    float V = texture(tv, st).r - 128.0 / 255.0;
    if (full_range == 0) {
        Y = (Y - 16.0 / 255.0) * (255.0 / 219.0);
        U *= 255.0 / 224.0;
        V *= 255.0 / 224.0;
    }
    vec3 rgb = bt709 == 1
        ? vec3(Y + 1.5748 * V, Y - 0.1873 * U - 0.4681 * V, Y + 1.8556 * U)
        : vec3(Y + 1.402 * V, Y - 0.344136 * U - 0.714136 * V, Y + 1.772 * U);
    color = vec4(clamp(rgb, 0.0, 1.0), 1.0);
}
"""


class VideoWidget(QOpenGLWidget):
    doubleClicked = Signal()
    wheelZoom = Signal(int)          # +1 = zoom in, -1 = zoom out

    def __init__(self, slot: FrameSlot, parent=None):
        super().__init__(parent)
        self.slot = slot
        self.geom: lens.EyeGeometry | None = None
        self.layout = "stereo"           # 'stereo' (lens-distorted panel) or 'flat'
        self.correct = True
        self.ctx: moderngl.Context | None = None
        self.tex = None
        self.tex_size = None
        self.seen = -1
        self.frame_meta = None           # (full, bt709, crop, w, h)
        self.setMinimumSize(320, 180)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(8)

    # ---- configuration from the window ----
    def configure(self, geom: lens.EyeGeometry | None, layout: str, correct: bool) -> None:
        self.geom, self.layout, self.correct = geom, layout, correct
        self.update()

    def output_aspect(self) -> float:
        if self.layout == "flat" or self.geom is None:
            if self.frame_meta:
                return self.frame_meta[3] / max(1, self.frame_meta[4])
            return 16 / 9
        return self.geom.aspect * (2 if self.geom.eye == "both" else 1)

    def has_picture(self) -> bool:
        return self.frame_meta is not None

    def clear(self) -> None:
        self.frame_meta = None
        self.seen = -1
        self.update()

    # ---- Qt events ----
    def mouseDoubleClickEvent(self, e) -> None:  # noqa: N802
        self.doubleClicked.emit()

    def wheelEvent(self, e) -> None:  # noqa: N802
        self.wheelZoom.emit(1 if e.angleDelta().y() > 0 else -1)

    def _tick(self) -> None:
        seq, _ = self.slot.get()
        if seq != self.seen:
            self.update()

    # ---- GL ----
    def initializeGL(self) -> None:  # noqa: N802
        self.ctx = moderngl.create_context()
        self.prog = self.ctx.program(vertex_shader=VERT, fragment_shader=FRAG)
        quad = np.array([-1, -1, 1, -1, -1, 1, 1, 1], dtype="f4")
        self.vbo = self.ctx.buffer(quad.tobytes())
        self.vao = self.ctx.vertex_array(self.prog, [(self.vbo, "2f", "pos")])

    def _upload(self, frame: tuple) -> None:
        w, h, y, u, v, full, bt709, crop = frame
        if self.tex_size != (w, h):
            if self.tex:
                for t in self.tex:
                    t.release()
            cw, ch = u.shape[1], u.shape[0]
            self.tex = [self.ctx.texture((w, h), 1, dtype="f1"),
                        self.ctx.texture((cw, ch), 1, dtype="f1"),
                        self.ctx.texture((cw, ch), 1, dtype="f1")]
            for t in self.tex:
                t.filter = (moderngl.LINEAR, moderngl.LINEAR)
                t.repeat_x = t.repeat_y = False
            self.tex_size = (w, h)
        self.tex[0].write(y.tobytes())
        self.tex[1].write(u.tobytes())
        self.tex[2].write(v.tobytes())
        self.frame_meta = (full, bt709, crop, w, h)

    def paintGL(self) -> None:  # noqa: N802
        fbo = self.ctx.detect_framebuffer(self.defaultFramebufferObject())
        fbo.use()
        ratio = self.devicePixelRatioF()
        fw, fh = int(self.width() * ratio), int(self.height() * ratio)
        self.ctx.viewport = (0, 0, fw, fh)
        self.ctx.clear(0.04, 0.05, 0.08)
        seq, frame = self.slot.get()
        if frame is not None and seq != self.seen:
            self._upload(frame)
            self.seen = seq
        if frame is None or self.frame_meta is None or fw == 0 or fh == 0:
            return
        full, bt709, crop, vw_, vh_ = self.frame_meta
        flat = self.layout == "flat" or self.geom is None or crop is None
        a = self.output_aspect()
        if fw / fh > a:
            vw, vh = int(fh * a), fh
        else:
            vw, vh = fw, int(fw / a)
        self.ctx.viewport = ((fw - vw) // 2, (fh - vh) // 2, vw, vh)

        u = self.prog
        for i, name in enumerate(("ty", "tu", "tv")):
            self.tex[i].use(i)
            u[name].value = i
        u["flat_mode"].value = 1 if flat else 0
        u["full_range"].value = 1 if full else 0
        u["bt709"].value = 1 if bt709 else 0
        if not flat:
            g, p = self.geom, self.geom.params
            u["crop"].value = tuple(float(c) for c in crop)
            u["center_l"].value = g.lens_center("left")
            u["center_r"].value = g.lens_center("right")
            u["radius"].value = g.radius_px
            u["tmax"].value = math.radians(p.tmax_deg)
            u["mixv"].value = float(p.mix) if self.correct else 1.0
            u["tan_x"].value = math.tan(math.radians(p.fov_deg))
            u["aspect"].value = float(g.aspect)
            u["both"].value = 1 if g.eye == "both" else 0
            u["eye_right"].value = 1 if g.eye == "right" else 0
            u["roll"].value = math.radians(p.roll_deg)
        self.vao.render(moderngl.TRIANGLE_STRIP)

    def grab_image(self):
        """Current view as a QImage (for screenshots)."""
        return self.grabFramebuffer()
