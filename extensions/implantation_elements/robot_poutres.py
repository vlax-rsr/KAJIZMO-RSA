"""Création des poutres (barres horizontales au plancher haut) dans Robot."""

from __future__ import annotations

import math

from journal import log
from predim import LONGUEUR_MIN
from robot_poteaux import I_LT_BAR_SECTION, I_LT_MATERIAL, Bilan, ErreurRobot, Etage, IndexNoeuds, Robot

# Constantes RobotOM des sections de poutres béton (vérifiées avec poutre_test.py)
I_BST_STANDARD = 0
I_BSST_CONCR_BEAM_RECT = -3
I_BSCDV_BEAM_RECT_H = 0
I_BSCDV_BEAM_RECT_B = 1

TOL = 0.005                       # m
RAYON_FUSION = LONGUEUR_MIN - 0.01  # deux points plus proches font un seul nœud


def _dans_poteau(point, poteau) -> bool:
    angle = math.radians(poteau.angle)
    dx, dy = point[0] - poteau.x, point[1] - poteau.y
    u = dx * math.cos(angle) + dy * math.sin(angle)
    v = -dx * math.sin(angle) + dy * math.cos(angle)
    return abs(u) <= poteau.b_cm / 200 + 0.06 and abs(v) <= poteau.h_cm / 200 + 0.06


def positions(poutres, poteaux, existants=()) -> dict[int, list[tuple]]:
    """Extrémités (x, y) de chaque barre, avec des nœuds communs entre les poutres.

    Priorité : centre du poteau, puis nœud déjà dans le modèle à ce niveau,
    puis point déjà utilisé par une autre barre.
    """
    connus: list[tuple[float, float]] = []

    def placer(point):
        dessous = [p for p in poteaux if _dans_poteau(point, p)]
        if dessous:
            p = min(dessous, key=lambda p: math.dist(point, (p.x, p.y)))
            return (p.x, p.y)
        for liste, rayon in ((existants, RAYON_FUSION), (connus, RAYON_FUSION)):
            proches = [q for q in liste if math.dist(point, q) <= rayon]
            if proches:
                return min(proches, key=lambda q: math.dist(point, q))
        connus.append(point)
        return point

    resultat = {}
    for r in poutres:
        barres = []
        for debut, fin in r.barres:
            a, b = placer(r.point(debut)), placer(r.point(fin))
            if a != b:
                barres.append((a, b))
        resultat[r.numero] = barres
    return resultat


def _lire(robot: Robot, poutres, poteaux, etage: Etage, *, noeuds=None):
    if noeuds is None:
        noeuds = robot._noeuds()
    au_niveau = [(x, y) for _, x, y, z in noeuds if abs(z - etage.haut) < TOL]
    return noeuds, positions(poutres, poteaux, au_niveau)


def etat(
    robot: Robot, poutres, poteaux, etage: Etage, *, noeuds=None, existantes=None
) -> dict[int, tuple[int, int]]:
    """Par poutre : (nombre de barres à créer, nombre de barres déjà présentes)."""
    noeuds, barres = _lire(robot, poutres, poteaux, etage, noeuds=noeuds)
    if existantes is None:
        existantes = robot._barres()
    noeuds = IndexNoeuds(noeuds)

    def presente(a, b):
        debuts = robot._chercher(noeuds, *a, etage.haut)
        fins = robot._chercher(noeuds, *b, etage.haut)
        return any(frozenset((i, j)) in existantes for i in debuts for j in fins)

    resultat = {}
    for numero, liste in barres.items():
        deja = sum(presente(a, b) for a, b in liste)
        resultat[numero] = (len(liste) - deja, deja)
    return resultat


