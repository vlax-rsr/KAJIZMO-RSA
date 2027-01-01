"""Extracteur RobotOM (lecture seule) pour la Phase 1 du prédimensionnement des poteaux.

Convertit les objets COM Robot en objets métier purs ``ModeleStructurel``.
Ne modifie jamais le modèle Robot et ne ferme jamais Robot.
"""

from __future__ import annotations

from kajizmo_core.infrastructure.performance import timed_operation

import logging
from collections.abc import Callable

import pythoncom

from kajizmo_core.domain.models.poteaux import (
    Barre,
    Materiau,
    ModeleStructurel,
    Niveau,
    Noeud,
    Poteau,
    Section,
    Sollicitation,
)
from kajizmo_core.infrastructure.logging_config import get_logger, log_event
from kajizmo_core.infrastructure.robot.robot_connector import RobotConnector
from kajizmo_core.infrastructure.robot.robot_project_manager import (
    RobotProjectManager,
)

# Constantes vérifiées dans robotom.tlb (RobotOM 26.0)
I_LT_NODE_SUPPORT = 0
I_LT_BAR_SECTION = 3
I_LT_BAR_MATERIAL = 8
I_BSCDV_COL_H = 0
I_BSCDV_COL_B = 1
I_CT_COMBINATION = 1


I_GOT_CONTOUR = 2  # IRobotGeoObjectType.I_GOT_CONTOUR : géométrie de contour (panneau)
TOL_VOILE_APPUI = 0.05  # m


def _dist_point_segment_2d(
    px: float, py: float, ax: float, ay: float, bx: float, by: float
) -> float:
    dx, dy = bx - ax, by - ay
    denom = dx * dx + dy * dy
    if denom < 1e-12:
        return ((px - ax) ** 2 + (py - ay) ** 2) ** 0.5
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / denom))
    return ((px - (ax + t * dx)) ** 2 + (py - (ay + t * dy)) ** 2) ** 0.5


def _extraire_noeuds_voiles(structure, nodes_by_id: dict[int, Noeud]) -> set[int]:
    """Identifie les nœuds portés par un voile (panneau vertical) dans Robot."""
    noeuds_voiles: set[int] = set()
    voiles: list[tuple[float, float, float, float, float, float]] = []
    try:
        all_objs = structure.Objects.GetAll()
    except Exception:  # noqa: BLE001
        return noeuds_voiles

    try:
        for i in range(1, int(all_objs.Count) + 1):
            obj = all_objs.Get(i)
            try:
                geom = obj.Main.Geometry
                if int(geom.Type) != I_GOT_CONTOUR:
                    continue
                segs = geom.Segments
                pts: list[tuple[float, float, float]] = []
                for j in range(1, int(segs.Count) + 1):
                    p = segs.Get(j).P1
                    pts.append((float(p.X), float(p.Y), float(p.Z)))
                if len(pts) < 3:
                    continue
                zs = [p[2] for p in pts]
                z_min, z_max = min(zs), max(zs)
                # Panneau vertical (voile) uniquement — écarte les dalles horizontales
                if z_max - z_min <= 0.1:
                    continue
                # Cherche le couple de sommets les plus éloignés en plan (axe du voile)
                best = None
                best_d2 = -1.0
                for p1 in pts:
                    for p2 in pts:
                        d2 = (p2[0] - p1[0]) ** 2 + (p2[1] - p1[1]) ** 2
                        if d2 > best_d2:
                            best_d2 = d2
                            best = (p1[0], p1[1], p2[0], p2[1])
                if best is not None and best_d2 > 1e-6:
                    voiles.append((best[0], best[1], best[2], best[3], z_min, z_max))
            except Exception:  # noqa: BLE001
                continue
    finally:
        del all_objs

    if not voiles:
        return noeuds_voiles

    for nid, n in nodes_by_id.items():
        for ax, ay, bx, by, z_min, z_max in voiles:
            if z_min - TOL_VOILE_APPUI <= n.z <= z_max + TOL_VOILE_APPUI:
                if _dist_point_segment_2d(n.x, n.y, ax, ay, bx, by) <= TOL_VOILE_APPUI:
                    noeuds_voiles.add(nid)
                    break
    return noeuds_voiles


class RobotExtractionError(RuntimeError):
    """Erreur lors de l'extraction structurelle depuis Robot."""


