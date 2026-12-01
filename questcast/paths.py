"""Where bundled files live, both when running from source and from the packaged .exe."""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)
ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
RES = ROOT / "resources"


def _first(*candidates: Path) -> Path | None:
    for c in candidates:
        if c and c.exists():
            return c
    return None


def _dev_scrcpy_dir() -> Path | None:
    tools = ROOT / "tools" / "scrcpy"
    dirs = sorted(tools.glob("scrcpy-win64-v*"), reverse=True) if tools.exists() else []
    return dirs[0] if dirs else None


def adb_exe() -> Path | None:
    dev = _dev_scrcpy_dir()
    return _first(RES / "adb" / "adb.exe", dev / "adb.exe" if dev else None)


def scrcpy_server() -> tuple[Path, str] | None:
    """(server jar, version string) for USB mode."""
    p = RES / "scrcpy-server"
    if p.exists():
        return p, (RES / "scrcpy-server.version").read_text(encoding="utf-8").strip()
    dev = _dev_scrcpy_dir()
    if dev and (dev / "scrcpy-server").exists():
        m = re.search(r"v(\d+(?:\.\d+)+)$", dev.name)
        return dev / "scrcpy-server", m.group(1) if m else "5.0.1"
    return None


def headset_apk() -> Path | None:
    return _first(RES / "QuestCast.apk", ROOT / "headset-app" / "build" / "QuestCast.apk")


def icon() -> Path | None:
    return _first(RES / "icon.png", ROOT / "assets" / "icon.png")


def data_dir() -> Path:
    base = Path(os.environ.get("APPDATA", Path.home())) / "QuestCast"
    base.mkdir(parents=True, exist_ok=True)
    return base


def videos_dir() -> Path:
    d = Path.home() / "Videos" / "QuestCast"
    return d
