"""Extension KAJIZMO-RSA : Prédim. poutres."""

from __future__ import annotations

from poutre_service import PoutreService
from poutres_tab import PoutresTab


def create_tab(context) -> PoutresTab:
    """Point d'entrée requis par le chargeur d'extensions KAJIZMO-RSA."""
    service = PoutreService(context.structure_extractor, context.section_assigner)
    return PoutresTab(
        service,
        is_connected_fn=context.is_connected_fn,
        progress_callback=context.report_progress_fn,
    )
