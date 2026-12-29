"""Modèles métier immuables pour les préférences de projet (.cov).

Totalement indépendants de RobotOM et de PySide6.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class PreferenceDiffStatus(str, Enum):
    """État de conformité d'un paramètre entre le projet actif et le profil."""

    CONFORME = "conforme"
    DIFFERENT = "different"
    NON_EXPOSE = "non_expose"


@dataclass(frozen=True)
class PreferenceProfile:
    """Profil de préférences extrait d'un fichier ``.cov`` (autonome)."""

    name: str
    version: str | None
    is_default_embedded: bool
    combination_norm: str | None = None
    rc_real_norm: str | None = None
    rc_real_norm_number: int | None = None
    rc_theoretical_norm: str | None = None
    rc_theoretical_norm_number: int | None = None
    seismic_norm: str | None = None
    seismic_norm_number: int | None = None
    material_database: str | None = None
    length_unit: str | None = None
    force_unit: str | None = None


@dataclass(frozen=True)
class PreferenceDiffItem:
    """Comparaison d'un paramètre entre le projet Robot actif et le profil."""

    key: str
    label: str
    current_value: str | None
    expected_value: str | None
    status: PreferenceDiffStatus
    applicable: bool = True


@dataclass(frozen=True)
class PreferenceComparisonResult:
    """Résultat complet de la comparaison projet actif vs profil par défaut."""

    profile: PreferenceProfile
    items: tuple[PreferenceDiffItem, ...]

    @property
    def is_conformant(self) -> bool:
        """Retourne ``True`` si aucun paramètre comparable n'est différent."""
        return all(item.status != PreferenceDiffStatus.DIFFERENT for item in self.items)

    @property
    def diff_count(self) -> int:
        return sum(1 for item in self.items if item.status == PreferenceDiffStatus.DIFFERENT)


@dataclass(frozen=True)
class PreferenceApplyResult:
    """Bilan honnête d'une application de préférences sur le projet Robot."""

    applied_keys: tuple[str, ...]
    skipped_keys: tuple[str, ...]
    errors: tuple[str, ...]
    comparison_after: PreferenceComparisonResult | None = None
