"""Adaptateur RobotOM pour lire et appliquer les préférences projet supportées.

Seule couche autorisée à accéder à ``Project.Preferences`` (COM STA unique).
Les sections ``.cov`` non exposées par RobotOM 26.0 (ex. absence de ``LoadCov``)
sont explicitement signalées comme ``NON_EXPOSE``.
"""

from __future__ import annotations

from dataclasses import dataclass
import logging

import pythoncom

from kajizmo_core.domain.models.project_preferences import PreferenceProfile
from kajizmo_core.infrastructure.logging_config import get_logger, log_event
from kajizmo_core.infrastructure.robot.robot_connector import RobotConnector
from kajizmo_core.infrastructure.robot.robot_norm_manager import (
    I_CT_CODE_COMBINATIONS,
    I_CT_RC_REAL_REINF,
    I_CT_RC_THEORETICAL_REINF,
)
from kajizmo_core.infrastructure.robot.robot_project_manager import (
    RobotProjectManager,
)

# Constantes vérifiées dans IRobotCodeType (RobotOM 26.0)
I_CT_SEISMIC_LOADS = 7
I_DB_MATERIALS = 1  # I_DB_TYPE_MATERIALS


class RobotPreferencesError(RuntimeError):
    """Erreur liée à la lecture ou l'application des préférences projet."""


@dataclass(frozen=True)
class RobotCurrentPreferences:
    """Valeurs actuellement lues sur ``Project.Preferences``."""

    combination_norm: str | None
    rc_real_norm: str | None
    rc_real_norm_number: int | None
    rc_theoretical_norm: str | None
    rc_theoretical_norm_number: int | None
    seismic_norm: str | None
    seismic_norm_number: int | None
    material_database: str | None


