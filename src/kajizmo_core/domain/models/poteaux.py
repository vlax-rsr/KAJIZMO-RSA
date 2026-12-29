"""Modèles métier orientés objet pour le prédimensionnement des poteaux.

Totalement indépendants de RobotOM et de PySide6.
Unités internes :
- Coordonnées & longueurs géométriques : mètres (``m``)
- Dimensions de section : centimètres (``cm``)
- Aires de section : centimètres carrés (``cm²``)
- Contrainte béton ``fc28`` : mégapascals (``MPa``)
- Effort normal ``N`` : kilonewtons (``kN``, positif en compression)
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Noeud:
    """Nœud géométrique du modèle structurel."""

    id: int
    x: float
    y: float
    z: float


@dataclass(frozen=True)
class Section:
    """Section transversale rectangulaire (dimensions en cm)."""

    nom: str
    largeur_cm: float  # b
    hauteur_cm: float  # h

    @property
    def aire_cm2(self) -> float:
        return self.largeur_cm * self.hauteur_cm

    @property
    def petit_cote_cm(self) -> float:
        return min(self.largeur_cm, self.hauteur_cm)

    @property
    def grand_cote_cm(self) -> float:
        return max(self.largeur_cm, self.hauteur_cm)


@dataclass(frozen=True)
class Materiau:
    """Matériau béton associé à une barre."""

    nom: str
    fc28_mpa: float | None = None


@dataclass(frozen=True)
class Barre:
    """Barre structurelle extraite de Robot."""

    id: int
    noeud_debut: Noeud
    noeud_fin: Noeud
    longueur_m: float
    section: Section
    materiau: Materiau

    @property
    def est_verticale(self) -> bool:
        dx = abs(self.noeud_fin.x - self.noeud_debut.x)
        dy = abs(self.noeud_fin.y - self.noeud_debut.y)
        dz = abs(self.noeud_fin.z - self.noeud_debut.z)
        return dz > 0.1 and dx < 0.05 and dy < 0.05

    @property
    def est_horizontale(self) -> bool:
        dx = abs(self.noeud_fin.x - self.noeud_debut.x)
        dy = abs(self.noeud_fin.y - self.noeud_debut.y)
        dz = abs(self.noeud_fin.z - self.noeud_debut.z)
        return math.hypot(dx, dy) > 0.1 and dz <= 0.05


@dataclass(frozen=True)
class Sollicitation:
    """Effort normal dimensionnant extrait pour une combinaison donnée."""

    combinaison_id: int
    combinaison_nom: str
    n_u_kn: float  # positif = compression
    position_relative: float = 0.0


@dataclass(frozen=True)
class Niveau:
    """Niveau / étage du bâtiment."""

    nom: str
    niveau_base_m: float
    hauteur_m: float

    @property
    def niveau_haut_m(self) -> float:
        return self.niveau_base_m + self.hauteur_m


@dataclass(frozen=True)
class Poteau:
    """Poteau identifié dans le modèle structurel, classé par niveau."""

    barre: Barre
    niveau_nom: str
    sollicitation_elu: Sollicitation | None = None

    @property
    def id(self) -> int:
        return self.barre.id

    @property
    def x_plan_m(self) -> float:
        return 0.5 * (self.barre.noeud_debut.x + self.barre.noeud_fin.x)

    @property
    def y_plan_m(self) -> float:
        return 0.5 * (self.barre.noeud_debut.y + self.barre.noeud_fin.y)

    @property
    def longueur_m(self) -> float:
        return self.barre.longueur_m

    @property
    def n_u_kn(self) -> float | None:
        return self.sollicitation_elu.n_u_kn if self.sollicitation_elu is not None else None


@dataclass(frozen=True)
class ModeleStructurel:
    """Instantané interne complet et indépendant de RobotOM."""

    nom_projet: str | None
    noeuds: tuple[Noeud, ...]
    barres: tuple[Barre, ...]
    niveaux: tuple[Niveau, ...]
    poteaux: tuple[Poteau, ...]
    combinaisons_elu: tuple[tuple[int, str], ...] = ()
    noeuds_appuyes: frozenset[int] = frozenset()
    noeuds_voiles: frozenset[int] = frozenset()

    def poteaux_par_niveau(self, niveau_nom: str) -> tuple[Poteau, ...]:
        return tuple(p for p in self.poteaux if p.niveau_nom == niveau_nom)


def est_multiple_de_5(valeur_cm: float, tol: float = 1e-6) -> bool:
    """Vérifie qu'une dimension en cm est strictement positive et multiple de 5."""
    if isinstance(valeur_cm, bool) or not isinstance(valeur_cm, (int, float)):
        return False
    val = float(valeur_cm)
    if not math.isfinite(val) or val <= 0.0:
        return False
    return abs(val - round(val / 5.0) * 5.0) <= tol
