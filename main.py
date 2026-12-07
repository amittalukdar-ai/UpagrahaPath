"""UpagrahaPath - start the app.

Run:  python main.py
"""

import sys

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication
from skyfield.api import load

from app import APP_DISPLAY_NAME
from app.config import Settings
from app.i18n import T
from app.mainwindow import MainWindow, apply_font
from app.predict import Predictor
from app.resources import resource
from app.tle import TLEStore


def main() -> int:
    if sys.platform.startswith("win"):
        # Lets Windows show our own icon in the taskbar and on notifications.
        try:
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("UpagrahaPath.SatelliteTracker")
        except Exception:
            pass

    app = QApplication(sys.argv)
    app.setApplicationName(APP_DISPLAY_NAME)
    app.setOrganizationName("UpagrahaPath")
    app.setQuitOnLastWindowClosed(False)  # keep running in the tray for alerts
    icon = QIcon(resource("assets", "upagrahapath.png"))
    app.setWindowIcon(icon)

    settings = Settings.load()
    T.set_language(settings["language"])
    apply_font(app, settings["language"])

    ts = load.timescale()  # built-in time data, no download needed
    store = TLEStore(ts)
    store.load()

    window = MainWindow(app, settings, store, Predictor(ts, store), icon)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