class RobotStructureExtractor:
    """Extrait nœuds, barres, niveaux, poteaux et efforts normaux ELU en lecture seule."""

    def __init__(
        self,
        connector: RobotConnector,
        project_manager: RobotProjectManager | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self._connector = connector
        self._project_manager = (
            project_manager if project_manager is not None else RobotProjectManager(connector)
        )
        self._logger = logger or get_logger("structure_extractor")

    def is_model_calculated(self) -> bool:
        """Indique si des résultats de calcul sont disponibles dans Robot."""
        proj_info = self._project_manager.get_project_info()
        if not proj_info.is_active:
            raise RobotExtractionError("Aucun projet Robot actif.")
        try:
            results = self._connector.application.Project.Structure.Results
            available = int(results.Available) != 0
        except pythoncom.com_error as err:
            raise RobotExtractionError(
                f"Erreur COM lors de la vérification des résultats : {err}"
            ) from err
        finally:
            if "results" in locals():
                del results
        return available

    @timed_operation("ROBOT", "CALCULATE_MODEL")
    def calculate_model(self) -> bool:
        """Lance le calcul dans Robot via CalcEngine.Calculate() et vérifie les résultats."""
        proj_info = self._project_manager.get_project_info()
        if not proj_info.is_active:
            raise RobotExtractionError("Aucun projet Robot actif.")
        log_event(
            self._logger,
            logging.INFO,
            f"Lancement du calcul Robot pour {proj_info.file_name!r}",
            mission="POTEAUX_P1",
            step="CALC_START",
        )
        try:
            calc_engine = self._connector.application.Project.CalcEngine
            calc_engine.Calculate()
        except pythoncom.com_error as err:
            raise RobotExtractionError(f"Erreur COM lors du calcul Robot : {err}") from err
        finally:
            if "calc_engine" in locals():
                del calc_engine

        ok = self.is_model_calculated()
        log_event(
            self._logger,
            logging.INFO if ok else logging.WARNING,
            f"Calcul Robot terminé (résultats disponibles={ok})",
            mission="POTEAUX_P1",
            step="CALC_DONE",
        )
        return ok

    @timed_operation("ROBOT", "EXTRACT_MODEL")
    def extract_model(
        self,
        progress_callback: Callable[[int, str], None] | None = None,
        *,
        include_forces: bool = True,
    ) -> ModeleStructurel:
        """Extrait l'instantané structurel complet du projet Robot actif."""
        proj_info = self._project_manager.get_project_info()
        if not proj_info.is_active:
            raise RobotExtractionError("Aucun projet Robot actif.")

        def _report(percent: int, message: str) -> None:
            if progress_callback is not None:
                progress_callback(max(0, min(100, int(percent))), message)

        _report(0, "Connexion à la structure Robot…")
        log_event(
            self._logger,
            logging.INFO,
            f"Extraction structurelle du projet {proj_info.file_name!r}",
            mission="POTEAUX_P1",
            step="EXTRACT_START",
        )

        try:
            structure = self._connector.application.Project.Structure
            nodes_srv = structure.Nodes
            bars_srv = structure.Bars
            labels_srv = structure.Labels
            cases_srv = structure.Cases
            storeys_srv = structure.Storeys
            forces_srv = structure.Results.Bars.Forces
        except pythoncom.com_error as err:
            raise RobotExtractionError(f"Erreur COM d'accès à la structure : {err}") from err

        try:
            # 1. Nœuds + appuis nodaux
            all_nodes = nodes_srv.GetAll()
            nodes_by_id: dict[int, Noeud] = {}
            noeuds_appuyes: set[int] = set()
            _report(5, f"Lecture des nœuds ({all_nodes.Count})…")
            for i in range(1, all_nodes.Count + 1):
                n = all_nodes.Get(i)
                nid = int(n.Number)
                nodes_by_id[nid] = Noeud(id=nid, x=float(n.X), y=float(n.Y), z=float(n.Z))
                try:
                    if int(n.HasLabel(I_LT_NODE_SUPPORT)) != 0:
                        noeuds_appuyes.add(nid)
                except Exception:  # noqa: BLE001
                    pass

            # 2. Niveaux
            niveaux: list[Niveau] = []
            _report(10, "Lecture des niveaux…")
            for i in range(1, storeys_srv.Count + 1):
                st = storeys_srv.Get(i)
                niveaux.append(
                    Niveau(
                        nom=str(st.Name),
                        niveau_base_m=float(st.Level),
                        hauteur_m=float(st.Height),
                    )
                )

            # 3. Combinaisons ELU (Type == 1 et CombinationType == 0)
            combinaisons_elu: list[tuple[int, str]] = []
            _report(15, "Lecture des combinaisons ELU…")
            all_cases = cases_srv.GetAll()
            for i in range(1, all_cases.Count + 1):
                cs = all_cases.Get(i)
                if int(cs.Type) == I_CT_COMBINATION:
                    comb_type = getattr(cs, "CombinationType", None)
                    name = str(cs.Name)
                    if comb_type == 0 or (comb_type is None and "ELU" in name.upper()):
                        combinaisons_elu.append((int(cs.Number), name))

            # 4. Barres & poteaux (avec cache sections / matériaux)
            section_cache: dict[str, Section] = {}
            material_cache: dict[str, Materiau] = {}
            barres: list[Barre] = []
            poteaux: list[Poteau] = []

            all_bars = bars_srv.GetAll()
            total_bars = int(all_bars.Count)
            for i in range(1, total_bars + 1):
                b = all_bars.Get(i)
                bid = int(b.Number)
                n1 = nodes_by_id[int(b.StartNode)]
                n2 = nodes_by_id[int(b.EndNode)]

                sec_name = str(b.GetLabelName(I_LT_BAR_SECTION))
                if sec_name not in section_cache:
                    section_cache[sec_name] = self._read_section(labels_srv, sec_name)

                mat_name = str(b.GetLabelName(I_LT_BAR_MATERIAL))
                if mat_name not in material_cache:
                    material_cache[mat_name] = self._read_material(labels_srv, mat_name)

                barre = Barre(
                    id=bid,
                    noeud_debut=n1,
                    noeud_fin=n2,
                    longueur_m=float(b.Length),
                    section=section_cache[sec_name],
                    materiau=material_cache[mat_name],
                )
                barres.append(barre)

                if barre.est_verticale:
                    niv_nom = self._assign_level_name(barre, niveaux)
                    soll = (
                        self._read_max_elu_axial(forces_srv, bid, combinaisons_elu)
                        if include_forces
                        else None
                    )
                    poteaux.append(Poteau(barre=barre, niveau_nom=niv_nom, sollicitation_elu=soll))

                pct = 15 + int((i / max(1, total_bars)) * 83)
                _report(pct, f"Analyse des barres : {i}/{total_bars}")
            _report(98, "Détection des appuis sur voiles…")
            noeuds_voiles = _extraire_noeuds_voiles(structure, nodes_by_id)
            _report(100, f"Extraction terminée : {len(barres)} barre(s)")
        finally:
            del forces_srv, storeys_srv, cases_srv, labels_srv, bars_srv, nodes_srv, structure

        log_event(
            self._logger,
            logging.INFO,
            f"Extraction terminée : {len(nodes_by_id)} nœuds, {len(barres)} barres, "
            f"{len(poteaux)} poteaux, {len(noeuds_voiles)} nœuds sur voiles, "
            f"{len(niveaux)} niveaux, {len(combinaisons_elu)} comb. ELU",
            mission="POTEAUX_P1",
            step="EXTRACT_DONE",
        )
        return ModeleStructurel(
            nom_projet=proj_info.file_name,
            noeuds=tuple(nodes_by_id.values()),
            barres=tuple(barres),
            niveaux=tuple(niveaux),
            poteaux=tuple(poteaux),
            combinaisons_elu=tuple(combinaisons_elu),
            noeuds_appuyes=frozenset(noeuds_appuyes),
            noeuds_voiles=frozenset(noeuds_voiles),
        )

    def _read_section(self, labels_srv, sec_name: str) -> Section:
        try:
            sec_lbl = labels_srv.Get(I_LT_BAR_SECTION, sec_name)
            conc = sec_lbl.Data.Concrete
            h_m = float(conc.GetValue(I_BSCDV_COL_H))
            b_m = float(conc.GetValue(I_BSCDV_COL_B))
            return Section(nom=sec_name, largeur_cm=b_m * 100.0, hauteur_cm=h_m * 100.0)
        except Exception:  # noqa: BLE001
            return Section(nom=sec_name, largeur_cm=0.0, hauteur_cm=0.0)

    def _read_material(self, labels_srv, mat_name: str) -> Materiau:
        try:
            mat_lbl = labels_srv.Get(I_LT_BAR_MATERIAL, mat_name)
            re_pa = float(mat_lbl.Data.RE)
            fc28_mpa = re_pa / 1e6 if re_pa > 0 else None
            return Materiau(nom=mat_name, fc28_mpa=fc28_mpa)
        except Exception:  # noqa: BLE001
            return Materiau(nom=mat_name, fc28_mpa=None)

    def _assign_level_name(self, barre: Barre, niveaux: list[Niveau]) -> str:
        z_mid = 0.5 * (barre.noeud_debut.z + barre.noeud_fin.z)
        for niv in niveaux:
            if niv.niveau_base_m - 0.05 <= z_mid <= niv.niveau_haut_m + 0.05:
                return niv.nom
        z_base = min(barre.noeud_debut.z, barre.noeud_fin.z)
        return f"Niveau z={z_base:.2f} m"

    def _read_max_elu_axial(
        self,
        forces_srv,
        bar_id: int,
        combinaisons_elu: list[tuple[int, str]],
    ) -> Sollicitation | None:
        best: Sollicitation | None = None
        for comb_id, comb_name in combinaisons_elu:
            for pos in (0.0, 0.5, 1.0):
                try:
                    fx_n = float(forces_srv.Value(bar_id, comb_id, pos).FX)
                except Exception:  # noqa: BLE001
                    continue
                n_kn = fx_n / 1000.0
                if best is None or n_kn > best.n_u_kn:
                    best = Sollicitation(
                        combinaison_id=comb_id,
                        combinaison_nom=comb_name,
                        n_u_kn=n_kn,
                        position_relative=pos,
                    )
        return best
