"""Main window: headset list on the left, welcome guide or live view on the right."""
from __future__ import annotations

import threading
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QKeySequence, QPainter, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                               QMainWindow, QMessageBox, QPushButton, QSlider, QStackedWidget,
                               QToolButton, QVBoxLayout, QWidget)

from . import __version__, paths
from . import adb as adbmod
from . import i18n
from .dialogs import CodeDialog, HostDialog, InstallDialog, SettingsDialog
from .i18n import tr
from .media import FrameSlot
from .session import Session, Target
from .settings import Settings
from .style import ACCENT, AMBER, GREEN
from .video_widget import VideoWidget
from .wifi_source import Discovery, WifiHeadset

ICON_FONT = "Segoe MDL2 Assets"
G_SETTINGS, G_CAMERA = "", ""


def fullscreen_icon() -> QIcon:
    """Four corner brackets, drawn so it doesn't depend on an icon font."""
    pm = QPixmap(40, 40)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    pen = QPen(QColor("#E8EBF4"), 3.2)
    pen.setCapStyle(Qt.RoundCap)
    p.setPen(pen)
    a, b, n = 8, 32, 9
    for x, y, dx, dy in ((a, a, 1, 1), (b, a, -1, 1), (a, b, 1, -1), (b, b, -1, -1)):
        p.drawLine(x, y, x + dx * n, y)
        p.drawLine(x, y, x, y + dy * n)
    p.end()
    return QIcon(pm)


def glyph_button(glyph: str, tip: str) -> QToolButton:
    b = QToolButton()
    b.setText(glyph)
    b.setFont(QFont(ICON_FONT, 13))
    b.setToolTip(tip)
    b.setCursor(Qt.PointingHandCursor)
    return b


def restart_app() -> None:
    """Start a fresh copy of QuestCast (exe or source) and quit this one."""
    import sys
    from PySide6.QtCore import QCoreApplication, QProcess
    args = sys.argv[1:] if paths.FROZEN else sys.argv
    QProcess.startDetached(sys.executable, args)
    QCoreApplication.quit()


class _Bridge(QObject):
    wifi = Signal(list)
    usb = Signal(list)
    wireless = Signal(bool, str, str)     # ok, address or error, model


class UsbWatcher(threading.Thread):
    """Polls adb for headsets on the cable or on wireless adb, and quietly reconnects to
    headsets that were switched to wireless earlier (works until the headset reboots)."""

    def __init__(self, emit, remembered) -> None:
        super().__init__(daemon=True)
        self.emit = emit
        self.remembered = remembered          # callable -> list of 'ip:port'
        self.adb = adbmod.find()
        self._stop = threading.Event()

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:
        last = None
        last_retry = 0.0
        while self.adb and not self._stop.is_set():
            try:
                devs = adbmod.list_devices(self.adb)
            except Exception:  # noqa: BLE001 - adb hiccups are not fatal
                devs = []
            if time.monotonic() - last_retry > 10:
                last_retry = time.monotonic()
                present = {d.serial for d in devs if d.state == "device"}
                for addr in self.remembered():
                    if addr not in present and adbmod.connect(self.adb, addr, timeout=3):
                        devs = adbmod.list_devices(self.adb)
            key = [(d.serial, d.state) for d in devs]
            if key != last:
                last = key
                self.emit(devs)
            self._stop.wait(2.0)


