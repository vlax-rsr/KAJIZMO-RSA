"""Contrat minimal entre le noyau KAJIZMO-RSA et les extensions."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable

if TYPE_CHECKING:
    from PySide6.QtWidgets import QWidget

    from kajizmo_core.infrastructure.reporting.report_writer import ReportWriter
    from kajizmo_core.infrastructure.robot.robot_connector import RobotConnector
    from kajizmo_core.infrastructure.robot.robot_load_case_manager import (
        RobotLoadCaseManager,
    )
    from kajizmo_core.infrastructure.robot.robot_norm_manager import RobotNormManager
    from kajizmo_core.infrastructure.robot.robot_project_manager import (
        RobotProjectManager,
    )
    from kajizmo_core.infrastructure.robot.robot_section_assigner import (
        RobotSectionAssigner,
    )
    from kajizmo_core.infrastructure.robot.robot_structure_extractor import (
        RobotStructureExtractor,
    )


@dataclass(frozen=True)
class ExtensionManifest:
    """Métadonnées lues dans ``extension.json``."""

    id: str
    tab_title: str
    version: str = "0.1.0"
    order: int = 100
    enabled: bool = True
    entry: str = "create_tab"
    description: str = ""
    folder: Path = Path(".")


@dataclass(frozen=True)
class ExtensionContext:
    """Services partagés fournis par le noyau à chaque extension (thread STA unique)."""

    connector: RobotConnector
    project_manager: RobotProjectManager
    norm_manager: RobotNormManager
    load_case_manager: RobotLoadCaseManager
    structure_extractor: RobotStructureExtractor
    section_assigner: RobotSectionAssigner
    report_writer: ReportWriter
    logs_dir: Path
    session_id: str
    extension_dir: Path
    is_connected_fn: Callable[[], bool]
    get_project_name_fn: Callable[[], str | None]
    get_norm_name_fn: Callable[[], str | None]
    notify_model_changed_fn: Callable[[], None]
    report_progress_fn: Callable[[int | None, str], None] = lambda _pct, _msg: None


@dataclass
class LoadedExtension:
    """Résultat de découverte/chargement d'une extension."""

    manifest: ExtensionManifest
    status: str  # "loaded" | "disabled" | "error"
    widget: QWidget | None = None
    error: str | None = None
    module: Any = None
