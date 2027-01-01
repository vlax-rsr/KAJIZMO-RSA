"""Lecture d'un DWG et détection des poteaux, des voiles et des poutres (indépendant de Robot et de l'interface)."""

from __future__ import annotations

from kajizmo_core.infrastructure.performance import timed_operation

import math
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

DOSSIER = Path(__file__).resolve().parent
CALQUE_AXES = "Axe_poteau"
CALQUE_CONTOURS = "Poteaux porteurs"
CALQUE_AXES_VOILES = "Axe_voile"
CALQUE_FACES_VOILES = "Murs"
CALQUE_AXES_POUTRES = "Axe_poutre"
CALQUE_FACES_POUTRES = "Ossature"
CALQUE_SOLS = "Sols"
AIRE_MIN_DALLE_M2 = 0.5  # écarte les petites découpes de poteaux (~0,06 m²)
LARGEUR_POUTRE_DEFAUT = 30  # cm
TOL = 0.005  # m

# Code $INSUNITS -> facteur vers le mètre
UNITES = {4: 0.001, 5: 0.01, 6: 1.0}


class ErreurDwg(RuntimeError):
    """Le plan ne peut pas être lu."""


@dataclass(frozen=True)
class PoteauPlan:
    numero: int
    x: float      # m
    y: float      # m
    b_cm: int     # dimension suivant l'axe local X
    h_cm: int     # dimension suivant l'axe local Y
    angle: float  # degrés, dans [-45 ; 45[

    @property
    def section(self) -> str:
        return f"{self.b_cm}×{self.h_cm}"


@dataclass(frozen=True)
class VoilePlan:
    nom: str                   # V1, V2a, V2b…
    a: tuple[float, float]     # m
    b: tuple[float, float]     # m
    e_cm: int

    @property
    def longueur(self) -> float:
        return math.dist(self.a, self.b)


@dataclass(frozen=True)
class PoutrePlan:
    a: tuple[float, float]     # m
    b: tuple[float, float]     # m
    b_cm: int                  # largeur


@dataclass(frozen=True)
class DallePlan:
    nom: str                                    # D1, D2…
    contour: tuple[tuple[float, float], ...]    # sommets (x, y) en m
    aire_m2: float


@dataclass(frozen=True)
class Plan:
    poteaux: tuple[PoteauPlan, ...]
    voiles: tuple[VoilePlan, ...]
    avertissements: tuple[str, ...]
    nb_voiles: int = 0         # nombre de voiles dessinés (avant découpe)
    poutres: tuple[PoutrePlan, ...] = ()
    dalles: tuple[DallePlan, ...] = ()


def trouver_dwg2dxf() -> str:
    candidats = list((DOSSIER / "libredwg").rglob("dwg2dxf.exe"))
    if candidats:
        return str(candidats[0])
    chemin = shutil.which("dwg2dxf")
    if chemin:
        return chemin
    raise ErreurDwg(
        "Convertisseur dwg2dxf.exe introuvable.\n"
        f"Décompressez LibreDWG (win64) dans : {DOSSIER / 'libredwg'}"
    )


