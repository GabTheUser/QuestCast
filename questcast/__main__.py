"""Start the QuestCast PC app:  python -m questcast"""
from __future__ import annotations

import sys
import threading
import time


class _Tee:
    """Copies everything printed (and every crash trace) into questcast.log for bug reports."""

    def __init__(self, original, logfile):
        self.original, self.logfile = original, logfile
        self.lock = threading.Lock()

    def write(self, text: str) -> int:
        with self.lock:
            if self.original:
                try:
                    self.original.write(text)
                except (OSError, ValueError):
                    pass
            try:
                self.logfile.write(text)
                self.logfile.flush()
            except (OSError, ValueError):
                pass
        return len(text)

    def flush(self) -> None:
        pass


def _start_log() -> None:
    from . import __version__, paths
    path = paths.data_dir() / "questcast.log"
    try:
        if path.exists() and path.stat().st_size > 2_000_000:
            path.replace(path.with_suffix(".old.log"))
        f = open(path, "a", encoding="utf-8")  # noqa: SIM115 - kept open for the app's lifetime
    except OSError:
        return
    sys.stdout = _Tee(sys.stdout, f)
    sys.stderr = _Tee(sys.stderr, f)
    import platform
    print(f"\n=== QuestCast {__version__} started {time.strftime('%Y-%m-%d %H:%M:%S')} "
          f"on {platform.platform()} ===", flush=True)


def main() -> int:
    _start_log()
    import argparse
    ap = argparse.ArgumentParser(prog="QuestCast", description="See your Meta Quest's view on this PC.")
    ap.add_argument("--connect", metavar="HOST[:PORT]", help="connect to a headset app at this address on start")
    ap.add_argument("--code", help="the 4-digit code shown in the headset (with --connect)")
    args, qt_args = ap.parse_known_args()

    from PySide6.QtCore import Qt
    from PySide6.QtGui import QSurfaceFormat
    from PySide6.QtWidgets import QApplication

    # The video view needs desktop OpenGL 3.3 (core profile) for its shader.
    fmt = QSurfaceFormat()
    fmt.setVersion(3, 3)
    fmt.setProfile(QSurfaceFormat.CoreProfile)
    fmt.setSwapInterval(1)
    QSurfaceFormat.setDefaultFormat(fmt)
    QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)

    app = QApplication([sys.argv[0], *qt_args])
    app.setApplicationName("QuestCast")
    app.setOrganizationName("QuestCast")

    from . import i18n
    from .settings import Settings
    i18n.set_language(Settings()["language"] or i18n.system_language())
    if i18n.language() != "en":      # Qt's own texts (Yes/No buttons, file dialogs)
        from PySide6.QtCore import QLibraryInfo, QTranslator
        qt_tr = QTranslator(app)
        if qt_tr.load(f"qtbase_{i18n.language()}", QLibraryInfo.path(QLibraryInfo.TranslationsPath)):
            app.installTranslator(qt_tr)

    from .main_window import MainWindow
    from .style import QSS
    app.setStyleSheet(QSS)

    try:  # taskbar groups and icon for our own app instead of python.exe
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("QuestCast.PC")
    except (AttributeError, OSError):
        pass

    win = MainWindow()
    win.show()
    if args.connect:
        from .session import Target
        host, _, port = args.connect.partition(":")
        target = Target("wifi", host, host, port=int(port) if port else 50556)
        if args.code:
            win.start_session(target, args.code)
        else:
            win.ask_code(target)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
