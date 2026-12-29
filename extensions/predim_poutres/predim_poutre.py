"""Règles pures de prédimensionnement analytique des poutres (sans RobotOM ni PySide6).

Approche topologique analytique basée sur les nœuds partagés dans Robot :
- Un nœud est « lié » (appuyé) dès qu'il porte un appui nodal ou un élément
  hors de la file colinéaire analysée : aucune tolérance géométrique, aucune
  qualification de la nature de l'appui (poteau, poutre, voile, etc.).
- Regroupement des barres horizontales colinéaires bout à bout en files continues.
- Classification exacte :
  - Porte-à-faux : 1 nœud appuyé, 1 nœud libre -> L / 10
  - Isostatique : 1 travée entre 2 nœuds appuyés -> L / 15
  - Continue : >= 2 travées colinéaires -> L_max / 20
  - Continue avec porte-à-faux : max(L_paf / 10, L_simple_max / 20)
- Hauteur minimale >= 20 cm, multiple de 5 cm, jusqu'à 150 cm (1.50 m).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from kajizmo_core.domain.models.poteaux import (
    Barre,
    ModeleStructurel,
    Section,
    est_multiple_de_5,
)
from kajizmo_core.domain.models.poutres import (
    FilePoutre,
    Poutre,
    TraveePoutre,
)

RATIO_PORTE_A_FAUX = 1.0 / 10.0
RATIO_ISOSTATIQUE = 1.0 / 15.0
RATIO_CONTINUE = 1.0 / 20.0

POUTRE_B_MIN_CM = 15.0
POUTRE_H_MIN_CM = 20.0
POUTRE_H_MAX_CM = 150.0


@dataclass(frozen=True)
class ResultatValidationPoutre:
    """Résultat du contrôle de section poutre saisie par l'utilisateur."""

    largeur_cm: float
    hauteur_cm: float
    h_min_cm: float
    valide: bool
    message: str


def _arrondir_sup_multiple_5(valeur_cm: float) -> float:
    return float(math.ceil((valeur_cm - 1e-6) / 5.0) * 5)


def _direction_xy(barre: Barre) -> tuple[float, float]:
    dx = barre.noeud_fin.x - barre.noeud_debut.x
    dy = barre.noeud_fin.y - barre.noeud_debut.y
    norm = math.hypot(dx, dy)
    if norm < 1e-9:
        return 1.0, 0.0
    return dx / norm, dy / norm


def _sont_colineaires(b1: Barre, b2: Barre, cos_min: float = 0.99) -> bool:
    ux1, uy1 = _direction_xy(b1)
    ux2, uy2 = _direction_xy(b2)
    return abs(ux1 * ux2 + uy1 * uy2) >= cos_min


def _assigner_niveau_poutre(barre: Barre, modele: ModeleStructurel) -> str:
    z_poutre = 0.5 * (barre.noeud_debut.z + barre.noeud_fin.z)
    for niv in modele.niveaux:
        if niv.niveau_base_m - 0.05 <= z_poutre <= niv.niveau_haut_m + 0.05:
            return niv.nom
    return f"Niveau z={z_poutre:.2f} m"


