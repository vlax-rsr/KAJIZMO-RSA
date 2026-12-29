"""Extraction en lecture seule des cas de charges Robot Structural Analysis 2026 (Mission 04).

Constantes vérifiées dans ``robotom.tlb`` (RobotOM 26.0) :
- ``IRobotCaseType`` :
  - ``I_CT_SIMPLE = 0``
  - ``I_CT_COMBINATION = 1``
  - ``I_CT_CODE_COMBINATION = 2``
  - ``I_CT_MOBILE = 3``
- ``IRobotCaseNature`` :
  - ``I_CN_PERMANENT = 0``
  - ``I_CN_EXPLOATATION = 1``
  - ``I_CN_WIND = 2``
  - ``I_CN_SNOW = 3``
  - ``I_CN_TEMPERATURE = 4``
  - ``I_CN_ACCIDENTAL = 5``
  - ``I_CN_SEISMIC = 6``

Collection : ``Project.Structure.Cases.GetAll()`` (indexée à partir de 1).
"""

from __future__ import annotations

import pythoncom

from kajizmo_core.domain.models import LoadCaseFamily, RobotLoadCase
from kajizmo_core.infrastructure.robot.robot_connector import RobotConnector
from kajizmo_core.infrastructure.robot.robot_project_manager import (
    RobotProjectManager,
)

# Valeurs exactes de IRobotCaseType (robotom.tlb 26.0)
I_CT_SIMPLE = 0
I_CT_COMBINATION = 1
I_CT_CODE_COMBINATION = 2
I_CT_MOBILE = 3
COMBINATION_CASE_TYPES = frozenset({I_CT_COMBINATION, I_CT_CODE_COMBINATION})

# Valeurs exactes de IRobotCaseNature (robotom.tlb 26.0)
I_CN_PERMANENT = 0
I_CN_EXPLOATATION = 1
I_CN_WIND = 2
I_CN_SNOW = 3
I_CN_TEMPERATURE = 4
I_CN_ACCIDENTAL = 5
I_CN_SEISMIC = 6

NATURE_MAPPING: dict[int, tuple[str, LoadCaseFamily]] = {
    I_CN_PERMANENT: ("Permanente", LoadCaseFamily.PERMANENT),
    I_CN_EXPLOATATION: ("Exploitation", LoadCaseFamily.EXPLOITATION),
    I_CN_WIND: ("Vent", LoadCaseFamily.WIND),
    I_CN_SNOW: ("Neige", LoadCaseFamily.OTHER),
    I_CN_TEMPERATURE: ("Température", LoadCaseFamily.OTHER),
    I_CN_ACCIDENTAL: ("Accidentelle", LoadCaseFamily.OTHER),
    I_CN_SEISMIC: ("Sismique", LoadCaseFamily.OTHER),
}


class RobotLoadCaseError(RuntimeError):
    """Erreur de base liée à l'extraction des cas de charges."""


class RobotLoadCaseCollectionError(RobotLoadCaseError):
    """La collection des cas de charges Robot est inaccessible."""


class RobotLoadCaseComError(RobotLoadCaseError):
    """Erreur COM survenue pendant l'extraction des cas de charges."""


def _format_com_error(err: pythoncom.com_error) -> str:
    """Formate un ``pythoncom.com_error`` avec son code HRESULT hexadécimal."""
    code = err.hresult & 0xFFFFFFFF
    return f"HRESULT=0x{code:08X} ({err.strerror})"


def classify_nature(raw_nature: object) -> tuple[int | None, str, LoadCaseFamily]:
    """Convertit une nature brute RobotOM en ``(valeur_brute, libellé, famille)``."""
    if raw_nature is None:
        return None, "Non définie", LoadCaseFamily.OTHER
    try:
        nature_int = int(raw_nature)
    except (TypeError, ValueError):
        return None, f"Inconnue ({raw_nature!r})", LoadCaseFamily.OTHER

    entry = NATURE_MAPPING.get(nature_int)
    if entry is None:
        return nature_int, f"Inconnue ({nature_int})", LoadCaseFamily.OTHER

    label, family = entry
    return nature_int, label, family


