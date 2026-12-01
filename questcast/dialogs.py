"""Dialogs: pairing code entry, headset-app installer, settings."""
from __future__ import annotations

import threading
from dataclasses import asdict

from PySide6.QtCore import QObject, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QIntValidator, QKeyEvent
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QPushButton, QSlider,
                               QVBoxLayout)

from . import adb as adbmod
from . import i18n, lens, paths
from .i18n import tr
from .protocol import StreamError
from .settings import Settings


def _label(text: str, name: str = "", wrap: bool = True) -> QLabel:
    lb = QLabel(text)
    if name:
        lb.setObjectName(name)
    lb.setWordWrap(wrap)
    return lb


# ---------------------------------------------------------------- code entry

class _DigitEdit(QLineEdit):
    back = Signal()

    def keyPressEvent(self, e: QKeyEvent) -> None:  # noqa: N802
        if e.key() == Qt.Key_Backspace and not self.text():
            self.back.emit()
            return
        super().keyPressEvent(e)


class CodeDialog(QDialog):
    """'Enter the code shown in the headset' with four big digit boxes."""
    submitted = Signal(str)

    def __init__(self, headset_name: str, host: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Connect to headset"))
        self.setModal(True)
        self.setMinimumWidth(480)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(32, 28, 32, 24)
        lay.setSpacing(10)
        lay.addWidget(_label(tr("Connect to {name}", name=headset_name), "h1"))
        lay.addWidget(_label(tr("Type the 4-digit code shown in the headset's QuestCast window.  ({host})",
                                host=host), "muted"))

        row = QHBoxLayout()
        row.setSpacing(12)
        row.addStretch()
        self.digits: list[_DigitEdit] = []
        for i in range(4):
            d = _DigitEdit()
            d.setObjectName("digit")
            d.setMaxLength(1)
            d.setValidator(QIntValidator(0, 9, d))
            d.setAlignment(Qt.AlignCenter)
            d.setFixedSize(68, 82)
            d.textEdited.connect(lambda t, i=i: self._typed(i, t))
            d.back.connect(lambda i=i: self._back(i))
            self.digits.append(d)
            row.addWidget(d)
        row.addStretch()
        lay.addSpacing(14)
        lay.addLayout(row)
        lay.addSpacing(6)

        self.status = _label("", "muted")
        self.status.setAlignment(Qt.AlignCenter)
        self.status.setMinimumHeight(40)
        lay.addWidget(self.status)

        btns = QHBoxLayout()
        btns.addStretch()
        cancel = QPushButton(tr("Cancel"))
        cancel.clicked.connect(self.reject)
        self.ok = QPushButton(tr("Connect"))
        self.ok.setObjectName("primary")
        self.ok.setEnabled(False)
        self.ok.clicked.connect(self._submit)
        btns.addWidget(cancel)
        btns.addWidget(self.ok)
        lay.addLayout(btns)
        self.digits[0].setFocus()

    def code(self) -> str:
        return "".join(d.text() for d in self.digits)

    def _typed(self, i: int, text: str) -> None:
        # Pasting "1234" into the first box fills all four.
        if len(text) > 1 or (i == 0 and len(text) == 4):
            for j, ch in enumerate(text[:4]):
                self.digits[j].setText(ch)
        elif text and i < 3:
            self.digits[i + 1].setFocus()
            self.digits[i + 1].selectAll()
        self.ok.setEnabled(len(self.code()) == 4)
        if len(self.code()) == 4 and self.ok.isEnabled():
            self._submit()

    def _back(self, i: int) -> None:
        if i > 0:
            self.digits[i - 1].clear()
            self.digits[i - 1].setFocus()
        self.ok.setEnabled(False)

    def _submit(self) -> None:
        if len(self.code()) != 4:
            return
        self.set_busy(True)
        self.submitted.emit(self.code())

    def set_busy(self, busy: bool) -> None:
        for d in self.digits:
            d.setEnabled(not busy)
        self.ok.setEnabled(not busy and len(self.code()) == 4)
        if busy:
            self.status.setStyleSheet("")
            self.status.setText(tr("Connecting…"))

    def show_error(self, msg: str) -> None:
        self.set_busy(False)
        self.status.setStyleSheet("color: #ff8a8f;")
        self.status.setText(msg)
        for d in self.digits:
            d.clear()
        self.digits[0].setFocus()
        self.ok.setEnabled(False)


# ---------------------------------------------------------------- manual IP

class HostDialog(QDialog):
    def __init__(self, recent: list[str], parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Connect by IP address"))
        self.setMinimumWidth(440)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 24, 28, 20)
        lay.addWidget(_label(tr("Connect by IP address"), "h2"))
        lay.addWidget(_label(tr("The IP is shown under the code in the headset's QuestCast window. Use this if "
                                "the headset doesn't appear in the list automatically."), "muted"))
        self.edit = QLineEdit()
        self.edit.setPlaceholderText(tr("e.g. 192.168.1.42"))
        if recent:
            self.edit.setText(recent[0])
        lay.addSpacing(8)
        lay.addWidget(self.edit)
        btns = QHBoxLayout()
        btns.addStretch()
        cancel = QPushButton(tr("Cancel"))
        cancel.clicked.connect(self.reject)
        ok = QPushButton(tr("Next"))
        ok.setObjectName("primary")
        ok.clicked.connect(self.accept)
        btns.addWidget(cancel)
        btns.addWidget(ok)
        lay.addSpacing(8)
        lay.addLayout(btns)

    def host(self) -> str:
        return self.edit.text().strip()


# ---------------------------------------------------------------- install headset app

class _Bridge(QObject):
    done = Signal(bool, str)
    devices = Signal(list)


class InstallDialog(QDialog):
    """Installs QuestCast.apk on a USB-connected headset and opens it."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Install QuestCast on your headset"))
        self.setMinimumSize(560, 460)
        self.adb = adbmod.find()
        self.apk = paths.headset_apk()
        self.bridge = _Bridge()
        self.bridge.done.connect(self._done)
        self.bridge.devices.connect(self._fill)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 24, 28, 20)
        lay.setSpacing(8)
        lay.addWidget(_label(tr("Install the headset app"), "h1"))
        lay.addWidget(_label(tr("One-time setup. You need Developer Mode on the headset (Meta Horizon phone app → "
                                "Devices → your headset → Headset settings → Developer Mode)."), "muted"))
        steps = _label(tr("1.  Connect the headset to this PC with a USB-C cable.\n2.  Put the headset on and "
                          "accept “Allow USB debugging” (tick Always allow).\n3.  Pick it below and press Install."))
        steps.setContentsMargins(0, 8, 0, 8)
        lay.addWidget(steps)
        self.list = QListWidget()
        self.list.setMinimumHeight(110)
        self.list.setStyleSheet("QListWidget { background: #1a1f33; border-radius: 10px; padding: 6px; }")
        lay.addWidget(self.list)
        self.status = _label("", "muted")
        self.status.setMinimumHeight(48)
        lay.addWidget(self.status)
        btns = QHBoxLayout()
        refresh = QPushButton(tr("Refresh"))
        refresh.clicked.connect(self.refresh)
        btns.addWidget(refresh)
        btns.addStretch()
        close = QPushButton(tr("Close"))
        close.clicked.connect(self.accept)
        self.install = QPushButton(tr("Install"))
        self.install.setObjectName("primary")
        self.install.clicked.connect(self._install)
        btns.addWidget(close)
        btns.addWidget(self.install)
        lay.addLayout(btns)
        if not self.adb or not self.apk:
            self.status.setText(tr("This installation is missing adb or the headset app package."))
            self.install.setEnabled(False)
        else:
            self.refresh()

    def refresh(self) -> None:
        self.status.setText(tr("Looking for USB headsets…"))
        self.install.setEnabled(False)

        def work():
            try:
                self.bridge.devices.emit(adbmod.list_usb(self.adb))
            except StreamError as e:
                self.bridge.done.emit(False, str(e))
        threading.Thread(target=work, daemon=True).start()

    def _fill(self, devices: list) -> None:
        self.list.clear()
        for d in devices:
            label = f"{d.model}   ·   {d.serial}"
            if d.state == "unauthorized":
                label += "   —   " + tr("put the headset on and accept “Allow USB debugging”")
            elif d.state != "device":
                label += f"   —   {d.state}"
            it = QListWidgetItem(label)
            it.setData(Qt.UserRole, d)
            if d.state != "device":
                it.setFlags(it.flags() & ~Qt.ItemIsEnabled)
            self.list.addItem(it)
        ready = [i for i in range(self.list.count()) if self.list.item(i).flags() & Qt.ItemIsEnabled]
        if ready:
            self.list.setCurrentRow(ready[0])
            self.status.setText(tr("Ready to install."))
            self.install.setEnabled(True)
        elif devices:
            self.status.setText(tr("Accept the USB debugging prompt in the headset, then press Refresh."))
        else:
            self.status.setText(tr("No headset found over USB. Check the cable (it must carry data) and that "
                                   "Developer Mode is on, then press Refresh."))

    def _install(self) -> None:
        it = self.list.currentItem()
        if not it:
            return
        dev = it.data(Qt.UserRole)
        self.install.setEnabled(False)
        self.status.setText(tr("Installing on {model}…", model=dev.model))

        def work():
            try:
                adbmod.install_app(self.adb, dev.serial, str(self.apk))
                adbmod.launch_app(self.adb, dev.serial)
                self.bridge.done.emit(True, tr("Installed and opened! Put on the headset, allow screen sharing, "
                                               "and then pick the headset in QuestCast on this PC. You can "
                                               "unplug the cable now."))
            except StreamError as e:
                self.bridge.done.emit(False, tr("Install failed: {error}", error=e))
        threading.Thread(target=work, daemon=True).start()

    def _done(self, ok: bool, msg: str) -> None:
        self.status.setStyleSheet("" if ok else "color: #ff8a8f;")
        self.status.setText(msg)
        self.install.setEnabled(True)


# ---------------------------------------------------------------- settings

class SettingsDialog(QDialog):
    lensChanged = Signal(object)        # LensParams, live while sliders move
    qualityChanged = Signal()
    languageChanged = Signal(str)

    def __init__(self, settings: Settings, model: str | None, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.model = model or "Quest 3"
        self.setWindowTitle(tr("Settings"))
        self.setMinimumWidth(540)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 24, 28, 20)
        lay.setSpacing(10)
        head = QHBoxLayout()
        head.addWidget(_label(tr("Settings"), "h1"))
        head.addStretch()
        head.addWidget(QLabel(tr("Language")))
        self.lang = QComboBox()
        for code, name in i18n.LANGUAGES.items():
            self.lang.addItem(name, code)
        self.lang.setCurrentIndex(max(0, self.lang.findData(i18n.language())))
        self.lang.activated.connect(lambda _: self.languageChanged.emit(self.lang.currentData()))
        head.addWidget(self.lang)
        lay.addLayout(head)

        lay.addWidget(_label(tr("QUALITY"), "section"))
        qrow = QHBoxLayout()
        self.qgroup = QButtonGroup(self)
        for key, text in (("low", "Smooth\n6 Mbit/s · 30 fps"), ("balanced", "Balanced\n12 Mbit/s · 60 fps"),
                          ("high", "Sharp\n24 Mbit/s · 60 fps")):
            b = QPushButton(tr(text))
            b.setCheckable(True)
            b.setMinimumHeight(54)
            b.setProperty("key", key)
            b.setChecked(settings["quality"] == key)
            self.qgroup.addButton(b)
            qrow.addWidget(b)
        self.qgroup.buttonClicked.connect(self._quality)
        lay.addLayout(qrow)

        lay.addSpacing(6)
        lay.addWidget(_label(tr("LENS CORRECTION  ·  {model}", model=self.model), "section"))
        lay.addWidget(_label(tr("Straightens the fisheye look of the headset's raw picture. Adjust until straight "
                                "lines (door frames, windows) look straight and level."), "muted"))
        self.params = settings.lens_for(self.model)
        self.sliders = {}
        for key, text, lo, hi, scale in (("fov_deg", "Zoom (field of view)", 20, 70, 1),
                                         ("tmax_deg", "Correction strength", 40, 75, 2),
                                         ("mix", "Fisheye ↔ flat", 0, 100, 100),
                                         ("roll_deg", "Eye rotation (tilt)", -40, 40, 2)):
            row = QHBoxLayout()
            name = QLabel(tr(text))
            name.setMinimumWidth(190)
            s = QSlider(Qt.Horizontal)
            s.setRange(int(lo * scale), int(hi * scale))
            s.setValue(int(getattr(self.params, key) * scale))
            s.valueChanged.connect(lambda v, k=key, sc=scale: self._lens(k, v / sc))
            row.addWidget(name)
            row.addWidget(s)
            self.sliders[key] = (s, scale)
            lay.addLayout(row)
        reset = QPushButton(tr("Reset lens settings"))
        reset.setObjectName("link")
        reset.clicked.connect(self._reset)
        lay.addWidget(reset)

        lay.addSpacing(6)
        lay.addWidget(_label(tr("OTHER"), "section"))
        self.keep = QCheckBox(tr("Keep the headset display on when nobody wears it (USB only)"))
        self.keep.setChecked(bool(settings["keepDisplayOn"]))
        self.keep.toggled.connect(lambda v: settings.__setitem__("keepDisplayOn", v))
        lay.addWidget(self.keep)
        rrow = QHBoxLayout()
        self.rec_dir = QLabel()
        self.rec_dir.setObjectName("muted")
        self._show_dir(settings["recordDir"])
        change = QPushButton(tr("Change…"))
        change.clicked.connect(self._pick_dir)
        rrow.addWidget(QLabel(tr("Recordings & screenshots:")))
        rrow.addWidget(self.rec_dir, 1)
        rrow.addWidget(change)
        lay.addLayout(rrow)

        btns = QHBoxLayout()
        logs = QPushButton(tr("Open log folder (for bug reports)"))
        logs.setObjectName("link")
        logs.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(paths.data_dir()))))
        btns.addWidget(logs)
        btns.addStretch()
        done = QPushButton(tr("Done"))
        done.setObjectName("primary")
        done.clicked.connect(self.accept)
        btns.addWidget(done)
        lay.addSpacing(8)
        lay.addLayout(btns)

    def _quality(self, b) -> None:
        self.settings["quality"] = b.property("key")
        self.qualityChanged.emit()

    def _lens(self, key: str, value: float) -> None:
        setattr(self.params, key, value)
        self.params.clamp()
        self.settings.save_lens(self.model, self.params)
        self.lensChanged.emit(lens.LensParams(**asdict(self.params)))

    def _reset(self) -> None:
        self.params = lens.defaults_for(self.model)
        for key, (s, scale) in self.sliders.items():
            s.blockSignals(True)
            s.setValue(int(getattr(self.params, key) * scale))
            s.blockSignals(False)
        self.settings.save_lens(self.model, self.params)
        self.lensChanged.emit(lens.LensParams(**asdict(self.params)))

    def _show_dir(self, d: str) -> None:
        self.rec_dir.setToolTip(d)
        self.rec_dir.setText(self.rec_dir.fontMetrics().elidedText(d, Qt.ElideMiddle, 260))

    def _pick_dir(self) -> None:
        d = QFileDialog.getExistingDirectory(self, tr("Folder for recordings"), self.settings["recordDir"])
        if d:
            self.settings["recordDir"] = d
            self._show_dir(d)
