"""Service central d'orchestration des combinaisons (Mission 13).

Réunit les deux mécanismes sans jamais les confondre :
1. Combinaisons personnalisées (``CustomCombinationManager`` + ``RobotCombinationManager``).
   Une combinaison personnalisée nommée ``ELU_1`` reste STRICTEMENT ``CUSTOM_USER``.
2. Combinaisons réglementaires BAEL natives (``CodeCombinationService`` + ``RobotCodeCombinationManager``).
   Aucun coefficient BAEL n'est calculé côté Python.

Ce module ne dépend ni de RobotOM, ni de pywin32, ni de PySide6.
"""

from __future__ import annotations

from kajizmo_core.infrastructure.performance import timed_operation

import logging
import time
from collections.abc import Iterable, Mapping
from datetime import datetime, timezone
from typing import Protocol

from services.code_combination_service import (
    CodeCombinationService,
)
from services.custom_combination_manager import (
    CustomCombinationManager,
)
from services.selection_manager import SelectionManager
from models.code_generation import CodeFilteringMode, RestorationStatus
from models.custom_combination import CustomCombination
from kajizmo_core.domain.models import (
    LoadCaseFamily,
    OperationReport,
    OperationStatus,
    OperationType,
)
from kajizmo_core.domain.models.operation_report import (
    CombinationOrigin,
    ReportedCombination,
)
from kajizmo_core.infrastructure.logging_config import get_logger, log_event

# Gabarit utilisateur pour combinaisons manuelles ELU / ELS (distinct de CodeCmbEngine).
DEFAULT_MANUAL_ELU_PERMANENT_COEFF = 1.35
DEFAULT_MANUAL_ELU_EXPLOITATION_COEFF = 1.5
DEFAULT_MANUAL_ELS_PERMANENT_COEFF = 1.0
DEFAULT_MANUAL_ELS_EXPLOITATION_COEFF = 1.0


class CustomCombinationCreatorPort(Protocol):
    """Port minimal attendu pour la création de combinaisons personnalisées."""

    def create_combination(
        self,
        combination: CustomCombination,
        combination_type: int,
        nature: int,
        analyze_type: int = 0,
    ) -> object:
        ...


class ReportWriterPort(Protocol):
    """Port optionnel de persistance des rapports d'opérations."""

    def write(self, report: OperationReport, *, prefix: str | None = None) -> object:
        ...


