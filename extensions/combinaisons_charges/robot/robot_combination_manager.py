"""Création sécurisée de combinaisons personnalisées dans Robot Structural Analysis 2026.

Ce module applique toutes les protections rendues nécessaires par les comportements
observés lors de la validation expérimentale (Mission 07.1) :
- Robot n'impose aucune unicité de nom (doublon exact, casse ou nom de cas simple acceptés).
- ``CaseFactors.New`` ne lève pas d'exception sur un cas inexistant (stocké en ``CaseNumber=0``).
- ``CaseFactors.New`` accepte les doublons de termes et ignore silencieusement un facteur ``0.0``.
- ``Cases.FreeNumber`` ne redescend pas automatiquement après suppression.

Toutes les validations préalables sont donc exécutées avant ``CreateCombination``,
toutes les propriétés et tous les termes sont relus et vérifiés après création,
et un rollback compensatoire via ``Cases.Delete(created_num)`` est exécuté en cas
d'échec post-création (uniquement sur le numéro créé par l'opération en cours).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import pythoncom

from models.custom_combination import CombinationTerm, CustomCombination
from kajizmo_core.infrastructure.robot.robot_connector import RobotConnector
from kajizmo_core.infrastructure.robot.robot_load_case_manager import (
    I_CT_CODE_COMBINATION,
    I_CT_COMBINATION,
    I_CT_SIMPLE,
)
from kajizmo_core.infrastructure.robot.robot_project_manager import (
    RobotProjectManager,
)

# Valeurs vérifiées dans robotom.tlb (RobotOM 26.0)
I_CAT_COMB = 0
VALID_COMBINATION_TYPES = frozenset({0, 1, 2, 3, 4, 5, 6})
VALID_CASE_NATURES = frozenset({0, 1, 2, 3, 4, 5, 6})


class RobotCombinationError(RuntimeError):
    """Erreur de base liée à la création de combinaisons dans Robot."""


class CombinationNameConflictError(RobotCombinationError):
    """Le nom demandé entre en collision avec un cas ou une combinaison existante."""


class MissingLoadCaseError(RobotCombinationError):
    """Un cas de charge référencé par la combinaison n'existe pas dans Robot."""


class InvalidLoadCaseError(RobotCombinationError):
    """Un identifiant référencé n'est pas un cas de charge simple."""


class RobotCombinationComError(RobotCombinationError):
    """Erreur COM survenue lors de la lecture ou création d'une combinaison."""


class CombinationVerificationError(RobotCombinationError):
    """La combinaison relue dans Robot ne correspond pas aux données demandées."""


class CombinationRollbackError(RobotCombinationError):
    """Échec du rollback après création : le modèle peut contenir une combinaison incomplète."""

    def __init__(self, message: str, *, created_number: int) -> None:
        super().__init__(message)
        self.created_number = created_number


@dataclass(frozen=True)
class CreatedCombinationInfo:
    """Informations vérifiées d'une combinaison créée dans Robot."""

    number: int
    name: str
    combination_type: int
    nature: int
    analyze_type: int
    terms: tuple[CombinationTerm, ...]


@dataclass(frozen=True)
class ExistingCombinationRef:
    """Identité vérifiée d'une combinaison existante dans Robot."""

    number: int
    unique_id: int
    name: str
    case_type: int
    combination_type: int


def _format_com_error(err: pythoncom.com_error) -> str:
    """Formate un ``pythoncom.com_error`` avec son code HRESULT hexadécimal."""
    code = err.hresult & 0xFFFFFFFF
    return f"HRESULT=0x{code:08X} ({err.strerror})"


