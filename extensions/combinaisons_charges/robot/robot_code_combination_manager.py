"""Pilotage sécurisé du moteur natif ``CodeCmbEngine`` de Robot 2026 (Mission 12).

Contraintes respectées conformément à la conception validée (Missions 11 / 11.1) :
- Vérifie connexion, thread STA, projet actif et norme BAEL avant toute écriture.
- Ne calcule jamais de coefficients BAEL en Python.
- Ne modifie jamais ``Groups`` ni ``ActiveCases.Coefficient`` (politique v1 : ``1.0``).
- Ne réécrit JAMAIS ``params.GenType`` à partir de ``observed_gen_type`` lors de la
  restauration (le getter RobotOM ne distingue pas ``I_CCGT_MANUAL=3`` de ``1``/``2``).
- Réinitialise explicitement tous les types de combinaisons (``0..6``) avant sélection.
- Tente un inventaire post-échec immédiatement si ``Generate()`` lève une exception.
- Distingue strictement ``unique_id`` (``int`` / ``I4``, identifiant principal) et
  ``number`` / ``case_number`` (numéro Robot complémentaire).
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import replace
from datetime import datetime, timezone

import pythoncom

from models.code_generation import (
    ActiveCaseSnapshot,
    CaseReference,
    CodeFilteringMode,
    CodeGenerationParamsSnapshot,
    CodeGenerationRequest,
    CodeGenerationResult,
    GeneratedCodeCombination,
    GroupPartitionEntry,
    ModelDiffDiagnostic,
    RelationRow,
    RestorationStatus,
)
from models.custom_combination import CombinationTerm
from kajizmo_core.infrastructure.robot.robot_connector import RobotConnector
from kajizmo_core.infrastructure.robot.robot_load_case_manager import (
    I_CT_COMBINATION,
    I_CT_SIMPLE,
)
from kajizmo_core.infrastructure.robot.robot_norm_manager import (
    NormUnavailableError,
    RobotNormManager,
    UnknownNormError,
)
from kajizmo_core.infrastructure.robot.robot_project_manager import (
    RobotProjectManager,
)

# Constantes vérifiées dans robotom.tlb (RobotOM 26.0)
I_CCGT_MANUAL = 3
ALL_COMBINATION_TYPES = (0, 1, 2, 3, 4, 5, 6)
ALL_CASE_NATURES = (0, 1, 2, 3, 4, 5, 6)
DECIDING_VALUE_IDS = (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 35)


class RobotCodeCombinationError(RuntimeError):
    """Erreur de base du gestionnaire natif ``CodeCmbEngine``."""


class UnsupportedCodeNormError(RobotCodeCombinationError):
    """La norme de combinaison active n'est pas BAEL ou n'est pas reconnue."""


class CodeGenerationParamsError(RobotCodeCombinationError):
    """Requête invalide, identifiants incohérents ou filtrage intra-nature impossible."""


class CodeGenerationConfirmationRequiredError(RobotCodeCombinationError):
    """Une confirmation explicite est requise avant d'exécuter ``Generate()``."""

    def __init__(
        self,
        message: str,
        *,
        tracked_present: tuple[CaseReference, ...],
        unknown_present: tuple[CaseReference, ...],
    ) -> None:
        super().__init__(message)
        self.tracked_present = tracked_present
        self.unknown_present = unknown_present


class CodeGenerationFailedError(RobotCodeCombinationError):
    """Échec lors de la configuration ou de l'appel à ``CodeCmbEngine.Generate()``."""

    def __init__(
        self,
        message: str,
        *,
        original_error: Exception,
        model_diff: ModelDiffDiagnostic | None,
    ) -> None:
        super().__init__(message)
        self.original_error = original_error
        self.model_diff = model_diff


class CodeGenerationVerificationError(RobotCodeCombinationError):
    """Anomalie détectée lors de la vérification du modèle ou des combinaisons relues."""

    def __init__(self, message: str, *, model_diff: ModelDiffDiagnostic | None) -> None:
        super().__init__(message)
        self.model_diff = model_diff


class PreexistingCaseLossError(RobotCodeCombinationError):
    """Un cas simple ou une combinaison manuelle connue a disparu ou changé d'identité."""

    def __init__(self, message: str, *, model_diff: ModelDiffDiagnostic) -> None:
        super().__init__(message)
        self.model_diff = model_diff


class CodeGenerationRestoreError(RobotCodeCombinationError):
    """Échec de restauration (ou de vérification) des paramètres ou relations."""

    def __init__(
        self,
        message: str,
        *,
        unrestored_fields: tuple[str, ...],
        model_diff: ModelDiffDiagnostic | None,
        original_error: Exception | None = None,
    ) -> None:
        super().__init__(message)
        self.unrestored_fields = unrestored_fields
        self.model_diff = model_diff
        self.original_error = original_error


def _format_com_error(err: pythoncom.com_error) -> str:
    code = err.hresult & 0xFFFFFFFF
    return f"HRESULT=0x{code:08X} ({err.strerror})"


