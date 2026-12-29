"""Réaffectation sécurisée des sections de poteaux dans Robot 2026 (Phase 4).

Crée ou réutilise les étiquettes de sections béton armé rectangulaires,
les affecte aux barres ciblées et vérifie la relecture de chaque barre.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import pythoncom

from kajizmo_core.infrastructure.logging_config import get_logger, log_event
from kajizmo_core.infrastructure.robot.robot_connector import RobotConnector
from kajizmo_core.infrastructure.robot.robot_project_manager import (
    RobotProjectManager,
)

# Constantes vérifiées dans robotom.tlb (RobotOM 26.0)
I_LT_BAR_SECTION = 3
I_BST_STANDARD = 0
I_BSST_CONCR_COL_R = -108
I_BSST_CONCR_BEAM_RECT = -3
I_BSCDV_COL_H = 0
I_BSCDV_COL_B = 1
I_BSCDV_BEAM_RECT_H = 0
I_BSCDV_BEAM_RECT_B = 1


class RobotSectionAssignError(RuntimeError):
    """Erreur lors de la création ou de la réaffectation d'une section."""


@dataclass(frozen=True)
class SectionAssignmentRequest:
    """Demande de réaffectation pour un poteau (dimensions en cm)."""

    bar_id: int
    largeur_cm: float
    hauteur_cm: float


@dataclass(frozen=True)
class SectionAssignmentResult:
    """Résultat vérifié de la réaffectation d'un lot de poteaux."""

    assigned: tuple[tuple[int, str], ...]  # (bar_id, label_name)
    created_labels: tuple[str, ...]
    errors: tuple[str, ...]


def format_section_label_name(largeur_cm: float, hauteur_cm: float) -> str:
    """Nom standardisé d'une étiquette de section rectangulaire béton (en cm)."""
    b_int = int(round(largeur_cm))
    h_int = int(round(hauteur_cm))
    return f"Poteau {b_int}x{h_int}"


def format_beam_section_label_name(largeur_cm: float, hauteur_cm: float) -> str:
    """Nom standardisé d'une étiquette de section rectangulaire poutre BA (en cm)."""
    b_int = int(round(largeur_cm))
    h_int = int(round(hauteur_cm))
    return f"Poutre {b_int}x{h_int}"