def analyser_files_poutres(modele: ModeleStructurel) -> tuple[FilePoutre, ...]:
    """Regroupe les poutres horizontales en files continues et calcule ``h_min``."""
    barres_horiz = [b for b in modele.barres if b.est_horizontale]
    if not barres_horiz:
        return ()

    # Index topologique : pour chaque nœud, les identifiants de toutes les barres
    # qui y aboutissent (horizontales, verticales ou inclinées).
    barres_par_noeud: dict[int, set[int]] = {}
    for b in modele.barres:
        barres_par_noeud.setdefault(b.noeud_debut.id, set()).add(b.id)
        barres_par_noeud.setdefault(b.noeud_fin.id, set()).add(b.id)

    # Index des barres horizontales par nœud pour détecter la colinéarité
    horiz_by_node: dict[int, list[Barre]] = {}
    for b in barres_horiz:
        horiz_by_node.setdefault(b.noeud_debut.id, []).append(b)
        horiz_by_node.setdefault(b.noeud_fin.id, []).append(b)

    horiz_by_id = {b.id: b for b in barres_horiz}
    visited: set[int] = set()
    files: list[FilePoutre] = []

    for start_bar in sorted(barres_horiz, key=lambda b: b.id):
        if start_bar.id in visited:
            continue

        # 1. Composante connexe colinéaire (même direction et bout à bout)
        file_bar_ids: set[int] = {start_bar.id}
        queue = [start_bar]
        visited.add(start_bar.id)
        while queue:
            cur = queue.pop()
            for nid in (cur.noeud_debut.id, cur.noeud_fin.id):
                for nb in horiz_by_node.get(nid, ()):
                    if nb.id not in visited and _sont_colineaires(cur, nb):
                        visited.add(nb.id)
                        file_bar_ids.add(nb.id)
                        queue.append(nb)

        file_bars = [horiz_by_id[bid] for bid in file_bar_ids]

        # 2. Ordonner les nœuds de la file d'un bout à l'autre
        adj: dict[int, list[Barre]] = {}
        for b in file_bars:
            adj.setdefault(b.noeud_debut.id, []).append(b)
            adj.setdefault(b.noeud_fin.id, []).append(b)

        endpoints = [nid for nid, bs in adj.items() if len(bs) == 1]
        start_nid = min(endpoints) if endpoints else min(adj.keys())

        ordered_bars: list[Barre] = []
        ordered_nodes: list[int] = [start_nid]
        used_bars: set[int] = set()
        cur_nid = start_nid
        while len(used_bars) < len(file_bars):
            nxt_bar = next((b for b in adj.get(cur_nid, ()) if b.id not in used_bars), None)
            if nxt_bar is None:
                break
            used_bars.add(nxt_bar.id)
            ordered_bars.append(nxt_bar)
            cur_nid = nxt_bar.noeud_fin.id if nxt_bar.noeud_debut.id == cur_nid else nxt_bar.noeud_debut.id
            ordered_nodes.append(cur_nid)

        if not ordered_bars:
            ordered_bars = sorted(file_bars, key=lambda b: b.id)

        # 3. Un nœud est « lié » (appuyé) s'il porte un appui nodal, un voile
        #    (panneau vertical), ou au moins une barre hors de cette file.
        def _est_noeud_lie(nid: int) -> bool:
            if nid in modele.noeuds_appuyes or nid in modele.noeuds_voiles:
                return True
            return bool(barres_par_noeud.get(nid, set()) - file_bar_ids)

        # 4. Découper en travées entre nœuds appuyés (fusionne les nœuds intermédiaires libres)
        travees: list[TraveePoutre] = []
        seg_bars: list[int] = []
        seg_len = 0.0
        seg_start_nid = ordered_nodes[0]

        for idx, bar in enumerate(ordered_bars):
            seg_bars.append(bar.id)
            seg_len += bar.longueur_m
            end_nid = ordered_nodes[idx + 1] if idx + 1 < len(ordered_nodes) else bar.noeud_fin.id

            is_last = idx == len(ordered_bars) - 1
            if _est_noeud_lie(end_nid) or is_last:
                start_sup = _est_noeud_lie(seg_start_nid)
                end_sup = _est_noeud_lie(end_nid)
                est_paf = (start_sup != end_sup)
                travees.append(
                    TraveePoutre(
                        debut_node_id=seg_start_nid,
                        fin_node_id=end_nid,
                        longueur_m=seg_len,
                        bar_ids=tuple(seg_bars),
                        est_porte_a_faux=est_paf,
                    )
                )
                seg_bars = []
                seg_len = 0.0
                seg_start_nid = end_nid

        # 5. Classification et calcul h_min selon le modèle de script.py
        nb_paf = sum(1 for t in travees if t.est_porte_a_faux)
        nb_simple = sum(1 for t in travees if not t.est_porte_a_faux)

        if nb_paf > 0 and nb_simple == 0:
            typologie = "Porte-à-faux"
            h_req_cm = max(t.longueur_m * 100.0 * RATIO_PORTE_A_FAUX for t in travees)
            critere = "Porte-à-faux (L/10)"
        elif nb_paf == 0 and nb_simple == 1:
            typologie = "Isostatique"
            h_req_cm = travees[0].longueur_m * 100.0 * RATIO_ISOSTATIQUE
            critere = "Isostatique (L/15)"
        elif nb_paf == 0:
            typologie = "Continue"
            h_req_cm = max(t.longueur_m * 100.0 * RATIO_CONTINUE for t in travees)
            critere = "Continue (L_max/20)"
        else:
            typologie = "Continue avec porte-à-faux"
            max_paf = max(t.longueur_m * 100.0 * RATIO_PORTE_A_FAUX for t in travees if t.est_porte_a_faux)
            max_smp = max(t.longueur_m * 100.0 * RATIO_CONTINUE for t in travees if not t.est_porte_a_faux)
            h_req_cm = max(max_paf, max_smp)
            critere = "Continue + console (max L_paf/10, L_max/20)"

        h_min_cm = max(POUTRE_H_MIN_CM, h_req_cm)
        h_ind = min(POUTRE_H_MAX_CM, _arrondir_sup_multiple_5(h_min_cm))

        rep_bar = ordered_bars[0]
        sec_act = rep_bar.section
        b_act = sec_act.largeur_cm if sec_act.largeur_cm > 0 else 20.0
        b_ind = _arrondir_sup_multiple_5(b_act) if b_act >= 20.0 else b_act
        b_ind = max(POUTRE_B_MIN_CM, b_ind)

        niv_nom = _assigner_niveau_poutre(rep_bar, modele)
        poutres_tuple = tuple(Poutre(barre=b, niveau_nom=niv_nom) for b in ordered_bars)
        id_file = f"B{rep_bar.id}" if len(ordered_bars) == 1 else f"F{rep_bar.id} ({len(ordered_bars)})"

        files.append(
            FilePoutre(
                id_file=id_file,
                niveau_nom=niv_nom,
                poutres=poutres_tuple,
                travees=tuple(travees),
                typologie=typologie,
                critere=critere,
                section_actuelle=sec_act if sec_act.largeur_cm > 0 else Section(sec_act.nom, b_act, h_ind),
                h_min_cm=h_min_cm,
                b_indicative_cm=b_ind,
                h_indicative_cm=h_ind,
            )
        )

    return tuple(files)