def _compute_model_diff(
    before: tuple[CaseReference, ...],
    after: tuple[CaseReference, ...] | None,
    *,
    restoration_status: RestorationStatus = RestorationStatus.VERIFIED_COMPLETE,
    unrestored_fields: tuple[str, ...] = (),
) -> ModelDiffDiagnostic:
    """Calcule le diagnostic différentiel basé sur ``unique_id`` comme clé principale."""
    if after is None:
        return ModelDiffDiagnostic(
            before=before,
            after=None,
            added_combinations=(),
            unexpected_added_cases=(),
            removed_combinations=(),
            removed_simple_cases=(),
            preserved_simple_cases=(),
            preserved_combinations=(),
            restoration_status=restoration_status,
            unrestored_fields=unrestored_fields,
        )

    before_by_uid = {c.unique_id: c for c in before}
    after_by_uid = {c.unique_id: c for c in after}

    added_combs = tuple(
        c for uid, c in after_by_uid.items() if uid not in before_by_uid and c.case_type == I_CT_COMBINATION
    )
    unexpected_added = tuple(
        c for uid, c in after_by_uid.items() if uid not in before_by_uid and c.case_type != I_CT_COMBINATION
    )
    removed_combs = tuple(
        c for uid, c in before_by_uid.items() if uid not in after_by_uid and c.case_type != I_CT_SIMPLE
    )
    removed_simple = tuple(
        c for uid, c in before_by_uid.items() if uid not in after_by_uid and c.case_type == I_CT_SIMPLE
    )
    preserved_simple = tuple(
        c for uid, c in before_by_uid.items() if uid in after_by_uid and c.case_type == I_CT_SIMPLE
    )
    preserved_combs = tuple(
        c for uid, c in before_by_uid.items() if uid in after_by_uid and c.case_type != I_CT_SIMPLE
    )

    return ModelDiffDiagnostic(
        before=before,
        after=after,
        added_combinations=added_combs,
        unexpected_added_cases=unexpected_added,
        removed_combinations=removed_combs,
        removed_simple_cases=removed_simple,
        preserved_simple_cases=preserved_simple,
        preserved_combinations=preserved_combs,
        restoration_status=restoration_status,
        unrestored_fields=unrestored_fields,
    )


