"""Détection et suppression sécurisée des nœuds isolés dans Robot Structural Analysis."""

from __future__ import annotations

from kajizmo_core.infrastructure.performance import timed_operation

import logging
from dataclasses import dataclass

from kajizmo_core.infrastructure.logging_config import get_logger, log_event

I_LT_NODE_SUPPORT = 0
I_GOT_CONTOUR = 2
TOL_PANEL = 0.05  # m


@dataclass(frozen=True)
class NoeudIsole:
    """Nœud non rattaché à une barre ni à un panneau (voile/dalle)."""

    id: int
    x: float
    y: float
    z: float
    a_appui: bool
    raison: str = "Aucune barre / aucun panneau"


@dataclass(frozen=True)
class RapportNoeudsIsoles:
    """Résultat d'une analyse de nœuds isolés."""

    total_noeuds: int
    total_barres: int
    total_panneaux: int
    noeuds_isoles: tuple[NoeudIsole, ...]


def _dist_point_segment_2d(
    px: float, py: float, ax: float, ay: float, bx: float, by: float
) -> float:
    dx, dy = bx - ax, by - ay
    denom = dx * dx + dy * dy
    if denom < 1e-12:
        return ((px - ax) ** 2 + (py - ay) ** 2) ** 0.5
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / denom))
    return ((px - (ax + t * dx)) ** 2 + (py - (ay + t * dy)) ** 2) ** 0.5


def _panneaux_boites(structure) -> list[tuple[float, float, float, float, float, float, bool, list[tuple[float, float]]]]:
    """Retourne les panneaux (xmin, xmax, ymin, ymax, zmin, zmax, est_vertical, poly_xy)."""
    panneaux = []
    try:
        all_objs = structure.Objects.GetAll()
    except Exception:  # noqa: BLE001
        return panneaux

    try:
        for i in range(1, int(all_objs.Count) + 1):
            obj = all_objs.Get(i)
            try:
                geom = obj.Main.Geometry
                if int(geom.Type) != I_GOT_CONTOUR:
                    continue
                segs = geom.Segments
                pts = [
                    (float(segs.Get(j).P1.X), float(segs.Get(j).P1.Y), float(segs.Get(j).P1.Z))
                    for j in range(1, int(segs.Count) + 1)
                ]
                if len(pts) < 3:
                    continue
                xs = [p[0] for p in pts]
                ys = [p[1] for p in pts]
                zs = [p[2] for p in pts]
                est_vertical = (max(zs) - min(zs)) > 0.1
                poly_xy = [(p[0], p[1]) for p in pts]
                panneaux.append(
                    (min(xs), max(xs), min(ys), max(ys), min(zs), max(zs), est_vertical, poly_xy)
                )
            except Exception:  # noqa: BLE001
                continue
    finally:
        del all_objs
    return panneaux


def _noeud_sur_panneau(
    x: float,
    y: float,
    z: float,
    panneaux: list[tuple[float, float, float, float, float, float, bool, list[tuple[float, float]]]],
    tol: float = TOL_PANEL,
) -> bool:
    for xmin, xmax, ymin, ymax, zmin, zmax, est_vertical, poly_xy in panneaux:
        if not (zmin - tol <= z <= zmax + tol):
            continue
        if not (xmin - tol <= x <= xmax + tol and ymin - tol <= y <= ymax + tol):
            continue
        if not est_vertical:
            # Dalle horizontale : boîte englobante XY suffisante pour ne pas supprimer à tort
            return True
        # Panneau vertical : vérifie la proximité au contour projeté en plan
        n = len(poly_xy)
        for i in range(n):
            ax, ay = poly_xy[i]
            bx, by = poly_xy[(i + 1) % n]
            if _dist_point_segment_2d(x, y, ax, ay, bx, by) <= tol:
                return True
    return False


@timed_operation("VERIFICATION", "ANALYSER_NOEUDS_ISOLES")
def analyser_noeuds_isoles(structure) -> RapportNoeudsIsoles:
    """Inspecte en lecture seule la structure Robot et liste les nœuds isolés."""
    nodes_col = structure.Nodes.GetAll()
    bars_col = structure.Bars.GetAll()
    try:
        total_noeuds = int(nodes_col.Count)
        total_barres = int(bars_col.Count)

        noeuds: dict[int, tuple[float, float, float, bool]] = {}
        for i in range(1, total_noeuds + 1):
            n = nodes_col.Get(i)
            nid = int(n.Number)
            try:
                a_appui = int(n.HasLabel(I_LT_NODE_SUPPORT)) != 0
            except Exception:  # noqa: BLE001
                a_appui = False
            noeuds[nid] = (float(n.X), float(n.Y), float(n.Z), a_appui)

        noeuds_barres: set[int] = set()
        for i in range(1, total_barres + 1):
            b = bars_col.Get(i)
            noeuds_barres.add(int(b.StartNode))
            noeuds_barres.add(int(b.EndNode))
    finally:
        del nodes_col, bars_col

    panneaux = _panneaux_boites(structure)
    isoles: list[NoeudIsole] = []
    for nid, (x, y, z, a_appui) in sorted(noeuds.items()):
        if nid in noeuds_barres:
            continue
        if _noeud_sur_panneau(x, y, z, panneaux):
            continue
        isoles.append(NoeudIsole(id=nid, x=x, y=y, z=z, a_appui=a_appui))

    return RapportNoeudsIsoles(
        total_noeuds=total_noeuds,
        total_barres=total_barres,
        total_panneaux=len(panneaux),
        noeuds_isoles=tuple(isoles),
    )


@timed_operation("VERIFICATION", "SUPPRIMER_NOEUDS")
def supprimer_noeuds(structure, node_ids: list[int]) -> tuple[int, list[str]]:
    """Supprime les nœuds demandés dans Robot et retourne (nb_supprimes, erreurs)."""
    logger = get_logger("verification_modele")
    nodes_srv = structure.Nodes
    supprimes = 0
    erreurs: list[str] = []
    try:
        for nid in node_ids:
            try:
                nodes_srv.Delete(int(nid))
                supprimes += 1
            except Exception as err:  # noqa: BLE001
                erreurs.append(f"Nœud {nid} : {err}")
    finally:
        del nodes_srv

    log_event(
        logger,
        logging.INFO if not erreurs else logging.WARNING,
        f"Suppression nœuds isolés : {supprimes} supprimé(s), {len(erreurs)} erreur(s)",
        mission="VERIF",
        step="DELETE_NODES",
    )
    return supprimes, erreurs
