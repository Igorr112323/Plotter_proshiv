"""Smoke-test the GUI offscreen and save a window screenshot."""
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer

from handwriter.gui.style import APP_QSS  # noqa: F401  (ensures app module imports)
from handwriter.gui.main_window import MainWindow

SAMPLE = (
    "Сегодня я проверяю работу приложения. Оно аккуратно превращает\n"
    "печатный текст в живой рукописный почерк.\n\n"
    "Каждая буква немного отличается от предыдущей, а соединения\n"
    "между буквами выглядят естественно.\n\n"
    "Проверка цифр: 1234567890, дат — 9 декабря 2026 года.\n"
    "Пунктуация: запятая, точка с запятой; тире — вот так!\n"
)


def main() -> None:
    app = QApplication(sys.argv)
    app.setStyleSheet(APP_QSS)
    win = MainWindow()
    win.resize(1280, 820)
    win.show()

    def set_text():
        win.editor.setPlainText(SAMPLE)

    def shot():
        pix = win.grab()
        out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           ".tmp_qa", "gui_main.png")
        os.makedirs(os.path.dirname(out), exist_ok=True)
        pix.save(out)
        print("saved", out, pix.width(), "x", pix.height())
        # also grab the settings dialog
        dlg_ok = False
        try:
            from handwriter.gui.settings_dialog import SettingsDialog
            dlg = SettingsDialog(win.settings, win)
            dlg.resize(520, 480)
            dlg.show()
            pix2 = dlg.grab()
            out2 = out.replace("gui_main", "gui_settings")
            pix2.save(out2)
            print("saved", out2, pix2.width(), "x", pix2.height())
            dlg_ok = True
            dlg.close()
        except Exception as e:
            print("settings dialog error:", e)
        app.quit()

    QTimer.singleShot(200, set_text)
    QTimer.singleShot(2500, shot)  # give the render thread time
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
