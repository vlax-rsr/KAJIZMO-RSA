"""Stockage autonome du profil ``.cov`` actif (indépendant du fichier source)."""

from __future__ import annotations

import shutil
from pathlib import Path

from kajizmo_core.domain.models.project_preferences import PreferenceProfile
from kajizmo_core.infrastructure.persistence.cov_parser import parse_cov_file

DEFAULT_EMBEDDED_COV = Path(__file__).resolve().parent / "default_profile.cov"


class ProfileStore:
    """Gère le profil actif copié en interne (sans dépendance au ``.cov`` d'origine)."""

    def __init__(
        self,
        config_dir: Path | str,
        *,
        default_cov_path: Path | str | None = None,
    ) -> None:
        self._config_dir = Path(config_dir)
        self._active_cov_path = self._config_dir / "active_profile.cov"
        self._default_cov_path = (
            Path(default_cov_path) if default_cov_path is not None else DEFAULT_EMBEDDED_COV
        )

    @property
    def active_cov_path(self) -> Path:
        return self._active_cov_path

    @property
    def has_custom_profile(self) -> bool:
        return self._active_cov_path.is_file()

    def load_active_profile(self) -> PreferenceProfile:
        """Charge le profil mémorisé, sinon le profil embarqué par défaut."""
        if self._active_cov_path.is_file():
            return parse_cov_file(self._active_cov_path, is_default_embedded=False)
        return parse_cov_file(self._default_cov_path, is_default_embedded=True)

    def import_cov_file(self, source_path: Path | str) -> PreferenceProfile:
        """Valide un fichier ``.cov`` puis en sauvegarde une copie interne autonome."""
        src = Path(source_path)
        # Valide avant d'écraser la copie interne existante.
        parse_cov_file(src, is_default_embedded=False)

        self._config_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, self._active_cov_path)
        return parse_cov_file(self._active_cov_path, is_default_embedded=False)

    def reset_to_default(self) -> PreferenceProfile:
        """Supprime la copie utilisateur et revient au profil par défaut embarqué."""
        if self._active_cov_path.is_file():
            self._active_cov_path.unlink()
        return parse_cov_file(self._default_cov_path, is_default_embedded=True)