class DeviceItem(QWidget):
    def __init__(self, title: str, subtitle: str, badge: str, badge_color: str):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        col = QVBoxLayout()
        col.setSpacing(1)
        t = QLabel(title)
        t.setStyleSheet("font-weight: 600; font-size: 10.5pt; background: transparent;")
        s = QLabel(subtitle)
        s.setStyleSheet("color: #98a1bc; font-size: 9pt; background: transparent;")
        s.setWordWrap(True)
        col.addWidget(t)
        col.addWidget(s)
        lay.addLayout(col, 1)
        b = QLabel(badge)
        b.setStyleSheet(f"color: {badge_color}; border: 1px solid {badge_color}; border-radius: 8px;"
                        f"padding: 1px 7px; font-size: 8.5pt; font-weight: 600; background: transparent;")
        lay.addWidget(b, 0, Qt.AlignTop)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.settings = Settings()
        self.slot = FrameSlot()
        self.session: Session | None = None
        self.code_dialog: CodeDialog | None = None
        self.wifi_headsets: list[WifiHeadset] = []
        self.usb_devices: list = []
        self.rec_started = 0.0
        self.user_disconnect = False

        self.setWindowTitle("QuestCast")
        icon = paths.icon()
        if icon:
            self.setWindowIcon(QIcon(str(icon)))
        self.resize(1280, 800)
        self.setMinimumSize(900, 560)

        root = QWidget()
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        self.sidebar = self._build_sidebar()
        h.addWidget(self.sidebar)
        content = QWidget()
        content.setObjectName("content")
        v = QVBoxLayout(content)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_welcome())
        self.stack.addWidget(self._build_player())
        v.addWidget(self.stack)
        h.addWidget(content, 1)
        self.setCentralWidget(root)

        self.toast = QLabel(content)
        self.toast.setObjectName("toast")
        self.toast.setWordWrap(True)
        self.toast.hide()
        self.toast_timer = QTimer(self, singleShot=True, timeout=self.toast.hide)

        self.status_timer = QTimer(self, timeout=self._refresh_status)
        self.status_timer.start(500)
        self.view_timer = QTimer(self, singleShot=True, timeout=self._apply_view_change)

        QShortcut(QKeySequence(Qt.Key_Escape), self, activated=self._escape)
        QShortcut(QKeySequence(Qt.Key_F11), self, activated=self.toggle_fullscreen)

        self.bridge = _Bridge()
        self.bridge.wifi.connect(self._on_wifi_list)
        self.bridge.usb.connect(self._on_usb_list)
        self.bridge.wireless.connect(self._wireless_done)
        self.discovery = Discovery(self.bridge.wifi.emit)
        self.discovery.start()
        self.usb_watcher = UsbWatcher(self.bridge.usb.emit, lambda: list(self.settings["adbWifi"]))
        self.usb_watcher.start()
        self._rebuild_list()

    # ================================================================ layout
    def _build_sidebar(self) -> QFrame:
        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(300)
        v = QVBoxLayout(side)
        v.setContentsMargins(18, 20, 18, 16)
        v.setSpacing(10)
        top = QHBoxLayout()
        icon = paths.icon()
        if icon:
            lg = QLabel()
            lg.setPixmap(QPixmap(str(icon)).scaled(34, 34, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            top.addWidget(lg)
        title = QLabel("QuestCast")
        title.setObjectName("appTitle")
        top.addWidget(title)
        top.addStretch()
        gear = glyph_button(G_SETTINGS, tr("Settings"))
        gear.clicked.connect(self.open_settings)
        top.addWidget(gear)
        v.addLayout(top)
        v.addSpacing(10)

        sec = QHBoxLayout()
        lb = QLabel(tr("HEADSETS"))
        lb.setObjectName("section")
        sec.addWidget(lb)
        sec.addStretch()
        v.addLayout(sec)
        self.devices = QListWidget()
        self.devices.setSelectionMode(QListWidget.SingleSelection)
        self.devices.itemClicked.connect(self._on_device_clicked)
        self.devices.setCursor(Qt.PointingHandCursor)
        v.addWidget(self.devices, 1)
        self.searching = QLabel(tr("Searching your network…\nOpen QuestCast in the headset."))
        self.searching.setObjectName("muted")
        self.searching.setAlignment(Qt.AlignCenter)
        v.addWidget(self.searching)

        ip = QPushButton("  " + tr("Connect by IP address…"))
        ip.setObjectName("link")
        ip.clicked.connect(self.connect_by_ip)
        v.addWidget(ip)
        inst = QPushButton("  " + tr("Install the headset app (USB)…"))
        inst.setObjectName("link")
        inst.clicked.connect(self.open_installer)
        v.addWidget(inst)
        bottom = QHBoxLayout()
        ver = QLabel(f"v{__version__}")
        ver.setObjectName("muted")
        ver.setStyleSheet("font-size: 8pt;")
        bottom.addWidget(ver)
        bottom.addStretch()
        self.lang_group = QButtonGroup(self)
        for code in i18n.LANGUAGES:
            b = QPushButton(code.upper())
            b.setCheckable(True)
            b.setChecked(code == i18n.language())
            b.setFixedSize(40, 26)
            b.setStyleSheet("padding: 0; font-size: 8.5pt;")
            b.setToolTip(i18n.LANGUAGES[code])
            b.clicked.connect(lambda _=False, c=code: self.change_language(c))
            self.lang_group.addButton(b)
            bottom.addWidget(b)
        v.addLayout(bottom)
        return side

    def _build_welcome(self) -> QWidget:
        w = QWidget()
        outer = QVBoxLayout(w)
        outer.setContentsMargins(60, 50, 60, 40)
        outer.addStretch(1)
        h1 = QLabel(tr("See your Quest on this PC"))
        h1.setObjectName("h1")
        h1.setStyleSheet("font-size: 24pt;")
        outer.addWidget(h1)
        sub = QLabel(tr("Stream what you see in the headset to this computer, over Wi-Fi or a USB cable."))
        sub.setObjectName("muted")
        sub.setStyleSheet("font-size: 11.5pt;")
        outer.addWidget(sub)
        outer.addSpacing(26)

        steps = [
            (tr("Install QuestCast on the headset"), tr("One-time setup over a USB cable (Developer Mode needed)."),
             tr("Install headset app…"), self.open_installer),
            (tr("Open QuestCast in the headset"), tr("App Library → Unknown Sources → QuestCast. Allow screen "
                                                     "sharing when asked. It shows a 4-digit code."), None, None),
            (tr("Pick your headset on the left"), tr("Type the code from the headset. Both devices must be on the "
                                                     "same Wi-Fi. With a USB cable plugged in you can also pick the "
                                                     "USB entry – no code or app needed."), None, None),
        ]
        for i, (title, text, btn, slot) in enumerate(steps, 1):
            card = QFrame()
            card.setObjectName("card")
            row = QHBoxLayout(card)
            row.setContentsMargins(20, 16, 20, 16)
            row.setSpacing(16)
            num = QLabel(str(i))
            num.setObjectName("stepNum")
            num.setAlignment(Qt.AlignCenter)
            row.addWidget(num, 0, Qt.AlignTop)
            col = QVBoxLayout()
            t = QLabel(title)
            t.setObjectName("h2")
            d = QLabel(text)
            d.setObjectName("muted")
            d.setWordWrap(True)
            col.addWidget(t)
            col.addWidget(d)
            row.addLayout(col, 1)
            if btn:
                b = QPushButton(btn)
                b.clicked.connect(slot)
                row.addWidget(b, 0, Qt.AlignVCenter)
            outer.addWidget(card)
            outer.addSpacing(10)
        outer.addStretch(2)
        return w

    def _build_player(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.video = VideoWidget(self.slot)
        self.video.doubleClicked.connect(self.toggle_fullscreen)
        self.video.wheelZoom.connect(self._wheel_zoom)
        v.addWidget(self.video, 1)

        bar = QFrame()
        bar.setObjectName("toolbar")
        self.toolbar = bar
        h = QHBoxLayout(bar)
        h.setContentsMargins(14, 8, 14, 8)
        h.setSpacing(8)
        self.chip = QLabel("")
        self.chip.setObjectName("chip")
        self.chip.setMinimumWidth(self.chip.fontMetrics().horizontalAdvance(
            tr("●  Live  {fps} fps · {mbps} Mbit/s", fps="60", mbps="12.0")) + 30)
        h.addWidget(self.chip)
        h.addStretch()

        self.eye_combo = QComboBox()
        for key, text in (("left", "Left eye"), ("right", "Right eye"), ("both", "Both")):
            self.eye_combo.addItem(tr(text), key)
        self.eye_combo.setCurrentIndex(max(0, self.eye_combo.findData(self.settings["eye"])))
        self.eye_combo.setToolTip(tr("Which eye's view to show"))
        self.eye_combo.activated.connect(lambda _: self._set_eye(self.eye_combo.currentData()))
        h.addWidget(self.eye_combo)
        self.fix_btn = QPushButton(tr("Lens fix"))
        self.fix_btn.setCheckable(True)
        self.fix_btn.setChecked(bool(self.settings["correction"]))
        self.fix_btn.setToolTip(tr("Straighten the headset's fisheye picture"))
        self.fix_btn.toggled.connect(self._set_correction)
        h.addWidget(self.fix_btn)
        self.zoom = QSlider(Qt.Horizontal)
        self.zoom.setRange(20, 70)
        self.zoom.setFixedWidth(110)
        self.zoom.setInvertedAppearance(True)
        self.zoom.setToolTip(tr("Zoom (or use the mouse wheel on the picture)"))
        self.zoom.valueChanged.connect(self._zoom_changed)
        h.addWidget(self.zoom)

        sep = QFrame()
        sep.setFixedWidth(1)
        sep.setStyleSheet("background: #2e3555;")
        h.addWidget(sep)
        self.rec_btn = QPushButton(tr("●  Record"))
        self.rec_btn.setObjectName("rec")
        self.rec_btn.setCheckable(True)
        self.rec_btn.toggled.connect(self._toggle_record)
        h.addWidget(self.rec_btn)
        shot = glyph_button(G_CAMERA, tr("Save a screenshot"))
        shot.clicked.connect(self.screenshot)
        h.addWidget(shot)
        full = QToolButton()
        full.setIcon(fullscreen_icon())
        full.setIconSize(QSize(20, 20))
        full.setToolTip(tr("Fullscreen (F11 or double-click the picture)"))
        full.setCursor(Qt.PointingHandCursor)
        full.clicked.connect(self.toggle_fullscreen)
        h.addWidget(full)
        self.wireless_btn = QPushButton(tr("Go wireless"))
        self.wireless_btn.setObjectName("primary")
        self.wireless_btn.setToolTip(tr("Switch this USB headset to Wi-Fi, then unplug the cable. No headset app "
                                        "needed. After the headset restarts, plug in once more."))
        self.wireless_btn.clicked.connect(self.go_wireless)
        self.wireless_btn.hide()
        h.addWidget(self.wireless_btn)
        disc = QPushButton(tr("Disconnect"))
        disc.setObjectName("danger")
        disc.clicked.connect(self.disconnect)
        h.addWidget(disc)
        v.addWidget(bar)
        return w

    # ================================================================ device list
    def _on_wifi_list(self, items: list) -> None:
        self.wifi_headsets = items
        self._rebuild_list()

    def _on_usb_list(self, items: list) -> None:
        self.usb_devices = items
        self._rebuild_list()

    def _rebuild_list(self) -> None:
        current = self.session.target.kind + ":" + self.session.target.id if self.session else None
        self.devices.clear()
        for hs in self.wifi_headsets:
            key = f"wifi:{hs.host}"
            live = key == current or (self.session is not None and self.session.target.kind == "wifi"
                                      and hs.busy and hs.name == self.session.target.name)
            sub = f"Wi-Fi · {hs.host}" + ("  ·  " + tr("streaming here") if live
                                          else "  ·  " + tr("busy") if hs.busy else "")
            self._add_item(key, ("wifi", hs), hs.name, sub, "Wi-Fi", ACCENT)
        for d in self.usb_devices:
            key = f"usb:{d.serial}"
            here = "  ·  " + tr("streaming here") if key == current else ""
            if d.wireless:
                if d.state != "device":
                    continue
                self._add_item(key, ("usb", d), d.model, tr("Wireless · {host} · no app needed", host=d.host) + here,
                               "Wi-Fi", GREEN)
                continue
            if d.state == "device":
                sub = tr("USB cable · no app needed") + here
            elif d.state == "unauthorized":
                sub = tr("Put the headset on and allow USB debugging")
            else:
                sub = f"USB · {d.state}"
            self._add_item(key, ("usb", d), d.model, sub, "USB", GREEN if d.state == "device" else AMBER)
        self.searching.setVisible(self.devices.count() == 0)

    def _add_item(self, key: str, data, title: str, sub: str, badge: str, color: str) -> None:
        it = QListWidgetItem()
        it.setData(Qt.UserRole, data)
        w = DeviceItem(title, sub, badge, color)
        it.setSizeHint(QSize(0, w.sizeHint().height() + 4))
        self.devices.addItem(it)
        self.devices.setItemWidget(it, w)
        if self.session and key == f"{self.session.target.kind}:{self.session.target.id}":
            it.setSelected(True)

    def _on_device_clicked(self, item: QListWidgetItem) -> None:
        # Handle after the click finishes: connecting rebuilds the list, which deletes this item.
        data = item.data(Qt.UserRole)
        QTimer.singleShot(0, lambda: self._handle_device(data))

    def _handle_device(self, data) -> None:
        kind, obj = data
        if kind == "wifi":
            if self.session and self.session.target.kind == "wifi" and self.session.target.id == obj.host:
                return
            self.ask_code(Target("wifi", obj.host, obj.name, obj.model, obj.port))
        else:
            if obj.state == "unauthorized":
                QMessageBox.information(self, tr("Allow USB debugging"),
                                        tr("Put the headset on and accept “Allow USB debugging” "
                                           "(tick “Always allow from this computer”)."))
                return
            if obj.state != "device":
                return
            if self.session and self.session.target.kind == "usb" and self.session.target.id == obj.serial:
                return
            self.start_session(Target("usb", obj.serial, obj.model, obj.model))

    # ================================================================ connecting
    def ask_code(self, target: Target) -> None:
        dlg = CodeDialog(target.name, target.id, self)
        self.code_dialog = dlg

        def submitted(code: str) -> None:
            self.start_session(target, code)
        dlg.submitted.connect(submitted)
        dlg.rejected.connect(self._code_cancelled)
        dlg.show()

    def _code_cancelled(self) -> None:
        self.code_dialog = None
        if self.session and self.session.worker.is_alive() and not self.session.worker.ever_live:
            self.disconnect()

    def connect_by_ip(self) -> None:
        dlg = HostDialog(self.settings["manualHosts"], self)
        if dlg.exec() and dlg.host():
            host = dlg.host()
            self.settings.remember_host(host)
            self.ask_code(Target("wifi", host, host))

    def start_session(self, target: Target, code: str = "") -> None:
        self.stop_session()
        self.user_disconnect = False
        self.slot.clear()
        self.video.clear()
        s = Session(target, self.settings, self.slot, code)
        s.event.connect(self._on_session_event)
        self.session = s
        self.wireless_btn.setVisible(target.kind == "usb" and ":" not in target.id)
        self.wireless_btn.setEnabled(True)
        self.wireless_btn.setText(tr("Go wireless"))
        self._sync_view()
        s.start()
        if target.kind == "usb":
            self.stack.setCurrentIndex(1)
        self._rebuild_list()

    def stop_session(self) -> None:
        if self.session:
            if self.rec_btn.isChecked():
                self.rec_btn.setChecked(False)
            self.session.event.disconnect(self._on_session_event)
            self.session.stop()
            self.session = None

    def disconnect(self) -> None:
        self.user_disconnect = True
        self.stop_session()
        self.exit_fullscreen()
        self.stack.setCurrentIndex(0)
        self.slot.clear()
        self.video.clear()
        self._rebuild_list()

    def _on_session_event(self, name: str, value) -> None:
        s = self.session
        if s is None or self.sender() is not s:
            return
        if name in ("status", "error", "layout", "session"):
            print(f"[{s.target.kind}:{s.target.id}] {name}: {value}", flush=True)
        if name == "status" and value == "live":
            if self.code_dialog:
                self.code_dialog.accept()
                self.code_dialog = None
            self.stack.setCurrentIndex(1)
            self._rebuild_list()
        elif name == "error":
            msg, fatal = value
            if fatal:
                if self.code_dialog:
                    self.code_dialog.show_error(msg)
                    self.stop_session()
                else:
                    self.disconnect()
                    QMessageBox.warning(self, "QuestCast", msg)
            else:
                self.show_toast(msg)
        elif name == "geometry" or name == "layout":
            self._sync_view()
        elif name == "status" and value == "stopped" and not self.user_disconnect and self.stack.currentIndex() == 1:
            pass

    # ================================================================ view controls
    def _sync_view(self) -> None:
        s = self.session
        if not s:
            return
        stereo = s.geom is not None and s.layout == "stereo"
        self.eye_combo.setEnabled(stereo)
        self.fix_btn.setEnabled(stereo)
        self.zoom.setEnabled(stereo)
        if stereo:
            self.zoom.blockSignals(True)
            self.zoom.setValue(int(s.geom.params.fov_deg))
            self.zoom.blockSignals(False)
        self.video.configure(s.geom, "stereo" if stereo else "flat", self.fix_btn.isChecked())

    def _set_eye(self, eye: str) -> None:
        self.settings["eye"] = eye
        if self.session:
            self.session.set_eye(eye)
            self._sync_view()

    def _set_correction(self, on: bool) -> None:
        self.settings["correction"] = on
        self._sync_view()

    def _zoom_changed(self, value: int) -> None:
        s = self.session
        if not s or not s.geom:
            return
        s.geom.params.fov_deg = float(value)
        self.settings.save_lens(s.model, s.geom.params)
        self.video.update()
        self.view_timer.start(400)      # debounce: re-crop once the user stops dragging

    def _wheel_zoom(self, step: int) -> None:
        if self.zoom.isEnabled():
            self.zoom.setValue(self.zoom.value() - 2 * step)

    def _apply_view_change(self) -> None:
        if self.session:
            self.session.refresh_crop()

    # ================================================================ status
    def _refresh_status(self) -> None:
        s = self.session
        if not s:
            return
        w = s.worker
        if w.ever_live and w.fps > 0 and time.monotonic() - w.last_frame < 3:
            text, color = tr("●  Live  {fps} fps · {mbps} Mbit/s", fps=f"{w.fps:.0f}", mbps=f"{w.mbps:.1f}"), GREEN
        elif w.ever_live and w.source is not None and time.monotonic() - max(w.last_frame, 1) > 3 and w.fps == 0 \
                and w.is_alive() and not w.restart.is_set():
            text, color = tr("No picture – is the headset asleep? Put it on."), AMBER
        elif w.ever_live:
            text, color = tr("Reconnecting…"), AMBER
        else:
            text, color = tr("Connecting…"), AMBER
        if s.target.kind == "wifi" and s.layout is None and w.ever_live:
            text += "  ·  " + tr("detecting view")
        self.chip.setText(text)
        self.chip.setStyleSheet(f"color: {color}; border: 1px solid {color};")
        if self.rec_btn.isChecked():
            secs = int(time.monotonic() - self.rec_started)
            self.rec_btn.setText(tr("■  Stop  {time}", time=f"{secs // 60:02d}:{secs % 60:02d}"))

    def show_toast(self, text: str, ms: int = 4000) -> None:
        self.toast.setText(text)
        self.toast.adjustSize()
        parent = self.toast.parentWidget()
        self.toast.setMaximumWidth(min(640, parent.width() - 40))
        self.toast.adjustSize()
        bottom = 70 if self.stack.currentIndex() == 1 and self.toolbar.isVisible() else 24
        self.toast.move((parent.width() - self.toast.width()) // 2, parent.height() - self.toast.height() - bottom)
        self.toast.raise_()
        self.toast.show()
        self.toast_timer.start(ms)

    # ================================================================ actions
    def _output_dir(self) -> Path:
        d = Path(self.settings["recordDir"])
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _toggle_record(self, on: bool) -> None:
        s = self.session
        if on:
            if not s or not s.worker.ever_live:
                self.rec_btn.setChecked(False)
                return
            path = self._output_dir() / f"QuestCast-{datetime.now():%Y-%m-%d_%H-%M-%S}.mp4"
            try:
                s.worker.start_recording(path)
            except Exception as e:  # noqa: BLE001
                self.rec_btn.setChecked(False)
                self.show_toast(tr("Couldn't start recording: {error}", error=e))
                return
            self.rec_started = time.monotonic()
        else:
            self.rec_btn.setText(tr("●  Record"))
            path = s.worker.stop_recording() if s else None
            if path and path.exists():
                self.show_toast(tr("Recording saved: {path}", path=path))

    def screenshot(self) -> None:
        if not self.video.has_picture():
            return
        img = self.video.grab_image()
        path = self._output_dir() / f"QuestCast-{datetime.now():%Y-%m-%d_%H-%M-%S}.png"
        img.save(str(path))
        self.show_toast(tr("Screenshot saved: {path}", path=path))

    def open_settings(self) -> None:
        model = self.session.model if self.session else None
        dlg = SettingsDialog(self.settings, model, self)
        dlg.lensChanged.connect(self._lens_from_settings)
        dlg.qualityChanged.connect(lambda: self.session and self.session.requality())
        dlg.languageChanged.connect(self.change_language)
        dlg.exec()

    def _lens_from_settings(self, params) -> None:
        if self.session and self.session.geom:
            self.session.geom.params = params
            self._sync_view()
            self.view_timer.start(400)

    def go_wireless(self) -> None:
        s = self.session
        if not s or s.target.kind != "usb":
            return
        serial, model, adb = s.target.id, s.model, adbmod.find()
        self.wireless_btn.setEnabled(False)
        self.wireless_btn.setText(tr("Switching…"))

        def work():
            try:
                self.bridge.wireless.emit(True, adbmod.go_wireless(adb, serial), model)
            except Exception as e:  # noqa: BLE001
                self.bridge.wireless.emit(False, str(e), model)
        threading.Thread(target=work, daemon=True).start()

    def _wireless_done(self, ok: bool, value: str, model: str) -> None:
        self.wireless_btn.setText(tr("Go wireless"))
        self.wireless_btn.setEnabled(True)
        if not ok:
            QMessageBox.warning(self, tr("Go wireless"), value)
            return
        hosts = [value] + [h for h in self.settings["adbWifi"] if h != value]
        self.settings["adbWifi"] = hosts[:4]
        self.start_session(Target("usb", value, model, model))
        self.show_toast(tr("Wireless now – you can unplug the cable. After the headset restarts, plug it in "
                           "once and press Go wireless again."), 7000)

    def change_language(self, code: str) -> None:
        if code == i18n.language():
            return
        self.settings["language"] = code
        i18n.set_language(code)      # so the question below is already in the new language
        for b in self.lang_group.buttons():
            b.setChecked(b.text().lower() == code)
        answer = QMessageBox.question(self, "QuestCast", tr("Restart QuestCast now to switch the language?"))
        if answer == QMessageBox.Yes:
            self.close()
            restart_app()

    def open_installer(self) -> None:
        InstallDialog(self).exec()

    def toggle_fullscreen(self) -> None:
        if self.isFullScreen():
            self.exit_fullscreen()
        elif self.stack.currentIndex() == 1:
            self.sidebar.hide()
            self.toolbar.hide()
            self.showFullScreen()

    def exit_fullscreen(self) -> None:
        if self.isFullScreen():
            self.showNormal()
        self.sidebar.show()
        self.toolbar.show()

    def _escape(self) -> None:
        if self.isFullScreen():
            self.exit_fullscreen()

    def closeEvent(self, e) -> None:  # noqa: N802
        self.stop_session()
        self.discovery.stop()
        self.usb_watcher.stop()
        super().closeEvent(e)
