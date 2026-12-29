"""Modèle métier représentant l'état et l'identification d'un projet Robot."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RobotProjectInfo:
    """Informations d'identification d'un projet Robot, indépendantes de RobotOM.

    Attributes:
        is_active: ``True`` si un projet est actuellement actif dans Robot.
        file_path: Chemin complet du fichier projet s'il est disponible, sinon ``None``.
        file_name: Nom du fichier extrait du chemin s'il est disponible, sinon ``None``.
    """

    is_active: bool
    file_path: str | None = None
    file_name: str | None = None
