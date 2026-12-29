"""Lecture seule des normes actives d'un projet Robot Structural Analysis 2026 (Mission 03).

Constantes ``IRobotCodeType`` vérifiées dans ``robotom.tlb`` (RobotOM 26.0) :
- ``I_CT_RC_REAL_REINF = 3``
- ``I_CT_RC_THEORETICAL_REINF = 4``
- ``I_CT_CODE_COMBINATIONS = 9``

Valeurs brutes de combinaison vérifiées :
- ``"BAEL 91"`` : retournée en direct par ``GetActiveCode(9)`` sur Robot 2026.1.0
  (``GetActiveCodeNumber(9)`` retourne ``0``).
- ``"BAEL 93"`` : citée dans le guide officiel ``Getting Started Guide Robot API.pdf`` (p. 13).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

import pythoncom

from kajizmo_core.domain.models import RobotNormInfo
from kajizmo_core.infrastructure.robot.robot_connector import RobotConnector
from kajizmo_core.infrastructure.robot.robot_project_manager import (
    RobotProjectManager,
)

# Valeurs exactes de l'énumération IRobotCodeType (vérifiées dans robotom.tlb 26.0)
I_CT_RC_REAL_REINF = 3
I_CT_RC_THEORETICAL_REINF = 4
I_CT_CODE_COMBINATIONS = 9


@dataclass(frozen=True)
class CombinationNormSpec:
    """Description exacte d'un identifiant de norme de combinaison reconnu."""

    display_name: str
    is_bael: bool


KNOWN_COMBINATION_CODES: dict[str, CombinationNormSpec] = {
    "BAEL 91": CombinationNormSpec(display_name="BAEL 91", is_bael=True),
    "BAEL 93": CombinationNormSpec(display_name="BAEL 93", is_bael=True),
}


class RobotNormError(RuntimeError):
    """Erreur de base liée à la lecture ou validation des normes Robot."""


class RobotNormComError(RobotNormError):
    """Erreur COM survenue lors de la lecture des normes actives."""


class NormUnavailableError(RobotNormError):
    """La norme de combinaison des charges n'est pas disponible dans le projet."""


class UnknownNormError(RobotNormError):
    """L'identifiant de norme retourné par RobotOM n'est pas reconnu."""


def _format_com_error(err: pythoncom.com_error) -> str:
    """Formate un ``pythoncom.com_error`` avec son code HRESULT hexadécimal."""
    code = err.hresult & 0xFFFFFFFF
    return f"HRESULT=0x{code:08X} ({err.strerror})"


def _normalize_code_string(raw: object) -> str | None:
    """Normalise une chaîne de code retournée par ``GetActiveCode`` (``None`` si vide)."""
    if raw is None:
        return None
    text = str(raw).strip()
    return text if text else None


