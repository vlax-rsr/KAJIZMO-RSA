"""Extension KAJIZMO - RSA : Vérification du modèle."""

from __future__ import annotations

from verification_tab import VerificationModeleTab


def create_tab(context) -> VerificationModeleTab:
    """Point d'entrée requis par le chargeur d'extensions KAJIZMO - RSA."""
    return VerificationModeleTab(context)
