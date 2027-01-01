"""Contrôle des nœuds et des bords inférieurs des voiles à la cote de base."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from checker import I_GOT_CONTOUR, I_LT_NODE_SUPPORT
from kajizmo_core.infrastructure.logging_config import get_logger, log_event
from kajizmo_core.infrastructure.performance import timed_operation

APPUI_DEFAUT = "Base"  # même réglage que l'implantation : UX, UY, UZ bloqués, rotations libres
TOL_Z = 0.02  # m
NOEUD = "Nœud"
VOILE = "Voile"


@dataclass(frozen=True)
class ElementBase:
    """Un nœud de base ou un bord inférieur de voile."""

    type: str
    numero: int  # numéro de nœud ou d'objet
    bord: int  # 0 pour un nœud
    x: float
    y: float
    z: float
    appui: str  # "" = aucun appui
    lisible: bool = True

    @property
    def manquant(self) -> bool:
        return self.lisible and not self.appui

    @property
    def cle(self) -> tuple[str, int, int]:
        return self.type, self.numero, self.bord


def _elements(collection):
    for i in range(1, int(collection.Count) + 1):
        yield collection.Get(i)


def cote_base(structure) -> float:
    return float(structure.Storeys.BaseLevel)


def _lire_appui(cible) -> tuple[str, bool]:
    """Retourne (nom de l'appui, lecture possible)."""
    try:
        if not int(cible.HasLabel(I_LT_NODE_SUPPORT)):
            return "", True
        return str(cible.GetLabelName(I_LT_NODE_SUPPORT)), True
    except Exception:  # noqa: BLE001
        return "", False


def _noeuds_base(structure, cote: float) -> list[ElementBase]:
    """Lit uniquement la cote de chaque nœud avant les propriétés des nœuds retenus."""
    trouves: list[ElementBase] = []
    for noeud in _elements(structure.Nodes.GetAll()):
        z = float(noeud.Z)
        if abs(z - cote) > TOL_Z:
            continue
        appui, lisible = _lire_appui(noeud)
        trouves.append(ElementBase(
            NOEUD, int(noeud.Number), 0, float(noeud.X), float(noeud.Y), z, appui, lisible
        ))
    return trouves


def _bords_base(objet, cote: float) -> list[ElementBase]:
    geometrie = objet.Main.Geometry
    if int(geometrie.Type) != I_GOT_CONTOUR:
        return []
    points = []
    for segment in _elements(geometrie.Segments):
        p = segment.P1
        points.append((float(p.X), float(p.Y), float(p.Z)))
    if len(points) < 3 or max(p[2] for p in points) - min(p[2] for p in points) <= 0.1:
        return []
    bords = []
    for i, p1 in enumerate(points):
        p2 = points[(i + 1) % len(points)]
        if abs(p1[2] - cote) > TOL_Z or abs(p2[2] - cote) > TOL_Z:
            continue
        try:
            appui, lisible = _lire_appui(objet.Main.Edges.Get(i + 1))
        except Exception:  # noqa: BLE001
            appui, lisible = "", False
        bords.append(ElementBase(VOILE, int(objet.Number), i + 1,
                                 (p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2,
                                 p1[2], appui, lisible))
    return bords


@timed_operation("VERIF", "LIRE_BORDS_VOILES_BASE")
def _voiles_base(structure, cote: float) -> list[ElementBase]:
    bords = []
    for objet in _elements(structure.Objects.GetAll()):
        try:
            bords.extend(_bords_base(objet, cote))
        except Exception as err:  # noqa: BLE001
            log_event(get_logger("verification_modele"), logging.WARNING,
                      f"Lecture d’un objet pour les appuis de voile impossible : {err}",
                      mission="VERIF", step="LIRE_BORDS_VOILES_BASE")
    return bords


@timed_operation("VERIF", "ANALYSER_APPUIS_BASE")
def analyser_base(structure, cote: float) -> list[ElementBase]:
    return sorted(_noeuds_base(structure, cote) + _voiles_base(structure, cote), key=lambda e: e.cle)


def noms_appuis(structure) -> list[str]:
    """Appuis disponibles dans Robot, « Base » en tête."""
    try:
        noms = structure.Labels.GetAvailableNames(I_LT_NODE_SUPPORT)
        liste = [str(noms.Get(i)) for i in range(1, int(noms.Count) + 1)]
    except Exception:  # noqa: BLE001
        liste = []
    return [APPUI_DEFAUT] + sorted(n for n in liste if n != APPUI_DEFAUT)


def _preparer_appui(structure, nom: str) -> None:
    labels = structure.Labels
    if labels.Exist(I_LT_NODE_SUPPORT, nom):
        return
    if nom != APPUI_DEFAUT:
        return  # étiquette de la bibliothèque Robot
    etiquette = labels.Create(I_LT_NODE_SUPPORT, nom)
    donnees = etiquette.Data
    for ddl in ("UX", "UY", "UZ"):
        setattr(donnees, ddl, -1)
    for ddl in ("RX", "RY", "RZ"):
        setattr(donnees, ddl, 0)
    labels.Store(etiquette)


def creer_appuis(
    structure, cles: set[tuple[str, int, int]], cote: float, nom: str
) -> tuple[int, list[str]]:
    """Crée les appuis demandés. Le modèle est relu : un appui existant n'est pas écrasé."""
    erreurs: list[str] = []
    crees = 0
    if not cles:
        return crees, erreurs
    _preparer_appui(structure, nom)
    for cle in sorted(cles):
        libelle = f"{cle[0]} {cle[1]}" + (f" (bord {cle[2]})" if cle[2] else "")
        if not ((cle[0] == NOEUD and cle[2] == 0) or (cle[0] == VOILE and cle[2] > 0)):
            erreurs.append(f"{libelle} : élément de base invalide.")
            continue
        try:
            objet = None
            if cle[0] == NOEUD:
                cible = structure.Nodes.Get(cle[1])
                if abs(float(cible.Z) - cote) > TOL_Z:
                    erreurs.append(f"{libelle} : hors de la cote de base.")
                    continue
            else:
                objet = structure.Objects.Get(cle[1])
                if not any(e.bord == cle[2] for e in _bords_base(objet, cote)):
                    erreurs.append(f"{libelle} : bord inférieur introuvable à cette cote.")
                    continue
                cible = objet.Main.Edges.Get(cle[2])
            appui, lisible = _lire_appui(cible)
            if not lisible:
                erreurs.append(f"{libelle} : lecture de l’appui impossible.")
                continue
            if appui:
                erreurs.append(f"{libelle} : appui « {appui} » conservé.")
                continue
            cible.SetLabel(I_LT_NODE_SUPPORT, nom)
            if objet is not None:
                objet.Update()
            if _lire_appui(cible) != (nom, True):
                erreurs.append(f"{libelle} : appui non confirmé après écriture.")
                continue
            crees += 1
        except Exception as err:  # noqa: BLE001
            erreurs.append(f"{libelle} : {err}")
    log_event(
        get_logger("verification_modele"),
        logging.WARNING if erreurs else logging.INFO,
        f"Appuis à la base « {nom} » : {crees} créé(s), {len(erreurs)} remarque(s) {erreurs}",
        mission="VERIF",
        step="BASE_SUPPORTS",
    )
    return crees, erreurs
