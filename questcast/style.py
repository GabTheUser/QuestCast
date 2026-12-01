"""Dark theme for the PC app."""

ACCENT = "#4C6EF5"
GREEN = "#2FBF71"
RED = "#E5484D"
AMBER = "#F5A524"

QSS = f"""
* {{
    font-family: "Segoe UI", "Segoe UI Variable", sans-serif;
    font-size: 10pt;
    color: #E8EBF4;
}}
QMainWindow, QDialog {{ background: #0F1220; }}
QWidget#content {{ background: #0F1220; }}
QFrame#sidebar {{ background: #151a2c; border-right: 1px solid #222842; }}
QLabel#appTitle {{ font-size: 15pt; font-weight: 600; }}
QLabel#section {{ color: #7d86a3; font-size: 8.5pt; font-weight: 600; letter-spacing: 1px; }}
QLabel#muted, QLabel[muted="true"] {{ color: #98a1bc; }}
QLabel#h1 {{ font-size: 20pt; font-weight: 600; }}
QLabel#h2 {{ font-size: 12.5pt; font-weight: 600; }}
QLabel#stepNum {{
    background: {ACCENT}; color: white; border-radius: 15px; font-weight: 700;
    min-width: 30px; max-width: 30px; min-height: 30px; max-height: 30px;
}}
QFrame#card {{ background: #1A1F33; border-radius: 14px; }}
QFrame#toolbar {{ background: #151a2c; border-top: 1px solid #222842; }}

QListWidget {{ background: transparent; border: none; outline: none; }}
QListWidget::item {{ border-radius: 10px; margin: 2px 0; }}
QListWidget::item:selected {{ background: #232a48; }}
QListWidget::item:hover:!selected {{ background: #1c2238; }}

QPushButton {{
    background: #252b45; border: 1px solid #2e3555; border-radius: 9px;
    padding: 7px 14px;
}}
QPushButton:hover {{ background: #2d3453; }}
QPushButton:pressed {{ background: #20253c; }}
QPushButton:disabled {{ color: #5c6480; background: #1a1f33; border-color: #22283f; }}
QPushButton#primary {{ background: {ACCENT}; border: none; color: white; font-weight: 600; padding: 9px 18px; }}
QPushButton#primary:hover {{ background: #5b7bff; }}
QPushButton#primary:disabled {{ background: #2c3560; color: #8e98c4; }}
QPushButton#danger {{ background: transparent; border: 1px solid #5a2a33; color: #ff8a8f; }}
QPushButton#danger:hover {{ background: #3a1d24; }}
QPushButton#link {{ background: transparent; border: none; color: #8ea3ff; padding: 4px 2px; text-align: left; }}
QPushButton#link:hover {{ color: #b3c0ff; }}
QPushButton:checked {{ background: #2f3a6b; border-color: {ACCENT}; }}
QPushButton#rec:checked {{ background: #4a1d24; border-color: {RED}; color: #ffb3b6; }}

QToolButton {{ background: transparent; border: none; border-radius: 8px; padding: 6px; }}
QToolButton:hover {{ background: #232a48; }}

QLineEdit {{
    background: #1a1f33; border: 1px solid #2e3555; border-radius: 9px; padding: 8px 10px;
    selection-background-color: {ACCENT};
}}
QLineEdit:focus {{ border-color: {ACCENT}; }}
QLineEdit#digit {{ font-size: 26pt; font-weight: 600; padding: 0; }}

QSlider::groove:horizontal {{ height: 4px; background: #2e3555; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: white; width: 14px; height: 14px; margin: -5px 0; border-radius: 7px; }}

QComboBox {{ background: #252b45; border: 1px solid #2e3555; border-radius: 9px; padding: 6px 10px; }}
QComboBox QAbstractItemView {{ background: #1a1f33; border: 1px solid #2e3555; selection-background-color: #2f3a6b; }}
QCheckBox::indicator, QRadioButton::indicator {{ width: 16px; height: 16px; }}
QToolTip {{ background: #1a1f33; color: #E8EBF4; border: 1px solid #2e3555; padding: 4px; }}
QLabel#toast {{
    background: rgba(26, 31, 51, 235); border: 1px solid #2e3555; border-radius: 10px; padding: 10px 16px;
}}
QLabel#chip {{ border-radius: 9px; padding: 3px 10px; font-weight: 600; }}
"""
