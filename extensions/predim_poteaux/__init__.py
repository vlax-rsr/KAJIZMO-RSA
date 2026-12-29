"""Extension KAJIZMO-RSA : Prédim. poteaux."""

from __future__ import annotations

from poteau_service import PoteauService
from poteaux_tab import PoteauxTab


def create_tab(context) -> PoteauxTab:
    """Point d'entrée requis par le chargeur d'extensions KAJIZMO-RSA."""
    service = PoteauService(context.structure_extractor, context.section_assigner)
    return PoteauxTab(
        service,
        is_connected_fn=context.is_connected_fn,
        progress_callback=context.report_progress_fn,
    )
