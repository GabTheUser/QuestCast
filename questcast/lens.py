"""Quest lens model shared by the viewer (GPU shader) and the calibration tool (numpy).

The compositor pre-distorts each eye so the lens cancels it out. On the panel, the
distance from the lens centre grows roughly with the *view angle* (like a fisheye),
not with tan(angle) like a normal flat picture. We model that as a blend:

    r_panel(theta) = ((1 - mix) * theta + mix * tan(theta)) / ((1 - mix) * tmax + mix * tan(tmax))

where r_panel is normalised to `radius_px` (half the eye width) and tmax is the view
angle that lands on that radius. mix = 1 means "no distortion" (plain rectilinear);
mix = 0 is a pure equidistant fisheye.

On top of that, each eye's image is drawn *rolled* (rotated about its lens centre), mirrored
between the eyes. On Quest 3 this is 22°: measured from real panel frames with the stereo rule
that a point seen by both eyes must sit at the same height in both views. roll_deg undoes it:
the left eye is sampled rotated by -roll, the right eye by +roll.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field


@dataclass
class LensParams:
    tmax_deg: float = 56.0       # view angle at radius_px from the lens centre
    mix: float = 0.2             # 0 = fisheye ... 1 = rectilinear (no correction)
    fov_deg: float = 42.0        # horizontal half-FOV of the corrected output view
    center_dx: float = 0.0       # lens centre offset from the eye-half centre (panel px)
    center_dy: float = 0.0
    roll_deg: float = 0.0        # per-eye image rotation on the panel (left -roll, right +roll)

    def clamp(self) -> "LensParams":
        self.tmax_deg = min(max(self.tmax_deg, 20.0), 85.0)
        self.mix = min(max(self.mix, 0.0), 1.0)
        self.fov_deg = min(max(self.fov_deg, 10.0), 75.0)
        self.roll_deg = min(max(self.roll_deg, -45.0), 45.0)
        return self


# Starting points per headset model; adjustable in Settings. Only Quest 3 is measured.
DEFAULTS = {
    "Quest 3": LensParams(roll_deg=22.0),
    "Quest 3S": LensParams(tmax_deg=52.0, mix=0.35),
    "Quest 2": LensParams(tmax_deg=52.0, mix=0.35),
    "Quest Pro": LensParams(tmax_deg=55.0, mix=0.25),
}


def defaults_for(model: str) -> LensParams:
    return LensParams(**asdict(DEFAULTS.get(model, LensParams())))


def radial(theta: float, p: LensParams) -> float:
    """Normalised panel radius for a view angle (radians)."""
    tmax = math.radians(p.tmax_deg)
    den = (1 - p.mix) * tmax + p.mix * math.tan(tmax)
    return ((1 - p.mix) * theta + p.mix * math.tan(theta)) / den


@dataclass
class EyeGeometry:
    panel_w: int
    panel_h: int
    eye: str                     # 'left' | 'right' | 'both'
    params: LensParams
    aspect: float = 16 / 9       # output aspect per eye
    crop: tuple[int, int, int, int] = field(default=(0, 0, 0, 0))  # x, y, w, h on the panel

    @property
    def eye_w(self) -> int:
        return self.panel_w // 2

    @property
    def radius_px(self) -> float:
        return self.eye_w / 2

    def lens_center(self, which: str) -> tuple[float, float]:
        x0 = self.eye_w if which == "right" else 0
        # mirror the horizontal offset for the right eye (IPD is symmetric)
        dx = -self.params.center_dx if which == "right" else self.params.center_dx
        return x0 + self.eye_w / 2 + dx, self.panel_h / 2 + self.params.center_dy

    def eye_roll(self, which: str) -> float:
        """Radians the sampling direction is rotated by for this eye (mirrored between eyes)."""
        r = math.radians(self.params.roll_deg)
        return r if which == "right" else -r

    def panel_point(self, which: str, tx: float, ty: float) -> tuple[float, float]:
        """Map a tangent-space direction (x right, y down) to panel pixels."""
        a = self.eye_roll(which)
        tx, ty = tx * math.cos(a) - ty * math.sin(a), tx * math.sin(a) + ty * math.cos(a)
        ru = math.hypot(tx, ty)
        cx, cy = self.lens_center(which)
        if ru < 1e-9:
            return cx, cy
        rd = radial(math.atan(ru), self.params) * self.radius_px
        return cx + tx / ru * rd, cy + ty / ru * rd

    def required_box(self, extra_deg: float = 0.0, margin: int = 16) -> tuple[int, int, int, int]:
        """Panel rectangle (x0, y0, x1, y1) the corrected view samples from."""
        eyes = ["left", "right"] if self.eye == "both" else [self.eye]
        tx_max = math.tan(math.radians(min(self.params.fov_deg + extra_deg, 80.0)))
        ty_max = tx_max / self.aspect
        xs, ys = [], []
        n = 32
        for which in eyes:
            for i in range(n + 1):
                f = -1 + 2 * i / n
                for tx, ty in ((f * tx_max, -ty_max), (f * tx_max, ty_max), (-tx_max, f * ty_max), (tx_max, f * ty_max)):
                    px, py = self.panel_point(which, tx, ty)
                    xs.append(px)
                    ys.append(py)
        lo_x = 0 if self.eye != "right" else self.eye_w
        hi_x = self.panel_w if self.eye != "left" else self.eye_w
        x0 = max(lo_x, int(min(xs)) - margin)
        x1 = min(hi_x, int(math.ceil(max(xs))) + margin)
        y0 = max(0, int(min(ys)) - margin)
        y1 = min(self.panel_h, int(math.ceil(max(ys))) + margin)
        return x0, y0, x1, y1

    def compute_crop(self, extra_deg: float = 4.0, align: int = 8) -> tuple[int, int, int, int]:
        """Crop rectangle (x, y, w, h) to request from the headset, with headroom for live tuning."""
        x0, y0, x1, y1 = self.required_box(extra_deg)
        x0 -= x0 % align
        y0 -= y0 % align
        w = (x1 - x0) // align * align
        h = (y1 - y0) // align * align
        self.crop = (x0, y0, w, h)
        return self.crop

    def crop_covers_view(self) -> bool:
        """False when live tuning moved the view outside the streamed crop (needs a restart)."""
        cx, cy, cw, ch = self.crop
        x0, y0, x1, y1 = self.required_box(margin=0)
        return x0 >= cx and y0 >= cy and x1 <= cx + cw and y1 <= cy + ch