def _preparer_section(robot: Robot, b_cm: int, h_cm: int, materiau: str) -> str:
    """Nom d'une section de poutre conforme, créée au besoin."""
    labels = robot.app.Project.Structure.Labels
    racine = f"B R{b_cm}x{h_cm}"
    for nom in (racine, f"{racine} {materiau}"):
        donnees = robot._donnees(I_LT_BAR_SECTION, nom)
        if donnees is None:
            etiquette = labels.Create(I_LT_BAR_SECTION, nom)
            donnees = etiquette.Data
            donnees.Type = I_BST_STANDARD
            donnees.ShapeType = I_BSST_CONCR_BEAM_RECT
            donnees.MaterialName = materiau
            beton = donnees.Concrete
            beton.SetValue(I_BSCDV_BEAM_RECT_B, b_cm / 100)
            beton.SetValue(I_BSCDV_BEAM_RECT_H, h_cm / 100)
            beton.CalcGeometry()
            labels.Store(etiquette)
            return nom
        beton = donnees.Concrete
        if (abs(float(beton.GetValue(I_BSCDV_BEAM_RECT_B)) - b_cm / 100) < TOL
                and abs(float(beton.GetValue(I_BSCDV_BEAM_RECT_H)) - h_cm / 100) < TOL
                and str(donnees.MaterialName) == materiau):
            return nom
    raise ErreurRobot(f"Des sections « {racine} » différentes existent déjà.")


def creer(robot: Robot, poutres, hauteurs, poteaux, etage: Etage, materiau: str, bilan: Bilan) -> Bilan:
    """``hauteurs`` : {numéro de poutre: hauteur retenue en cm}."""
    app = robot.app
    structure = app.Project.Structure
    noeuds, barres = _lire(robot, poutres, poteaux, etage)  # relu juste avant d'écrire
    existantes = robot._barres()

    interactif = app.Interactive
    app.Interactive = 0
    try:
        try:
            robot._charger_materiau(materiau)
        except Exception as err:  # noqa: BLE001
            bilan.avertissements.append(f"Matériau {materiau} non chargé explicitement ({err}). À vérifier.")

        def noeud(x, y) -> tuple[int, bool]:
            trouves = robot._chercher(noeuds, x, y, etage.haut)
            if trouves:
                return trouves[0], False
            numero = int(structure.Nodes.FreeNumber)
            structure.Nodes.Create(numero, x, y, etage.haut)
            noeuds.append((numero, x, y, etage.haut))
            return numero, True

        crees_ids: list[int] = []
        for r in poutres:
            h_cm = hauteurs.get(r.numero)
            if h_cm is None or not barres[r.numero]:
                continue
            creees = 0
            try:
                section = None
                for a, b in barres[r.numero]:
                    nouveaux_noeuds: list[int] = []
                    debut, debut_nouveau = noeud(*a)
                    if debut_nouveau:
                        nouveaux_noeuds.append(debut)
                    fin, fin_nouveau = noeud(*b)
                    if fin_nouveau:
                        nouveaux_noeuds.append(fin)
                    if debut == fin:
                        # Deux extrémités confondues sur un même nœud existant : ignore
                        continue
                    if frozenset((debut, fin)) in existantes:
                        bilan.barres_ignorees += 1
                        continue
                    if section is None:
                        section = _preparer_section(robot, r.b_cm, h_cm, materiau)
                    numero = int(structure.Bars.FreeNumber)
                    try:
                        structure.Bars.Create(numero, debut, fin)
                    except Exception:
                        for nid in nouveaux_noeuds:
                            try:
                                structure.Nodes.Delete(nid)
                                noeuds[:] = [item for item in noeuds if item[0] != nid]
                            except Exception:  # noqa: BLE001
                                pass
                        raise
                    crees_ids.append(numero)
                    bilan.barres_ids.append(numero)
                    bilan.noeuds_ids.extend(nouveaux_noeuds)
                    existantes.add(frozenset((debut, fin)))
                    creees += 1
                    barre = structure.Bars.Get(numero)
                    barre.SetLabel(I_LT_BAR_SECTION, section)
                    barre.SetLabel(I_LT_MATERIAL, materiau)
                    lu = str(barre.GetLabelName(I_LT_BAR_SECTION))
                    if lu != section:
                        bilan.erreurs.append(f"Barre {numero} : section {lu!r} au lieu de {section!r}.")
                    log.info("%s : barre %s (nœuds %s-%s), %s", r.nom, numero, debut, fin, section)
            except Exception as err:  # noqa: BLE001
                log.exception("%s : échec", r.nom)
                bilan.erreurs.append(f"{r.nom} : {err}")
            bilan.barres_creees += creees
            bilan.poutres_creees += bool(creees)
        robot.affecter_etage(etage, crees_ids)
    finally:
        app.Interactive = interactif
        app.Project.ViewMngr.Refresh()
    return bilan