@timed_operation("DWG", "LIRE_PLAN")
def lire_plan(chemin_dwg: str | Path) -> Plan:
    source = Path(chemin_dwg)
    if not source.is_file():
        raise ErreurDwg(f"Fichier introuvable : {source}")
    convertisseur = trouver_dwg2dxf()
    # Copie sous un nom simple : évite les problèmes d'accents dans les chemins
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copyfile(source, Path(tmp) / "plan.dwg")
        try:
            proc = subprocess.run(
                [convertisseur, "-y", "-o", "plan.dxf", "plan.dwg"],
                cwd=tmp, capture_output=True, text=True, errors="replace",
                timeout=120, check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except (OSError, subprocess.TimeoutExpired) as err:
            raise ErreurDwg(f"Échec de la conversion : {err}") from err
        dxf = Path(tmp) / "plan.dxf"
        if not dxf.is_file():
            raise ErreurDwg(f"Conversion impossible.\n{proc.stderr[-500:]}")
        return lire_dxf(dxf)


@timed_operation("DWG", "LIRE_DXF")
def lire_dxf(chemin: Path) -> Plan:
    from ezdxf import recover

    try:
        document, _ = recover.readfile(chemin)
    except Exception as err:  # noqa: BLE001
        raise ErreurDwg(f"Lecture du plan impossible : {err}") from err

    unite = int(document.header.get("$INSUNITS", 0))
    if unite not in UNITES:
        raise ErreurDwg(f"Unité du plan non reconnue (INSUNITS = {unite}).")
    k = UNITES[unite]

    calques = {n: [] for n in (CALQUE_AXES, CALQUE_CONTOURS, CALQUE_AXES_VOILES, CALQUE_FACES_VOILES,
                               CALQUE_AXES_POUTRES, CALQUE_FACES_POUTRES)}
    for entite in document.modelspace():
        if entite.dxf.layer not in calques:
            continue
        if entite.dxftype() == "LINE":
            morceaux = [entite]
        elif entite.dxftype() in ("LWPOLYLINE", "POLYLINE"):
            morceaux = [e for e in entite.virtual_entities() if e.dxftype() == "LINE"]
        else:
            continue
        cible = calques[entite.dxf.layer]
        for ligne in morceaux:
            a = (ligne.dxf.start.x * k, ligne.dxf.start.y * k)
            b = (ligne.dxf.end.x * k, ligne.dxf.end.y * k)
            cible.append((a, b))

    if not any(calques[n] for n in (CALQUE_AXES, CALQUE_AXES_VOILES, CALQUE_AXES_POUTRES)):
        raise ErreurDwg(
            f"Aucune ligne sur les calques « {CALQUE_AXES} », « {CALQUE_AXES_VOILES} » "
            f"et « {CALQUE_AXES_POUTRES} »."
        )
    plan = detecter(calques[CALQUE_AXES], calques[CALQUE_CONTOURS])
    voiles, nombre, alertes = detecter_voiles(
        calques[CALQUE_AXES_VOILES], calques[CALQUE_FACES_VOILES]
    )
    poutres, alertes_poutres = detecter_poutres(
        calques[CALQUE_AXES_POUTRES], calques[CALQUE_FACES_POUTRES]
    )
    dalles = detecter_dalles(document.modelspace(), k)
    return Plan(
        plan.poteaux,
        voiles,
        plan.avertissements + alertes + alertes_poutres,
        nombre,
        poutres,
        dalles,
    )


def _aire_polygone(pts: list[tuple[float, float]]) -> float:
    n = len(pts)
    if n < 3:
        return 0.0
    return abs(
        sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n))
    ) / 2.0


def _nettoyer_contour(
    pts: list[tuple[float, float]], tol_dist: float = 0.01, tol_colin: float = 0.005
) -> list[tuple[float, float]]:
    """Supprime les doublons consécutifs et les points colinéaires redondants."""
    uniques: list[tuple[float, float]] = []
    for p in pts:
        if not uniques or math.dist(p, uniques[-1]) > tol_dist:
            uniques.append(p)
    if len(uniques) >= 2 and math.dist(uniques[0], uniques[-1]) <= tol_dist:
        uniques.pop()
    if len(uniques) < 3:
        return uniques

    # Retire les points intermédiaires colinéaires
    propres: list[tuple[float, float]] = []
    n = len(uniques)
    for i in range(n):
        prev = uniques[i - 1]
        cur = uniques[i]
        nxt = uniques[(i + 1) % n]
        seg_len = math.dist(prev, nxt)
        if seg_len < tol_dist:
            continue
        aire2 = abs((cur[0] - prev[0]) * (nxt[1] - prev[1]) - (cur[1] - prev[1]) * (nxt[0] - prev[0]))
        if aire2 / seg_len > tol_colin:
            propres.append(cur)
    return propres if len(propres) >= 3 else uniques


