"""Charte graphique Kajizmo adaptée à PySide6.

Reprend fidèlement la palette, les rayons et la hiérarchie typographique de
``charges_permanentes/dotnet/src/App/Theme.cs``.
"""

from __future__ import annotations

from pathlib import Path

NAVY = "#17365D"
NAVY_HOVER = "#24508A"
NAVY_PRESSED = "#0F2A4A"
NAVY_DISABLED = "#8FA2B7"
INK = "#1B2A3A"
MUTED = "#5E6B78"
TILE = "#DAE3EB"
TILE_BORDER = "#C4D1DE"
LINE = "#D3D9DF"
HOVER_FILL = "#E6ECF1"
VERMILLON = "#C9372C"
DANGER_HOVER = "#FDF2F2"
DANGER_PRESSED = "#FBE4E4"
FOND = "#E9EDF0"
BLANC = "#FFFFFF"
FOND_TABLE_ALT = "#F7F9FB"
DISABLED_TEXT = "#9EABB7"
SUCCESS = "#1E7A46"

KAJIZMO_STYLESHEET = f"""
QWidget {{
    font-family: "Segoe UI";
    font-size: 13px;
    color: {INK};
}}

QMainWindow, QDialog {{
    background-color: {FOND};
}}

QLabel {{
    border: none;
    background: transparent;
}}

QCheckBox {{
    spacing: 7px;
    background: transparent;
}}

QCheckBox::indicator, QAbstractItemView::indicator {{
    width: 16px;
    height: 16px;
    border: 1px solid {TILE_BORDER};
    border-radius: 4px;
    background-color: {BLANC};
}}

QCheckBox::indicator:hover, QAbstractItemView::indicator:hover {{
    border-color: {NAVY_HOVER};
}}

QCheckBox::indicator:checked, QAbstractItemView::indicator:checked {{
    border-color: {NAVY};
    background-color: {NAVY};
    image: url(__CHECKMARK__);
}}

QCheckBox::indicator:disabled, QAbstractItemView::indicator:disabled {{
    border-color: {LINE};
    background-color: {FOND};
}}

QFrame#HeaderBar {{
    background: qlineargradient(
        x1: 0, y1: 0, x2: 0, y2: 1,
        stop: 0.00 {NAVY_PRESSED},
        stop: 0.42 {NAVY},
        stop: 0.72 {NAVY_HOVER},
        stop: 0.90 #B8CCE0,
        stop: 1.00 {FOND}
    );
    border: none;
}}

QLabel#HeaderTitle {{
    color: {BLANC};
    font-size: 19px;
    font-weight: 700;
    letter-spacing: 1px;
    border: none;
    background: transparent;
}}

QToolButton#MenuDots {{
    background-color: transparent;
    color: {BLANC};
    font-size: 20px;
    font-weight: 700;
    border: none;
    border-radius: 6px;
    padding: 2px 10px;
    min-height: 30px;
}}

QToolButton#MenuDots:hover {{
    background-color: rgba(255, 255, 255, 45);
}}

QToolButton#MenuDots:pressed {{
    background-color: rgba(15, 42, 74, 120);
}}

QStatusBar {{
    background-color: {BLANC};
    border-top: 2px solid {LINE};
    min-height: 36px;
    padding: 3px 16px;
}}

QStatusBar::item {{
    border: none;
}}

QToolButton#MenuDots::menu-indicator {{
    image: none;
    width: 0px;
}}

QFrame#Card {{
    background-color: rgba(255, 255, 255, 200);
    border: 1px solid rgba(196, 209, 222, 205);
    border-radius: 8px;
}}

QTabWidget::pane {{
    background-color: rgba(255, 255, 255, 205);
    border: 1px solid rgba(196, 209, 222, 205);
    border-radius: 8px;
    top: -1px;
}}

QTableWidget {{
    background-color: rgba(255, 255, 255, 215);
    alternate-background-color: rgba(247, 249, 251, 215);
}}

QGraphicsView {{
    background-color: rgba(255, 255, 255, 218);
}}

QFrame#FormulaPill {{
    background-color: {FOND_TABLE_ALT};
    border: 1px solid {TILE_BORDER};
    border-radius: 6px;
}}

QLabel#SectionTitle {{
    color: {NAVY};
    font-size: 14px;
    font-weight: 700;
}}

QLabel#MutedLabel {{
    color: {MUTED};
    font-size: 12px;
    font-weight: 600;
}}

QLabel#InfoValue {{
    color: {INK};
    font-size: 13px;
    font-weight: 500;
}}

QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
    background-color: {BLANC};
    color: {INK};
    border: 1.5px solid {LINE};
    border-radius: 6px;
    padding: 3px 8px;
    min-height: 22px;
    selection-background-color: {TILE};
}}

QComboBox {{
    padding-right: 24px;
}}

QComboBox::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 24px;
    border: none;
    background: transparent;
}}

QComboBox::down-arrow {{
    width: 12px;
    height: 12px;
    image: url("__CHEVRON_DOWN__");
}}

QComboBox::down-arrow:disabled {{
    image: url("__CHEVRON_DOWN_DISABLED__");
}}

QSpinBox, QDoubleSpinBox {{
    padding-right: 22px;
}}

QSpinBox::up-button, QDoubleSpinBox::up-button {{
    subcontrol-origin: border;
    subcontrol-position: top right;
    width: 20px;
    border: none;
    border-left: 1px solid {HOVER_FILL};
    border-top-right-radius: 6px;
    background: transparent;
}}

QSpinBox::down-button, QDoubleSpinBox::down-button {{
    subcontrol-origin: border;
    subcontrol-position: bottom right;
    width: 20px;
    border: none;
    border-left: 1px solid {HOVER_FILL};
    border-bottom-right-radius: 6px;
    background: transparent;
}}

QSpinBox::up-button:hover, QSpinBox::down-button:hover,
QDoubleSpinBox::up-button:hover, QDoubleSpinBox::down-button:hover {{
    background-color: {HOVER_FILL};
}}

QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{
    width: 9px;
    height: 9px;
    image: url("__CHEVRON_UP__");
}}

QSpinBox::up-arrow:disabled, QDoubleSpinBox::up-arrow:disabled {{
    image: url("__CHEVRON_UP_DISABLED__");
}}

QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{
    width: 9px;
    height: 9px;
    image: url("__CHEVRON_DOWN__");
}}

QSpinBox::down-arrow:disabled, QDoubleSpinBox::down-arrow:disabled {{
    image: url("__CHEVRON_DOWN_DISABLED__");
}}

QLineEdit:hover, QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover {{
    border-color: {TILE_BORDER};
}}

QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
    border-color: {NAVY_HOVER};
}}

QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {{
    background-color: {HOVER_FILL};
    color: {MUTED};
}}

QTableWidget QComboBox {{
    border: 1px solid {TILE_BORDER};
    border-radius: 5px;
    padding: 1px 20px 1px 8px;
    min-height: 20px;
    background-color: {BLANC};
}}

QTableWidget QComboBox::drop-down {{
    width: 18px;
}}

QTableWidget QComboBox:focus {{
    border-color: {NAVY_HOVER};
}}

QTableWidget QSpinBox, QTableWidget QDoubleSpinBox {{
    border: 1px solid {TILE_BORDER};
    border-radius: 5px;
    padding: 0px 2px 0px 4px;
    min-height: 20px;
    background-color: {BLANC};
}}

QTableWidget QSpinBox::up-button, QTableWidget QDoubleSpinBox::up-button,
QTableWidget QSpinBox::down-button, QTableWidget QDoubleSpinBox::down-button {{
    width: 18px;
}}

QTableWidget QSpinBox:focus, QTableWidget QDoubleSpinBox:focus {{
    border-color: {NAVY_HOVER};
}}

QPushButton {{
    background-color: {BLANC};
    color: {INK};
    border: 1.5px solid {LINE};
    border-radius: 6px;
    padding: 5px 14px;
    min-height: 22px;
    font-weight: 500;
}}

QPushButton:hover {{
    background-color: {HOVER_FILL};
}}

QPushButton:pressed {{
    background-color: {TILE};
}}

QPushButton:disabled {{
    background-color: {HOVER_FILL};
    color: {DISABLED_TEXT};
}}

QPushButton#PrimaryButton {{
    background-color: {NAVY};
    color: {BLANC};
    border: none;
    border-radius: 6px;
    padding: 8px 20px;
    min-height: 24px;
    font-weight: 600;
}}

QPushButton#PrimaryButton:hover {{
    background-color: {NAVY_HOVER};
}}

QPushButton#PrimaryButton:pressed {{
    background-color: {NAVY_PRESSED};
}}

QPushButton#PrimaryButton:disabled {{
    background-color: {NAVY_DISABLED};
    color: {BLANC};
}}

QPushButton#DangerButton {{
    background-color: {BLANC};
    color: {VERMILLON};
    border: 1.5px solid {LINE};
}}

QPushButton#DangerButton:hover {{
    background-color: {DANGER_HOVER};
    border-color: {VERMILLON};
}}

QPushButton#DangerButton:pressed {{
    background-color: {DANGER_PRESSED};
    border-color: {VERMILLON};
}}

QTabWidget::pane {{
    background-color: rgba(255, 255, 255, 206);
    border: 1px solid rgba(196, 209, 222, 210);
    border-radius: 8px;
    border-top-left-radius: 0px;
    top: -1px;
}}

QTabBar::tab {{
    background-color: {HOVER_FILL};
    color: {MUTED};
    border: 1px solid {TILE_BORDER};
    border-bottom: none;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    padding: 8px 22px;
    margin-right: 4px;
    font-weight: 600;
}}

QTabBar::tab:selected {{
    background-color: {BLANC};
    color: {NAVY};
    border: 1px solid {TILE_BORDER};
    border-bottom: 2px solid {BLANC};
}}

QTabBar::tab:hover:!selected {{
    background-color: {TILE};
    color: {INK};
}}

QTableWidget {{
    background-color: rgba(255, 255, 255, 214);
    alternate-background-color: rgba(247, 249, 251, 214);
    border: 1px solid {TILE_BORDER};
    border-radius: 6px;
    gridline-color: {HOVER_FILL};
    selection-background-color: {TILE};
    selection-color: {INK};
    outline: none;
}}

QTableWidget::item {{
    padding: 4px 8px;
    border: none;
}}

QHeaderView::section {{
    background-color: {FOND};
    color: {NAVY};
    font-weight: 700;
    font-size: 12px;
    padding: 7px 8px;
    border: none;
    border-right: 1px solid {LINE};
    border-bottom: 1.5px solid {TILE_BORDER};
}}

QHeaderView::section:last {{
    border-right: none;
}}

QPlainTextEdit {{
    background-color: {BLANC};
    color: {INK};
    border: 1px solid {LINE};
    border-radius: 6px;
    font-family: "Consolas", "Courier New", monospace;
    font-size: 12px;
    padding: 6px;
}}

QListWidget {{
    background-color: {BLANC};
    border: 1px solid {LINE};
    border-radius: 6px;
    outline: none;
}}

QListWidget::item {{
    padding: 6px 8px;
    border-radius: 4px;
}}

QListWidget::item:selected {{
    background-color: {TILE};
    color: {INK};
    font-weight: 600;
}}

QStatusBar {{
    background-color: {BLANC};
    border-top: 1px solid {TILE_BORDER};
    color: {INK};
    padding: 3px 10px;
}}

QStatusBar::item {{
    border: none;
}}

QMenu {{
    background-color: {BLANC};
    border: 1px solid {LINE};
    border-radius: 6px;
    padding: 4px;
}}

QMenu::item {{
    padding: 6px 18px;
    border-radius: 4px;
}}

QMenu::item:selected {{
    background-color: {TILE};
    color: {NAVY};
}}
"""


def build_stylesheet(assets_dir: Path | None = None) -> str:
    """Retourne la feuille de style Kajizmo avec les icônes SVG résolues."""
    if assets_dir is None:
        assets_dir = Path(__file__).resolve().parents[3] / "assets"

    def _url(name: str) -> str:
        return (assets_dir / name).as_posix()

    return (
        KAJIZMO_STYLESHEET
        .replace("__CHECKMARK__", _url("checkmark.svg"))
        .replace("__CHEVRON_DOWN__", _url("chevron_down.svg"))
        .replace("__CHEVRON_DOWN_DISABLED__", _url("chevron_down_disabled.svg"))
        .replace("__CHEVRON_UP__", _url("chevron_up.svg"))
        .replace("__CHEVRON_UP_DISABLED__", _url("chevron_up_disabled.svg"))
    )
