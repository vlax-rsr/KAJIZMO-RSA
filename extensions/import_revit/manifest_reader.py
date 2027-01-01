"""Lecture et validation du fichier pont ``projet_kajizmo.json`` (Revit -> Robot)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


class ManifestError(ValueError):
    """Erreur de format ou de contenu dans projet_kajizmo.json."""


@dataclass(frozen=True)
class RevitLevelEntry:
    """Un niveau exporté depuis Revit et son fichier DWG associé."""

    name: str
    view_name: str
    bottom_m: float
    top_m: float
    is_base: bool
    dwg_path: Path

    @property
    def height_m(self) -> float:
        return round(self.top_m - self.bottom_m, 4)

    @property
    def dwg_exists(self) -> bool:
        return self.dwg_path.is_file()


@dataclass(frozen=True)
class RevitProjectManifest:
    """Contenu validé d'un fichier projet_kajizmo.json."""

    schema_version: str
    project: str
    manifest_path: Path
    levels: tuple[RevitLevelEntry, ...]


def read_manifest(path: str | Path) -> RevitProjectManifest:
    """Lit et valide un fichier ``projet_kajizmo.json``."""
    p = Path(path).resolve()
    if not p.is_file():
        raise ManifestError(f"Fichier introuvable : {p}")
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except Exception as err:  # noqa: BLE001
        raise ManifestError(f"JSON invalide : {err}") from err

    if not isinstance(raw, dict):
        raise ManifestError("Le manifeste doit contenir un objet JSON.")

    raw_levels = raw.get("levels")
    if not isinstance(raw_levels, list) or not raw_levels:
        raise ManifestError("Aucun niveau trouvé dans projet_kajizmo.json.")

    levels: list[RevitLevelEntry] = []
    for idx, item in enumerate(raw_levels):
        if not isinstance(item, dict):
            raise ManifestError(f"Entrée de niveau invalide à l'index {idx}.")
        name = str(item.get("name") or "").strip()
        if not name:
            raise ManifestError(f"Nom de niveau manquant à l'index {idx}.")
        try:
            bottom_m = float(item["bottom_m"])
            top_m = float(item["top_m"])
        except (KeyError, TypeError, ValueError) as err:
            raise ManifestError(f"Cotes invalides pour le niveau {name!r}.") from err
        if top_m <= bottom_m:
            raise ManifestError(
                f"Cote haute ({top_m}) <= cote basse ({bottom_m}) pour le niveau {name!r}."
            )
        dwg_rel = str(item.get("dwg_file") or "").strip()
        if not dwg_rel:
            raise ManifestError(f"Fichier DWG manquant pour le niveau {name!r}.")
        dwg_path = Path(dwg_rel)
        if not dwg_path.is_absolute():
            dwg_path = p.parent / dwg_path
        levels.append(
            RevitLevelEntry(
                name=name,
                view_name=str(item.get("view_name") or name),
                bottom_m=bottom_m,
                top_m=top_m,
                is_base=bool(item.get("is_base", idx == 0)),
                dwg_path=dwg_path,
            )
        )

    levels.sort(key=lambda lv: lv.bottom_m)
    return RevitProjectManifest(
        schema_version=str(raw.get("schema_version") or "1.0"),
        project=str(raw.get("project") or p.parent.name),
        manifest_path=p,
        levels=tuple(levels),
    )
