"""User settings, stored as JSON in %APPDATA%\\QuestCast\\settings.json."""
from __future__ import annotations

import json
from dataclasses import asdict

from . import lens, paths

QUALITY = {
    # name: (bit rate, max fps, max video size)
    "low": (6_000_000, 30, 1280),
    "balanced": (12_000_000, 60, 1920),
    "high": (24_000_000, 60, 0),
}

DEFAULTS = {
    "language": "",         # "" = follow Windows; "en" / "ru"
    "quality": "balanced",
    "eye": "left",
    "correction": True,
    "keepDisplayOn": False,
    "recordDir": str(paths.videos_dir()),
    "lens": {},
    "manualHosts": [],
    "adbWifi": [],          # headsets switched to wireless adb ("ip:5555"), reconnected automatically
}


class Settings:
    def __init__(self) -> None:
        self.path = paths.data_dir() / "settings.json"
        self.data = dict(DEFAULTS)
        try:
            self.data.update(json.loads(self.path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass

    def __getitem__(self, key):
        return self.data.get(key, DEFAULTS.get(key))

    def __setitem__(self, key, value) -> None:
        self.data[key] = value
        self.save()

    def save(self) -> None:
        try:
            self.path.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
        except OSError:
            pass

    def quality(self) -> tuple[int, int, int]:
        return QUALITY.get(self["quality"], QUALITY["balanced"])

    def lens_for(self, model: str) -> lens.LensParams:
        p = lens.defaults_for(model)
        for k, v in (self["lens"].get(model) or {}).items():
            if hasattr(p, k):
                setattr(p, k, float(v))
        return p.clamp()

    def save_lens(self, model: str, p: lens.LensParams) -> None:
        all_lens = dict(self["lens"])
        all_lens[model] = {k: round(v, 3) for k, v in asdict(p).items()}
        self["lens"] = all_lens

    def remember_host(self, host: str) -> None:
        hosts = [h for h in self["manualHosts"] if h != host]
        self["manualHosts"] = [host] + hosts[:4]
