"""Règles pures de prédimensionnement des poteaux en compression centrée (BAEL 91).

Aucune dépendance à RobotOM ni à PySide6.
Hypothèses retenues :
- Section rectangulaire (``a × b`` en cm, multiples de 5 cm).
- Effort normal seul ``N_u`` (ELU, en kN).
- Longueur de flambement ``L_f = 1.0 × L``.
- Élancement limité à ``lambda <= 50``.
- Deux sections calculées :
  1. ``B_elancement`` : liée à ``lambda <= 50`` (``a_min = L_f * sqrt(12) / 50``).
  2. ``B_compression`` : liée à ``N_u`` et ``f_c28`` (BAEL 91 compression centrée).
- Section minimale retenue : ``B_min = max(B_elancement, B_compression)``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from kajizmo_core.domain.models.poteaux import est_multiple_de_5

DEFAULT_COEFF_FLAMBEMENT = 1.0
DEFAULT_ELANCEMENT_MAX = 50.0
DEFAULT_GAMMA_B = 1.5
DEFAULT_THETA = 1.0
ENROBAGE_FORFAIT_CM = 2.0  # Br = (a - 2 cm)(b - 2 cm)
DIMENSION_MIN_CM = 15.0


@dataclass(frozen=True)
class ResultatPredimPoteau:
    """Résultat détaillé du prédimensionnement d'un poteau."""

    poteau_id: int
    longueur_m: float
    longueur_flambement_m: float
    n_u_kn: float
    fc28_mpa: float
    elancement_cible: float
    alpha: float
    a_min_elancement_cm: float
    section_elancement_cm2: float
    section_reduite_nu_cm2: float
    section_compression_cm2: float
    section_min_cm2: float
    critere_dimensionnant: str  # "elancement" ou "compression"
    dimension_a_indicative_cm: float
    dimension_b_indicative_cm: float


@dataclass(frozen=True)
class ResultatValidationSection:
    """Contrôle d'une section rectangulaire saisie par l'utilisateur (Phase 3)."""

    largeur_cm: float
    hauteur_cm: float
    aire_choisie_cm2: float
    aire_min_cm2: float
    valide: bool
    message: str


def calculer_alpha_bael(elancement: float) -> float:
    """Coefficient réducteur ``alpha`` BAEL 91 en fonction de l'élancement ``lambda``."""
    if elancement <= 50.0:
        return 0.85 / (1.0 + 0.2 * (elancement / 35.0) ** 2)
    return 0.85 * ((50.0 / elancement) ** 2) * 0.6


def arrondir_sup_multiple_5(valeur_cm: float) -> float:
    """Arrondit une dimension en cm au multiple de 5 supérieur."""
    return float(math.ceil(valeur_cm / 5.0) * 5)


