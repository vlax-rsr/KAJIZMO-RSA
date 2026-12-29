"""Modèles métier immuables pour la génération native de combinaisons (Mission 12).

Ces modèles ne dépendent ni de RobotOM, ni de pywin32, ni de PySide6.
Convention d'identifiants :
- ``unique_id`` (``int``, ``I4`` dans RobotOM 26.0) : identifiant principal de traçabilité.
- ``number`` / ``case_number`` (``int``) : numéro utilisateur Robot complémentaire.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum

from .custom_combination import CombinationTerm

VALID_COMBINATION_TYPE_VALUES = frozenset({0, 1, 2, 3, 4, 5, 6})
VALID_OPERATOR_VALUES = frozenset({0, 1, 2})


def _require_int(value: object, label: str, *, allow_zero: bool = True, allow_negative: bool = True) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{label} doit être un entier (int non booléen) : {value!r}.")
    if not allow_negative and value < 0:
        raise ValueError(f"{label} doit être >= 0 : {value!r}.")
    if not allow_zero and value == 0:
        raise ValueError(f"{label} ne peut pas être 0.")
    return value


class CodeFilteringMode(str, Enum):
    """Mode de filtrage des cas pour la génération réglementaire native."""

    ALL_CASES = "all_cases"
    BY_RELATIONS = "by_relations"


class RestorationStatus(str, Enum):
    """État de restauration des paramètres de ``CodeCmbEngine.Params``."""

    VERIFIED_COMPLETE = "verified_complete"
    PARTIAL_GENTYPE_UNVERIFIABLE = "partial_gentype_unverifiable"
    FAILED = "failed"


@dataclass(frozen=True)
class CaseReference:
    """Référence uniforme d'un cas ou d'une combinaison dans Robot."""

    unique_id: int
    number: int
    name: str
    case_type: int

    def __post_init__(self) -> None:
        _require_int(self.unique_id, "unique_id", allow_zero=False, allow_negative=False)
        _require_int(self.number, "number", allow_zero=False, allow_negative=False)
        if not isinstance(self.name, str):
            raise ValueError(f"name doit être une chaîne : {self.name!r}.")
        _require_int(self.case_type, "case_type", allow_negative=False)


@dataclass(frozen=True)
class GroupPartitionEntry:
    """Groupe identifié par sa nature et son numéro au sein de cette nature."""

    nature: int
    group_number: int
    case_numbers: tuple[int, ...]

    def __post_init__(self) -> None:
        _require_int(self.nature, "nature", allow_negative=False)
        _require_int(self.group_number, "group_number", allow_zero=False, allow_negative=False)
        nums = tuple(
            _require_int(n, "case_number", allow_zero=False, allow_negative=False)
            for n in self.case_numbers
        )
        object.__setattr__(self, "case_numbers", nums)


@dataclass(frozen=True)
class RelationRow:
    """Ligne immuable de la matrice ``IRobotCodeCmbGroupRelation``."""

    operator: int
    group_numbers: tuple[int, ...]

    def __post_init__(self) -> None:
        _require_int(self.operator, "operator")
        if self.operator not in VALID_OPERATOR_VALUES:
            raise ValueError(
                f"Opérateur de relation invalide : {self.operator!r} "
                f"(attendu parmi {sorted(VALID_OPERATOR_VALUES)})."
            )
        groups = tuple(
            _require_int(g, "group_number", allow_zero=False, allow_negative=False)
            for g in self.group_numbers
        )
        object.__setattr__(self, "group_numbers", groups)


@dataclass(frozen=True)
class ActiveCaseSnapshot:
    """État sauvegardé d'un élément de ``CodeCmbEngine.Params.ActiveCases``."""

    index: int
    case_number: int
    case_nature: int
    group_number: int
    is_selected: bool
    coefficient: float

    def __post_init__(self) -> None:
        _require_int(self.index, "index", allow_zero=False, allow_negative=False)
        _require_int(self.case_number, "case_number", allow_zero=False, allow_negative=False)
        _require_int(self.case_nature, "case_nature", allow_negative=False)
        _require_int(self.group_number, "group_number", allow_negative=False)
        if not isinstance(self.is_selected, bool):
            raise ValueError(f"is_selected doit être un booléen : {self.is_selected!r}.")
        if isinstance(self.coefficient, bool) or not isinstance(self.coefficient, (int, float)):
            raise ValueError(f"coefficient non numérique : {self.coefficient!r}.")
        coeff = float(self.coefficient)
        if not math.isfinite(coeff):
            raise ValueError(f"coefficient non fini : {self.coefficient!r}.")
        object.__setattr__(self, "coefficient", coeff)