class CombinationOrchestrator:
    """Orchestre les opérations personnalisées et réglementaires natives."""

    def __init__(
        self,
        *,
        selection_manager: SelectionManager,
        custom_manager: CustomCombinationManager,
        custom_creator: CustomCombinationCreatorPort,
        code_service: CodeCombinationService,
        report_writer: ReportWriterPort | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self._selection_manager = selection_manager
        self._custom_manager = custom_manager
        self._custom_creator = custom_creator
        self._code_service = code_service
        self._report_writer = report_writer
        self._logger = logger or get_logger("orchestrator")

    def _emit_report(self, report: OperationReport) -> None:
        if self._report_writer is not None:
            try:
                self._report_writer.write(report)
            except Exception as err:  # noqa: BLE001
                log_event(
                    self._logger,
                    logging.ERROR,
                    f"Impossible d'enregistrer le rapport : {type(err).__name__}: {err}",
                    mission="14",
                    step="REPORT_WRITE",
                    exc_info=True,
                )

    @timed_operation("COMBINAISONS", "CREATE_CUSTOM_COMBINATION")
    def create_custom_combination(
        self,
        *,
        name: str,
        factors: Mapping[int, float] | Iterable[tuple[int, float]],
        combination_type: int,
        nature: int,
        analyze_type: int = 0,
        session_id: str = "manual",
        project_name: str | None = None,
        norm_name: str | None = None,
    ) -> OperationReport:
        """Valide et crée une combinaison personnalisée (toujours ``CUSTOM_USER``)."""
        started = time.perf_counter()
        timestamp = datetime.now(timezone.utc).isoformat()
        selected_ids = tuple(c.id for c in self._selection_manager.get_selected_cases())

        log_event(
            self._logger,
            logging.INFO,
            f"Démarrage combinaison personnalisée {name!r} (cas={list(selected_ids)})",
            mission="13",
            step="CUSTOM_START",
        )

        try:
            combination = self._custom_manager.build_combination(name=name, factors=factors)
            created = self._custom_creator.create_combination(
                combination=combination,
                combination_type=combination_type,
                nature=nature,
                analyze_type=analyze_type,
            )
            created_uid = getattr(created, "unique_id", None)
            if isinstance(created_uid, bool) or not isinstance(created_uid, int):
                created_uid = None
            reported = ReportedCombination(
                name=str(getattr(created, "name", combination.name)),
                number=int(getattr(created, "number", 0)),
                unique_id=created_uid,
                origin=CombinationOrigin.CUSTOM_USER,
                factors=tuple((t.load_case_id, t.coefficient) for t in getattr(created, "terms", combination.terms)),
                combination_type=int(getattr(created, "combination_type", combination_type)),
            )
            duration_ms = (time.perf_counter() - started) * 1000.0
            report = OperationReport(
                session_id=session_id,
                timestamp=timestamp,
                operation_type=OperationType.CUSTOM_COMBINATION,
                status=OperationStatus.SUCCESS,
                project_name=project_name,
                norm_name=norm_name,
                selected_case_ids=selected_ids,
                created_combinations=(reported,),
                duration_ms=duration_ms,
            )
            log_event(
                self._logger,
                logging.INFO,
                f"Combinaison personnalisée créée : ID={reported.number}, nom={reported.name!r}",
                mission="13",
                step="CUSTOM_DONE",
                duration_ms=duration_ms,
            )
            self._emit_report(report)
            return report
        except Exception as err:  # noqa: BLE001
            duration_ms = (time.perf_counter() - started) * 1000.0
            msg = f"{type(err).__name__}: {err}"
            log_event(
                self._logger,
                logging.ERROR,
                f"Échec combinaison personnalisée {name!r} : {msg}",
                mission="13",
                step="CUSTOM_ERROR",
                duration_ms=duration_ms,
                exc_info=True,
            )
            report = OperationReport(
                session_id=session_id,
                timestamp=timestamp,
                operation_type=OperationType.CUSTOM_COMBINATION,
                status=OperationStatus.FAILED,
                project_name=project_name,
                norm_name=norm_name,
                selected_case_ids=selected_ids,
                errors=(msg,),
                duration_ms=duration_ms,
            )
            self._emit_report(report)
            return report

    @timed_operation("COMBINAISONS", "GENERATE_BAEL_CODE_COMBINATIONS")
    def generate_bael_code_combinations(
        self,
        *,
        combination_types: tuple[int, ...],
        filtering_mode: CodeFilteringMode,
        tracked_generated_unique_ids: frozenset[int] = frozenset(),
        known_manual_unique_ids: frozenset[int] = frozenset(),
        confirm_replace_tracked_batch: bool = False,
        confirm_with_unknown_combinations: bool = False,
        session_id: str = "manual",
        project_name: str | None = None,
        norm_name: str | None = None,
    ) -> OperationReport:
        """Déclenche la génération réglementaire native BAEL via ``CodeCombinationService``."""
        started = time.perf_counter()
        timestamp = datetime.now(timezone.utc).isoformat()
        selected_ids = tuple(c.id for c in self._selection_manager.get_selected_cases())

        log_event(
            self._logger,
            logging.INFO,
            f"Démarrage génération BAEL native (types={combination_types}, mode={filtering_mode.value})",
            mission="13",
            step="BAEL_START",
        )

        try:
            result = self._code_service.generate_for_selection(
                combination_types=combination_types,
                filtering_mode=filtering_mode,
                tracked_generated_unique_ids=tracked_generated_unique_ids,
                known_manual_unique_ids=known_manual_unique_ids,
                confirm_replace_tracked_batch=confirm_replace_tracked_batch,
                confirm_with_unknown_combinations=confirm_with_unknown_combinations,
            )
            created_items = tuple(
                ReportedCombination(
                    name=c.name,
                    number=c.number,
                    unique_id=c.unique_id,
                    origin=CombinationOrigin.NATIVE_CODE_ENGINE,
                    factors=tuple((t.load_case_id, t.coefficient) for t in c.terms),
                    combination_type=c.combination_type,
                )
                for c in result.generated_combinations
            )
            removed_items = tuple(
                ReportedCombination(
                    name=c.name,
                    number=c.number,
                    unique_id=c.unique_id,
                    origin=CombinationOrigin.UNKNOWN,
                )
                for c in result.model_diff.removed_combinations
            )
            preserved_items = tuple(
                ReportedCombination(
                    name=c.name,
                    number=c.number,
                    unique_id=c.unique_id,
                    origin=(
                        CombinationOrigin.CUSTOM_USER
                        if c.unique_id in known_manual_unique_ids
                        else CombinationOrigin.UNKNOWN
                    ),
                )
                for c in result.model_diff.preserved_combinations
            )

            restoration = result.model_diff.restoration_status
            warnings = tuple(result.warnings)
            is_partial = (
                bool(warnings)
                or bool(result.unverified_fields)
                or restoration != RestorationStatus.VERIFIED_COMPLETE
            )
            status = OperationStatus.PARTIAL if is_partial else OperationStatus.SUCCESS

            diff_summary: dict[str, object] = {
                "created_count": len(created_items),
                "removed_count": len(removed_items),
                "preserved_count": len(preserved_items),
                "unverified_fields": list(result.unverified_fields),
                "restoration_status": restoration.value,
            }
            duration_ms = (time.perf_counter() - started) * 1000.0
            report = OperationReport(
                session_id=session_id,
                timestamp=timestamp,
                operation_type=OperationType.CODE_COMBINATION_BAEL,
                status=status,
                project_name=project_name,
                norm_name=norm_name or getattr(result, "norm_name", None),
                selected_case_ids=selected_ids,
                created_combinations=created_items,
                removed_combinations=removed_items,
                preserved_combinations=preserved_items,
                warnings=warnings,
                restoration_status=restoration.value,
                model_diff_summary=diff_summary,
                duration_ms=duration_ms,
            )
            log_event(
                self._logger,
                logging.INFO if status == OperationStatus.SUCCESS else logging.WARNING,
                f"Génération BAEL terminée : statut={status.value}, créées={len(created_items)}, "
                f"supprimées={len(removed_items)}, préservées={len(preserved_items)}",
                mission="13",
                step="BAEL_DONE",
                duration_ms=duration_ms,
            )
            self._emit_report(report)
            return report
        except Exception as err:  # noqa: BLE001
            duration_ms = (time.perf_counter() - started) * 1000.0
            msg = f"{type(err).__name__}: {err}"
            log_event(
                self._logger,
                logging.ERROR,
                f"Échec génération BAEL native : {msg}",
                mission="13",
                step="BAEL_ERROR",
                duration_ms=duration_ms,
                exc_info=True,
            )
            report = OperationReport(
                session_id=session_id,
                timestamp=timestamp,
                operation_type=OperationType.CODE_COMBINATION_BAEL,
                status=OperationStatus.FAILED,
                project_name=project_name,
                norm_name=norm_name,
                selected_case_ids=selected_ids,
                errors=(msg,),
                duration_ms=duration_ms,
            )
            self._emit_report(report)
            return report

    def _build_manual_family_factors(
        self,
        *,
        permanent_coeff: float,
        exploitation_coeff: float,
    ) -> dict[int, float]:
        """Associe les coefficients manuels selon la famille Robot (jamais selon le nom)."""
        factors: dict[int, float] = {}
        for case in self._selection_manager.get_selected_cases():
            if case.family == LoadCaseFamily.PERMANENT:
                factors[case.id] = permanent_coeff
            elif case.family == LoadCaseFamily.EXPLOITATION:
                factors[case.id] = exploitation_coeff
        return factors

    def _create_manual_limit_state(
        self,
        *,
        name: str,
        combination_type: int,
        permanent_coeff: float,
        exploitation_coeff: float,
        nature: int,
        analyze_type: int,
        session_id: str,
        project_name: str | None,
        norm_name: str | None,
    ) -> OperationReport:
        selected_cases = self._selection_manager.get_selected_cases()
        factors = self._build_manual_family_factors(
            permanent_coeff=permanent_coeff,
            exploitation_coeff=exploitation_coeff,
        )
        if not factors:
            timestamp = datetime.now(timezone.utc).isoformat()
            msg = (
                f"Impossible de créer la combinaison manuelle {name!r} : "
                "aucun cas de charge Permanente ou Exploitation n'est sélectionné."
            )
            log_event(
                self._logger,
                logging.ERROR,
                msg,
                mission="13",
                step="MANUAL_LIMIT_STATE_ERROR",
            )
            report = OperationReport(
                session_id=session_id,
                timestamp=timestamp,
                operation_type=OperationType.CUSTOM_COMBINATION,
                status=OperationStatus.FAILED,
                project_name=project_name,
                norm_name=norm_name,
                selected_case_ids=tuple(c.id for c in selected_cases),
                errors=(msg,),
            )
            self._emit_report(report)
            return report

        # Aligne temporairement la sélection sur les seuls cas G/Q retenus si d'autres familles existent
        # sans modifier la sélection permanente de l'appelant.
        temp_sel = SelectionManager(selected_cases)
        for case_id in factors:
            temp_sel.select(case_id)
        temp_custom_mgr = CustomCombinationManager(temp_sel)
        prev_custom_mgr = self._custom_manager
        self._custom_manager = temp_custom_mgr
        try:
            return self.create_custom_combination(
                name=name,
                factors=factors,
                combination_type=combination_type,
                nature=nature,
                analyze_type=analyze_type,
                session_id=session_id,
                project_name=project_name,
                norm_name=norm_name,
            )
        finally:
            self._custom_manager = prev_custom_mgr

    @timed_operation("COMBINAISONS", "CREATE_MANUAL_ELU")
    def create_manual_elu(
        self,
        *,
        name: str = "ELU",
        permanent_coeff: float = DEFAULT_MANUAL_ELU_PERMANENT_COEFF,
        exploitation_coeff: float = DEFAULT_MANUAL_ELU_EXPLOITATION_COEFF,
        nature: int = 1,
        analyze_type: int = 0,
        session_id: str = "manual",
        project_name: str | None = None,
        norm_name: str | None = None,
    ) -> OperationReport:
        """Crée une combinaison manuelle unique ``ELU`` (ou nom personnalisé).

        Applique par défaut ``1.35`` aux charges permanentes et ``1.50`` aux
        charges d'exploitation sélectionnées. N'appelle pas ``CodeCmbEngine``.
        """
        return self._create_manual_limit_state(
            name=name,
            combination_type=0,
            permanent_coeff=permanent_coeff,
            exploitation_coeff=exploitation_coeff,
            nature=nature,
            analyze_type=analyze_type,
            session_id=session_id,
            project_name=project_name,
            norm_name=norm_name,
        )

    @timed_operation("COMBINAISONS", "CREATE_MANUAL_ELS")
    def create_manual_els(
        self,
        *,
        name: str = "ELS",
        permanent_coeff: float = DEFAULT_MANUAL_ELS_PERMANENT_COEFF,
        exploitation_coeff: float = DEFAULT_MANUAL_ELS_EXPLOITATION_COEFF,
        nature: int = 1,
        analyze_type: int = 0,
        session_id: str = "manual",
        project_name: str | None = None,
        norm_name: str | None = None,
    ) -> OperationReport:
        """Crée une combinaison manuelle unique ``ELS`` (ou nom personnalisé).

        Applique par défaut ``1.00`` aux charges permanentes et ``1.00`` aux
        charges d'exploitation sélectionnées. N'appelle pas ``CodeCmbEngine``.
        """
        return self._create_manual_limit_state(
            name=name,
            combination_type=1,
            permanent_coeff=permanent_coeff,
            exploitation_coeff=exploitation_coeff,
            nature=nature,
            analyze_type=analyze_type,
            session_id=session_id,
            project_name=project_name,
            norm_name=norm_name,
        )
