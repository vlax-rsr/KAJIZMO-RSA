"""Service applicatif d'orchestration du prédimensionnement des poteaux (Phases 1 → 4)."""

from __future__ import annotations

from kajizmo_core.infrastructure.performance import timed_operation

from collections.abc import Callable
from typing import Protocol

from kajizmo_core.domain.models.poteaux import ModeleStructurel, Poteau
from predim_poteau import (
    DEFAULT_COEFF_FLAMBEMENT,
    DEFAULT_ELANCEMENT_MAX,
    ResultatPredimPoteau,
    ResultatValidationSection,
    calculer_predim_poteau,
    valider_section_utilisateur,
)
from kajizmo_core.infrastructure.robot.robot_section_assigner import (
    SectionAssignmentRequest,
    SectionAssignmentResult,
)


class StructureExtractorPort(Protocol):
    def is_model_calculated(self) -> bool:
        ...

    def calculate_model(self) -> bool:
        ...

    def extract_model(
        self,
        progress_callback: Callable[[int, str], None] | None = None,
    ) -> ModeleStructurel:
        ...


class SectionAssignerPort(Protocol):
    def assign_sections(
        self,
        requests: list[SectionAssignmentRequest],
    ) -> SectionAssignmentResult:
        ...


class PoteauService:
    """Orchestre extraction, calcul BAEL, validation utilisateur et réaffectation."""

    def __init__(
        self,
        extractor: StructureExtractorPort,
        assigner: SectionAssignerPort,
    ) -> None:
        self._extractor = extractor
        self._assigner = assigner

    def est_modele_calcule(self) -> bool:
        return self._extractor.is_model_calculated()

    def calculer_modele(self) -> bool:
        return self._extractor.calculate_model()

    @timed_operation("POTEAUX", "EXTRAIRE_MODELE")
    def extraire_modele(
        self,
        progress_callback: Callable[[int, str], None] | None = None,
    ) -> ModeleStructurel:
        return self._extractor.extract_model(progress_callback=progress_callback)

    def calculer_poteau(
        self,
        poteau: Poteau,
        *,
        fc28_fallback_mpa: float = 25.0,
        coeff_flambement: float = DEFAULT_COEFF_FLAMBEMENT,
        elancement_max: float = DEFAULT_ELANCEMENT_MAX,
    ) -> ResultatPredimPoteau:
        n_u = poteau.n_u_kn if poteau.n_u_kn is not None else 0.0
        fc28 = poteau.barre.materiau.fc28_mpa or fc28_fallback_mpa
        return calculer_predim_poteau(
            poteau_id=poteau.id,
            longueur_m=poteau.longueur_m,
            n_u_kn=max(0.0, n_u),
            fc28_mpa=fc28,
            coeff_flambement=coeff_flambement,
            elancement_max=elancement_max,
        )

    def valider_section(
        self,
        largeur_cm: float,
        hauteur_cm: float,
        aire_min_cm2: float,
    ) -> ResultatValidationSection:
        return valider_section_utilisateur(largeur_cm, hauteur_cm, aire_min_cm2)

    @timed_operation("POTEAUX", "REAFFECTER_SECTIONS")
    def reaffecter_sections(
        self,
        choix_valides: list[tuple[int, float, float]],
    ) -> SectionAssignmentResult:
        requests = [
            SectionAssignmentRequest(bar_id=bar_id, largeur_cm=b_cm, hauteur_cm=h_cm)
            for bar_id, b_cm, h_cm in choix_valides
        ]
        return self._assigner.assign_sections(requests)