def valider_section_poutre(
    largeur_cm: float,
    hauteur_cm: float,
    h_min_cm: float,
) -> ResultatValidationPoutre:
    """Valide une section poutre saisie (multiples de 5, b>=15, h>=20, h<=150, h>=h_min)."""
    if not est_multiple_de_5(largeur_cm) or not est_multiple_de_5(hauteur_cm):
        return ResultatValidationPoutre(
            largeur_cm=largeur_cm,
            hauteur_cm=hauteur_cm,
            h_min_cm=h_min_cm,
            valide=False,
            message="Les dimensions doivent être strictement positives et multiples de 5 cm.",
        )
    if largeur_cm < POUTRE_B_MIN_CM:
        return ResultatValidationPoutre(
            largeur_cm=float(largeur_cm),
            hauteur_cm=float(hauteur_cm),
            h_min_cm=h_min_cm,
            valide=False,
            message=f"La largeur b doit être >= {POUTRE_B_MIN_CM:.0f} cm.",
        )
    if hauteur_cm < POUTRE_H_MIN_CM or hauteur_cm > POUTRE_H_MAX_CM:
        return ResultatValidationPoutre(
            largeur_cm=float(largeur_cm),
            hauteur_cm=float(hauteur_cm),
            h_min_cm=h_min_cm,
            valide=False,
            message=f"La hauteur h doit être comprise entre {POUTRE_H_MIN_CM:.0f} et {POUTRE_H_MAX_CM:.0f} cm.",
        )
    if hauteur_cm + 1e-6 < h_min_cm:
        return ResultatValidationPoutre(
            largeur_cm=float(largeur_cm),
            hauteur_cm=float(hauteur_cm),
            h_min_cm=h_min_cm,
            valide=False,
            message=f"Hauteur insuffisante : {hauteur_cm:.0f} cm < {h_min_cm:.1f} cm requis.",
        )
    return ResultatValidationPoutre(
        largeur_cm=float(largeur_cm),
        hauteur_cm=float(hauteur_cm),
        h_min_cm=h_min_cm,
        valide=True,
        message=f"Section valide ({largeur_cm:.0f}×{hauteur_cm:.0f} cm, h >= {h_min_cm:.1f} cm).",
    )