class RobotLoadCaseManager:
    """Extrait les cas de charges du modèle Robot actif (lecture seule).

    Contraintes respectées :
    - N'utilise jamais le nom d'un cas pour déduire sa nature.
    - Exclut les combinaisons existantes (``I_CT_COMBINATION`` / ``I_CT_CODE_COMBINATION``).
    - Conserve les natures brutes et n'interrompt pas l'extraction si une nature est inconnue.
    - Ne modifie aucun élément du modèle et ne crée aucune combinaison.
    """

    def __init__(
        self,
        connector: RobotConnector,
        project_manager: RobotProjectManager | None = None,
    ) -> None:
        self._connector = connector
        self._project_manager = (
            project_manager if project_manager is not None else RobotProjectManager(connector)
        )

    def get_load_cases(self) -> list[RobotLoadCase]:
        """Retourne la liste des cas de charges simples (hors combinaisons).

        Raises:
            RobotNotConnectedError: Si ``RobotConnector`` n'est pas connecté.
            NoActiveProjectError: Si aucun projet n'est actif dans Robot.
            RobotThreadError: Si appelé depuis un thread différent du thread STA propriétaire.
            RobotProjectComError: Si la vérification du projet échoue via COM.
            RobotLoadCaseCollectionError: Si la collection des cas est inaccessible (``None``).
            RobotLoadCaseComError: Si une erreur COM survient pendant l'extraction.
        """
        self._project_manager.require_active_project()

        app = self._connector.application
        project = None
        structure = None
        cases_server = None
        case_collection = None
        cases: list[RobotLoadCase] = []

        try:
            try:
                project = app.Project
                if project is None:
                    raise RobotLoadCaseCollectionError("RobotApplication.Project est None.")
                structure = project.Structure
                if structure is None:
                    raise RobotLoadCaseCollectionError("Project.Structure est None.")
                cases_server = structure.Cases
                if cases_server is None:
                    raise RobotLoadCaseCollectionError("Project.Structure.Cases est None.")
                case_collection = cases_server.GetAll()
                if case_collection is None:
                    raise RobotLoadCaseCollectionError("Cases.GetAll() a retourné None.")
            except pythoncom.com_error as err:
                raise RobotLoadCaseCollectionError(
                    f"Collection des cas de charges inaccessible : {_format_com_error(err)}"
                ) from err

            try:
                count = int(case_collection.Count)
            except pythoncom.com_error as err:
                raise RobotLoadCaseComError(
                    f"Erreur COM lors de la lecture de Cases.Count : {_format_com_error(err)}"
                ) from err

            for index in range(1, count + 1):
                case_obj = None
                try:
                    case_obj = case_collection.Get(index)
                    if case_obj is None:
                        raise RobotLoadCaseComError(
                            f"Cases.GetAll().Get({index}) a retourné None."
                        )

                    case_type = int(case_obj.Type)
                    if case_type in COMBINATION_CASE_TYPES:
                        continue

                    case_id = int(case_obj.Number)
                    case_name = str(case_obj.Name) if case_obj.Name is not None else ""
                    raw_nature = case_obj.Nature
                except pythoncom.com_error as err:
                    raise RobotLoadCaseComError(
                        f"Erreur COM lors de la lecture du cas à l'index {index} : "
                        f"{_format_com_error(err)}"
                    ) from err
                finally:
                    if case_obj is not None:
                        del case_obj

                nature_val, nature_label, family = classify_nature(raw_nature)
                cases.append(
                    RobotLoadCase(
                        id=case_id,
                        name=case_name,
                        nature=nature_val,
                        nature_label=nature_label,
                        family=family,
                    )
                )

            return cases
        finally:
            if case_collection is not None:
                del case_collection
            if cases_server is not None:
                del cases_server
            if structure is not None:
                del structure
            if project is not None:
                del project