@dataclass(frozen=True)
class CodeGenerationParamsSnapshot:
    """Sauvegarde complète des paramètres réversibles de ``CodeCmbEngine.Params``.

    ``observed_gen_type`` est conservé pour observation uniquement : il ne doit
    jamais être réécrit lors de la restauration car le getter RobotOM ne permet
    pas de distinguer ``I_CCGT_MANUAL (3)`` de ``1`` ou ``2``.
    """

    observed_gen_type: int
    simplified: bool
    all_nodes: bool
    node_sel: str
    all_bars: bool
    bar_sel: str
    points_on_bar: int
    extremal_snow_factor: float
    combination_type_selection: tuple[tuple[int, bool], ...]
    combination_template_selection: tuple[tuple[int, bool], ...]
    deciding_value_selection: tuple[tuple[int, bool], ...]
    active_cases: tuple[ActiveCaseSnapshot, ...]
    relations: tuple[tuple[int, tuple[RelationRow, ...]], ...]


@dataclass(frozen=True)
class ModelDiffDiagnostic:
    """Diagnostic immuable des modifications observées sur le modèle."""

    before: tuple[CaseReference, ...]
    after: tuple[CaseReference, ...] | None
    added_combinations: tuple[CaseReference, ...]
    unexpected_added_cases: tuple[CaseReference, ...]
    removed_combinations: tuple[CaseReference, ...]
    removed_simple_cases: tuple[CaseReference, ...]
    preserved_simple_cases: tuple[CaseReference, ...]
    preserved_combinations: tuple[CaseReference, ...]
    restoration_status: RestorationStatus
    unrestored_fields: tuple[str, ...] = ()


@dataclass(frozen=True)
class CodeGenerationRequest:
    """Contrat d'entrée pour une génération réglementaire native BAEL.

    En v1, aucune surcharge de ``ActiveCases.Coefficient`` n'est exposée :
    le coefficient standard reste à ``1.0``.
    """

    combination_types: tuple[int, ...]
    filtering_mode: CodeFilteringMode
    included_case_numbers: tuple[int, ...] | None = None
    tracked_generated_unique_ids: frozenset[int] = frozenset()
    known_manual_unique_ids: frozenset[int] = frozenset()
    confirm_replace_tracked_batch: bool = False
    confirm_with_unknown_combinations: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.filtering_mode, CodeFilteringMode):
            raise ValueError(f"filtering_mode invalide : {self.filtering_mode!r}.")

        cts = tuple(_require_int(ct, "combination_type", allow_negative=False) for ct in self.combination_types)
        if not cts:
            raise ValueError("combination_types ne peut pas être vide.")
        invalid_cts = [ct for ct in cts if ct not in VALID_COMBINATION_TYPE_VALUES]
        if invalid_cts:
            raise ValueError(f"Types de combinaisons invalides : {invalid_cts}.")
        # Déduplication en préservant l'ordre
        object.__setattr__(self, "combination_types", tuple(dict.fromkeys(cts)))

        if self.included_case_numbers is not None:
            inc = tuple(
                _require_int(n, "included_case_number", allow_zero=False, allow_negative=False)
                for n in self.included_case_numbers
            )
            object.__setattr__(self, "included_case_numbers", tuple(dict.fromkeys(inc)))

        tracked = frozenset(
            _require_int(uid, "tracked_generated_unique_id", allow_zero=False, allow_negative=False)
            for uid in self.tracked_generated_unique_ids
        )
        manual = frozenset(
            _require_int(uid, "known_manual_unique_id", allow_zero=False, allow_negative=False)
            for uid in self.known_manual_unique_ids
        )
        overlap = tracked & manual
        if overlap:
            raise ValueError(
                f"Identifiants UniqueId présents à la fois dans tracked et manual : {sorted(overlap)}."
            )
        object.__setattr__(self, "tracked_generated_unique_ids", tracked)
        object.__setattr__(self, "known_manual_unique_ids", manual)


@dataclass(frozen=True)
class GeneratedCodeCombination:
    """Combinaison générée par le moteur natif Robot, relue et traçable."""

    unique_id: int
    number: int
    name: str
    combination_type: int
    nature: int
    analyze_type: int
    terms: tuple[CombinationTerm, ...]
    norm_name: str
    generated_at_iso: str

    def __post_init__(self) -> None:
        _require_int(self.unique_id, "unique_id", allow_zero=False, allow_negative=False)
        _require_int(self.number, "number", allow_zero=False, allow_negative=False)
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("Le nom de la combinaison générée ne peut pas être vide.")
        _require_int(self.combination_type, "combination_type", allow_negative=False)
        _require_int(self.nature, "nature", allow_negative=False)
        _require_int(self.analyze_type, "analyze_type")
        object.__setattr__(self, "terms", tuple(self.terms))
        if not isinstance(self.norm_name, str) or not self.norm_name.strip():
            raise ValueError("norm_name ne peut pas être vide.")
        if not isinstance(self.generated_at_iso, str) or not self.generated_at_iso.strip():
            raise ValueError("generated_at_iso ne peut pas être vide.")


@dataclass(frozen=True)
class CodeGenerationResult:
    """Résultat complet d'une exécution de génération réglementaire native."""

    norm_name: str
    generated_combinations: tuple[GeneratedCodeCombination, ...]
    model_diff: ModelDiffDiagnostic
    warnings: tuple[str, ...]
    unverified_fields: tuple[str, ...]
