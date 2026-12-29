"""Modèle métier représentant les normes actives d'un projet Robot."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RobotNormInfo:
    """Normes de combinaison et de béton armé lues dans Robot, indépendantes de RobotOM.

    Les deux types de normes sont volontairement séparés car Robot les stocke
    dans des entrées distinctes de ``IRobotCodeType`` :
    - ``I_CT_CODE_COMBINATIONS`` (9) : code de combinaison des actions.
    - ``I_CT_RC_REAL_REINF`` (3) : norme béton armé — ferraillage réel.
    - ``I_CT_RC_THEORETICAL_REINF`` (4) : norme béton armé — ferraillage théorique.
    """

    is_available: bool
    combination_code_raw: str | None
    combination_code_number: int | None
    combination_norm_name: str | None
    is_recognized: bool
    rc_real_reinf_code_raw: str | None = None
    rc_real_reinf_code_number: int | None = None
    rc_theoretical_reinf_code_raw: str | None = None
    rc_theoretical_reinf_code_number: int | None = None
