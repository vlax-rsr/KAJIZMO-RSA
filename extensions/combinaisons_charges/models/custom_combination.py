"""Modèles métier immuables pour les combinaisons personnalisées (Mission 06).

Ces modèles sont totalement indépendants de RobotOM et de PySide6.
Ils ne portent aucune sémantique réglementaire (ELU/ELS, BAEL, etc.).
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class CombinationTerm:
    """Contribution d'un cas de charge à une combinaison personnalisée.

    Attributes:
        load_case_id: Identifiant numérique du cas de charge Robot.
        coefficient: Multiplicateur numérique fini et non nul (sans dimension).
    """

    load_case_id: int
    coefficient: float

    def __post_init__(self) -> None:
        if isinstance(self.load_case_id, bool) or not isinstance(self.load_case_id, int):
            raise ValueError(f"load_case_id invalide : {self.load_case_id!r}.")
        if isinstance(self.coefficient, bool) or not isinstance(self.coefficient, (int, float)):
            raise ValueError(f"Coefficient non numérique : {self.coefficient!r}.")
        coeff = float(self.coefficient)
        if not math.isfinite(coeff) or coeff == 0.0:
            raise ValueError(f"Coefficient invalide (non fini ou nul) : {self.coefficient!r}.")
        object.__setattr__(self, "coefficient", coeff)


@dataclass(frozen=True)
class CustomCombination:
    """Combinaison personnalisée validée en mémoire.

    Attributes:
        name: Nom nettoyé de la combinaison (sans espaces superflus en début/fin).
        terms: Collection ordonnée et immuable de ``CombinationTerm``.
    """

    name: str
    terms: tuple[CombinationTerm, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("Le nom de la combinaison ne peut pas être vide.")
        cleaned_name = self.name.strip()
        object.__setattr__(self, "name", cleaned_name)

        terms_tuple = tuple(self.terms)
        if not terms_tuple:
            raise ValueError("Une combinaison doit contenir au moins un terme.")
        seen: set[int] = set()
        for term in terms_tuple:
            if not isinstance(term, CombinationTerm):
                raise ValueError(f"Terme invalide : {term!r}.")
            if term.load_case_id in seen:
                raise ValueError(f"Cas de charge dupliqué dans la combinaison : ID={term.load_case_id}.")
            seen.add(term.load_case_id)
        object.__setattr__(self, "terms", terms_tuple)
