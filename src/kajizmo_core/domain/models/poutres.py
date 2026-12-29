"""Modèles métier orientés objet pour le prédimensionnement des poutres.

Totalement indépendants de RobotOM et de PySide6.
"""

from __future__ import annotations

from dataclasses import dataclass

from kajizmo_core.domain.models.poteaux import Barre, Section


@dataclass(frozen=True)
class Poutre:
    """Poutre (barre horizontale) identifiée dans le modèle structurel."""

    barre: Barre
    niveau_nom: str

    @property
    def id(self) -> int:
        return self.barre.id

    @property
    def longueur_m(self) -> float:
        return self.barre.longueur_m


@dataclass(frozen=True)
class TraveePoutre:
    """Travée analytique entre deux appuis (ou porte-à-faux entre appui et nœud libre)."""

    debut_node_id: int
    fin_node_id: int
    longueur_m: float
    bar_ids: tuple[int, ...]
    est_porte_a_faux: bool


@dataclass(frozen=True)
class FilePoutre:
    """File continue (ou travée isolée) de poutres colinéaires."""

    id_file: str
    niveau_nom: str
    poutres: tuple[Poutre, ...]
    travees: tuple[TraveePoutre, ...]
    typologie: str
    critere: str
    section_actuelle: Section
    h_min_cm: float
    b_indicative_cm: float
    h_indicative_cm: float

    @property
    def bar_ids(self) -> tuple[int, ...]:
        return tuple(p.id for p in self.poutres)

    @property
    def longueur_totale_m(self) -> float:
        return sum(p.longueur_m for p in self.poutres)
