"""Extension KAJIZMO - RSA : Import multi-niveaux depuis Revit (projet_kajizmo.json)."""

from __future__ import annotations

from import_tab import ImportRevitTab


def create_tab(context) -> ImportRevitTab:
    """Point d'entrée requis par le chargeur d'extensions KAJIZMO - RSA."""
    return ImportRevitTab(context)
