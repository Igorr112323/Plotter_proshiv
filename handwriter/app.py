"""Application entry point."""

from __future__ import annotations

import sys


def main() -> int:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    from .gui.main_window import MainWindow
    from .gui.style import APP_QSS

    app = QApplication(sys.argv)
    app.setApplicationName("PlotterText")
    app.setOrganizationName("PlotterText")
    app.setStyleSheet(APP_QSS)

    icon_path = __import__("os").path.join(
        __import__("os").path.dirname(__import__("os").path.abspath(__file__)),
        "assets", "icon.png")
    try:
        app.setWindowIcon(QIcon(icon_path))
    except Exception:
        pass

    win = MainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