def detecter_dalles(modelspace, facteur_unite: float) -> tuple[DallePlan, ...]:
    """Extrait les contours de sols depuis les entités HATCH du calque ``Sols``."""
    dalles: list[DallePlan] = []
    idx = 0
    for entite in modelspace:
        if entite.dxf.layer != CALQUE_SOLS or entite.dxftype() != "HATCH":
            continue
        for path in entite.paths:
            bruts: list[tuple[float, float]] = []
            if hasattr(path, "edges"):
                for ed in path.edges:
                    if hasattr(ed, "start"):
                        bruts.append((float(ed.start[0]) * facteur_unite, float(ed.start[1]) * facteur_unite))
            elif hasattr(path, "vertices"):
                for v in path.vertices:
                    bruts.append((float(v[0]) * facteur_unite, float(v[1]) * facteur_unite))
            pts = _nettoyer_contour(bruts)
            if len(pts) < 3:
                continue
            aire = _aire_polygone(pts)
            if aire < AIRE_MIN_DALLE_M2:
                continue
            idx += 1
            dalles.append(
                DallePlan(
                    nom=f"D{idx}",
                    contour=tuple((round(x, 5), round(y, 5)) for x, y in pts),
                    aire_m2=round(aire, 2),
                )
            )
    return tuple(dalles)


def detecter_poutres(axes, faces):
    """Largeur entre les deux faces parallèles les plus proches de chaque axe."""
    poutres, alertes = [], []
    axes = [(a, b) for a, b in axes if math.dist(a, b) > TOL]
    for numero, (a, b) in enumerate(axes, start=1):
        longueur, local = _repere(a, b)
        gauche, droite = [], []
        for p, q in faces:
            (t1, d1), (t2, d2) = local(p), local(q)
            recouvrement = min(max(t1, t2), longueur) - max(min(t1, t2), 0.0)
            if abs(d1 - d2) <= TOL and recouvrement > 0.2 and TOL < abs(d1) <= 0.6:
                (gauche if d1 > 0 else droite).append(abs(d1))
        if gauche and droite:
            largeur = round((min(gauche) + min(droite)) * 100)
        else:
            largeur = LARGEUR_POUTRE_DEFAUT
            alertes.append(f"Poutre {numero} : largeur introuvable, {largeur} cm par défaut.")
        poutres.append(PoutrePlan(a, b, largeur))
    return tuple(poutres), tuple(alertes)


def _repere(a, b):
    """Longueur et fonction donnant (abscisse, écart) d'un point par rapport à l'axe a-b."""
    longueur = math.dist(a, b)
    ux, uy = (b[0] - a[0]) / longueur, (b[1] - a[1]) / longueur

    def local(p):
        dx, dy = p[0] - a[0], p[1] - a[1]
        return dx * ux + dy * uy, -dx * uy + dy * ux

    return longueur, local


def detecter_voiles(axes, faces):
    """Épaisseur entre les deux faces parallèles, puis découpe des voiles aux jonctions."""
    voiles, alertes = [], []
    axes = [(a, b) for a, b in axes if math.dist(a, b) > TOL]
    for numero, (a, b) in enumerate(axes, start=1):
        longueur, local = _repere(a, b)
        gauche, droite = [], []
        for p, q in faces:
            (t1, d1), (t2, d2) = local(p), local(q)
            parallele = abs(d1 - d2) <= TOL
            recouvrement = min(max(t1, t2), longueur) - max(min(t1, t2), 0.0)
            if parallele and recouvrement > 0.2 and TOL < abs(d1) <= 0.6:
                (gauche if d1 > 0 else droite).append(abs(d1))
        if not gauche or not droite or abs(min(gauche) - min(droite)) > 0.01:
            alertes.append(f"V{numero} : épaisseur introuvable, voile ignoré.")
            continue
        epaisseur = round((min(gauche) + min(droite)) * 100)

        # Points de l'axe où un autre voile arrive ou le traverse
        coupures = []
        for autre, (c, d) in enumerate(axes, start=1):
            if autre == numero:
                continue
            (t1, d1), (t2, d2) = local(c), local(d)
            points = [(t1, d1), (t2, d2)]
            if d1 * d2 < 0:  # croisement
                points.append((t1 + (t2 - t1) * d1 / (d1 - d2), 0.0))
            for t, ecart in points:
                if abs(ecart) <= 0.01 and 0.02 < t < longueur - 0.02:
                    if all(abs(t - u) > 0.02 for u in coupures):
                        coupures.append(t)

        abscisses = [0.0, *sorted(coupures), longueur]
        for i in range(len(abscisses) - 1):
            extremites = [
                (round(a[0] + (b[0] - a[0]) * t / longueur, 5),
                 round(a[1] + (b[1] - a[1]) * t / longueur, 5))
                for t in (abscisses[i], abscisses[i + 1])
            ]
            suffixe = chr(ord("a") + i) if coupures else ""
            voiles.append(VoilePlan(f"V{numero}{suffixe}", *extremites, epaisseur))
    return tuple(voiles), len(axes), tuple(alertes)