class RobotSectionAssigner:
    """Crée/retrouve et réaffecte des sections rectangulaires BA dans Robot."""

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
        self._logger = logger or get_logger("section_assigner")

    def assign_sections(
        self,
        requests: list[SectionAssignmentRequest],
    ) -> SectionAssignmentResult:
        """Affecte les sections demandées et vérifie chaque barre après écriture."""
        if not requests:
            return SectionAssignmentResult(assigned=(), created_labels=(), errors=())

        proj_info = self._project_manager.get_project_info()
        if not proj_info.is_active:
            raise RobotSectionAssignError("Aucun projet Robot actif.")

        log_event(
            self._logger,
            logging.INFO,
            f"Réaffectation de {len(requests)} poteau(x) dans {proj_info.file_name!r}",
            mission="POTEAUX_P4",
            step="ASSIGN_START",
        )

        assigned: list[tuple[int, str]] = []
        created_labels: list[str] = []
        errors: list[str] = []
        known_labels: set[str] = set()

        app = self._connector.application
        prev_interactive = None
        try:
            prev_interactive = app.Interactive
            app.Interactive = 0
            log_event(
                self._logger,
                logging.INFO,
                f"Mode Robot Interactive=0 (précédent={prev_interactive!r}) pour valider sans dialogue bloquant.",
                mission="POTEAUX_P4",
                step="INTERACTIVE_OFF",
            )
        except Exception:  # noqa: BLE001
            prev_interactive = None

        try:
            structure = app.Project.Structure
            labels_srv = structure.Labels
            bars_srv = structure.Bars
        except pythoncom.com_error as err:
            if prev_interactive is not None:
                try:
                    app.Interactive = prev_interactive
                except Exception:  # noqa: BLE001
                    pass
            raise RobotSectionAssignError(f"Erreur COM d'accès au modèle : {err}") from err

        try:
            for req in requests:
                label_name = format_section_label_name(req.largeur_cm, req.hauteur_cm)
                try:
                    if label_name not in known_labels:
                        exists = int(labels_srv.Exist(I_LT_BAR_SECTION, label_name)) != 0
                        if not exists:
                            self._create_rect_column_label(
                                labels_srv,
                                label_name,
                                req.largeur_cm,
                                req.hauteur_cm,
                            )
                            created_labels.append(label_name)
                        known_labels.add(label_name)

                    bar = bars_srv.Get(req.bar_id)
                    bar.SetLabel(I_LT_BAR_SECTION, label_name)
                    actual = str(bar.GetLabelName(I_LT_BAR_SECTION))
                    if actual != label_name:
                        msg = (
                            f"Vérification échouée pour la barre {req.bar_id} : "
                            f"attendu={label_name!r}, relu={actual!r}."
                        )
                        errors.append(msg)
                        log_event(
                            self._logger,
                            logging.ERROR,
                            msg,
                            mission="POTEAUX_P4",
                            step="VERIFY_FAIL",
                        )
                    else:
                        assigned.append((req.bar_id, label_name))
                except Exception as err:  # noqa: BLE001
                    msg = f"Barre {req.bar_id} ({label_name}) : {type(err).__name__}: {err}"
                    errors.append(msg)
                    log_event(
                        self._logger,
                        logging.ERROR,
                        msg,
                        mission="POTEAUX_P4",
                        step="ASSIGN_ERROR",
                        exc_info=True,
                    )
        finally:
            del bars_srv, labels_srv, structure
            if prev_interactive is not None:
                try:
                    app.Interactive = prev_interactive
                except Exception:  # noqa: BLE001
                    pass

        log_event(
            self._logger,
            logging.INFO if not errors else logging.WARNING,
            f"Fin réaffectation : affectées={len(assigned)}, "
            f"nouvelles étiquettes={len(created_labels)}, erreurs={len(errors)}",
            mission="POTEAUX_P4",
            step="ASSIGN_DONE",
        )
        return SectionAssignmentResult(
            assigned=tuple(assigned),
            created_labels=tuple(created_labels),
            errors=tuple(errors),
        )

    def _create_rect_column_label(
        self,
        labels_srv,
        label_name: str,
        largeur_cm: float,
        hauteur_cm: float,
    ) -> None:
        sec_lbl = labels_srv.Create(I_LT_BAR_SECTION, label_name)
        data = sec_lbl.Data
        data.Type = I_BST_STANDARD
        data.ShapeType = I_BSST_CONCR_COL_R
        conc = data.Concrete
        conc.SetValue(I_BSCDV_COL_B, largeur_cm / 100.0)
        conc.SetValue(I_BSCDV_COL_H, hauteur_cm / 100.0)
        conc.CalcGeometry()
        labels_srv.Store(sec_lbl)
        log_event(
            self._logger,
            logging.INFO,
            f"Étiquette de section créée : {label_name!r} ({largeur_cm:.0f}x{hauteur_cm:.0f} cm)",
            mission="POTEAUX_P4",
            step="CREATE_LABEL",
        )

    def assign_beam_sections(
        self,
        requests: list[SectionAssignmentRequest],
    ) -> SectionAssignmentResult:
        """Crée/retrouve et réaffecte des sections rectangulaires de poutres BA."""
        return self._assign_with_shape(
            requests=requests,
            label_formatter=format_beam_section_label_name,
            shape_type=I_BSST_CONCR_BEAM_RECT,
            b_idx=I_BSCDV_BEAM_RECT_B,
            h_idx=I_BSCDV_BEAM_RECT_H,
            mission="POUTRES_P4",
        )

    def _assign_with_shape(
        self,
        *,
        requests: list[SectionAssignmentRequest],
        label_formatter,
        shape_type: int,
        b_idx: int,
        h_idx: int,
        mission: str,
    ) -> SectionAssignmentResult:
        if not requests:
            return SectionAssignmentResult(assigned=(), created_labels=(), errors=())

        proj_info = self._project_manager.get_project_info()
        if not proj_info.is_active:
            raise RobotSectionAssignError("Aucun projet Robot actif.")

        log_event(
            self._logger,
            logging.INFO,
            f"Réaffectation de {len(requests)} barre(s) dans {proj_info.file_name!r}",
            mission=mission,
            step="ASSIGN_START",
        )

        assigned: list[tuple[int, str]] = []
        created_labels: list[str] = []
        errors: list[str] = []
        known_labels: set[str] = set()

        app = self._connector.application
        prev_interactive = None
        try:
            prev_interactive = app.Interactive
            app.Interactive = 0
        except Exception:  # noqa: BLE001
            prev_interactive = None

        try:
            structure = app.Project.Structure
            labels_srv = structure.Labels
            bars_srv = structure.Bars
        except pythoncom.com_error as err:
            if prev_interactive is not None:
                try:
                    app.Interactive = prev_interactive
                except Exception:  # noqa: BLE001
                    pass
            raise RobotSectionAssignError(f"Erreur COM d'accès au modèle : {err}") from err

        try:
            for req in requests:
                label_name = label_formatter(req.largeur_cm, req.hauteur_cm)
                try:
                    if label_name not in known_labels:
                        exists = int(labels_srv.Exist(I_LT_BAR_SECTION, label_name)) != 0
                        if not exists:
                            sec_lbl = labels_srv.Create(I_LT_BAR_SECTION, label_name)
                            data = sec_lbl.Data
                            data.Type = I_BST_STANDARD
                            data.ShapeType = shape_type
                            conc = data.Concrete
                            conc.SetValue(b_idx, req.largeur_cm / 100.0)
                            conc.SetValue(h_idx, req.hauteur_cm / 100.0)
                            conc.CalcGeometry()
                            labels_srv.Store(sec_lbl)
                            created_labels.append(label_name)
                        known_labels.add(label_name)

                    bar = bars_srv.Get(req.bar_id)
                    bar.SetLabel(I_LT_BAR_SECTION, label_name)
                    actual = str(bar.GetLabelName(I_LT_BAR_SECTION))
                    if actual != label_name:
                        errors.append(
                            f"Vérification échouée pour la barre {req.bar_id} : "
                            f"attendu={label_name!r}, relu={actual!r}."
                        )
                    else:
                        assigned.append((req.bar_id, label_name))
                except Exception as err:  # noqa: BLE001
                    errors.append(f"Barre {req.bar_id} ({label_name}) : {type(err).__name__}: {err}")
        finally:
            del bars_srv, labels_srv, structure
            if prev_interactive is not None:
                try:
                    app.Interactive = prev_interactive
                except Exception:  # noqa: BLE001
                    pass

        log_event(
            self._logger,
            logging.INFO if not errors else logging.WARNING,
            f"Fin réaffectation : affectées={len(assigned)}, "
            f"nouvelles étiquettes={len(created_labels)}, erreurs={len(errors)}",
            mission=mission,
            step="ASSIGN_DONE",
        )
        return SectionAssignmentResult(
            assigned=tuple(assigned),
            created_labels=tuple(created_labels),
            errors=tuple(errors),
        )
