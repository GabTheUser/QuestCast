"""Small adb helpers for USB mode and for installing the headset app."""
from __future__ import annotations

import re
import shutil
import time
import subprocess
from dataclasses import dataclass

from . import paths
from .i18n import tr
from .protocol import StreamError

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
APP_PACKAGE = "com.questcast.app"


def find() -> str | None:
    p = paths.adb_exe()
    if p:
        return str(p)
    return shutil.which("adb")


def run(adb: str, *args: str, timeout: float = 15) -> str:
    try:
        out = subprocess.run([adb, *args], capture_output=True, text=True, encoding="utf-8",
                             errors="replace", timeout=timeout, creationflags=NO_WINDOW)
    except subprocess.TimeoutExpired as e:
        raise StreamError(f"adb {' '.join(args[:3])} timed out") from e
    if out.returncode != 0:
        raise StreamError((out.stderr or out.stdout).strip() or f"adb {' '.join(args)} failed")
    return out.stdout


WIFI_PORT = 5555


@dataclass
class UsbDevice:
    """A device adb can talk to: over the USB cable, or over Wi-Fi after "Go wireless"."""
    serial: str
    state: str          # device | unauthorized | offline | ...
    model: str

    @property
    def is_quest(self) -> bool:
        return "quest" in self.model.lower()

    @property
    def wireless(self) -> bool:
        return ":" in self.serial

    @property
    def host(self) -> str:
        return self.serial.split(":")[0]


def list_devices(adb: str) -> list[UsbDevice]:
    out = run(adb, "devices", "-l", timeout=8)
    devices = []
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) < 2:
            continue
        serial, state = parts[0], parts[1]
        if "_adb-tls" in serial or serial.startswith("emulator-"):
            continue
        m = re.search(r"model:(\S+)", line)
        model = m.group(1).replace("_", " ") if m else ("Quest" if ":" in serial else "Android device")
        devices.append(UsbDevice(serial, state, model))
    return devices


def list_usb(adb: str) -> list[UsbDevice]:
    return [d for d in list_devices(adb) if not d.wireless]


def wifi_ip(adb: str, serial: str) -> str | None:
    out = run(adb, "-s", serial, "shell", "ip", "-f", "inet", "addr", "show", "wlan0")
    m = re.search(r"inet (\d+\.\d+\.\d+\.\d+)", out)
    return m.group(1) if m else None


def connect(adb: str, address: str, timeout: float = 6) -> bool:
    try:
        out = run(adb, "connect", address, timeout=timeout)
    except StreamError:
        return False
    if "connected to" not in out:
        return False
    try:
        return run(adb, "-s", address, "get-state", timeout=4).strip() == "device"
    except StreamError:
        return False


def go_wireless(adb: str, serial: str) -> str:
    """Switch a USB-connected headset to adb over Wi-Fi; returns the new 'ip:port' serial.
    Lasts until the headset reboots."""
    ip = wifi_ip(adb, serial)
    if not ip:
        raise StreamError(tr("The headset isn't connected to Wi-Fi."))
    address = f"{ip}:{WIFI_PORT}"
    run(adb, "-s", serial, "tcpip", str(WIFI_PORT))

    time.sleep(2)
    for _ in range(5):
        if connect(adb, address):
            return address
        time.sleep(1)
    raise StreamError(tr("Couldn't reach the headset at {ip}. Make sure this PC is on the same network "
                         "(guest networks often block devices from seeing each other).", ip=ip))


def display_size(adb: str, serial: str) -> tuple[int, int]:
    out = run(adb, "-s", serial, "shell", "wm", "size")
    m = re.search(r"Physical size:\s*(\d+)x(\d+)", out)
    if not m:
        raise StreamError(tr("Couldn't read the headset's display size."))
    return int(m.group(1)), int(m.group(2))


def model(adb: str, serial: str) -> str:
    return run(adb, "-s", serial, "shell", "getprop", "ro.product.model").strip() or "Quest"


def app_installed(adb: str, serial: str) -> bool:
    return APP_PACKAGE in run(adb, "-s", serial, "shell", "pm", "list", "packages", APP_PACKAGE)


def install_app(adb: str, serial: str, apk: str) -> None:
    out = run(adb, "-s", serial, "install", "-r", apk, timeout=180)
    if "Success" not in out:
        raise StreamError(out.strip() or "install failed")


def launch_app(adb: str, serial: str) -> None:
    run(adb, "-s", serial, "shell", "am", "start", "-n", f"{APP_PACKAGE}/.MainActivity")


def keep_display_on(adb: str, serial: str, on: bool) -> None:
    """Quest-only: disable/restore the proximity sensor so the display stays on unworn."""
    action = "com.oculus.vrpowermanager.prox_close" if on else "com.oculus.vrpowermanager.automation_disable"
    try:
        run(adb, "-s", serial, "shell", "am", "broadcast", "-a", action)
        if on:
            run(adb, "-s", serial, "shell", "input", "keyevent", "KEYCODE_WAKEUP")
    except StreamError:
        pass