class RobotCodeCombinationManager:
    """Pilote le moteur natif ``CodeCmbEngine`` de Robot 2026 en mode sécurisé."""

    def __init__(
        self,
        connector: RobotConnector,
        project_manager: RobotProjectManager | None = None,
        norm_manager: RobotNormManager | None = None,
    ) -> None:
        self._connector = connector
        self._project_manager = (
            project_manager if project_manager is not None else RobotProjectManager(connector)
        )
        self._norm_manager = (
            norm_manager
            if norm_manager is not None
            else RobotNormManager(connector, self._project_manager)
        )

    def _acquire_cases_engine_params(self) -> tuple[object, object, object, object, object]:
        """Retourne ``(project, structure, cases_srv, engine, params)``."""
        app = self._connector.application
        project = app.Project
        if project is None:
            raise CodeGenerationFailedError(
                "RobotApplication.Project est None.",
                original_error=RuntimeError("Project is None"),
                model_diff=None,
            )
        structure = project.Structure
        if structure is None:
            del project
            raise CodeGenerationFailedError(
                "Project.Structure est None.",
                original_error=RuntimeError("Structure is None"),
                model_diff=None,
            )
        cases_srv = structure.Cases
        if cases_srv is None:
            del structure, project
            raise CodeGenerationFailedError(
                "Project.Structure.Cases est None.",
                original_error=RuntimeError("Cases is None"),
                model_diff=None,
            )
        engine = cases_srv.CodeCmbEngine
        if engine is None:
            del cases_srv, structure, project
            raise CodeGenerationFailedError(
                "Cases.CodeCmbEngine est None.",
                original_error=RuntimeError("CodeCmbEngine is None"),
                model_diff=None,
            )
        params = engine.Params
        if params is None:
            del engine, cases_srv, structure, project
            raise CodeGenerationFailedError(
                "CodeCmbEngine.Params est None.",
                original_error=RuntimeError("Params is None"),
                model_diff=None,
            )
        return project, structure, cases_srv, engine, params

    @staticmethod
    def _snapshot_active_cases(params: object) -> tuple[ActiveCaseSnapshot, ...]:
        ac = None
        items: list[ActiveCaseSnapshot] = []
        try:
            ac = params.ActiveCases  # type: ignore[attr-defined]
            count = int(ac.Count)
            for idx in range(1, count + 1):
                info = None
                try:
                    info = ac.Get(idx)
                    items.append(
                        ActiveCaseSnapshot(
                            index=idx,
                            case_number=int(info.CaseNumber),
                            case_nature=int(info.CaseNature),
                            group_number=int(info.GroupNumber),
                            is_selected=bool(info.IsSelected),
                            coefficient=float(info.Coefficient),
                        )
                    )
                finally:
                    if info is not None:
                        del info
            return tuple(items)
        finally:
            if ac is not None:
                del ac

    @staticmethod
    def _snapshot_relations(params: object) -> tuple[tuple[int, tuple[RelationRow, ...]], ...]:
        rels_srv = None
        result: list[tuple[int, tuple[RelationRow, ...]]] = []
        try:
            rels_srv = params.Relations  # type: ignore[attr-defined]
            for nat in ALL_CASE_NATURES:
                rel = None
                try:
                    rel = rels_srv.Get(nat)
                    row_count = int(rel.RowCount)
                    rows: list[RelationRow] = []
                    for r_idx in range(1, row_count + 1):
                        op = int(rel.GetOperator(r_idx))
                        g_count = int(rel.GetGroupCount(r_idx))
                        g_nums = tuple(int(rel.GetGroup(r_idx, g_idx)) for g_idx in range(1, g_count + 1))
                        rows.append(RelationRow(operator=op, group_numbers=g_nums))
                    result.append((nat, tuple(rows)))
                finally:
                    if rel is not None:
                        del rel
            return tuple(result)
        finally:
            if rels_srv is not None:
                del rels_srv

    def _snapshot_params(self, params: object) -> CodeGenerationParamsSnapshot:
        reg = None
        combs = None
        try:
            reg = params.Regulations  # type: ignore[attr-defined]
            combs = reg.Combinations
            comb_count = int(combs.Count)
            comb_sel = tuple(
                (idx, bool(params.IsCombinationSelected(idx)))  # type: ignore[attr-defined]
                for idx in range(1, comb_count + 1)
            )
        finally:
            if combs is not None:
                del combs
            if reg is not None:
                del reg

        ct_sel = tuple(
            (ct, bool(params.IsCombinationTypeSelected(ct)))  # type: ignore[attr-defined]
            for ct in ALL_COMBINATION_TYPES
        )
        dv_sel = tuple(
            (dv, bool(params.IsDecidingValueSelected(dv)))  # type: ignore[attr-defined]
            for dv in DECIDING_VALUE_IDS
        )
        return CodeGenerationParamsSnapshot(
            observed_gen_type=int(params.GenType),  # type: ignore[attr-defined]
            simplified=bool(params.Simplified),  # type: ignore[attr-defined]
            all_nodes=bool(params.AllNodes),  # type: ignore[attr-defined]
            node_sel=str(params.NodeSel),  # type: ignore[attr-defined]
            all_bars=bool(params.AllBars),  # type: ignore[attr-defined]
            bar_sel=str(params.BarSel),  # type: ignore[attr-defined]
            points_on_bar=int(params.PointsOnBar),  # type: ignore[attr-defined]
            extremal_snow_factor=float(params.ExtremalSnowFactor),  # type: ignore[attr-defined]
            combination_type_selection=ct_sel,
            combination_template_selection=comb_sel,
            deciding_value_selection=dv_sel,
            active_cases=self._snapshot_active_cases(params),
            relations=self._snapshot_relations(params),
        )

    @staticmethod
    def _restore_relations(
        params: object,
        relations_snapshot: tuple[tuple[int, tuple[RelationRow, ...]], ...],
    ) -> None:
        rels_srv = None
        try:
            rels_srv = params.Relations  # type: ignore[attr-defined]
            for nat, rows in relations_snapshot:
                rel = None
                try:
                    rel = rels_srv.Get(nat)
                    rel.Clear()
                    for row in rows:
                        new_row_idx = int(rel.NewRow(row.operator))
                        for g_num in row.group_numbers:
                            rel.AddGroup(new_row_idx, g_num)
                    rels_srv.Set(rel)
                finally:
                    if rel is not None:
                        del rel
        finally:
            if rels_srv is not None:
                del rels_srv

    def _restore_and_verify_params(
        self,
        params: object,
        snapshot: CodeGenerationParamsSnapshot,
        *,
        gen_type_was_modified: bool,
    ) -> tuple[RestorationStatus, tuple[str, ...]]:
        """Restaure tous les paramètres vérifiables SANS réécrire ``params.GenType``."""
        unrestored: list[str] = []

        # 1. Relations
        try:
            self._restore_relations(params, snapshot.relations)
        except Exception:  # noqa: BLE001
            unrestored.append("relations")

        # 2. Scalaires (GenType volontairement NON réécrit !)
        scalar_writes = (
            ("simplified", lambda: setattr(params, "Simplified", snapshot.simplified)),
            ("all_nodes", lambda: setattr(params, "AllNodes", snapshot.all_nodes)),
            ("node_sel", lambda: setattr(params, "NodeSel", snapshot.node_sel)),
            ("all_bars", lambda: setattr(params, "AllBars", snapshot.all_bars)),
            ("bar_sel", lambda: setattr(params, "BarSel", snapshot.bar_sel)),
            ("points_on_bar", lambda: setattr(params, "PointsOnBar", snapshot.points_on_bar)),
            (
                "extremal_snow_factor",
                lambda: setattr(params, "ExtremalSnowFactor", snapshot.extremal_snow_factor),
            ),
        )
        for field_name, writer in scalar_writes:
            try:
                writer()
            except Exception:  # noqa: BLE001
                unrestored.append(field_name)

        # 3. Sélections de types, modèles et valeurs décisives
        try:
            for ct, val in snapshot.combination_type_selection:
                params.SelectCombinationType(ct, val)  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            unrestored.append("combination_type_selection")

        try:
            for idx, val in snapshot.combination_template_selection:
                params.SelectCombination(idx, val)  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            unrestored.append("combination_template_selection")

        try:
            for dv, val in snapshot.deciding_value_selection:
                params.SelectDecidingValue(dv, val)  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            unrestored.append("deciding_value_selection")

        # 4. ActiveCases (IsSelected uniquement — Coefficient JAMAIS réécrit en v1)
        ac = None
        try:
            ac = params.ActiveCases  # type: ignore[attr-defined]
            for item in snapshot.active_cases:
                info = None
                try:
                    info = ac.Get(item.index)
                    info.IsSelected = item.is_selected
                finally:
                    if info is not None:
                        del info
        except Exception:  # noqa: BLE001
            unrestored.append("active_cases")
        finally:
            if ac is not None:
                del ac

        # 5. Relecture et vérification stricte (hors GenType ; Coefficient vérifié en lecture seule)
        try:
            after_snap = self._snapshot_params(params)
            if after_snap.simplified != snapshot.simplified:
                unrestored.append("simplified")
            if after_snap.all_nodes != snapshot.all_nodes:
                unrestored.append("all_nodes")
            if after_snap.node_sel.strip() != snapshot.node_sel.strip():
                unrestored.append("node_sel")
            if after_snap.all_bars != snapshot.all_bars:
                unrestored.append("all_bars")
            if after_snap.bar_sel.strip() != snapshot.bar_sel.strip():
                unrestored.append("bar_sel")
            if after_snap.points_on_bar != snapshot.points_on_bar:
                unrestored.append("points_on_bar")
            if not math.isclose(
                after_snap.extremal_snow_factor,
                snapshot.extremal_snow_factor,
                rel_tol=1e-9,
                abs_tol=1e-12,
            ):
                unrestored.append("extremal_snow_factor")
            if after_snap.combination_type_selection != snapshot.combination_type_selection:
                unrestored.append("combination_type_selection")
            if after_snap.combination_template_selection != snapshot.combination_template_selection:
                unrestored.append("combination_template_selection")
            if after_snap.deciding_value_selection != snapshot.deciding_value_selection:
                unrestored.append("deciding_value_selection")
            if len(after_snap.active_cases) != len(snapshot.active_cases):
                unrestored.append("active_cases")
            else:
                for before_ac, after_ac in zip(
                    snapshot.active_cases, after_snap.active_cases, strict=True
                ):
                    if (
                        after_ac.index != before_ac.index
                        or after_ac.case_number != before_ac.case_number
                        or after_ac.case_nature != before_ac.case_nature
                        or after_ac.group_number != before_ac.group_number
                        or after_ac.is_selected != before_ac.is_selected
                    ):
                        unrestored.append("active_cases")
                    if not math.isclose(
                        after_ac.coefficient,
                        before_ac.coefficient,
                        rel_tol=1e-9,
                        abs_tol=1e-12,
                    ):
                        unrestored.append("active_cases_coefficient")
            if after_snap.relations != snapshot.relations:
                unrestored.append("relations")
        except Exception:  # noqa: BLE001
            unrestored.append("restoration_verification")

        deduped = tuple(dict.fromkeys(unrestored))
        if deduped:
            return RestorationStatus.FAILED, deduped
        if gen_type_was_modified:
            return RestorationStatus.PARTIAL_GENTYPE_UNVERIFIABLE, ()
        return RestorationStatus.VERIFIED_COMPLETE, ()

    @staticmethod
    def _build_group_partition(
        active_cases: tuple[ActiveCaseSnapshot, ...],
    ) -> tuple[GroupPartitionEntry, ...]:
        buckets: dict[tuple[int, int], list[int]] = {}
        for item in active_cases:
            key = (item.case_nature, item.group_number)
            buckets.setdefault(key, []).append(item.case_number)
        return tuple(
            GroupPartitionEntry(nature=nat, group_number=g_num, case_numbers=tuple(sorted(nums)))
            for (nat, g_num), nums in sorted(buckets.items())
        )

    @staticmethod
    def _snapshot_cases(cases_srv: object) -> tuple[CaseReference, ...]:
        col = None
        refs: list[CaseReference] = []
        try:
            col = cases_srv.GetAll()  # type: ignore[attr-defined]
            if col is None:
                raise RobotCodeCombinationError("Cases.GetAll() a retourné None.")
            count = int(col.Count)
            for idx in range(1, count + 1):
                c = None
                try:
                    c = col.Get(idx)
                    if c is None:
                        raise RobotCodeCombinationError(f"Cases.GetAll().Get({idx}) a retourné None.")
                    num = int(c.Number)
                    uid = int(cases_srv.GetUniqueId(num))  # type: ignore[attr-defined]
                    name = str(c.Name) if c.Name is not None else ""
                    case_type = int(c.Type)
                    refs.append(CaseReference(unique_id=uid, number=num, name=name, case_type=case_type))
                finally:
                    if c is not None:
                        del c
            return tuple(refs)
        finally:
            if col is not None:
                del col

    @staticmethod
    def _evaluate_group_filtering(
        partition: tuple[GroupPartitionEntry, ...],
        included_case_numbers: Iterable[int],
    ) -> tuple[bool, str, dict[int, set[int]]]:
        """Vérifie si ``included_case_numbers`` correspond à une union exacte de groupes complets."""
        requested = set(included_case_numbers)
        if not requested:
            return False, "Aucun numéro de cas fourni pour le filtrage par relations.", {}

        known_case_numbers = {n for entry in partition for n in entry.case_numbers}
        unknown_nums = sorted(requested - known_case_numbers)
        if unknown_nums:
            return (
                False,
                f"Numéros de cas absents de ActiveCases : {unknown_nums}.",
                {},
            )

        selected_groups_by_nature: dict[int, set[int]] = {}
        for entry in partition:
            entry_set = set(entry.case_numbers)
            overlap = entry_set & requested
            if overlap and overlap != entry_set:
                return (
                    False,
                    f"Sélection partielle intra-groupe impossible sans modifier Groups : "
                    f"nature={entry.nature}, groupe={entry.group_number}, "
                    f"cas du groupe={sorted(entry_set)}, demandés={sorted(overlap)}.",
                    {},
                )
            if overlap == entry_set:
                selected_groups_by_nature.setdefault(entry.nature, set()).add(entry.group_number)

        return True, "OK", selected_groups_by_nature

    @staticmethod
    def _apply_relations_filter(
        params: object,
        relations_snapshot: tuple[tuple[int, tuple[RelationRow, ...]], ...],
        selected_groups_by_nature: dict[int, set[int]],
    ) -> None:
        """Exclut temporairement les groupes non sélectionnés via ``Relations``."""
        rels_srv = None
        try:
            rels_srv = params.Relations  # type: ignore[attr-defined]
            for nat, rows in relations_snapshot:
                allowed = selected_groups_by_nature.get(nat, set())
                rel = None
                try:
                    rel = rels_srv.Get(nat)
                    rel.Clear()
                    if allowed:
                        for row in rows:
                            kept_groups = [g for g in row.group_numbers if g in allowed]
                            if kept_groups:
                                new_row_idx = int(rel.NewRow(row.operator))
                                for g_num in kept_groups:
                                    rel.AddGroup(new_row_idx, g_num)
                    rels_srv.Set(rel)
                finally:
                    if rel is not None:
                        del rel
        finally:
            if rels_srv is not None:
                del rels_srv

    @staticmethod
    def _read_and_verify_generated_combinations(
        cases_srv: object,
        added_combs: tuple[CaseReference, ...],
        initial_simple_numbers: set[int],
        norm_name: str,
        generated_at_iso: str,
        allowed_case_numbers: set[int] | None,
        allowed_combination_types: set[int],
        model_diff: ModelDiffDiagnostic,
    ) -> tuple[GeneratedCodeCombination, ...]:
        results: list[GeneratedCodeCombination] = []
        for ref in added_combs:
            comb = None
            cf = None
            try:
                try:
                    comb = cases_srv.Get(ref.number)  # type: ignore[attr-defined]
                    if comb is None:
                        raise CodeGenerationVerificationError(
                            f"Cases.Get({ref.number}) a retourné None.",
                            model_diff=model_diff,
                        )
                    actual_type = int(comb.Type)
                    actual_uid = int(comb.UniqueId)
                    actual_num = int(comb.Number)
                    actual_name = str(comb.Name) if comb.Name is not None else ""
                    actual_comb_type = int(comb.CombinationType)
                    actual_nature = int(comb.Nature)
                    actual_analyze = int(comb.AnalizeType)
                    cf = comb.CaseFactors
                    if cf is None:
                        raise CodeGenerationVerificationError(
                            f"CaseFactors est None pour la combinaison UniqueId={ref.unique_id} (ID={ref.number}).",
                            model_diff=model_diff,
                        )
                    factor_count = int(cf.Count)
                    raw_pairs: list[tuple[int, float]] = []
                    for idx in range(1, factor_count + 1):
                        f_obj = None
                        try:
                            f_obj = cf.Get(idx)
                            if f_obj is None:
                                raise CodeGenerationVerificationError(
                                    f"CaseFactors.Get({idx}) a retourné None (UniqueId={ref.unique_id}).",
                                    model_diff=model_diff,
                                )
                            raw_pairs.append((int(f_obj.CaseNumber), float(f_obj.Factor)))
                        finally:
                            if f_obj is not None:
                                del f_obj
                except pythoncom.com_error as err:
                    raise CodeGenerationVerificationError(
                        f"Erreur COM lors de la lecture de la combinaison UniqueId={ref.unique_id} "
                        f"(ID={ref.number}) : {_format_com_error(err)}",
                        model_diff=model_diff,
                    ) from err

                if actual_type != I_CT_COMBINATION or actual_uid != ref.unique_id or actual_num != ref.number:
                    raise CodeGenerationVerificationError(
                        f"Identité incohérente sur la combinaison relue : attendu=({ref.unique_id}, {ref.number}, type=1), "
                        f"relu=({actual_uid}, {actual_num}, type={actual_type}).",
                        model_diff=model_diff,
                    )

                if actual_comb_type not in allowed_combination_types:
                    raise CodeGenerationVerificationError(
                        f"Type de combinaison inattendu pour UniqueId={actual_uid} (ID={actual_num}, "
                        f"{actual_name!r}) : relu={actual_comb_type}, demandés={sorted(allowed_combination_types)}.",
                        model_diff=model_diff,
                    )

                if not raw_pairs:
                    raise CodeGenerationVerificationError(
                        f"Combinaison générée vide : UniqueId={actual_uid} (ID={actual_num}, {actual_name!r}).",
                        model_diff=model_diff,
                    )

                seen_cases: set[int] = set()
                terms: list[CombinationTerm] = []
                for case_num, coeff in raw_pairs:
                    if case_num == 0 or case_num not in initial_simple_numbers:
                        raise CodeGenerationVerificationError(
                            f"CaseNumber invalide ({case_num}) dans la combinaison UniqueId={actual_uid} "
                            f"(ID={actual_num}).",
                            model_diff=model_diff,
                        )
                    if case_num in seen_cases:
                        raise CodeGenerationVerificationError(
                            f"Terme dupliqué (CaseNumber={case_num}) dans la combinaison UniqueId={actual_uid}.",
                            model_diff=model_diff,
                        )
                    if not math.isfinite(coeff) or coeff == 0.0:
                        raise CodeGenerationVerificationError(
                            f"Coefficient invalide ({coeff!r}) pour CaseNumber={case_num} "
                            f"dans UniqueId={actual_uid}.",
                            model_diff=model_diff,
                        )
                    if allowed_case_numbers is not None and case_num not in allowed_case_numbers:
                        raise CodeGenerationVerificationError(
                            f"Cas non autorisé (CaseNumber={case_num}) présent dans la combinaison "
                            f"générée UniqueId={actual_uid} malgré le filtrage BY_RELATIONS.",
                            model_diff=model_diff,
                        )
                    seen_cases.add(case_num)
                    terms.append(CombinationTerm(load_case_id=case_num, coefficient=coeff))

                results.append(
                    GeneratedCodeCombination(
                        unique_id=actual_uid,
                        number=actual_num,
                        name=actual_name,
                        combination_type=actual_comb_type,
                        nature=actual_nature,
                        analyze_type=actual_analyze,
                        terms=tuple(terms),
                        norm_name=norm_name,
                        generated_at_iso=generated_at_iso,
                    )
                )
            finally:
                if cf is not None:
                    del cf
                if comb is not None:
                    del comb

        return tuple(results)

    def read_params_snapshot(self) -> CodeGenerationParamsSnapshot:
        """Lit en lecture seule l'état réversible de ``CodeCmbEngine.Params``."""
        self._project_manager.require_active_project()
        project = structure = cases_srv = engine = params = None
        try:
            project, structure, cases_srv, engine, params = self._acquire_cases_engine_params()
            return self._snapshot_params(params)
        except pythoncom.com_error as err:
            raise CodeGenerationFailedError(
                f"Erreur COM lors de la lecture des paramètres : {_format_com_error(err)}",
                original_error=err,
                model_diff=None,
            ) from err
        finally:
            for obj in (params, engine, cases_srv, structure, project):
                if obj is not None:
                    del obj

    def inspect_group_partition(self) -> tuple[GroupPartitionEntry, ...]:
        """Retourne la partition réelle des groupes (nature, numéro, cas) depuis ``ActiveCases``."""
        snapshot = self.read_params_snapshot()
        return self._build_group_partition(snapshot.active_cases)

    def can_filter_by_relations(self, included_case_numbers: Iterable[int]) -> tuple[bool, str]:
        """Vérifie sans écriture si ``included_case_numbers`` correspond à des groupes entiers."""
        partition = self.inspect_group_partition()
        ok, reason, _ = self._evaluate_group_filtering(partition, included_case_numbers)
        return ok, reason

    def generate_code_combinations(
        self,
        request: CodeGenerationRequest,
    ) -> CodeGenerationResult:
        """Exécute la génération réglementaire BAEL native de façon sécurisée."""
        # 1-3. Connexion, thread STA et projet actif
        self._project_manager.require_active_project()

        # 4. Vérification stricte de la norme BAEL
        norm_info = self._norm_manager.get_norm_info()
        try:
            is_bael = self._norm_manager.is_bael_norm(norm_info)
        except (NormUnavailableError, UnknownNormError) as err:
            raise UnsupportedCodeNormError(str(err)) from err
        if not is_bael:
            raise UnsupportedCodeNormError(
                f"Norme de combinaison non supportée (BAEL requis) : "
                f"{norm_info.combination_code_raw!r}."
            )
        norm_name = norm_info.combination_norm_name or str(norm_info.combination_code_raw)

        # 5. Validation de cohérence de la requête
        if request.filtering_mode == CodeFilteringMode.BY_RELATIONS and not request.included_case_numbers:
            raise CodeGenerationParamsError(
                "included_case_numbers est obligatoire lorsque filtering_mode == BY_RELATIONS."
            )

        project = structure = cases_srv = engine = params = None
        try:
            # 6-8. Acquisition, snapshot paramètres/relations et inventaire avant génération
            try:
                project, structure, cases_srv, engine, params = self._acquire_cases_engine_params()
                params_snapshot = self._snapshot_params(params)
                before = self._snapshot_cases(cases_srv)
            except pythoncom.com_error as err:
                raise CodeGenerationFailedError(
                    f"Erreur COM lors de la préparation de la génération : {_format_com_error(err)}",
                    original_error=err,
                    model_diff=None,
                ) from err

            warnings: list[str] = []
            non_unit_coeffs = [
                (ac.case_number, ac.coefficient)
                for ac in params_snapshot.active_cases
                if not math.isclose(ac.coefficient, 1.0, rel_tol=1e-9, abs_tol=1e-12)
            ]
            if non_unit_coeffs:
                warnings.append(
                    f"ActiveCases avec coefficient != 1.0 détectés (conservés non modifiés en v1) : "
                    f"{non_unit_coeffs}."
                )

            # Vérification de la partition si filtrage BY_RELATIONS
            selected_groups_by_nature: dict[int, set[int]] = {}
            allowed_case_numbers: set[int] | None = None
            if request.filtering_mode == CodeFilteringMode.BY_RELATIONS:
                assert request.included_case_numbers is not None
                partition = self._build_group_partition(params_snapshot.active_cases)
                can_filter, reason, selected_groups_by_nature = self._evaluate_group_filtering(
                    partition, request.included_case_numbers
                )
                if not can_filter:
                    raise CodeGenerationParamsError(reason)
                allowed_case_numbers = set(request.included_case_numbers)

            # Vérifications explicites sur les UniqueId déclarés (doivent être Type=1 si présents)
            before_by_uid = {c.unique_id: c for c in before}
            for uid in sorted(request.tracked_generated_unique_ids):
                if uid in before_by_uid and before_by_uid[uid].case_type != I_CT_COMBINATION:
                    ref = before_by_uid[uid]
                    raise CodeGenerationParamsError(
                        f"UniqueId={uid} déclaré comme combinaison suivie correspond à un élément "
                        f"de Type={ref.case_type} (ID={ref.number}, {ref.name!r}) et non Type=1."
                    )
            for uid in sorted(request.known_manual_unique_ids):
                if uid in before_by_uid and before_by_uid[uid].case_type != I_CT_COMBINATION:
                    ref = before_by_uid[uid]
                    raise CodeGenerationParamsError(
                        f"UniqueId={uid} déclaré comme combinaison manuelle correspond à un élément "
                        f"de Type={ref.case_type} (ID={ref.number}, {ref.name!r}) et non Type=1."
                    )

            # 9-10. Classification des Type=1 préexistantes et contrôle de confirmation
            tracked_present = tuple(
                c
                for c in before
                if c.case_type == I_CT_COMBINATION and c.unique_id in request.tracked_generated_unique_ids
            )
            manual_present = tuple(
                c
                for c in before
                if c.case_type == I_CT_COMBINATION and c.unique_id in request.known_manual_unique_ids
            )
            unknown_present = tuple(
                c
                for c in before
                if c.case_type == I_CT_COMBINATION
                and c.unique_id not in request.tracked_generated_unique_ids
                and c.unique_id not in request.known_manual_unique_ids
            )

            if tracked_present and not request.confirm_replace_tracked_batch:
                raise CodeGenerationConfirmationRequiredError(
                    f"Confirmation requise : {len(tracked_present)} combinaison(s) suivie(s) "
                    "risquent d'être remplacées par Generate().",
                    tracked_present=tracked_present,
                    unknown_present=unknown_present,
                )
            if unknown_present and not request.confirm_with_unknown_combinations:
                raise CodeGenerationConfirmationRequiredError(
                    f"Confirmation requise : {len(unknown_present)} combinaison(s) Type=1 "
                    "d'origine inconnue sont présentes dans le modèle.",
                    tracked_present=tracked_present,
                    unknown_present=unknown_present,
                )

            initial_simple_numbers = {c.number for c in before if c.case_type == I_CT_SIMPLE}
            gen_type_modified = False
            original_error: Exception | None = None
            model_diff: ModelDiffDiagnostic | None = None
            generated_combinations: tuple[GeneratedCodeCombination, ...] = ()

            try:
                # 11. Configuration réversible du moteur (sans modifier Groups ni Coefficient)
                params.Simplified = False  # type: ignore[attr-defined]
                # Marquer GenType comme potentiellement modifié AVANT d'appeler son setter
                gen_type_modified = True
                try:
                    params.GenType = I_CCGT_MANUAL  # type: ignore[attr-defined]
                except Exception as gt_err:  # noqa: BLE001
                    model_diff = _compute_model_diff(
                        before,
                        None,
                        restoration_status=RestorationStatus.PARTIAL_GENTYPE_UNVERIFIABLE,
                    )
                    raise CodeGenerationFailedError(
                        f"Échec lors de l'affectation de GenType={I_CCGT_MANUAL} : "
                        f"{type(gt_err).__name__}: {gt_err}",
                        original_error=gt_err,
                        model_diff=model_diff,
                    ) from gt_err

                # Réinitialisation explicite de tous les types de combinaisons (0..6)
                for ct in ALL_COMBINATION_TYPES:
                    params.SelectCombinationType(ct, False)  # type: ignore[attr-defined]
                for ct in request.combination_types:
                    params.SelectCombinationType(ct, True)  # type: ignore[attr-defined]

                if request.filtering_mode == CodeFilteringMode.BY_RELATIONS:
                    self._apply_relations_filter(
                        params, params_snapshot.relations, selected_groups_by_nature
                    )

                # 12. Appel natif Generate() (VT_VOID)
                try:
                    engine.Generate()  # type: ignore[attr-defined]
                except Exception as gen_err:  # noqa: BLE001
                    # 12b. Tentative immédiate d'inventaire post-échec
                    after_on_err: tuple[CaseReference, ...] | None
                    try:
                        after_on_err = self._snapshot_cases(cases_srv)
                    except Exception:  # noqa: BLE001
                        after_on_err = None
                    model_diff = _compute_model_diff(
                        before, after_on_err, restoration_status=RestorationStatus.FAILED
                    )
                    raise CodeGenerationFailedError(
                        f"Échec de CodeCmbEngine.Generate() : {type(gen_err).__name__}: {gen_err}",
                        original_error=gen_err,
                        model_diff=model_diff,
                    ) from gen_err

                # 13. Inventaire après génération
                after = self._snapshot_cases(cases_srv)
                model_diff = _compute_model_diff(
                    before, after, restoration_status=RestorationStatus.VERIFIED_COMPLETE
                )

                # 14. Vérification stricte des éléments préexistants et ajouts inattendus
                if model_diff.removed_simple_cases:
                    raise PreexistingCaseLossError(
                        f"Perte inattendue de cas simple(s) après Generate() : "
                        f"{[(c.unique_id, c.number, c.name) for c in model_diff.removed_simple_cases]}.",
                        model_diff=model_diff,
                    )

                after_by_uid = {c.unique_id: c for c in after}
                for m_ref in manual_present:
                    if m_ref.unique_id not in after_by_uid:
                        raise PreexistingCaseLossError(
                            f"Combinaison manuelle connue disparue après Generate() : "
                            f"UniqueId={m_ref.unique_id} (ID={m_ref.number}, {m_ref.name!r}).",
                            model_diff=model_diff,
                        )
                    after_ref = after_by_uid[m_ref.unique_id]
                    if after_ref.number != m_ref.number:
                        raise PreexistingCaseLossError(
                            f"Combinaison manuelle connue a changé de numéro : "
                            f"UniqueId={m_ref.unique_id}, avant ID={m_ref.number}, après ID={after_ref.number}.",
                            model_diff=model_diff,
                        )

                if model_diff.unexpected_added_cases:
                    raise CodeGenerationVerificationError(
                        f"Éléments inattendus (Type != 1) ajoutés par Generate() : "
                        f"{[(c.unique_id, c.number, c.name, c.case_type) for c in model_diff.unexpected_added_cases]}.",
                        model_diff=model_diff,
                    )

                # 15-16. Lecture et vérification des combinaisons générées
                generated_at_iso = datetime.now(timezone.utc).isoformat()
                generated_combinations = self._read_and_verify_generated_combinations(
                    cases_srv=cases_srv,
                    added_combs=model_diff.added_combinations,
                    initial_simple_numbers=initial_simple_numbers,
                    norm_name=norm_name,
                    generated_at_iso=generated_at_iso,
                    allowed_case_numbers=allowed_case_numbers,
                    allowed_combination_types=set(request.combination_types),
                    model_diff=model_diff,
                )

                if not generated_combinations:
                    warnings.append("Generate() n'a produit aucune combinaison.")

            except Exception as err:  # noqa: BLE001
                original_error = err
            finally:
                # 18. Restauration intégrale des paramètres vérifiables (GenType NON réécrit)
                restoration_status, unrestored_fields = self._restore_and_verify_params(
                    params, params_snapshot, gen_type_was_modified=gen_type_modified
                )
                if model_diff is not None:
                    model_diff = replace(
                        model_diff,
                        restoration_status=restoration_status,
                        unrestored_fields=unrestored_fields,
                    )
                    if isinstance(
                        original_error,
                        (
                            CodeGenerationFailedError,
                            CodeGenerationVerificationError,
                            PreexistingCaseLossError,
                        ),
                    ):
                        original_error.model_diff = model_diff

                if restoration_status == RestorationStatus.FAILED:
                    raise CodeGenerationRestoreError(
                        f"Échec de restauration des paramètres CodeCmbEngine : {unrestored_fields}.",
                        unrestored_fields=unrestored_fields,
                        model_diff=model_diff,
                        original_error=original_error,
                    ) from original_error

            if original_error is not None:
                raise original_error

            assert model_diff is not None
            unverified_fields: tuple[str, ...] = ()
            if model_diff.restoration_status == RestorationStatus.PARTIAL_GENTYPE_UNVERIFIABLE:
                unverified_fields = ("gen_type",)
                warnings.append(
                    "GenType n'a pas été réécrit après passage en mode I_CCGT_MANUAL (3) car "
                    "sa valeur initiale réelle ne peut pas être lue de façon fiable via RobotOM."
                )

            return CodeGenerationResult(
                norm_name=norm_name,
                generated_combinations=generated_combinations,
                model_diff=model_diff,
                warnings=tuple(warnings),
                unverified_fields=unverified_fields,
            )
        finally:
            for obj in (params, engine, cases_srv, structure, project):
                if obj is not None:
                    del obj
