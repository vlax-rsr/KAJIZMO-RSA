"""Découverte et chargement dynamique des extensions depuis ``extensions/``.

Règles :
- Chaque extension est un sous-dossier contenant ``extension.json`` et ``__init__.py``.
- Les sous-dossiers commençant par ``_`` ou ``.`` sont ignorés.
- Une extension invalide ou en erreur n'empêche jamais le démarrage du noyau.
- Supprimer le dossier de l'extension suffit à la retirer au lancement suivant.
"""

from __future__ import annotations

import importlib.util
import json
import logging
import sys
from pathlib import Path
from typing import Callable

from kajizmo_core.extensions.contract import (
    ExtensionContext,
    ExtensionManifest,
    LoadedExtension,
)
from kajizmo_core.infrastructure.logging_config import get_logger, log_event
from kajizmo_core.infrastructure.performance import measure_operation


def _parse_manifest(folder: Path) -> ExtensionManifest:
    manifest_path = folder / "extension.json"
    raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("extension.json doit contenir un objet JSON.")
    ext_id = str(raw.get("id") or folder.name).strip()
    tab_title = str(raw.get("tab_title") or ext_id).strip()
    if not ext_id or not tab_title:
        raise ValueError("Les champs 'id' et 'tab_title' sont requis.")
    return ExtensionManifest(
        id=ext_id,
        tab_title=tab_title,
        version=str(raw.get("version", "0.1.0")),
        order=int(raw.get("order", 100)),
        enabled=bool(raw.get("enabled", True)),
        entry=str(raw.get("entry", "create_tab")),
        description=str(raw.get("description", "")),
        folder=folder,
    )


def discover_manifests(extensions_dir: Path) -> tuple[list[ExtensionManifest], list[LoadedExtension]]:
    """Découvre les manifestes dans ``extensions_dir`` triés par ``(order, tab_title)``."""
    manifests: list[ExtensionManifest] = []
    errors: list[LoadedExtension] = []
    if not extensions_dir.exists() or not extensions_dir.is_dir():
        return manifests, errors

    for child in sorted(extensions_dir.iterdir(), key=lambda p: p.name.lower()):
        if not child.is_dir():
            continue
        if child.name.startswith(("_", ".")):
            continue
        manifest_path = child / "extension.json"
        if not manifest_path.is_file():
            continue
        try:
            manifests.append(_parse_manifest(child))
        except Exception as err:  # noqa: BLE001
            fallback = ExtensionManifest(id=child.name, tab_title=child.name, folder=child)
            errors.append(
                LoadedExtension(
                    manifest=fallback,
                    status="error",
                    error=f"Manifeste invalide : {err}",
                )
            )

    manifests.sort(key=lambda m: (m.order, m.tab_title.lower()))
    return manifests, errors


def _import_extension_module(manifest: ExtensionManifest):
    init_file = manifest.folder / "__init__.py"
    if not init_file.is_file():
        raise FileNotFoundError(f"Fichier introuvable : {init_file.name}")

    module_name = f"kajizmo_ext_{manifest.id}"
    # Ajouter le dossier de l'extension dans sys.path pour ses imports locaux internes
    ext_dir_str = str(manifest.folder)
    if ext_dir_str not in sys.path:
        sys.path.insert(0, ext_dir_str)

    spec = importlib.util.spec_from_file_location(
        module_name,
        str(init_file),
        submodule_search_locations=[ext_dir_str],
    )
    if spec is None or spec.loader is None:
        raise ImportError(f"Impossible de créer le spec Python pour {manifest.id}")

    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def load_extensions(
    extensions_dir: Path,
    context_factory: Callable[[Path], ExtensionContext],
) -> list[LoadedExtension]:
    """Découvre et charge toutes les extensions valides de ``extensions_dir``."""
    logger = get_logger("extensions.loader")
    with measure_operation("EXT", "DISCOVERY"):
        manifests, results = discover_manifests(extensions_dir)

    for manifest in manifests:
        if not manifest.enabled:
            results.append(LoadedExtension(manifest=manifest, status="disabled"))
            log_event(
                logger,
                logging.INFO,
                f"Extension désactivée : {manifest.id} ({manifest.folder.name})",
                mission="EXT",
                step="DISABLED",
            )
            continue

        try:
            with measure_operation("EXT", f"{manifest.id}.IMPORT"):
                module = _import_extension_module(manifest)
            entry_fn = getattr(module, manifest.entry, None)
            if not callable(entry_fn):
                raise AttributeError(
                    f"Point d'entrée {manifest.entry!r} absent ou non appelable."
                )
            with measure_operation("EXT", f"{manifest.id}.CREATE"):
                context = context_factory(manifest.folder)
                widget = entry_fn(context)
            results.append(
                LoadedExtension(
                    manifest=manifest,
                    status="loaded",
                    widget=widget,
                    module=module,
                )
            )
            log_event(
                logger,
                logging.INFO,
                f"Extension chargée : {manifest.id} v{manifest.version} (ordre={manifest.order})",
                mission="EXT",
                step="LOADED",
            )
        except Exception as err:  # noqa: BLE001
            results.append(
                LoadedExtension(
                    manifest=manifest,
                    status="error",
                    error=f"{type(err).__name__} : {err}",
                )
            )
            log_event(
                logger,
                logging.ERROR,
                f"Échec chargement extension {manifest.id} : {type(err).__name__} : {err}",
                mission="EXT",
                step="ERROR",
            )

    return results
