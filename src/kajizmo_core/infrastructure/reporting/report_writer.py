"""Persistance des rapports structurés (JSON + résumé texte) (Mission 14)."""

from __future__ import annotations

import json
from pathlib import Path

from kajizmo_core.domain.models.operation_report import OperationReport


class ReportWriter:
    """Écrit les rapports d'opérations dans ``logs/reports/`` (UTF-8)."""

    def __init__(self, reports_dir: Path | str) -> None:
        self._reports_dir = Path(reports_dir)

    @property
    def reports_dir(self) -> Path:
        return self._reports_dir

    def write(self, report: OperationReport, *, prefix: str | None = None) -> tuple[Path, Path]:
        """Enregistre le rapport en JSON et en texte lisible.

        Returns:
            Un couple ``(chemin_json, chemin_txt)``.
        """
        self._reports_dir.mkdir(parents=True, exist_ok=True)
        base_name = prefix or f"{report.operation_type.value}_{report.session_id}"
        safe_base = "".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in base_name)

        json_path = self._reports_dir / f"{safe_base}.json"
        txt_path = self._reports_dir / f"{safe_base}.txt"

        json_path.write_text(
            json.dumps(report.to_dict(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        txt_path.write_text(format_report_text(report), encoding="utf-8")
        return json_path, txt_path


def format_report_text(report: OperationReport) -> str:
    """Formate un ``OperationReport`` en texte lisible (console ou archive)."""
    lines = [
        "=" * 56,
        f"RAPPORT — {report.operation_type.value.upper()}",
        "=" * 56,
        f"Session           : {report.session_id}",
        f"Horodatage        : {report.timestamp}",
        f"Statut            : {report.status.value.upper()}",
        f"Projet            : {report.project_name or 'N/A'}",
        f"Norme             : {report.norm_name or 'N/A'}",
        f"Cas sélectionnés  : {list(report.selected_case_ids)}",
        f"Créées            : {len(report.created_combinations)}",
        f"Supprimées        : {len(report.removed_combinations)}",
        f"Préservées        : {len(report.preserved_combinations)}",
        f"Restauration      : {report.restoration_status or 'N/A'}",
        f"Durée (ms)        : {report.duration_ms:.2f}",
    ]
    if report.created_combinations:
        lines.append("Combinaisons créées :")
        for comb in report.created_combinations:
            factors_str = ", ".join(f"C{cid}*{coeff}" for cid, coeff in comb.factors)
            lines.append(
                f"  - ID={comb.number} | UID={comb.unique_id} | {comb.name!r} "
                f"[{comb.origin.value}] ({factors_str})"
            )
    if report.warnings:
        lines.append("Avertissements :")
        for w in report.warnings:
            lines.append(f"  - {w}")
    if report.errors:
        lines.append("Erreurs :")
        for e in report.errors:
            lines.append(f"  - {e}")
    lines.append("=" * 56)
    return "\n".join(lines) + "\n"
