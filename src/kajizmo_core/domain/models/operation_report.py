"""Modèles métier immuables pour les rapports d'opérations et la traçabilité (Mission 14).

Totalement indépendants de RobotOM et de PySide6.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class OperationType(str, Enum):
    """Nature de l'opération exécutée par l'orchestrateur."""

    CUSTOM_COMBINATION = "custom_combination"
    CODE_COMBINATION_BAEL = "code_combination_bael"
    DIAGNOSTIC = "diagnostic"
    VALIDATION = "validation"


class OperationStatus(str, Enum):
    """Statut honnête et explicite d'une opération."""

    SUCCESS = "success"
    PARTIAL = "partial"
    FAILED = "failed"
    INTERRUPTED = "interrupted"


class CombinationOrigin(str, Enum):
    """Origine traçable d'une combinaison."""

    CUSTOM_USER = "custom_user"
    NATIVE_CODE_ENGINE = "native_code_engine"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class ReportedCombination:
    """Description sérialisable d'une combinaison créée, supprimée ou préservée."""

    name: str
    number: int
    unique_id: int | None
    origin: CombinationOrigin
    factors: tuple[tuple[int, float], ...] = ()
    combination_type: int | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "name": self.name,
            "number": self.number,
            "unique_id": self.unique_id,
            "origin": self.origin.value,
            "combination_type": self.combination_type,
            "factors": [
                {"load_case_id": case_id, "coefficient": coeff}
                for case_id, coeff in self.factors
            ],
        }


@dataclass(frozen=True)
class OperationReport:
    """Rapport structuré d'une opération (indépendant de l'interface graphique)."""

    session_id: str
    timestamp: str
    operation_type: OperationType
    status: OperationStatus
    project_name: str | None = None
    norm_name: str | None = None
    selected_case_ids: tuple[int, ...] = ()
    created_combinations: tuple[ReportedCombination, ...] = ()
    removed_combinations: tuple[ReportedCombination, ...] = ()
    preserved_combinations: tuple[ReportedCombination, ...] = ()
    warnings: tuple[str, ...] = ()
    errors: tuple[str, ...] = ()
    restoration_status: str | None = None
    model_diff_summary: dict[str, object] | None = None
    duration_ms: float = 0.0

    def to_dict(self) -> dict[str, object]:
        return {
            "session_id": self.session_id,
            "timestamp": self.timestamp,
            "operation_type": self.operation_type.value,
            "status": self.status.value,
            "project_name": self.project_name,
            "norm_name": self.norm_name,
            "selected_case_ids": list(self.selected_case_ids),
            "created_combinations": [c.to_dict() for c in self.created_combinations],
            "removed_combinations": [c.to_dict() for c in self.removed_combinations],
            "preserved_combinations": [c.to_dict() for c in self.preserved_combinations],
            "warnings": list(self.warnings),
            "errors": list(self.errors),
            "restoration_status": self.restoration_status,
            "model_diff_summary": self.model_diff_summary,
            "duration_ms": round(self.duration_ms, 2),
        }
