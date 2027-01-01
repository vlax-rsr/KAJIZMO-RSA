"""Service applicatif d'orchestration du prédimensionnement des poutres."""

from __future__ import annotations

from kajizmo_core.infrastructure.performance import timed_operation

from collections.abc import Callable
from typing import Protocol

from kajizmo_core.domain.models.poteaux import ModeleStructurel
from kajizmo_core.domain.models.poutres import FilePoutre
from predim_poutre import (
    ResultatValidationPoutre,
    analyser_files_poutres,
    valider_section_poutre,
)
from kajizmo_core.infrastructure.robot.robot_section_assigner import (
    SectionAssignmentRequest,
    SectionAssignmentResult,
)


class BeamStructureExtractorPort(Protocol):
    def extract_model(
        self,
        progress_callback: Callable[[int, str], None] | None = None,
        *,
        include_forces: bool = True,
    ) -> ModeleStructurel:
        ...


class BeamSectionAssignerPort(Protocol):
    def assign_beam_sections(
        self,
        requests: list[SectionAssignmentRequest],
    ) -> SectionAssignmentResult:
        ...


class PoutreService:
    """Orchestre extraction géométrique, classification analytique, validation et réaffectation."""

    def __init__(
        self,
        extractor: BeamStructureExtractorPort,
        assigner: BeamSectionAssignerPort,
    ) -> None:
        self._extractor = extractor
        self._assigner = assigner

    @timed_operation("POUTRES", "EXTRAIRE_MODELE")
    def extraire_modele(
        self,
        progress_callback: Callable[[int, str], None] | None = None,
    ) -> ModeleStructurel:
        return self._extractor.extract_model(
            progress_callback=progress_callback,
            include_forces=False,
        )

    @timed_operation("POUTRES", "ANALYSER_FILES")
    def analyser_files(self, modele: ModeleStructurel) -> tuple[FilePoutre, ...]:
        return analyser_files_poutres(modele)

    def valider_section(
        self,
        largeur_cm: float,
        hauteur_cm: float,
        h_min_cm: float,
    ) -> ResultatValidationPoutre:
        return valider_section_poutre(largeur_cm, hauteur_cm, h_min_cm)

    @timed_operation("POUTRES", "REAFFECTER_SECTIONS")
    def reaffecter_sections(
        self,
        choix_valides: list[tuple[int, float, float]],
    ) -> SectionAssignmentResult:
        requests = [
            SectionAssignmentRequest(bar_id=bar_id, largeur_cm=b_cm, hauteur_cm=h_cm)
            for bar_id, b_cm, h_cm in choix_valides
        ]
        return self._assigner.assign_beam_sections(requests)