def _safe_str(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _safe_int(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


class RobotPreferencesManager:
    """Lit et applique les préférences exposées par ``IRobotProjectPreferences``."""

    def __init__(
        self,
        connector: RobotConnector,
        project_manager: RobotProjectManager | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self._connector = connector
        self._project_manager = (
            project_manager if project_manager is not None else RobotProjectManager(connector)
        )
        self._logger = logger or get_logger("robot_preferences")

    def _get_preferences_com(self):
        project_info = self._project_manager.get_project_info()
        if not project_info.is_active:
            raise RobotPreferencesError("Aucun projet Robot actif.")
        try:
            prefs = self._connector.application.Project.Preferences
        except pythoncom.com_error as err:
            raise RobotPreferencesError(f"Erreur COM d'accès à Project.Preferences : {err}") from err
        if prefs is None:
            raise RobotPreferencesError("Project.Preferences est inaccessible.")
        return prefs

    def read_current_preferences(self) -> RobotCurrentPreferences:
        """Lit les normes et bases actuellement configurées dans le projet actif."""
        prefs = self._get_preferences_com()
        try:
            comb_norm = _safe_str(prefs.GetActiveCode(I_CT_CODE_COMBINATIONS))
            rc_real = _safe_str(prefs.GetActiveCode(I_CT_RC_REAL_REINF))
            rc_real_num = _safe_int(prefs.GetActiveCodeNumber(I_CT_RC_REAL_REINF))
            rc_theo = _safe_str(prefs.GetActiveCode(I_CT_RC_THEORETICAL_REINF))
            rc_theo_num = _safe_int(prefs.GetActiveCodeNumber(I_CT_RC_THEORETICAL_REINF))
            try:
                seismic = _safe_str(prefs.GetActiveCode(I_CT_SEISMIC_LOADS))
                seismic_num = _safe_int(prefs.GetActiveCodeNumber(I_CT_SEISMIC_LOADS))
            except Exception:  # noqa: BLE001
                seismic = None
                seismic_num = None
            try:
                mat_db = _safe_str(prefs.GetCurrentDatabase(I_DB_MATERIALS))
            except Exception:  # noqa: BLE001
                mat_db = None
        finally:
            del prefs

        return RobotCurrentPreferences(
            combination_norm=comb_norm,
            rc_real_norm=rc_real,
            rc_real_norm_number=rc_real_num,
            rc_theoretical_norm=rc_theo,
            rc_theoretical_norm_number=rc_theo_num,
            seismic_norm=seismic,
            seismic_norm_number=seismic_num,
            material_database=mat_db,
        )

    def apply_profile(self, profile: PreferenceProfile) -> tuple[list[str], list[str], list[str]]:
        """Applique les paramètres supportés par RobotOM 26.0.

        Returns:
            ``(applied_keys, skipped_keys, errors)``
        """
        log_event(
            self._logger,
            logging.INFO,
            f"Application du profil {profile.name!r} sur Project.Preferences",
            mission="PREFS",
            step="APPLY_START",
        )
        prefs = self._get_preferences_com()
        applied: list[str] = []
        skipped: list[str] = []
        errors: list[str] = []

        try:
            # 1. Norme de combinaison
            if profile.combination_norm:
                try:
                    res = prefs.SetActiveCode(I_CT_CODE_COMBINATIONS, profile.combination_norm)
                    log_event(
                        self._logger,
                        logging.INFO,
                        f"SetActiveCode(comb={profile.combination_norm!r}) -> {res!r}",
                        mission="PREFS",
                        step="SET_COMB_NORM",
                    )
                    applied.append("combination_norm")
                except Exception as err:  # noqa: BLE001
                    msg = f"Norme combinaisons ({profile.combination_norm}) : {err}"
                    errors.append(msg)
                    log_event(
                        self._logger,
                        logging.ERROR,
                        msg,
                        mission="PREFS",
                        step="SET_COMB_NORM",
                        exc_info=True,
                    )

            # 2. Norme béton armé (ferraillage réel)
            if profile.rc_real_norm_number is not None:
                try:
                    res = prefs.SetActiveCodeNumber(I_CT_RC_REAL_REINF, profile.rc_real_norm_number)
                    log_event(
                        self._logger,
                        logging.INFO,
                        f"SetActiveCodeNumber(rc_real={profile.rc_real_norm_number}) -> {res!r}",
                        mission="PREFS",
                        step="SET_RC_REAL",
                    )
                    applied.append("rc_real_norm")
                except Exception as err:  # noqa: BLE001
                    msg = f"Norme BA réel ({profile.rc_real_norm_number}) : {err}"
                    errors.append(msg)
                    log_event(
                        self._logger,
                        logging.ERROR,
                        msg,
                        mission="PREFS",
                        step="SET_RC_REAL",
                        exc_info=True,
                    )
            elif profile.rc_real_norm:
                try:
                    res = prefs.SetActiveCode(I_CT_RC_REAL_REINF, profile.rc_real_norm)
                    log_event(
                        self._logger,
                        logging.INFO,
                        f"SetActiveCode(rc_real={profile.rc_real_norm!r}) -> {res!r}",
                        mission="PREFS",
                        step="SET_RC_REAL",
                    )
                    applied.append("rc_real_norm")
                except Exception as err:  # noqa: BLE001
                    msg = f"Norme BA réel ({profile.rc_real_norm}) : {err}"
                    errors.append(msg)
                    log_event(
                        self._logger,
                        logging.ERROR,
                        msg,
                        mission="PREFS",
                        step="SET_RC_REAL",
                        exc_info=True,
                    )

            # 3. Norme béton armé (ferraillage théorique)
            if profile.rc_theoretical_norm_number is not None:
                try:
                    res = prefs.SetActiveCodeNumber(I_CT_RC_THEORETICAL_REINF, profile.rc_theoretical_norm_number)
                    log_event(
                        self._logger,
                        logging.INFO,
                        f"SetActiveCodeNumber(rc_theo={profile.rc_theoretical_norm_number}) -> {res!r}",
                        mission="PREFS",
                        step="SET_RC_THEO",
                    )
                    applied.append("rc_theoretical_norm")
                except Exception as err:  # noqa: BLE001
                    msg = f"Norme BA théorique ({profile.rc_theoretical_norm_number}) : {err}"
                    errors.append(msg)
                    log_event(
                        self._logger,
                        logging.ERROR,
                        msg,
                        mission="PREFS",
                        step="SET_RC_THEO",
                        exc_info=True,
                    )

            # 4. Norme sismique
            if profile.seismic_norm_number is not None:
                try:
                    res = prefs.SetActiveCodeNumber(I_CT_SEISMIC_LOADS, profile.seismic_norm_number)
                    log_event(
                        self._logger,
                        logging.INFO if res else logging.ERROR,
                        f"SetActiveCodeNumber(seismic={profile.seismic_norm_number}) -> {res!r}",
                        mission="PREFS",
                        step="SET_SEISMIC",
                    )
                    if res:
                        applied.append("seismic_norm")
                    else:
                        errors.append(
                            f"Norme sismique ({profile.seismic_norm_number}) refusée par Robot (retour={res!r})."
                        )
                except Exception as err:  # noqa: BLE001
                    msg = f"Norme sismique ({profile.seismic_norm_number}) : {err}"
                    errors.append(msg)
                    log_event(
                        self._logger,
                        logging.ERROR,
                        msg,
                        mission="PREFS",
                        step="SET_SEISMIC",
                        exc_info=True,
                    )

            # 5. Base matériaux
            if profile.material_database:
                try:
                    res = prefs.SetCurrentDatabase(I_DB_MATERIALS, profile.material_database)
                    log_event(
                        self._logger,
                        logging.INFO,
                        f"SetCurrentDatabase(materials={profile.material_database!r}) -> {res!r}",
                        mission="PREFS",
                        step="SET_MAT_DB",
                    )
                    applied.append("material_database")
                except Exception as err:  # noqa: BLE001
                    msg = f"Base matériaux ({profile.material_database}) : {err}"
                    errors.append(msg)
                    log_event(
                        self._logger,
                        logging.ERROR,
                        msg,
                        mission="PREFS",
                        step="SET_MAT_DB",
                        exc_info=True,
                    )

            # Sections .cov non chargées directement par RobotOM
            skipped.append("cov_units_and_mesh_details")

            if applied:
                try:
                    save_res = prefs.Save()
                    log_event(
                        self._logger,
                        logging.INFO,
                        f"Preferences.Save() -> {save_res!r}",
                        mission="PREFS",
                        step="SAVE",
                    )
                except Exception as err:  # noqa: BLE001
                    msg = f"Preferences.Save() échec : {err}"
                    errors.append(msg)
                    log_event(
                        self._logger,
                        logging.ERROR,
                        msg,
                        mission="PREFS",
                        step="SAVE",
                        exc_info=True,
                    )
        finally:
            del prefs

        log_event(
            self._logger,
            logging.INFO if not errors else logging.WARNING,
            f"Fin application profil : applied={applied}, skipped={skipped}, errors={len(errors)}",
            mission="PREFS",
            step="APPLY_DONE",
        )
        return applied, skipped, errors