class RobotNormManager:
    """Lit et identifie les normes de combinaison et de béton armé du projet Robot actif.

    Contraintes respectées :
    - Lecture seule uniquement (aucun appel à ``SetActiveCode`` / ``Save``).
    - Réutilise ``RobotConnector`` et ``RobotProjectManager``.
    - Ne considère jamais une norme inconnue comme BAEL.
    - Respecte le thread propriétaire STA.
    """

    def __init__(
        self,
        connector: RobotConnector,
        project_manager: RobotProjectManager | None = None,
        known_codes: Mapping[str, CombinationNormSpec] | None = None,
    ) -> None:
        self._connector = connector
        self._project_manager = (
            project_manager if project_manager is not None else RobotProjectManager(connector)
        )
        self._known_codes: Mapping[str, CombinationNormSpec] = (
            known_codes if known_codes is not None else KNOWN_COMBINATION_CODES
        )

    def _read_code_pair(self, prefs: object, code_type: int, label: str) -> tuple[str | None, int | None]:
        """Lit ``GetActiveCode(code_type)`` et ``GetActiveCodeNumber(code_type)``."""
        try:
            raw_code = prefs.GetActiveCode(code_type)  # type: ignore[attr-defined]
        except pythoncom.com_error as err:
            raise RobotNormComError(
                f"Erreur COM lors de la lecture de GetActiveCode({label}={code_type}) : "
                f"{_format_com_error(err)}"
            ) from err

        try:
            raw_num = prefs.GetActiveCodeNumber(code_type)  # type: ignore[attr-defined]
        except pythoncom.com_error as err:
            raise RobotNormComError(
                f"Erreur COM lors de la lecture de GetActiveCodeNumber({label}={code_type}) : "
                f"{_format_com_error(err)}"
            ) from err

        code_str = _normalize_code_string(raw_code)
        code_num = int(raw_num) if raw_num is not None else None
        return code_str, code_num

    def get_norm_info(self) -> RobotNormInfo:
        """Récupère les normes actives du projet Robot (combinaisons + béton armé).

        Raises:
            RobotNotConnectedError: Si ``RobotConnector`` n'est pas connecté.
            NoActiveProjectError: Si aucun projet n'est actif dans Robot.
            RobotThreadError: Si appelé depuis un thread différent du thread STA propriétaire.
            RobotProjectComError: Si la vérification du projet échoue via COM.
            RobotNormComError: Si une erreur COM survient pendant la lecture des préférences/normes.
        """
        # Valide connexion, thread STA et projet actif (lève les exceptions correspondantes).
        self._project_manager.require_active_project()

        app = self._connector.application
        project = None
        prefs = None
        try:
            try:
                project = app.Project
                if project is None:
                    raise RobotNormComError("RobotApplication.Project a retourné None.")
                prefs = project.Preferences
                if prefs is None:
                    raise RobotNormComError("Project.Preferences a retourné None.")
            except pythoncom.com_error as err:
                raise RobotNormComError(
                    f"Erreur COM lors de l'accès à Project.Preferences : {_format_com_error(err)}"
                ) from err

            comb_raw, comb_num = self._read_code_pair(
                prefs, I_CT_CODE_COMBINATIONS, "I_CT_CODE_COMBINATIONS"
            )
            rc_real_raw, rc_real_num = self._read_code_pair(
                prefs, I_CT_RC_REAL_REINF, "I_CT_RC_REAL_REINF"
            )
            rc_theo_raw, rc_theo_num = self._read_code_pair(
                prefs, I_CT_RC_THEORETICAL_REINF, "I_CT_RC_THEORETICAL_REINF"
            )

            if comb_raw is None:
                return RobotNormInfo(
                    is_available=False,
                    combination_code_raw=None,
                    combination_code_number=comb_num,
                    combination_norm_name=None,
                    is_recognized=False,
                    rc_real_reinf_code_raw=rc_real_raw,
                    rc_real_reinf_code_number=rc_real_num,
                    rc_theoretical_reinf_code_raw=rc_theo_raw,
                    rc_theoretical_reinf_code_number=rc_theo_num,
                )

            spec = self._known_codes.get(comb_raw)
            if spec is not None:
                return RobotNormInfo(
                    is_available=True,
                    combination_code_raw=comb_raw,
                    combination_code_number=comb_num,
                    combination_norm_name=spec.display_name,
                    is_recognized=True,
                    rc_real_reinf_code_raw=rc_real_raw,
                    rc_real_reinf_code_number=rc_real_num,
                    rc_theoretical_reinf_code_raw=rc_theo_raw,
                    rc_theoretical_reinf_code_number=rc_theo_num,
                )

            return RobotNormInfo(
                is_available=True,
                combination_code_raw=comb_raw,
                combination_code_number=comb_num,
                combination_norm_name=None,
                is_recognized=False,
                rc_real_reinf_code_raw=rc_real_raw,
                rc_real_reinf_code_number=rc_real_num,
                rc_theoretical_reinf_code_raw=rc_theo_raw,
                rc_theoretical_reinf_code_number=rc_theo_num,
            )
        finally:
            if prefs is not None:
                del prefs
            if project is not None:
                del project

    def is_bael_norm(self, norm_info: RobotNormInfo | None = None) -> bool:
        """Vérifie strictement si la norme de combinaison des charges est BAEL.

        Args:
            norm_info: Informations déjà lues (sinon ``get_norm_info()`` est appelé).

        Returns:
            ``True`` si l'identifiant exact correspond à une norme BAEL reconnue,
            ``False`` s'il correspond à une autre norme reconnue.

        Raises:
            NormUnavailableError: Si la norme de combinaison est indisponible.
            UnknownNormError: Si l'identifiant brut n'est pas reconnu (jamais assimilé à BAEL).
        """
        info = norm_info if norm_info is not None else self.get_norm_info()
        if not info.is_available or info.combination_code_raw is None:
            raise NormUnavailableError(
                "La norme de combinaison des charges est indisponible dans le projet actif."
            )
        spec = self._known_codes.get(info.combination_code_raw)
        if spec is None:
            raise UnknownNormError(
                f"Norme de combinaison non reconnue : {info.combination_code_raw!r}. "
                "Impossible de la considérer comme BAEL."
            )
        return spec.is_bael
