"""Lecture seule des informations d'identification du projet Robot actif (Mission 02).

Ce module réutilise ``RobotConnector`` sans dupliquer la connexion COM et n'accède
qu'aux propriétés ``IRobotApplication.Project``, ``IRobotProject.IsActive`` et
``IRobotProject.FileName`` vérifiées dans ``robotom.tlb`` (RobotOM 26.0).
"""

from __future__ import annotations

from pathlib import PureWindowsPath
from typing import Any

import pythoncom

from kajizmo_core.domain.models import RobotProjectInfo
from kajizmo_core.infrastructure.robot.robot_connector import (
    RobotComError,
    RobotConnector,
)


class RobotProjectError(RuntimeError):
    """Erreur de base liée à l'accès au projet Robot."""


class RobotNotConnectedError(RobotProjectError):
    """Le connecteur Robot n'est pas connecté à une instance active."""


class NoActiveProjectError(RobotProjectError):
    """Robot est connecté mais aucun projet n'est actuellement actif."""


class RobotProjectComError(RobotProjectError):
    """Erreur COM survenue lors de la lecture des propriétés du projet Robot."""


def _format_com_error(err: pythoncom.com_error) -> str:
    """Formate un ``pythoncom.com_error`` avec son code HRESULT hexadécimal."""
    code = err.hresult & 0xFFFFFFFF
    return f"HRESULT=0x{code:08X} ({err.strerror})"


class RobotProjectManager:
    """Lit les informations d'identification du projet actif dans Robot 2026.

    Contraintes respectées :
    - Opérations en lecture seule uniquement.
    - N'ouvre, ne ferme, n'enregistre et ne modifie aucun projet.
    - N'appelle jamais ``Quit()``.
    - Respecte le thread propriétaire STA en s'appuyant sur ``RobotConnector``.
    """

    def __init__(self, connector: RobotConnector) -> None:
        self._connector = connector

    def _get_application(self) -> Any:
        """Valide la connexion active et retourne l'objet COM ``IRobotApplication``."""
        if not self._connector.is_connected or self._connector.application is None:
            raise RobotNotConnectedError(
                "Aucune connexion Robot active. Appelez RobotConnector.connect() avant "
                "de lire les informations du projet."
            )
        try:
            if not self._connector.check_connection():
                raise RobotNotConnectedError("La connexion Robot n'est plus active.")
        except RobotComError as err:
            raise RobotProjectComError(
                f"Connexion Robot interrompue avant lecture du projet : {err}"
            ) from err
        return self._connector.application

    def get_project_info(self) -> RobotProjectInfo:
        """Récupère l'état actif et l'identification fichier du projet Robot.

        Returns:
            ``RobotProjectInfo`` :
            - Si aucun projet n'est actif : ``is_active=False, file_path=None, file_name=None``.
            - Si un projet est actif sans chemin enregistré :
              ``is_active=True, file_path=None, file_name=None``.
            - Si un projet est actif avec un chemin valide : chemin complet et nom de fichier.

        Raises:
            RobotNotConnectedError: Si ``RobotConnector`` n'est pas connecté.
            RobotThreadError: Si appelé depuis un thread différent du thread STA propriétaire.
            RobotProjectComError: Si une erreur COM survient lors de la lecture de
                ``Project``, ``Project.IsActive`` ou ``Project.FileName``.
        """
        app = self._get_application()
        project = None
        try:
            try:
                project = app.Project
            except pythoncom.com_error as err:
                raise RobotProjectComError(
                    f"Erreur COM lors de l'accès à RobotApplication.Project : "
                    f"{_format_com_error(err)}"
                ) from err

            if project is None:
                raise RobotProjectComError(
                    "RobotApplication.Project a retourné None de manière inattendue."
                )

            try:
                raw_is_active = project.IsActive
            except pythoncom.com_error as err:
                raise RobotProjectComError(
                    f"Erreur COM lors de la lecture de Project.IsActive : "
                    f"{_format_com_error(err)}"
                ) from err

            is_active = bool(raw_is_active)
            if not is_active:
                return RobotProjectInfo(is_active=False, file_path=None, file_name=None)

            try:
                raw_file_name = project.FileName
            except pythoncom.com_error as err:
                raise RobotProjectComError(
                    f"Erreur COM lors de la lecture de Project.FileName : "
                    f"{_format_com_error(err)}"
                ) from err

            if raw_file_name is None:
                return RobotProjectInfo(is_active=True, file_path=None, file_name=None)

            file_path = str(raw_file_name).strip()
            if not file_path:
                return RobotProjectInfo(is_active=True, file_path=None, file_name=None)

            file_name = PureWindowsPath(file_path).name or None
            return RobotProjectInfo(
                is_active=True,
                file_path=file_path,
                file_name=file_name,
            )
        finally:
            if project is not None:
                del project

    def require_active_project(self) -> RobotProjectInfo:
        """Retourne les informations du projet actif ou lève ``NoActiveProjectError``."""
        info = self.get_project_info()
        if not info.is_active:
            raise NoActiveProjectError(
                "Robot est connecté mais aucun projet n'est actuellement actif."
            )
        return info
