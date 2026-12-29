"""Création des voiles (panneaux verticaux) dans Robot."""

from __future__ import annotations

from journal import log
from robot_poteaux import APPUI, Bilan, ErreurRobot, Etage, Robot

PREFIXE = "VOILE"

# Constantes RobotOM vérifiées dans robotom.tlb
I_GOT_CONTOUR = 2  # IRobotGeoObjectType.I_GOT_CONTOUR : géométrie de contour (panneau)
TOL_VOILE = 0.01   # m : tolérance sur les sommets pour reconnaître un voile déjà présent

# La lecture des enums de RobotOM via COM prend ~2 s ; ces valeurs sont constantes
# pour toute la session, on les met donc en cache.
_CACHE_CONSTANTES: dict[str, int] | None = None


def _constantes(app) -> dict[str, int]:
    """Constantes lues dans la bibliothèque de types de Robot (mises en cache)."""
    global _CACHE_CONSTANTES
    if _CACHE_CONSTANTES is not None:
        return _CACHE_CONSTANTES
    import pythoncom

    bibliotheque, _ = app._oleobj_.GetTypeInfo().GetContainingTypeLib()
    valeurs: dict[str, int] = {}
    for i in range(bibliotheque.GetTypeInfoCount()):
        if bibliotheque.GetTypeInfoType(i) != pythoncom.TKIND_ENUM:
            continue
        enum = bibliotheque.GetTypeInfo(i)
        for j in range(enum.GetTypeAttr().cVars):
            variable = enum.GetVarDesc(j)
            valeurs[enum.GetNames(variable.memid)[0]] = variable.value
    _CACHE_CONSTANTES = valeurs
    return valeurs


def _constante(table: dict[str, int], *noms: str) -> int:
    for nom in noms:
        if nom in table:
            return table[nom]
    raise ErreurRobot(f"Constante RobotOM introuvable : {' / '.join(noms)}")


def _coins_voile(voile, etage: Etage) -> list[tuple[float, float, float]]:
    """Les 4 sommets du panneau : le premier côté (points 1 -> 2) est le bord inférieur."""
    return [
        (*voile.a, etage.bas), (*voile.b, etage.bas),
        (*voile.b, etage.haut), (*voile.a, etage.haut),
    ]


def _coins_panneau(objet) -> list[tuple[float, float, float]] | None:
    """Sommets (P1 des segments) si l'objet est un contour (panneau), sinon None.

    Les barres présentes dans Objects.GetAll() ont une géométrie sans « Segments » :
    on les écarte via Geometry.Type avant d'y toucher.
    """
    try:
        geometrie = objet.Main.Geometry
        if int(geometrie.Type) != I_GOT_CONTOUR:
            return None
        segments = geometrie.Segments
        points = []
        for j in range(1, segments.Count + 1):
            segment = segments.Get(j)
            p = segment.P1
            points.append((float(p.X), float(p.Y), float(p.Z)))
        return points or None
    except Exception as err:  # noqa: BLE001
        log.debug("Objet écarté du relevé des contours (%s)", err)
        return None


def _contient_coins(points, attendus, tol: float = TOL_VOILE) -> bool:
    """Vrai si chaque sommet attendu trouve un sommet distinct à moins de tol (ordre libre)."""
    if len(points) != len(attendus):
        return False
    restants = list(points)
    for cible in attendus:
        indice = None
        for i, p in enumerate(restants):
            if all(abs(a - b) <= tol for a, b in zip(cible, p)):
                indice = i
                break
        if indice is None:
            return False
        restants.pop(indice)
    return True


def _panneaux_existants(robot: Robot) -> list[list[tuple[float, float, float]]]:
    """Sommets des contours (panneaux) déjà présents dans le modèle, barres ignorées."""
    tous = robot.app.Project.Structure.Objects.GetAll()
    panneaux = []
    for i in range(1, tous.Count + 1):
        objet = tous.Get(i)
        coins = _coins_panneau(objet)
        if coins is not None:
            panneaux.append(coins)
    return panneaux


def _diagnostic(robot: Robot) -> None:
    """Lecture seule : note dans le journal (niveau DEBUG) un résumé des objets existants."""
    try:
        tous = robot.app.Project.Structure.Objects.GetAll()
        details = []
        nb_autres = 0
        for i in range(1, tous.Count + 1):
            objet = tous.Get(i)
            coins = _coins_panneau(objet)
            if coins is None:
                nb_autres += 1
            else:
                numero = objet.Number
                arrondis = [(round(x, 3), round(y, 3), round(z, 3)) for x, y, z in coins]
                details.append((numero, arrondis))
        log.debug(
            "Objets présents dans Robot : %s (%s panneaux, %s autres objets/barres)",
            tous.Count, len(details), nb_autres,
        )
        for numero, arrondis in details[:50]:
            log.debug("Panneau %s | coins %s", numero, arrondis)
    except Exception as err:  # noqa: BLE001
        log.warning("Lecture des objets de Robot impossible : %s", err)


