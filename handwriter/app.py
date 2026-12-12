"""Application entry point."""

from __future__ import annotations

import sys


def main() -> int:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QIcon, QPalette
    from PySide6.QtWidgets import QApplication

    from .gui.main_window import MainWindow
    from .gui.style import APP_QSS

    app = QApplication(sys.argv)
    app.setApplicationName("PlotterText")
    app.setOrganizationName("PlotterText")

    # светлая тема принудительно (чтобы тёмная тема Windows не «протекала»)
    app.setStyle("Fusion")
    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, QColor("#f5f5f7"))
    pal.setColor(QPalette.ColorRole.WindowText, QColor("#1d1d1f"))
    pal.setColor(QPalette.ColorRole.Base, QColor("#ffffff"))
    pal.setColor(QPalette.ColorRole.AlternateBase, QColor("#f5f5f7"))
    pal.setColor(QPalette.ColorRole.Text, QColor("#1d1d1f"))
    pal.setColor(QPalette.ColorRole.Button, QColor("#ffffff"))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor("#1d1d1f"))
    pal.setColor(QPalette.ColorRole.ToolTipBase, QColor("#ffffff"))
    pal.setColor(QPalette.ColorRole.ToolTipText, QColor("#1d1d1f"))
    pal.setColor(QPalette.ColorRole.Highlight, QColor("#0a84ff"))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    pal.setColor(QPalette.ColorRole.PlaceholderText, QColor("#8e8e93"))
    app.setPalette(pal)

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