def calculer_predim_poteau(
    *,
    poteau_id: int,
    longueur_m: float,
    n_u_kn: float,
    fc28_mpa: float,
    coeff_flambement: float = DEFAULT_COEFF_FLAMBEMENT,
    elancement_max: float = DEFAULT_ELANCEMENT_MAX,
    gamma_b: float = DEFAULT_GAMMA_B,
    theta: float = DEFAULT_THETA,
) -> ResultatPredimPoteau:
    """Calcule les deux sections minimales BAEL 91 et retient le maximum."""
    if longueur_m <= 0.0:
        raise ValueError(f"Longueur invalide pour le poteau {poteau_id} : {longueur_m}")
    if fc28_mpa <= 0.0:
        raise ValueError(f"fc28 invalide pour le poteau {poteau_id} : {fc28_mpa}")
    if n_u_kn < 0.0:
        # En traction accidentelle ou inversion de signe, on prend la valeur absolue pour ne pas masquer.
        raise ValueError(
            f"Effort normal N_u négatif (traction) pour le poteau {poteau_id} : {n_u_kn:.2f} kN."
        )
    if elancement_max <= 0.0 or elancement_max > 50.0:
        raise ValueError(f"Élancement limite doit être dans ]0, 50] : {elancement_max}")

    lf_m = coeff_flambement * longueur_m

    # 1. Section liée à l'élancement (section rectangulaire : lambda = Lf * sqrt(12) / a)
    a_min_elancement_m = lf_m * math.sqrt(12.0) / elancement_max
    a_min_elancement_cm = a_min_elancement_m * 100.0
    section_elancement_cm2 = a_min_elancement_cm ** 2

    # 2. Section liée à la compression centrée (N_u et f_c28)
    alpha = calculer_alpha_bael(elancement_max)
    fbu_mpa = 0.85 * fc28_mpa / (theta * gamma_b)  # MPa = N/mm²
    # N_u en N = n_u_kn * 1000 ; Br (mm²) = N_u / (alpha * (fbu / 0.9))
    br_mm2 = (n_u_kn * 1000.0) / (alpha * (fbu_mpa / 0.9)) if n_u_kn > 0.0 else 0.0
    section_reduite_nu_cm2 = br_mm2 / 100.0
    cote_br_cm = math.sqrt(section_reduite_nu_cm2)
    cote_brut_nu_cm = cote_br_cm + ENROBAGE_FORFAIT_CM
    section_compression_cm2 = cote_brut_nu_cm ** 2

    if section_compression_cm2 >= section_elancement_cm2:
        section_min_cm2 = section_compression_cm2
        critere = "compression"
        cote_ind = arrondir_sup_multiple_5(cote_brut_nu_cm)
    else:
        section_min_cm2 = section_elancement_cm2
        critere = "elancement"
        cote_ind = arrondir_sup_multiple_5(a_min_elancement_cm)

    return ResultatPredimPoteau(
        poteau_id=poteau_id,
        longueur_m=longueur_m,
        longueur_flambement_m=lf_m,
        n_u_kn=n_u_kn,
        fc28_mpa=fc28_mpa,
        elancement_cible=elancement_max,
        alpha=alpha,
        a_min_elancement_cm=a_min_elancement_cm,
        section_elancement_cm2=section_elancement_cm2,
        section_reduite_nu_cm2=section_reduite_nu_cm2,
        section_compression_cm2=section_compression_cm2,
        section_min_cm2=section_min_cm2,
        critere_dimensionnant=critere,
        dimension_a_indicative_cm=cote_ind,
        dimension_b_indicative_cm=cote_ind,
    )


def valider_section_utilisateur(
    largeur_cm: float,
    hauteur_cm: float,
    aire_min_cm2: float,
) -> ResultatValidationSection:
    """Valide une section rectangulaire saisie en cm (multiples de 5 et aire >= aire_min)."""
    if not est_multiple_de_5(largeur_cm) or not est_multiple_de_5(hauteur_cm):
        return ResultatValidationSection(
            largeur_cm=largeur_cm,
            hauteur_cm=hauteur_cm,
            aire_choisie_cm2=0.0,
            aire_min_cm2=aire_min_cm2,
            valide=False,
            message="Les dimensions doivent être strictement positives et multiples de 5 cm.",
        )

    if largeur_cm < DIMENSION_MIN_CM or hauteur_cm < DIMENSION_MIN_CM:
        return ResultatValidationSection(
            largeur_cm=float(largeur_cm),
            hauteur_cm=float(hauteur_cm),
            aire_choisie_cm2=float(largeur_cm) * float(hauteur_cm),
            aire_min_cm2=aire_min_cm2,
            valide=False,
            message=f"Chaque dimension doit être >= {DIMENSION_MIN_CM:.0f} cm.",
        )

    aire_choisie = float(largeur_cm) * float(hauteur_cm)
    if aire_choisie + 1e-6 < aire_min_cm2:
        return ResultatValidationSection(
            largeur_cm=float(largeur_cm),
            hauteur_cm=float(hauteur_cm),
            aire_choisie_cm2=aire_choisie,
            aire_min_cm2=aire_min_cm2,
            valide=False,
            message=(
                f"Section insuffisante : {aire_choisie:.1f} cm² < "
                f"{aire_min_cm2:.1f} cm² requis."
            ),
        )

    return ResultatValidationSection(
        largeur_cm=float(largeur_cm),
        hauteur_cm=float(hauteur_cm),
        aire_choisie_cm2=aire_choisie,
        aire_min_cm2=aire_min_cm2,
        valide=True,
        message=f"Section valide ({aire_choisie:.1f} cm² >= {aire_min_cm2:.1f} cm²).",
    )