def _validate_int_enum(value: object, valid_values: frozenset[int], label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value not in valid_values:
        raise RobotCombinationError(
            f"Valeur invalide pour {label} : {value!r} (attendu parmi {sorted(valid_values)})."
        )
    return value


class RobotCombinationManager:
    """Crée et vérifie des combinaisons personnalisées dans Robot 2026."""

    def __init__(
        self,
        connector: RobotConnector,
        project_manager: RobotProjectManager | None = None,
    ) -> None:
        self._connector = connector
        self._project_manager = (
            project_manager if project_manager is not None else RobotProjectManager(connector)
        )

    def _scan_existing_cases(self, cases_srv: object) -> dict[int, tuple[str, int]]:
        """Retourne ``{number: (name, case_type)}`` pour tous les cas et combinaisons."""
        collection = None
        existing: dict[int, tuple[str, int]] = {}
        try:
            try:
                collection = cases_srv.GetAll()  # type: ignore[attr-defined]
                if collection is None:
                    raise RobotCombinationComError("Cases.GetAll() a retourné None.")
                count = int(collection.Count)
            except pythoncom.com_error as err:
                raise RobotCombinationComError(
                    f"Erreur COM lors de la lecture de Cases.GetAll() : {_format_com_error(err)}"
                ) from err

            for index in range(1, count + 1):
                case_obj = None
                try:
                    case_obj = collection.Get(index)
                    if case_obj is None:
                        raise RobotCombinationComError(
                            f"Cases.GetAll().Get({index}) a retourné None."
                        )
                    num = int(case_obj.Number)
                    name = str(case_obj.Name) if case_obj.Name is not None else ""
                    case_type = int(case_obj.Type)
                    existing[num] = (name, case_type)
                except pythoncom.com_error as err:
                    raise RobotCombinationComError(
                        f"Erreur COM lors de la lecture du cas existant à l'index {index} : "
                        f"{_format_com_error(err)}"
                    ) from err
                finally:
                    if case_obj is not None:
                        del case_obj
            return existing
        finally:
            if collection is not None:
                del collection

    def _validate_preconditions(
        self,
        cases_srv: object,
        combination: CustomCombination,
        existing: dict[int, tuple[str, int]],
    ) -> None:
        """Valide collisions de noms (sans casse), existence et nature simple des cas."""
        target_name_folded = combination.name.casefold()
        for existing_num, (existing_name, existing_type) in existing.items():
            if existing_name.casefold() == target_name_folded:
                kind = "cas simple" if existing_type == I_CT_SIMPLE else f"cas/combinaison (type={existing_type})"
                raise CombinationNameConflictError(
                    f"Collision de nom détectée : {combination.name!r} correspond déjà au "
                    f"{kind} ID={existing_num} ({existing_name!r})."
                )

        for term in combination.terms:
            try:
                exists_flag = int(cases_srv.Exist(term.load_case_id))  # type: ignore[attr-defined]
            except pythoncom.com_error as err:
                raise RobotCombinationComError(
                    f"Erreur COM lors de Cases.Exist({term.load_case_id}) : "
                    f"{_format_com_error(err)}"
                ) from err

            if exists_flag == 0 or term.load_case_id not in existing:
                raise MissingLoadCaseError(
                    f"Le cas de charge ID={term.load_case_id} n'existe pas dans le projet Robot."
                )

            existing_name, existing_type = existing[term.load_case_id]
            if existing_type != I_CT_SIMPLE:
                raise InvalidLoadCaseError(
                    f"L'identifiant ID={term.load_case_id} ({existing_name!r}) n'est pas un cas "
                    f"simple (Type={existing_type})."
                )

    def _verify_created_combination(
        self,
        cases_srv: object,
        created_num: int,
        combination: CustomCombination,
        combination_type: int,
        nature: int,
        analyze_type: int,
    ) -> CreatedCombinationInfo:
        """Relit et vérifie intégralement la combinaison créée dans Robot."""
        created = None
        cf = None
        try:
            try:
                if int(cases_srv.Exist(created_num)) == 0:  # type: ignore[attr-defined]
                    raise CombinationVerificationError(
                        f"La combinaison créée (ID={created_num}) est introuvable via Cases.Exist."
                    )
                created = cases_srv.Get(created_num)  # type: ignore[attr-defined]
                if created is None:
                    raise CombinationVerificationError(
                        f"Cases.Get({created_num}) a retourné None."
                    )

                actual_num = int(created.Number)
                actual_name = str(created.Name) if created.Name is not None else ""
                actual_type = int(created.Type)
                actual_comb_type = int(created.CombinationType)
                actual_nature = int(created.Nature)
                actual_analyze = int(created.AnalizeType)

                cf = created.CaseFactors
                if cf is None:
                    raise CombinationVerificationError(
                        f"CaseFactors est None pour la combinaison ID={created_num}."
                    )
                factor_count = int(cf.Count)
                actual_pairs: list[tuple[int, float]] = []
                for idx in range(1, factor_count + 1):
                    factor_obj = None
                    try:
                        factor_obj = cf.Get(idx)
                        if factor_obj is None:
                            raise CombinationVerificationError(
                                f"CaseFactors.Get({idx}) a retourné None (combinaison ID={created_num})."
                            )
                        actual_pairs.append((int(factor_obj.CaseNumber), float(factor_obj.Factor)))
                    finally:
                        if factor_obj is not None:
                            del factor_obj
            except pythoncom.com_error as err:
                raise CombinationVerificationError(
                    f"Erreur COM lors de la vérification de la combinaison ID={created_num} : "
                    f"{_format_com_error(err)}"
                ) from err

            if actual_num != created_num:
                raise CombinationVerificationError(
                    f"Numéro incohérent : attendu={created_num}, relu={actual_num}."
                )
            if actual_name != combination.name:
                raise CombinationVerificationError(
                    f"Nom incohérent : attendu={combination.name!r}, relu={actual_name!r}."
                )
            if actual_type != I_CT_COMBINATION:
                raise CombinationVerificationError(
                    f"Type de cas incohérent : attendu={I_CT_COMBINATION}, relu={actual_type}."
                )
            if actual_comb_type != combination_type:
                raise CombinationVerificationError(
                    f"CombinationType incohérent : attendu={combination_type}, relu={actual_comb_type}."
                )
            if actual_nature != nature:
                raise CombinationVerificationError(
                    f"Nature incohérente : attendu={nature}, relu={actual_nature}."
                )
            if actual_analyze != analyze_type:
                raise CombinationVerificationError(
                    f"AnalizeType incohérent : attendu={analyze_type}, relu={actual_analyze}."
                )

            if any(case_num == 0 for case_num, _ in actual_pairs):
                raise CombinationVerificationError(
                    f"Terme corrompu détecté (CaseNumber=0) dans la combinaison ID={created_num} : "
                    f"{actual_pairs}."
                )

            if len(actual_pairs) != len(combination.terms):
                raise CombinationVerificationError(
                    f"Nombre de termes incohérent : attendu={len(combination.terms)}, "
                    f"relu={len(actual_pairs)} ({actual_pairs})."
                )

            seen_actual: dict[int, float] = {}
            for case_num, coeff in actual_pairs:
                if case_num in seen_actual:
                    raise CombinationVerificationError(
                        f"Terme dupliqué détecté (CaseNumber={case_num}) dans la combinaison "
                        f"ID={created_num}."
                    )
                seen_actual[case_num] = coeff

            verified_terms: list[CombinationTerm] = []
            for expected in combination.terms:
                if expected.load_case_id not in seen_actual:
                    raise CombinationVerificationError(
                        f"Terme manquant (ID={expected.load_case_id}) dans la combinaison "
                        f"ID={created_num}."
                    )
                actual_coeff = seen_actual[expected.load_case_id]
                if not math.isclose(actual_coeff, expected.coefficient, rel_tol=1e-9, abs_tol=1e-12):
                    raise CombinationVerificationError(
                        f"Coefficient incohérent pour le cas ID={expected.load_case_id} : "
                        f"attendu={expected.coefficient!r}, relu={actual_coeff!r}."
                    )
                verified_terms.append(
                    CombinationTerm(load_case_id=expected.load_case_id, coefficient=actual_coeff)
                )

            return CreatedCombinationInfo(
                number=actual_num,
                name=actual_name,
                combination_type=actual_comb_type,
                nature=actual_nature,
                analyze_type=actual_analyze,
                terms=tuple(verified_terms),
            )
        finally:
            if cf is not None:
                del cf
            if created is not None:
                del created

    def _matches_expected_combination_header(
        self,
        cases_srv: object,
        comb_num: int,
        combination: CustomCombination,
        combination_type: int,
        nature: int,
        analyze_type: int,
    ) -> bool:
        """Vérifie que ``comb_num`` correspond bien à la combinaison en cours de création."""
        candidate = None
        try:
            candidate = cases_srv.Get(comb_num)  # type: ignore[attr-defined]
            if candidate is None:
                return False
            actual_name = str(candidate.Name) if candidate.Name is not None else ""
            return (
                int(candidate.Number) == comb_num
                and int(candidate.Type) == I_CT_COMBINATION
                and actual_name == combination.name
                and int(candidate.CombinationType) == combination_type
                and int(candidate.Nature) == nature
                and int(candidate.AnalizeType) == analyze_type
            )
        finally:
            if candidate is not None:
                del candidate

    def _cleanup_after_create_call_failure(
        self,
        cases_srv: object,
        comb_num: int,
        existing_ids: set[int],
        combination: CustomCombination,
        combination_type: int,
        nature: int,
        analyze_type: int,
        original_error: Exception,
    ) -> None:
        """Nettoie ``comb_num`` si ``CreateCombination`` l'a créé avant d'échouer."""
        if comb_num in existing_ids:
            # Protection absolue : ne jamais supprimer un élément préexistant.
            return

        try:
            exists_now = int(cases_srv.Exist(comb_num)) != 0  # type: ignore[attr-defined]
        except Exception as check_err:  # noqa: BLE001
            raise CombinationRollbackError(
                f"Impossible de vérifier si la combinaison ID={comb_num} a été créée après "
                f"l'échec de CreateCombination ({check_err}). Le modèle peut contenir une "
                f"combinaison incomplète. Erreur initiale : {original_error}",
                created_number=comb_num,
            ) from check_err

        if not exists_now:
            return

        try:
            matches = self._matches_expected_combination_header(
                cases_srv, comb_num, combination, combination_type, nature, analyze_type
            )
        except Exception as inspect_err:  # noqa: BLE001
            raise CombinationRollbackError(
                f"La combinaison ID={comb_num} existe après l'échec de CreateCombination mais "
                f"n'a pas pu être vérifiée avant suppression ({inspect_err}). Le modèle peut "
                f"contenir une combinaison incomplète. Erreur initiale : {original_error}",
                created_number=comb_num,
            ) from inspect_err

        if not matches:
            raise CombinationRollbackError(
                f"Un élément ID={comb_num} est apparu après l'échec de CreateCombination mais "
                "ne correspond pas aux caractéristiques attendues : suppression refusée par "
                f"sécurité. Le modèle peut être incomplet. Erreur initiale : {original_error}",
                created_number=comb_num,
            ) from original_error

        self._rollback_created_combination(cases_srv, comb_num, original_error)

    def _rollback_created_combination(
        self,
        cases_srv: object,
        created_num: int,
        original_error: Exception,
    ) -> None:
        """Supprime uniquement la combinaison créée par l'opération en cours."""
        try:
            if int(cases_srv.Exist(created_num)) != 0:  # type: ignore[attr-defined]
                cases_srv.Delete(created_num)  # type: ignore[attr-defined]
            if int(cases_srv.Exist(created_num)) != 0:  # type: ignore[attr-defined]
                raise CombinationRollbackError(
                    f"Échec du rollback de la combinaison ID={created_num} : elle existe toujours "
                    "dans Robot. Le modèle peut contenir une combinaison incomplète. "
                    f"Erreur initiale : {original_error}",
                    created_number=created_num,
                ) from original_error
        except CombinationRollbackError:
            raise
        except Exception as rollback_err:  # noqa: BLE001
            raise CombinationRollbackError(
                f"Échec du rollback de la combinaison ID={created_num} ({rollback_err}). "
                "Le modèle peut contenir une combinaison incomplète. "
                f"Erreur initiale : {original_error}",
                created_number=created_num,
            ) from rollback_err

    def create_combination(
        self,
        combination: CustomCombination,
        combination_type: int,
        nature: int,
        analyze_type: int = I_CAT_COMB,
    ) -> CreatedCombinationInfo:
        """Crée et vérifie de façon sécurisée une combinaison personnalisée dans Robot.

        Raises:
            RobotNotConnectedError / NoActiveProjectError / RobotThreadError / RobotProjectComError:
                Propagées depuis ``RobotProjectManager`` / ``RobotConnector``.
            CombinationNameConflictError: Si le nom entre en collision (sans casse).
            MissingLoadCaseError: Si un cas référencé n'existe pas.
            InvalidLoadCaseError: Si un identifiant référencé n'est pas un cas simple.
            RobotCombinationComError: En cas d'erreur COM.
            CombinationVerificationError: Si la relecture diverge (rollback réussi).
            CombinationRollbackError: Si la création échoue ensuite et que le rollback échoue.
        """
        self._project_manager.require_active_project()

        comb_type_val = _validate_int_enum(
            combination_type, VALID_COMBINATION_TYPES, "combination_type"
        )
        nature_val = _validate_int_enum(nature, VALID_CASE_NATURES, "nature")
        if isinstance(analyze_type, bool) or not isinstance(analyze_type, int):
            raise RobotCombinationError(f"analyze_type invalide : {analyze_type!r}.")

        app = self._connector.application
        project = None
        structure = None
        cases_srv = None
        created_comb = None
        cf = None

        try:
            try:
                project = app.Project
                if project is None:
                    raise RobotCombinationComError("RobotApplication.Project est None.")
                structure = project.Structure
                if structure is None:
                    raise RobotCombinationComError("Project.Structure est None.")
                cases_srv = structure.Cases
                if cases_srv is None:
                    raise RobotCombinationComError("Project.Structure.Cases est None.")
            except pythoncom.com_error as err:
                raise RobotCombinationComError(
                    f"Erreur COM lors de l'accès à Project.Structure.Cases : "
                    f"{_format_com_error(err)}"
                ) from err

            existing = self._scan_existing_cases(cases_srv)
            existing_ids = set(existing)
            self._validate_preconditions(cases_srv, combination, existing)

            try:
                comb_num = int(cases_srv.FreeNumber)
                if comb_num in existing_ids or int(cases_srv.Exist(comb_num)) != 0:
                    raise RobotCombinationComError(
                        f"Cases.FreeNumber ({comb_num}) correspond déjà à un cas existant."
                    )
            except pythoncom.com_error as err:
                raise RobotCombinationComError(
                    f"Erreur COM lors de la lecture de Cases.FreeNumber : {_format_com_error(err)}"
                ) from err

            try:
                created_comb = cases_srv.CreateCombination(
                    comb_num,
                    combination.name,
                    comb_type_val,
                    nature_val,
                    analyze_type,
                )
            except pythoncom.com_error as err:
                wrapped_err = RobotCombinationComError(
                    f"Erreur COM lors de CreateCombination({comb_num}, {combination.name!r}) : "
                    f"{_format_com_error(err)}"
                )
                self._cleanup_after_create_call_failure(
                    cases_srv,
                    comb_num,
                    existing_ids,
                    combination,
                    comb_type_val,
                    nature_val,
                    analyze_type,
                    wrapped_err,
                )
                raise wrapped_err from err
            except Exception as err:
                self._cleanup_after_create_call_failure(
                    cases_srv,
                    comb_num,
                    existing_ids,
                    combination,
                    comb_type_val,
                    nature_val,
                    analyze_type,
                    err,
                )
                raise RobotCombinationError(
                    f"Erreur inattendue lors de CreateCombination({comb_num}, {combination.name!r}) : "
                    f"{type(err).__name__}: {err}"
                ) from err

            if created_comb is None:
                none_err = RobotCombinationComError(
                    f"CreateCombination({comb_num}, {combination.name!r}) a retourné None."
                )
                self._cleanup_after_create_call_failure(
                    cases_srv,
                    comb_num,
                    existing_ids,
                    combination,
                    comb_type_val,
                    nature_val,
                    analyze_type,
                    none_err,
                )
                raise none_err

            try:
                try:
                    cf = created_comb.CaseFactors
                    if cf is None:
                        raise RobotCombinationComError(
                            f"CaseFactors est None pour la combinaison ID={comb_num}."
                        )
                    for term in combination.terms:
                        cf.New(term.load_case_id, float(term.coefficient))
                except pythoncom.com_error as err:
                    raise RobotCombinationComError(
                        f"Erreur COM lors de l'ajout d'un terme à la combinaison ID={comb_num} : "
                        f"{_format_com_error(err)}"
                    ) from err
                finally:
                    if cf is not None:
                        del cf
                        cf = None
                    if created_comb is not None:
                        del created_comb
                        created_comb = None

                return self._verify_created_combination(
                    cases_srv,
                    comb_num,
                    combination,
                    comb_type_val,
                    nature_val,
                    analyze_type,
                )
            except Exception as err:
                self._rollback_created_combination(cases_srv, comb_num, err)
                raise
        finally:
            if cf is not None:
                del cf
            if created_comb is not None:
                del created_comb
            if cases_srv is not None:
                del cases_srv
            if structure is not None:
                del structure
            if project is not None:
                del project

    def list_elu_els_combinations(self) -> tuple[ExistingCombinationRef, ...]:
        """Détecte les combinaisons ELU (0) et ELS (1) du modèle actif, quel que soit leur nom."""
        project_info = self._project_manager.get_project_info()
        if not project_info.is_active:
            raise RobotCombinationError("Aucun projet Robot actif.")

        project = None
        structure = None
        cases_srv = None
        collection = None
        found: list[ExistingCombinationRef] = []
        try:
            try:
                app = self._connector.application
                project = app.Project
                structure = project.Structure
                cases_srv = structure.Cases
                collection = cases_srv.GetAll()
                if collection is None:
                    raise RobotCombinationComError("Cases.GetAll() a retourné None.")
                count = int(collection.Count)
            except pythoncom.com_error as err:
                raise RobotCombinationComError(
                    f"Erreur COM lors de la lecture des combinaisons existantes : {_format_com_error(err)}"
                ) from err

            for index in range(1, count + 1):
                case_obj = None
                try:
                    case_obj = collection.Get(index)
                    if case_obj is None:
                        continue
                    case_type = int(case_obj.Type)
                    if case_type not in (I_CT_COMBINATION, I_CT_CODE_COMBINATION):
                        continue
                    comb_type = int(case_obj.CombinationType)
                    if comb_type not in (0, 1):
                        continue
                    num = int(case_obj.Number)
                    name = str(case_obj.Name) if case_obj.Name is not None else ""
                    uid = cases_srv.GetUniqueId(num)
                    if isinstance(uid, bool) or not isinstance(uid, int) or uid <= 0:
                        raise RobotCombinationComError(
                            f"UniqueId invalide pour la combinaison ID={num} : {uid!r}."
                        )
                    found.append(
                        ExistingCombinationRef(
                            number=num,
                            unique_id=uid,
                            name=name,
                            case_type=case_type,
                            combination_type=comb_type,
                        )
                    )
                except pythoncom.com_error as err:
                    raise RobotCombinationComError(
                        f"Erreur COM lors de l'inspection des combinaisons : {_format_com_error(err)}"
                    ) from err
                finally:
                    if case_obj is not None:
                        del case_obj
            return tuple(found)
        finally:
            if collection is not None:
                del collection
            if cases_srv is not None:
                del cases_srv
            if structure is not None:
                del structure
            if project is not None:
                del project

    def delete_combinations_safely(
        self,
        refs: list[ExistingCombinationRef] | tuple[ExistingCombinationRef, ...],
    ) -> tuple[tuple[int, ...], tuple[str, ...]]:
        """Supprime uniquement les combinaisons dont ``Number`` et ``UniqueId`` correspondent."""
        if not refs:
            return (), ()
        project_info = self._project_manager.get_project_info()
        if not project_info.is_active:
            raise RobotCombinationError("Aucun projet Robot actif.")

        project = None
        structure = None
        cases_srv = None
        deleted: list[int] = []
        errors: list[str] = []
        try:
            try:
                app = self._connector.application
                project = app.Project
                structure = project.Structure
                cases_srv = structure.Cases
            except pythoncom.com_error as err:
                raise RobotCombinationComError(
                    f"Erreur COM d'accès à Cases pour suppression : {_format_com_error(err)}"
                ) from err

            for ref in sorted(refs, key=lambda r: r.number, reverse=True):
                if ref.case_type not in (I_CT_COMBINATION, I_CT_CODE_COMBINATION):
                    errors.append(
                        f"Suppression refusée : ID={ref.number} ({ref.name!r}) n'est pas une combinaison."
                    )
                    continue
                try:
                    if int(cases_srv.Exist(ref.number)) == 0:
                        continue
                    actual_uid = cases_srv.GetUniqueId(ref.number)
                    if isinstance(actual_uid, bool) or not isinstance(actual_uid, int) or actual_uid != ref.unique_id:
                        errors.append(
                            f"Suppression refusée pour ID={ref.number} ({ref.name!r}) : "
                            f"discordance UniqueId (attendu={ref.unique_id}, relu={actual_uid!r})."
                        )
                        continue
                    cases_srv.Delete(ref.number)
                    if int(cases_srv.Exist(ref.number)) != 0:
                        errors.append(
                            f"La combinaison ID={ref.number} ({ref.name!r}) existe encore après suppression."
                        )
                        continue
                    deleted.append(ref.number)
                except pythoncom.com_error as err:
                    errors.append(
                        f"Erreur COM lors de la suppression de ID={ref.number} ({ref.name!r}) : "
                        f"{_format_com_error(err)}"
                    )
            return tuple(deleted), tuple(errors)
        finally:
            if cases_srv is not None:
                del cases_srv
            if structure is not None:
                del structure
            if project is not None:
                del project
