"""Tests unitaires de l'extension import_revit (lecture projet_kajizmo.json)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
EXT_DIR = PROJECT_ROOT / "extensions" / "import_revit"
if str(EXT_DIR) not in sys.path:
    sys.path.insert(0, str(EXT_DIR))

from manifest_reader import ManifestError, read_manifest


def test_read_manifest_valide_et_trie_les_niveaux(tmp_path: Path) -> None:
    (tmp_path / "et1.dwg").write_bytes(b"dwg1")
    (tmp_path / "rdc.dwg").write_bytes(b"dwg0")
    manifest_file = tmp_path / "projet_kajizmo.json"
    manifest_file.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "project": "IMM-7",
                "levels": [
                    {
                        "name": "Etage 1",
                        "view_name": "PH Etage 1",
                        "bottom_m": 0.0,
                        "top_m": 3.5,
                        "is_base": False,
                        "dwg_file": "et1.dwg",
                    },
                    {
                        "name": "RDC",
                        "view_name": "PH RDC",
                        "bottom_m": -4.3,
                        "top_m": 0.0,
                        "is_base": True,
                        "dwg_file": "rdc.dwg",
                    },
                ],
            }
        ),
        encoding="utf-8",
    )

    m = read_manifest(manifest_file)
    assert m.project == "IMM-7"
    assert [lv.name for lv in m.levels] == ["RDC", "Etage 1"]
    assert m.levels[0].height_m == 4.3
    assert m.levels[0].dwg_exists is True
    assert m.levels[1].dwg_path == (tmp_path / "et1.dwg").resolve()


def test_read_manifest_refuse_cotes_invalides(tmp_path: Path) -> None:
    manifest_file = tmp_path / "projet_kajizmo.json"
    manifest_file.write_text(
        json.dumps(
            {
                "project": "BAD",
                "levels": [
                    {"name": "RDC", "bottom_m": 3.0, "top_m": 0.0, "dwg_file": "rdc.dwg"}
                ],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ManifestError):
        read_manifest(manifest_file)


def test_read_manifest_refuse_sans_niveaux(tmp_path: Path) -> None:
    manifest_file = tmp_path / "projet_kajizmo.json"
    manifest_file.write_text(json.dumps({"project": "VIDE", "levels": []}), encoding="utf-8")
    with pytest.raises(ManifestError):
        read_manifest(manifest_file)
