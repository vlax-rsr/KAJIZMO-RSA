"""Création des sols / dalles (panneaux horizontaux) dans Robot."""

from __future__ import annotations

from journal import log
from robot_poteaux import Bilan, Etage, Robot
from robot_voiles import _coins_panneau, _constante, _constantes

PREFIXE = "DALLE"
TOL_Z = 0.02  # m
TOL_CENTRE = 0.05  # m


def _centroide_aire(pts_xy: list[tuple[float, float]]) -> tuple[float, float, float]:
    n = len(pts_xy)
    if n < 3:
        return 0.0, 0.0, 0.0
    cx = sum(p[0] for p in pts_xy) / n
    cy = sum(p[1] for p in pts_xy) / n
    aire = abs(
        sum(
            pts_xy[i][0] * pts_xy[(i + 1) % n][1] - pts_xy[(i + 1) % n][0] * pts_xy[i][1]
            for i in range(n)
        )
    ) / 2.0
    return cx, cy, aire


def _dalles_existantes(robot: Robot) -> list[tuple[float, float, float, float]]:
    """Retourne (z_moy, cx, cy, aire) des panneaux horizontaux déjà présents."""
    tous = robot.app.Project.Structure.Objects.GetAll()
    dalles: list[tuple[float, float, float, float]] = []
    for i in range(1, int(tous.Count) + 1):
        coins = _coins_panneau(tous.Get(i))
        if not coins:
            continue
        zs = [p[2] for p in coins]
        if max(zs) - min(zs) > 0.1:
            continue
        cx, cy, aire = _centroide_aire([(p[0], p[1]) for p in coins])
        dalles.append((sum(zs) / len(zs), cx, cy, aire))
    return dalles


def _deja_presente(dalle, z: float, existantes: list[tuple[float, float, float, float]]) -> bool:
    cx, cy, aire = _centroide_aire(list(dalle.contour))
    for ez, ecx, ecy, eaire in existantes:
        if abs(ez - z) <= TOL_Z and abs(ecx - cx) <= TOL_CENTRE and abs(ecy - cy) <= TOL_CENTRE:
            if abs(eaire - aire) <= max(0.2, 0.05 * max(aire, 1.0)):
                return True
    return False


def creer(
    robot: Robot,
    dalles,
    etage: Etage,
    materiau: str,
    bilan: Bilan,
    epaisseur_cm: int = 20,
) -> Bilan:
    """Crée les panneaux horizontaux (dalles) au plancher haut de ``etage``."""
    if not dalles:
        return bilan

    app = robot.app
    structure = app.Project.Structure
    labels, objets = structure.Labels, structure.Objects

    c = _constantes(app)
    lt_epaisseur = _constante(c, "I_LT_PANEL_THICKNESS")
    ct_points = _constante(c, "I_CT_POINTS_ARRAY")
    tt_homogene = _constante(c, "I_TT_HOMOGENEOUS")
    tht_constante = _constante(c, "I_THT_CONSTANT")
    ost_dalle = _constante(c, "I_OST_SLAB", "I_OST_FLOOR")

    try:
        existantes = _dalles_existantes(robot)
    except Exception as err:  # noqa: BLE001
        log.warning("Vérification des doublons de dalles impossible : %s", err)
        existantes = []

    a_creer = [d for d in dalles if not _deja_presente(d, etage.haut, existantes)]
    bilan.dalles_ignores += len(dalles) - len(a_creer)
    if not a_creer:
        return bilan

    nom_ep = f"Dalle {epaisseur_cm} {materiau}"
    interactif = app.Interactive
    app.Interactive = 0
    crees_ids: list[int] = []
    try:
        if not labels.Exist(lt_epaisseur, nom_ep):
            etiquette = labels.Create(lt_epaisseur, nom_ep)
            donnees = etiquette.Data
            donnees.MaterialName = materiau
            donnees.ThicknessType = tt_homogene
            homogene = donnees.Data
            homogene.Type = tht_constante
            homogene.ThickConst = epaisseur_cm / 100.0
            labels.Store(etiquette)

        for d in a_creer:
            try:
                points = app.CmpntFactory.Create(ct_points)
                points.SetSize(len(d.contour))
                for i, (x, y) in enumerate(d.contour, start=1):
                    points.Set(i, float(x), float(y), float(etage.haut))
                numero = int(objets.FreeNumber)
                objets.CreateContour(numero, points)
                objet = objets.Get(numero)
                objet.Main.Attribs.Meshed = True
                objet.StructuralType = ost_dalle
                objet.SetLabel(lt_epaisseur, nom_ep)
                objet.Initialize()
                try:
                    objet.NameTemplate = PREFIXE
                except Exception:  # noqa: BLE001
                    pass
                objet.Update()
                crees_ids.append(numero)
                bilan.dalles_ids.append(numero)
                bilan.dalles_crees += 1
                log.info("%s : dalle %s créée (%s, %.2f m²)", d.nom, numero, nom_ep, d.aire_m2)
            except Exception as err:  # noqa: BLE001
                log.exception("%s : échec création dalle", d.nom)
                bilan.erreurs.append(f"{d.nom} : {err}")
        robot.affecter_etage(etage, crees_ids)
    finally:
        app.Interactive = interactif
        app.Project.ViewMngr.Refresh()
    return bilan
