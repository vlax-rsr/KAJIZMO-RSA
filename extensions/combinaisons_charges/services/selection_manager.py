"""Gestionnaire indépendant de sélection des cas de charges (Mission 05).

Ce module ne dépend ni de RobotOM ni de PySide6.
Il opère exclusivement sur les objets métier ``RobotLoadCase`` déjà filtrés
en amont par ``RobotLoadCaseManager`` (hors combinaisons existantes).
"""

from __future__ import annotations

from collections.abc import Iterable

from kajizmo_core.domain.models import LoadCaseFamily, RobotLoadCase


class SelectionError(ValueError):
    """Erreur de base liée à la sélection des cas de charges."""


class CaseNotFoundError(SelectionError):
    """L'identifiant de cas demandé n'existe pas dans les cas disponibles."""


class DuplicateCaseIdError(SelectionError):
    """La collection de cas disponibles contient un identifiant en double."""


class SelectionManager:
    """Gère la sélection des cas de charges destinés à la génération de combinaisons.

    Règles garanties :
    - Seuls les cas présents dans la liste fournie peuvent être sélectionnés.
    - Aucun doublon n'est autorisé dans la sélection.
    - Les objets métier ``RobotLoadCase`` originaux sont conservés sans copie.
    - L'ordre de sélection est préservé.
    - Une sélection vide est autorisée.
    - Tout identifiant inexistant lève ``CaseNotFoundError``.
    """

    def __init__(self, available_cases: Iterable[RobotLoadCase]) -> None:
        self._available_by_id: dict[int, RobotLoadCase] = {}
        for case in available_cases:
            if case.id in self._available_by_id:
                raise DuplicateCaseIdError(
                    f"Identifiant de cas en double dans les cas disponibles : {case.id}."
                )
            self._available_by_id[case.id] = case

        # dict utilisé comme ensemble ordonné pour garantir unicité et ordre.
        self._selected_ids: dict[int, None] = {}

    def _require_case_id(self, case_id: int) -> None:
        if case_id not in self._available_by_id:
            raise CaseNotFoundError(
                f"Cas de charge inexistant dans la liste disponible : ID={case_id}."
            )

    @property
    def selected_count(self) -> int:
        """Retourne le nombre de cas actuellement sélectionnés."""
        return len(self._selected_ids)

    @property
    def available_count(self) -> int:
        """Retourne le nombre total de cas disponibles."""
        return len(self._available_by_id)

    def get_available_cases(self) -> list[RobotLoadCase]:
        """Retourne les cas disponibles dans leur ordre initial (sans copie des objets)."""
        return list(self._available_by_id.values())

    def get_selected_cases(self) -> list[RobotLoadCase]:
        """Retourne les cas sélectionnés dans leur ordre de sélection (sans copie des objets)."""
        return [self._available_by_id[case_id] for case_id in self._selected_ids]

    def is_selected(self, case_id: int) -> bool:
        """Indique si le cas identifié par ``case_id`` est sélectionné."""
        self._require_case_id(case_id)
        return case_id in self._selected_ids

    def select(self, case_id: int) -> None:
        """Sélectionne un cas par son identifiant (idempotent)."""
        self._require_case_id(case_id)
        self._selected_ids[case_id] = None

    def deselect(self, case_id: int) -> None:
        """Désélectionne un cas par son identifiant (idempotent)."""
        self._require_case_id(case_id)
        self._selected_ids.pop(case_id, None)

    def select_all(self) -> None:
        """Sélectionne tous les cas disponibles dans leur ordre initial."""
        for case_id in self._available_by_id:
            self._selected_ids[case_id] = None

    def select_by_family(self, family: LoadCaseFamily) -> int:
        """Sélectionne tous les cas appartenant à la famille métier donnée.

        Returns:
            Le nombre de cas nouvellement ajoutés à la sélection.
        """
        added = 0
        for case_id, case in self._available_by_id.items():
            if case.family == family and case_id not in self._selected_ids:
                self._selected_ids[case_id] = None
                added += 1
        return added

    def clear(self) -> None:
        """Vide entièrement la sélection."""
        self._selected_ids.clear()