def deja_presents(robot: Robot, voiles, etage: Etage) -> set[str]:
    """Noms (v.nom) des voiles du plan qui ont déjà un panneau aux mêmes 4 sommets.

    La détection est purement géométrique : elle reconnaît aussi bien les voiles
    créés par l'application (dont Name reste vide) que ceux dessinés à la main.
    """
    _diagnostic(robot)
    existants = _panneaux_existants(robot)
    return {
        v.nom for v in voiles
        if any(_contient_coins(pts, _coins_voile(v, etage)) for pts in existants)
    }


def creer(robot: Robot, voiles, etage: Etage, materiau: str, bilan: Bilan) -> Bilan:
    app = robot.app
    structure = app.Project.Structure
    labels, objets = structure.Labels, structure.Objects

    c = _constantes(app)
    # I_LT_SUPPORT (= I_LT_NODE_SUPPORT) est le type d'étiquette « support » générique :
    # appliqué à un bord de panneau, Robot l'enregistre bien comme appui linéaire.
    lt_appui = _constante(c, "I_LT_SUPPORT", "I_LT_NODE_SUPPORT")
    lt_epaisseur = _constante(c, "I_LT_PANEL_THICKNESS")
    ct_points = _constante(c, "I_CT_POINTS_ARRAY")
    tt_homogene = _constante(c, "I_TT_HOMOGENEOUS")
    tht_constante = _constante(c, "I_THT_CONSTANT")
    ost_mur = _constante(c, "I_OST_WALL")

    try:
        presents = deja_presents(robot, voiles, etage)
    except Exception as err:  # noqa: BLE001
        log.warning("Vérification des doublons de voiles impossible : %s", err)
        presents = set()
        bilan.avertissements.append(f"Doublons de voiles non vérifiables ({err}).")
    a_creer = [v for v in voiles if v.nom not in presents]
    bilan.voiles_ignores = len(presents)
    if presents:
        log.info("Voiles déjà présents ignorés (%s) : %s", len(presents), sorted(presents))
    if not a_creer:
        return bilan

    def epaisseur(e_cm: int) -> str:
        nom = f"Voile {e_cm} {materiau}"
        if not labels.Exist(lt_epaisseur, nom):
            etiquette = labels.Create(lt_epaisseur, nom)
            donnees = etiquette.Data
            donnees.MaterialName = materiau
            donnees.ThicknessType = tt_homogene
            homogene = donnees.Data
            homogene.Type = tht_constante
            homogene.ThickConst = e_cm / 100
            labels.Store(etiquette)
        return nom

    interactif = app.Interactive
    app.Interactive = 0
    try:
        if etage.est_base:
            robot._preparer_appui(bilan)
        noms_epaisseurs: dict[int, str] = {}
        for v in a_creer:
            try:
                if v.e_cm not in noms_epaisseurs:
                    noms_epaisseurs[v.e_cm] = epaisseur(v.e_cm)
                points = app.CmpntFactory.Create(ct_points)
                coins = _coins_voile(v, etage)
                points.SetSize(len(coins))
                for i, (x, y, z) in enumerate(coins, start=1):
                    points.Set(i, x, y, z)
                numero = int(objets.FreeNumber)
                objets.CreateContour(numero, points)
                objet = objets.Get(numero)
                objet.Main.Attribs.Meshed = True
                objet.StructuralType = ost_mur  # type « voile / mur » (et non dalle générique)
                objet.SetLabel(lt_epaisseur, noms_epaisseurs[v.e_cm])
                objet.Initialize()
                try:
                    # Name est en lecture seule ; NameTemplate permet seulement un préfixe lisible.
                    objet.NameTemplate = PREFIXE
                except Exception as err:  # noqa: BLE001
                    log.debug("%s : NameTemplate non défini (%s)", v.nom, err)
                objet.Update()
                log.info(
                    "%s : objet %s créé (épaisseur %s, type mur), coins %s",
                    v.nom, numero, noms_epaisseurs[v.e_cm], coins,
                )
                bilan.voiles_crees += 1
                if etage.est_base:
                    # Le bord 1 correspond au premier segment (points 1 -> 2), donc au bas.
                    objet.Main.Edges.Get(1).SetLabel(lt_appui, APPUI)
                    objet.Update()
                    bilan.appuis_lineaires += 1
            except Exception as err:  # noqa: BLE001
                log.exception("%s : échec", v.nom)
                bilan.erreurs.append(f"{v.nom} : {err}")
    finally:
        app.Interactive = interactif
        app.Project.ViewMngr.Refresh()
    return bilan
