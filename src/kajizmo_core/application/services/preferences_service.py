"""Service applicatif de gestion et comparaison des préférences de projet (.cov)."""

from __future__ import annotations

from pathlib import Path
import logging
import time
from typing import Protocol

from kajizmo_core.domain.models.project_preferences import (
    PreferenceApplyResult,
    PreferenceComparisonResult,
    PreferenceDiffItem,
    PreferenceDiffStatus,
    PreferenceProfile,
)
from kajizmo_core.infrastructure.logging_config import get_logger, log_event
from kajizmo_core.infrastructure.persistence.profile_store import ProfileStore


class RobotPreferencesPort(Protocol):
    """Port minimal d'accès aux préférences du projet Robot actif."""

    def read_current_preferences(self) -> object:
        ...

    def apply_profile(self, profile: PreferenceProfile) -> tuple[list[str], list[str], list[str]]:
        ...


def _norm_eq(a: str | None, b: str | None) -> bool:
    if a is None or b is None:
        return a == b
    return a.strip().casefold() == b.strip().casefold()


class PreferencesService:
    """Orchestre le profil `.cov` embarqué, la comparaison et l'application sur Robot."""

    def __init__(
        self,
        store: ProfileStore,
        robot_prefs: RobotPreferencesPort,
        logger: logging.Logger | None = None,
    ) -> None:
        self._store = store
        self._robot_prefs = robot_prefs
        self._logger = logger or get_logger("preferences_service")

    def get_active_profile(self) -> PreferenceProfile:
        return self._store.load_active_profile()

    def import_cov_file(self, source_path: Path | str) -> PreferenceProfile:
        profile = self._store.import_cov_file(source_path)
        log_event(
            self._logger,
            logging.INFO,
            f"Profil .cov importé en interne : {profile.name!r} (depuis {source_path})",
            mission="PREFS",
            step="IMPORT_COV",
        )
        return profile

    def reset_to_default(self) -> PreferenceProfile:
        profile = self._store.reset_to_default()
        log_event(
            self._logger,
            logging.INFO,
            f"Profil réinitialisé au défaut embarqué : {profile.name!r}",
            mission="PREFS",
            step="RESET_COV",
        )
        return profile

    def compare_with_active_project(self) -> PreferenceComparisonResult:
        """Compare les paramètres exposés par RobotOM avec le profil mémorisé."""
        profile = self._store.load_active_profile()
        current = self._robot_prefs.read_current_preferences()

        items: list[PreferenceDiffItem] = []

        # Norme de combinaisons
        cur_comb = getattr(current, "combination_norm", None)
        if profile.combination_norm is not None:
            items.append(
                PreferenceDiffItem(
                    key="combination_norm",
                    label="Norme combinaisons",
                    current_value=cur_comb,
                    expected_value=profile.combination_norm,
                    status=(
                        PreferenceDiffStatus.CONFORME
                        if _norm_eq(cur_comb, profile.combination_norm)
                        else PreferenceDiffStatus.DIFFERENT
                    ),
                )
            )

        # Norme BA (réel) — comparaison prioritairement par numéro Robot
        cur_rc_real = getattr(current, "rc_real_norm", None)
        cur_rc_real_num = getattr(current, "rc_real_norm_number", None)
        if profile.rc_real_norm_number is not None or profile.rc_real_norm is not None:
            if profile.rc_real_norm_number is not None and cur_rc_real_num is not None:
                match = cur_rc_real_num == profile.rc_real_norm_number
            else:
                match = _norm_eq(cur_rc_real, profile.rc_real_norm)
            items.append(
                PreferenceDiffItem(
                    key="rc_real_norm",
                    label="Norme BA (ferr. réel)",
                    current_value=f"{cur_rc_real} (#{cur_rc_real_num})" if cur_rc_real_num is not None else cur_rc_real,
                    expected_value=(
                        f"{profile.rc_real_norm} (#{profile.rc_real_norm_number})"
                        if profile.rc_real_norm_number is not None
                        else profile.rc_real_norm
                    ),
                    status=PreferenceDiffStatus.CONFORME if match else PreferenceDiffStatus.DIFFERENT,
                )
            )

        # Norme sismique
        cur_seis = getattr(current, "seismic_norm", None)
        cur_seis_num = getattr(current, "seismic_norm_number", None)
        if profile.seismic_norm_number is not None or profile.seismic_norm is not None:
            if profile.seismic_norm_number is not None and cur_seis_num is not None:
                match = cur_seis_num == profile.seismic_norm_number
            else:
                match = _norm_eq(cur_seis, profile.seismic_norm)
            items.append(
                PreferenceDiffItem(
                    key="seismic_norm",
                    label="Norme sismique",
                    current_value=f"{cur_seis} (#{cur_seis_num})" if cur_seis_num is not None else cur_seis,
                    expected_value=(
                        f"{profile.seismic_norm} (#{profile.seismic_norm_number})"
                        if profile.seismic_norm_number is not None
                        else profile.seismic_norm
                    ),
                    status=PreferenceDiffStatus.CONFORME if match else PreferenceDiffStatus.DIFFERENT,
                )
            )

        # Base matériaux
        cur_mat = getattr(current, "material_database", None)
        if profile.material_database is not None:
            items.append(
                PreferenceDiffItem(
                    key="material_database",
                    label="Base matériaux",
                    current_value=cur_mat,
                    expected_value=profile.material_database,
                    status=(
                        PreferenceDiffStatus.CONFORME
                        if _norm_eq(cur_mat, profile.material_database)
                        else PreferenceDiffStatus.DIFFERENT
                    ),
                )
            )

        # Éléments .cov non exposés par LoadCov dans RobotOM
        items.append(
            PreferenceDiffItem(
                key="cov_units_and_mesh_details",
                label="Unités & options fines maillage (.cov)",
                current_value="Géré par Robot",
                expected_value=f"Longueur={profile.length_unit or '?'}, Force={profile.force_unit or '?'}",
                status=PreferenceDiffStatus.NON_EXPOSE,
                applicable=False,
            )
        )

        return PreferenceComparisonResult(profile=profile, items=tuple(items))

    def apply_active_profile(self) -> PreferenceApplyResult:
        """Applique le profil actif sur le projet Robot puis relit la comparaison."""
        started = time.perf_counter()
        profile = self._store.load_active_profile()
        before = self.compare_with_active_project()
        applied, skipped, errors = self._robot_prefs.apply_profile(profile)
        after = self.compare_with_active_project()
        duration_ms = (time.perf_counter() - started) * 1000.0

        summary = "; ".join(
            f"{it.key}: {it.current_value} (attendu={it.expected_value}, {it.status.value})"
            for it in after.items
        )
        log_event(
            self._logger,
            logging.INFO if (not errors and after.is_conformant) else logging.WARNING,
            f"Comparaison après application (écarts {before.diff_count} -> {after.diff_count}) : {summary}",
            mission="PREFS",
            step="APPLY_VERIFY",
            duration_ms=duration_ms,
        )
        return PreferenceApplyResult(
            applied_keys=tuple(applied),
            skipped_keys=tuple(skipped),
            errors=tuple(errors),
            comparison_after=after,
        )
