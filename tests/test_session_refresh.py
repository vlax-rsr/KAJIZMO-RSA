"""Vérifie l'actualisation différée des onglets sans connexion à Robot."""

import os
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from PySide6.QtWidgets import QApplication
from kajizmo_core.presentation.main_window import MainWindow


def test_connection_refreshes_visible_tab_then_on_demand(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    window = MainWindow(ROOT, tmp_path, "test", ROOT / "extensions")
    widgets = window._active_widgets()
    calls = []
    for widget in widgets:
        monkeypatch.setattr(widget, "on_refresh", lambda w=widget: calls.append(w), raising=False)

    def connect():
        window._connector._connected = True

    monkeypatch.setattr(window._connector, "connect", connect)
    monkeypatch.setattr(window._project_mgr, "get_project_info",
                        Mock(return_value=SimpleNamespace(file_name="Projet")))
    monkeypatch.setattr(window._norm_mgr, "get_norm_info",
                        Mock(return_value=SimpleNamespace(combination_norm_name="BAEL")))
    monkeypatch.setattr(window, "_update_preferences_indicator", Mock())
    monkeypatch.setattr(window, "_update_calc_indicator", Mock())
    try:
        window._on_connect()
        first = window._module_tabs.currentWidget()
        assert calls == [first]

        window._module_tabs.setCurrentIndex(1)
        second = window._module_tabs.currentWidget()
        assert calls == [first, second]
        window._module_tabs.setCurrentIndex(0)
        assert calls == [first, second]

        window._on_refresh()
        assert calls[2:] == widgets
    finally:
        window._connector._connected = False
        window.close()
        assert app is not None


def test_model_verification_requires_explicit_analysis(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    window = MainWindow(ROOT, tmp_path, "test", ROOT / "extensions")
    tab = next(w for w in window._active_widgets() if hasattr(w, "_analyser_noeuds"))
    nodes = Mock(return_value=True)
    supports = Mock(return_value=True)
    monkeypatch.setattr(tab, "_refresh_isolated", nodes)
    monkeypatch.setattr(tab._appuis, "analyser", supports)
    try:
        window._connector._connected = True
        tab.set_connected(True)
        tab.on_refresh()
        nodes.assert_not_called()
        supports.assert_not_called()
        assert not tab._btn_delete.isEnabled()
        assert not tab._appuis._btn_creer.isEnabled()

        tab._btn_analyse.click()
        nodes.assert_called_once()
        supports.assert_not_called()
        tab._appuis._btn_analyse.click()
        supports.assert_called_once()
        assert tab._analysed
        assert not tab._bardages._checked

        tab.on_model_changed()
        assert not tab._analysed
        assert tab._btn_analyse.text() == "Analyser"
        assert not tab._btn_delete.isEnabled()
        assert not tab._appuis._btn_creer.isEnabled()
    finally:
        window._connector._connected = False
        window.close()
        assert app is not None


def test_bardages_filter_keeps_checked_floors(tmp_path):
    from PySide6.QtCore import Qt

    app = QApplication.instance() or QApplication([])
    window = MainWindow(ROOT, tmp_path, "test", ROOT / "extensions")
    from conversion_bardages import Panel
    tab = next(w for w in window._active_widgets() if hasattr(w, "_bardages"))
    section = tab._bardages
    try:
        window._connector._connected = True
        section.set_connected(True)
        section._panels = {
            1: Panel(1, ((0, 0, 0), (1, 0, 0), (0, 1, 0))),
            2: Panel(2, ((0, 0, 3), (1, 0, 3), (0, 1, 3))),
        }
        section._levels = {1: "RDC", 2: "Étage 1"}
        section._level.addItems(["RDC", "Étage 1"])
        section._level.setCurrentText("RDC")
        assert section._table.rowCount() == 1
        section._check_visible(True)
        assert section._table.item(0, 0).checkState() == Qt.CheckState.Checked
        section._level.setCurrentText("Étage 1")
        assert section._checked == {1}
        section._check_visible(True)
        section._check_visible(False)
        assert section._checked == {1}
        section._level.setCurrentText("Tous les niveaux")
        assert section._table.rowCount() == 2
        assert section._convert.isEnabled()
    finally:
        window._connector._connected = False
        window.close()
        assert app is not None
