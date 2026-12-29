"""Service métier de construction et validation de combinaisons personnalisées (Mission 06).

Ce module opère uniquement en mémoire :
- Aucune dépendance à RobotOM ni à PySide6.
- Aucune règle réglementaire (pas de coefficients BAEL/ELU/ELS automatiques).
- Aucune création ou modification dans Robot.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping

from services.selection_manager import SelectionManager
from models.custom_combination import CombinationTerm, CustomCombination


class CustomCombinationError(ValueError):
    """Erreur de base liée à la construction d'une combinaison personnalisée."""


class InvalidCombinationNameError(CustomCombinationError):
    """Le nom de la combinaison est vide ou invalide."""


class EmptyCombinationError(CustomCombinationError):
    """Aucun cas sélectionné ou aucun terme fourni pour la combinaison."""


class UnselectedCaseError(CustomCombinationError):
    """Un coefficient a été fourni pour un cas qui n'est pas dans la sélection."""


class DuplicateTermError(CustomCombinationError):
    """Le même cas de charge apparaît plusieurs fois dans les coefficients."""


class MissingCoefficientError(CustomCombinationError):
    """Au moins un cas sélectionné ne possède pas de coefficient."""


class InvalidCoefficientError(CustomCombinationError):
    """Un coefficient est non numérique, non fini (NaN/Inf) ou nul."""


def _validate_name(name: object) -> str:
    if not isinstance(name, str):
        raise InvalidCombinationNameError(f"Le nom doit être une chaîne de caractères : {name!r}.")
    cleaned = name.strip()
    if not cleaned:
        raise InvalidCombinationNameError("Le nom de la combinaison ne peut pas être vide.")
    return cleaned


def _validate_coefficient(case_id: int, raw_coeff: object) -> float:
    if isinstance(raw_coeff, bool) or not isinstance(raw_coeff, (int, float)):
        raise InvalidCoefficientError(
            f"Coefficient non numérique pour le cas ID={case_id} : {raw_coeff!r}."
        )
    coeff = float(raw_coeff)
    if not math.isfinite(coeff):
        raise InvalidCoefficientError(
            f"Coefficient non fini (NaN/Inf) pour le cas ID={case_id} : {raw_coeff!r}."
        )
    if coeff == 0.0:
        raise InvalidCoefficientError(
            f"Coefficient nul interdit pour le cas ID={case_id}."
        )
    return coeff


class CustomCombinationManager:
    """Construit des objets ``CustomCombination`` validés à partir de ``SelectionManager``."""

    def __init__(self, selection_manager: SelectionManager) -> None:
        self._selection_manager = selection_manager

    def build_combination(
        self,
        name: str,
        factors: Mapping[int, float] | Iterable[tuple[int, float]],
    ) -> CustomCombination:
        """Construit et valide une combinaison personnalisée en mémoire.

        Args:
            name: Nom de la combinaison (les espaces en début/fin sont supprimés).
            factors: Association ``(load_case_id -> coefficient)`` sous forme de
                dictionnaire ou d'itérable de paires ``(load_case_id, coefficient)``
                (ce qui permet aussi de détecter explicitement les doublons).

        Returns:
            Un objet ``CustomCombination`` immuable préservant l'ordre des cas sélectionnés.
        """
        cleaned_name = _validate_name(name)

        selected_cases = self._selection_manager.get_selected_cases()
        if not selected_cases:
            raise EmptyCombinationError(
                "Impossible de construire une combinaison : aucun cas n'est sélectionné."
            )

        pairs = list(factors.items()) if isinstance(factors, Mapping) else list(factors)
        if not pairs:
            raise EmptyCombinationError(
                "Impossible de construire une combinaison : aucun coefficient fourni."
            )

        selected_ids = {case.id for case in selected_cases}
        validated_coeffs: dict[int, float] = {}

        for case_id, raw_coeff in pairs:
            if case_id not in selected_ids:
                raise UnselectedCaseError(
                    f"Le cas ID={case_id} n'est pas présent dans la sélection active."
                )
            if case_id in validated_coeffs:
                raise DuplicateTermError(
                    f"Le cas ID={case_id} est dupliqué dans les coefficients."
                )
            validated_coeffs[case_id] = _validate_coefficient(case_id, raw_coeff)

        missing_ids = [case.id for case in selected_cases if case.id not in validated_coeffs]
        if missing_ids:
            raise MissingCoefficientError(
                f"Coefficients manquants pour les cas sélectionnés : {missing_ids}."
            )

        terms = tuple(
            CombinationTerm(load_case_id=case.id, coefficient=validated_coeffs[case.id])
            for case in selected_cases
        )
        return CustomCombination(name=cleaned_name, terms=terms)
