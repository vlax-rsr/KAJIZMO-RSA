"""Tests du chargeur d'extensions et du chargement réel des 4 onglets KAJIZMO-RSA."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from unittest.mock import MagicMock

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from kajizmo_core.extensions.contract import ExtensionContext
from kajizmo_core.extensions.loader import discover_manifests, load_extensions


def _fake_context(ext_dir: Path) -> ExtensionContext:
    return ExtensionContext(
        connector=MagicMock(is_connected=False),
        project_manager=MagicMock(),
        norm_manager=MagicMock(),
        load_case_manager=MagicMock(),
        structure_extractor=MagicMock(),
        section_assigner=MagicMock(),
        report_writer=MagicMock(),
        logs_dir=ext_dir,
        session_id="test_session",
        extension_dir=ext_dir,
        is_connected_fn=lambda: False,
        get_project_name_fn=lambda: None,
        get_norm_name_fn=lambda: None,
        notify_model_changed_fn=lambda: None,
    )


def test_real_extensions_order() -> None:
    manifests, errors = discover_manifests(PROJECT_ROOT / "extensions")
    assert errors == []
    titles = [m.tab_title for m in manifests]
    assert titles == [
        "Implantation des éléments",
        "Import Revit",
        "Vérification du modèle",
        "Combinaisons de charges",
        "Prédim. poutres",
        "Prédim. poteaux",
    ]


def test_disabled_and_ignored_folders(tmp_path: Path) -> None:
    ignored = tmp_path / "_old_ext"
    ignored.mkdir()
    (ignored / "extension.json").write_text(
        json.dumps({"id": "old", "tab_title": "Old", "order": 1}),
        encoding="utf-8",
    )

    disabled = tmp_path / "off_ext"
    disabled.mkdir()
    (disabled / "extension.json").write_text(
        json.dumps({"id": "off", "tab_title": "Off", "order": 2, "enabled": False}),
        encoding="utf-8",
    )

    results = load_extensions(tmp_path, _fake_context)
    assert len(results) == 1
    assert results[0].manifest.id == "off"
    assert results[0].status == "disabled"


def test_broken_extension_does_not_crash_loader(tmp_path: Path) -> None:
    bad_json = tmp_path / "bad_json"
    bad_json.mkdir()
    (bad_json / "extension.json").write_text("{not valid json", encoding="utf-8")

    bad_code = tmp_path / "bad_code"
    bad_code.mkdir()
    (bad_code / "extension.json").write_text(
        json.dumps({"id": "bad_code", "tab_title": "Bad", "order": 1}),
        encoding="utf-8",
    )
    (bad_code / "__init__.py").write_text(
        "def create_tab(ctx):\n    raise RuntimeError('boom')\n",
        encoding="utf-8",
    )

    good = tmp_path / "good_ext"
    good.mkdir()
    (good / "extension.json").write_text(
        json.dumps({"id": "good_ext", "tab_title": "Good", "order": 2}),
        encoding="utf-8",
    )
    (good / "__init__.py").write_text(
        "def create_tab(ctx):\n    return object()\n",
        encoding="utf-8",
    )

    results = load_extensions(tmp_path, _fake_context)
    by_id = {r.manifest.id: r for r in results}
    assert by_id["bad_json"].status == "error"
    assert by_id["bad_code"].status == "error"
    assert by_id["good_ext"].status == "loaded"


def test_real_main_window_loads_all_extensions_in_order(tmp_path: Path) -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from kajizmo_core.presentation.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    assert app is not None

    win = MainWindow(
        base_dir=PROJECT_ROOT,
        logs_dir=tmp_path,
        session_id="smoke_test",
        extensions_dir=PROJECT_ROOT / "extensions",
    )
    try:
        loaded_errors = [e for e in win._loaded_extensions if e.status == "error"]
        assert loaded_errors == [], f"Erreurs de chargement : {loaded_errors}"
        tab_titles = [
            win._module_tabs.tabText(i) for i in range(win._module_tabs.count())
        ]
        assert tab_titles == [
            "Implantation des éléments",
            "Import Revit",
            "Vérification du modèle",
            "Combinaisons de charges",
            "Prédim. poutres",
            "Prédim. poteaux",
        ]
    finally:
        win.close()