def _proches(p, q) -> bool:
    return math.dist(p, q) <= TOL


def _groupes_connectes(segments):
    """Regroupe les segments qui se touchent par leurs extrémités."""
    restants = list(segments)
    while restants:
        groupe = [restants.pop()]
        i = 0
        while i < len(groupe):
            for s in restants[:]:
                if any(_proches(p, q) for p in s for q in groupe[i]):
                    groupe.append(s)
                    restants.remove(s)
            i += 1
        yield groupe


@timed_operation("DWG", "DETECTER")
def detecter(axes, contours) -> Plan:
    # 1. Les centres : milieu commun des deux branches de chaque croix
    croix: list[dict] = []
    for a, b in axes:
        milieu = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        angle = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
        for c in croix:
            if _proches(c["centre"], milieu):
                c["angles"].append(angle)
                break
        else:
            croix.append({"centre": milieu, "angles": [angle]})

    groupes = list(_groupes_connectes(contours))
    utilises: set[int] = set()
    poteaux, avertissements = [], []

    # Ordre de lecture : de haut en bas, puis de gauche à droite
    croix.sort(key=lambda c: (-round(c["centre"][1], 2), c["centre"][0]))

    for c in croix:
        cx, cy = c["centre"]
        position = f"({cx:.2f} ; {cy:.2f})"
        if len(c["angles"]) != 2:
            avertissements.append(f"Axe incomplet ignoré en {position}.")
            continue
        # Orientation de la section, ramenée dans [-45 ; 45[
        angle = ((c["angles"][0] + 45.0) % 90.0) - 45.0
        cos, sin = math.cos(math.radians(angle)), math.sin(math.radians(angle))

        trouve = None
        for i, groupe in enumerate(groupes):
            if len(groupe) != 4:
                continue
            local = [
                ((x - cx) * cos + (y - cy) * sin, -(x - cx) * sin + (y - cy) * cos)
                for segment in groupe for x, y in segment
            ]
            xs, ys = [p[0] for p in local], [p[1] for p in local]
            rectangle = all(
                (abs(x - min(xs)) <= TOL or abs(x - max(xs)) <= TOL)
                and (abs(y - min(ys)) <= TOL or abs(y - max(ys)) <= TOL)
                for x, y in local
            )
            centre = abs(min(xs) + max(xs)) <= 2 * TOL and abs(min(ys) + max(ys)) <= 2 * TOL
            if rectangle and centre:
                trouve = (i, max(xs) - min(xs), max(ys) - min(ys))
                break

        if trouve is None:
            avertissements.append(f"Contour rectangulaire introuvable en {position} : poteau ignoré.")
            continue
        i, largeur, hauteur = trouve
        utilises.add(i)
        poteaux.append(PoteauPlan(
            numero=len(poteaux) + 1,
            x=round(cx, 5), y=round(cy, 5),
            b_cm=round(largeur * 100), h_cm=round(hauteur * 100),
            angle=round(angle, 1) + 0.0,
        ))

    orphelins = len(groupes) - len(utilises)
    if orphelins:
        avertissements.append(f"{orphelins} contour(s) de poteau sans axe : non pris en compte.")
    return Plan(tuple(poteaux), (), tuple(avertissements))
