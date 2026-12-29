"""Service applicatif d'orchestration de la génération réglementaire native (Mission 12).

Ce module ne dépend ni de RobotOM, ni de pywin32, ni de PySide6.
Il coordonne ``SelectionManager`` et un gestionnaire de génération injecté
(typiquement ``RobotCodeCombinationManager`` via protocole structurel),
sans prétendre fournir de persistance entre deux sessions de l'application.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Protocol

from services.selection_manager import SelectionManager
from models.code_generation import (
    CodeFilteringMode,
    CodeGenerationRequest,
    CodeGenerationResult,
)


class CodeCombinationGeneratorPort(Protocol):
    """Port minimal attendu par ``CodeCombinationService`` (découplage infrastructure)."""

    def can_filter_by_relations(self, included_case_numbers: Iterable[int]) -> tuple[bool, str]:
        ...

    def generate_code_combinations(
        self,
        request: CodeGenerationRequest,
    ) -> CodeGenerationResult:
        ...


class CodeCombinationService:
    """Orchestre la génération native à partir de la sélection utilisateur.

    Responsabilités :
    - Convertir la sélection de ``SelectionManager`` en ``CodeGenerationRequest``
      (en utilisant les numéros de cas Robot ``case.id``).
    - Vérifier si un filtrage par ``Relations`` est réalisable pour la sélection.
    - Transmettre explicitement les ``unique_id`` suivis/manuels reçus de l'appelant
      (aucune mémoire persistante cachée en v1).
    """

    def __init__(
        self,
        selection_manager: SelectionManager,
        generator: CodeCombinationGeneratorPort,
    ) -> None:
        self._selection_manager = selection_manager
        self._generator = generator

    def check_selection_filterability(self) -> tuple[bool, str]:
        """Indique si la sélection courante peut être filtrée nativement par ``Relations``."""
        selected_numbers = tuple(case.id for case in self._selection_manager.get_selected_cases())
        if not selected_numbers:
            return False, "Aucun cas de charge n'est sélectionné."
        return self._generator.can_filter_by_relations(selected_numbers)

    def generate_for_selection(
        self,
        *,
        combination_types: tuple[int, ...],
        filtering_mode: CodeFilteringMode,
        tracked_generated_unique_ids: frozenset[int] = frozenset(),
        known_manual_unique_ids: frozenset[int] = frozenset(),
        confirm_replace_tracked_batch: bool = False,
        confirm_with_unknown_combinations: bool = False,
    ) -> CodeGenerationResult:
        """Construit et exécute la requête de génération native pour la sélection courante."""
        included_numbers: tuple[int, ...] | None = None
        if filtering_mode == CodeFilteringMode.BY_RELATIONS:
            selected_numbers = tuple(
                case.id for case in self._selection_manager.get_selected_cases()
            )
            if not selected_numbers:
                raise ValueError(
                    "Impossible de générer en mode BY_RELATIONS : aucun cas n'est sélectionné."
                )
            included_numbers = selected_numbers

        request = CodeGenerationRequest(
            combination_types=combination_types,
            filtering_mode=filtering_mode,
            included_case_numbers=included_numbers,
            tracked_generated_unique_ids=tracked_generated_unique_ids,
            known_manual_unique_ids=known_manual_unique_ids,
            confirm_replace_tracked_batch=confirm_replace_tracked_batch,
            confirm_with_unknown_combinations=confirm_with_unknown_combinations,
        )
        return self._generator.generate_code_combinations(request)
