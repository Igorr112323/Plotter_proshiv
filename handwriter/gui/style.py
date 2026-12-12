"""Apple-inspired light theme for the interface."""

APP_QSS = """
* {
    font-family: "SF Pro Text", "Segoe UI", "Inter", "Helvetica Neue", Arial, sans-serif;
    font-size: 13px;
    color: #1d1d1f;
}

QMainWindow, QDialog {
    background: #f5f5f7;
}

QWidget#toolbar {
    background: rgba(250, 250, 252, 246);
    border-bottom: 1px solid #e5e5ea;
}

QPushButton {
    background: #ffffff;
    border: 1px solid #d8d8dd;
    border-radius: 10px;
    padding: 7px 14px;
    min-height: 18px;
    font-weight: 500;
}

QPushButton:hover {
    background: #f0f0f3;
}

QPushButton:pressed {
    background: #e4e4ea;
}

QPushButton#accent {
    background: #0a84ff;
    border: 1px solid #0a84ff;
    color: #ffffff;
    font-weight: 600;
}

QPushButton#accent:hover {
    background: #2b93ff;
}

QPushButton#accent:pressed {
    background: #0071e3;
}

QPushButton#ghost {
    background: transparent;
    border: 1px solid transparent;
}

QPushButton#ghost:hover {
    background: #eaeaea;
}

QPlainTextEdit, QTextEdit {
    background: #ffffff;
    border: 1px solid #e2e2e7;
    border-radius: 12px;
    padding: 10px;
    font-size: 15px;
    line-height: 1.4;
    selection-background-color: #b9d9ff;
}

QScrollArea#previewScroll {
    background: #ececf0;
    border: none;
}

QScrollArea#previewScroll QWidget {
    background: #ececf0;
}

QFrame#card {
    background: #ffffff;
    border: 1px solid #e8e8ed;
    border-radius: 14px;
}

QLabel#pageImg {
    background: #ffffff;
    border-radius: 10px;
}

QLabel#hint {
    color: #8e8e93;
}

QLabel#statusText {
    color: #6e6e73;
    padding-left: 6px;
}

QLabel#pageTitle {
    font-size: 12px;
    font-weight: 600;
    color: #6e6e73;
    padding: 3px 12px;
    background: #e3e3e9;
    border: none;
    border-radius: 9px;
}

QProgressBar {
    background: #e8e8ed;
    border: none;
    border-radius: 6px;
    max-height: 10px;
    min-height: 10px;
    text-align: center;
}

QProgressBar::chunk {
    background: #0a84ff;
    border-radius: 6px;
}

QSlider::groove:horizontal {
    height: 4px;
    background: #d8d8dd;
    border-radius: 2px;
}

QSlider::handle:horizontal {
    width: 18px;
    height: 18px;
    margin: -8px 0;
    border-radius: 9px;
    background: #ffffff;
    border: 1px solid #c7c7cc;
}

QSlider::handle:horizontal:hover {
    background: #f0f0f3;
}

QComboBox {
    background: #ffffff;
    border: 1px solid #d8d8dd;
    border-radius: 8px;
    padding: 5px 10px;
    min-height: 18px;
}

QSpinBox, QDoubleSpinBox {
    background: #ffffff;
    border: 1px solid #d8d8dd;
    border-radius: 8px;
    padding: 4px 8px;
}

QGroupBox {
    font-weight: 600;
    border: 1px solid #e2e2e7;
    border-radius: 12px;
    margin-top: 14px;
    padding: 14px 10px 8px 10px;
    background: #ffffff;
}

QGroupBox::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 4px;
}

QStatusBar {
    background: rgba(250, 250, 252, 246);
    border-top: 1px solid #e5e5ea;
}

QSplitter::handle {
    background: transparent;
    width: 10px;
}

QScrollBar:vertical {
    background: transparent;
    width: 10px;
    margin: 2px;
}

QScrollBar::handle:vertical {
    background: #c7c7cc;
    border-radius: 5px;
    min-height: 30px;
}

QScrollBar::add-line, QScrollBar::sub-line {
    height: 0;
}

QScrollBar:horizontal {
    background: transparent;
    height: 10px;
    margin: 2px;
}

QScrollBar::handle:horizontal {
    background: #c7c7cc;
    border-radius: 5px;
    min-width: 30px;
}
"""
