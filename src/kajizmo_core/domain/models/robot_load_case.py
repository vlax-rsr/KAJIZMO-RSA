"""Modèle métier représentant un cas de charge extrait de Robot."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class LoadCaseFamily(str, Enum):
    """Familles métier initiales de cas de charges."""

    PERMANENT = "Permanentes"
    EXPLOITATION = "Exploitation"
    WIND = "Vent"
    OTHER = "Autres / non classées"


@dataclass(frozen=True)
class RobotLoadCase:
    """Cas de charge indépendant de RobotOM et de PySide6.

    Attributes:
        id: Identifiant numérique unique du cas (``IRobotCase.Number``).
        name: Nom utilisateur du cas (``IRobotCase.Name``).
        nature: Valeur brute retournée par Robot (``IRobotCase.Nature``).
        nature_label: Désignation lisible de la nature.
        family: Famille métier attribuée exclusivement depuis la classification Robot.
    """

    id: int
    name: str
    nature: int | None
    nature_label: str
    family: LoadCaseFamily
