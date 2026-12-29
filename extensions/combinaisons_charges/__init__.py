"""Extension KAJIZMO-RSA : Combinaisons de charges (ELU/ELS & Personnalisée)."""

from __future__ import annotations

from tab import CombinaisonsTab


def create_tab(context) -> CombinaisonsTab:
    """Point d'entrée requis par le chargeur d'extensions KAJIZMO-RSA."""
    return CombinaisonsTab(context)
