"""Appuis, travées et prédimensionnement des poutres lues dans le DWG.

Module pur (ni Robot, ni interface). Critères repris du bouton Revit
« Prédimensionnement des poutres » : porte-à-faux L/10, isostatique L/15,
continue L max/20, au multiple de 5 cm supérieur, entre 20 et 150 cm.
Les longueurs sont en mètres, mesurées sur l'axe de la poutre.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

RATIO_PORTE_A_FAUX = 1 / 10
RATIO_ISOSTATIQUE = 1 / 15
RATIO_CONTINUE = 1 / 20
H_MIN_CM = 20
H_MAX_CM = 150
TOL_NOEUD = 0.15        # deux appuis plus proches n'en font qu'un
LONGUEUR_MIN = 0.20     # ni travée ni barre plus courte
MARGE = 0.05
SIN_PARALLELE = 0.0872  # sin 5°


@dataclass(frozen=True)
class Travee:
    debut: float
    fin: float
    porte_a_faux: bool

    @property
    def longueur(self) -> float:
        return self.fin - self.debut


@dataclass(frozen=True)
class Croisement:
    autre: int          # numéro de la poutre croisée
    portee_par: bool    # True : l'autre poutre porte celle-ci
    a_verifier: bool    # les deux poutres sont aussi bien appuyées l'une que l'autre


@dataclass
class Resultat:
    numero: int
    a: tuple[float, float]
    b: tuple[float, float]
    b_cm: int
    longueur: float
    type: str = ""
    critere: str = ""
    travees: list[Travee] = field(default_factory=list)
    h_cm: int | None = None               # hauteur proposée
    appuis: list[float] = field(default_factory=list)
    raccords: list[float] = field(default_factory=list)    # nœuds qui ne sont pas des appuis
    barres: list[tuple[float, float]] = field(default_factory=list)
    croisements: list[Croisement] = field(default_factory=list)
    alertes: list[str] = field(default_factory=list)

    @property
    def nom(self) -> str:
        return f"B{self.numero}"

    @property
    def portee_max(self) -> float:
        return max((t.longueur for t in self.travees), default=0.0)

    @property
    def a_verifier(self) -> bool:
        return bool(self.alertes) or any(c.a_verifier for c in self.croisements)

    def point(self, s: float) -> tuple[float, float]:
        k = s / self.longueur
        return (self.a[0] + (self.b[0] - self.a[0]) * k, self.a[1] + (self.b[1] - self.a[1]) * k)


@dataclass(frozen=True)
class _Contact:
    s: float
    genre: str               # POTEAU, VOILE ou POUTRE
    demi: float              # encombrement le long de l'axe
    autre: int = 0
    au_bout: bool = False
    autre_au_bout: bool = False

    @property
    def dur(self) -> bool:
        return self.genre != "POUTRE"


def _direction(a, b):
    longueur = math.dist(a, b)
    return (b[0] - a[0]) / longueur, (b[1] - a[1]) / longueur, longueur


def _croisement(p, pu, q, qu):
    """Abscisses (sur p, sur q) de l'intersection des deux droites et sinus de l'angle."""
    sinus = pu[0] * qu[1] - pu[1] * qu[0]
    if abs(sinus) <= SIN_PARALLELE:
        return None
    dx, dy = q[0] - p[0], q[1] - p[1]
    return (dx * qu[1] - dy * qu[0]) / sinus, (dx * pu[1] - dy * pu[0]) / sinus, abs(sinus)


def _contact_poteau(poutre: Resultat, u, poteau) -> tuple[_Contact, float] | None:
    """L'axe passe-t-il dans le contour du poteau (tourné ou non) ?"""
    angle = math.radians(poteau.angle)
    cos, sin = math.cos(angle), math.sin(angle)

    def local(p):
        dx, dy = p[0] - poteau.x, p[1] - poteau.y
        return dx * cos + dy * sin, -dx * sin + dy * cos

    depart, arrivee = local(poutre.a), local(poutre.b)
    demis = (poteau.b_cm / 200, poteau.h_cm / 200)
    t0, t1 = 0.0, 1.0
    for i in range(2):
        d = arrivee[i] - depart[i]
        limite = demis[i] + MARGE
        if abs(d) < 1e-9:
            if abs(depart[i]) > limite:
                return None
            continue
        x, y = sorted(((-limite - depart[i]) / d, (limite - depart[i]) / d))
        t0, t1 = max(t0, x), min(t1, y)
    if t0 > t1:
        return None
    rx, ry = poteau.x - poutre.a[0], poteau.y - poutre.a[1]
    s = min(max(rx * u[0] + ry * u[1], 0.0), poutre.longueur)
    ecart = abs(-rx * u[1] + ry * u[0])
    demi = (abs(u[0] * cos + u[1] * sin) * demis[0] + abs(-u[0] * sin + u[1] * cos) * demis[1])
    return _Contact(s, "POTEAU", demi), ecart


def _contacts_voiles(poutre: Resultat, u, voiles):
    contacts, le_long = [], []
    for voile in voiles:
        vx, vy, lv = _direction(voile.a, voile.b)
        demi = voile.e_cm / 200
        inter = _croisement(poutre.a, u, voile.a, (vx, vy))
        if inter:
            s, t, sinus = inter
            tol = demi / sinus + MARGE
            if -tol <= s <= poutre.longueur + tol and -(demi + MARGE) <= t <= lv + demi + MARGE:
                contacts.append(_Contact(min(max(s, 0.0), poutre.longueur), "VOILE", demi / sinus))
            continue
        ecarts, abscisses = [], []
        for p in (voile.a, voile.b):
            dx, dy = p[0] - poutre.a[0], p[1] - poutre.a[1]
            abscisses.append(dx * u[0] + dy * u[1])
            ecarts.append(abs(-dx * u[1] + dy * u[0]))
        if sum(ecarts) / 2 <= demi + MARGE:
            debut, fin = max(0.0, min(abscisses)), min(poutre.longueur, max(abscisses))
            if fin - debut > MARGE:
                le_long.append((debut, fin, demi))
    fusion: list[list[float]] = []
    for debut, fin, demi in sorted(le_long):
        if fusion and debut <= fusion[-1][1] + TOL_NOEUD:
            fusion[-1][1] = max(fusion[-1][1], fin)
        else:
            fusion.append([debut, fin, demi])
    return contacts, fusion


def _fusionner(axes):
    """Réunit les axes alignés, de même largeur, qui se touchent bout à bout."""
    axes = list(axes)
    i = 0
    while i < len(axes):
        a, b, largeur = axes[i]
        ux, uy, _ = _direction(a, b)
        for j in range(i + 1, len(axes)):
            c, d, autre = axes[j]
            vx, vy, _ = _direction(c, d)
            if autre != largeur or abs(ux * vy - uy * vx) > 0.001:
                continue
            communs = [(p, q) for p in (a, b) for q in (c, d) if math.dist(p, q) <= 0.01]
            if len(communs) == 1:
                p, q = communs[0]
                axes[i] = (b if p == a else a, d if q == c else c, largeur)
                del axes[j]
                break
        else:
            i += 1
    return axes


def _grouper(valeurs, tolerance):
    groupes: list[list] = []
    for v in sorted(valeurs, key=lambda x: x.s):
        if groupes and v.s - groupes[-1][-1].s <= tolerance:
            groupes[-1].append(v)
        else:
            groupes.append([v])
    return groupes


def _cotes(s, directs, longueurs_voile):
    """(nombre de côtés tenus par un poteau ou un voile, portée) autour de l'abscisse s."""
    points = [(c.s, c.dur) for c in directs]
    points += [(p, True) for debut, fin, _ in longueurs_voile for p in (debut, fin)]
    avant = [p for p in points if p[0] < s - TOL_NOEUD]
    apres = [p for p in points if p[0] > s + TOL_NOEUD]
    gauche, droite = max(avant, default=None), min(apres, default=None)
    tenus = sum(1 for p in (gauche, droite) if p and p[1])
    portee = droite[0] - gauche[0] if gauche and droite else math.inf
    return tenus, portee


def analyser(poutres, poteaux, voiles, inversions=frozenset()) -> list[Resultat]:
    """``inversions`` : ensemble de frozenset({n, m}) dont on inverse la porteuse."""
    axes = _fusionner((p.a, p.b, p.b_cm) for p in poutres)
    resultats = [Resultat(n, a, b, largeur, math.dist(a, b)) for n, (a, b, largeur) in enumerate(axes, 1)]
    directions = [_direction(r.a, r.b)[:2] for r in resultats]
    contacts: list[list[_Contact]] = []
    voiles_le_long = []

    for r, u in zip(resultats, directions):
        liste, le_long = _contacts_voiles(r, u, voiles)
        for poteau in poteaux:
            trouve = _contact_poteau(r, u, poteau)
            if trouve:
                liste.append(trouve[0])
                if trouve[1] > 0.01:
                    r.alertes.append(f"Axe décalé de {trouve[1] * 100:.0f} cm par rapport au poteau {poteau.numero}.")
        contacts.append(liste)
        voiles_le_long.append(le_long)

    for i, r in enumerate(resultats):
        for j, autre in enumerate(resultats):
            if i == j:
                continue
            inter = _croisement(r.a, directions[i], autre.a, directions[j])
            if not inter:
                continue
            s, t, _ = inter
            tol = max(r.b_cm, autre.b_cm) / 200 + MARGE
            if -tol <= s <= r.longueur + tol and -tol <= t <= autre.longueur + tol:
                contacts[i].append(_Contact(
                    min(max(s, 0.0), r.longueur), "POUTRE", autre.b_cm / 200, autre.numero,
                    au_bout=s <= tol or s >= r.longueur - tol,
                    autre_au_bout=t <= tol or t >= autre.longueur - tol,
                ))

    # Appuis certains : poteaux, voiles et poutres rencontrées à un bout
    directs = [[c for c in liste if c.dur or c.au_bout] for liste in contacts]

    for i, r in enumerate(resultats):
        appuis = list(directs[i])
        for c in contacts[i]:
            if c.dur or c.au_bout or c.autre_au_bout:
                continue
            if any(d.dur and abs(d.s - c.s) <= TOL_NOEUD for d in contacts[i]):
                continue
            j = c.autre - 1
            s_autre = next(x.s for x in contacts[j] if x.autre == r.numero)
            ici = _cotes(c.s, directs[i], voiles_le_long[i])
            la = _cotes(s_autre, directs[j], voiles_le_long[j])
            # La porteuse : mieux tenue par poteaux/voiles, sinon plus petite portée
            portee_par = (-la[0], la[1], c.autre) < (-ici[0], ici[1], r.numero)
            if frozenset((r.numero, c.autre)) in inversions:
                portee_par = not portee_par
            r.croisements.append(Croisement(c.autre, portee_par, ici[0] == la[0]))
            if portee_par:
                appuis.append(c)
        _travees(r, appuis, voiles_le_long[i])
        _barres(r, contacts[i], voiles_le_long[i])
    return resultats


def _travees(r: Resultat, appuis, le_long) -> None:
    points = []
    for groupe in _grouper(appuis, TOL_NOEUD):
        durs = [c for c in groupe if c.dur]
        retenus = durs or groupe
        points.append((sum(c.s for c in retenus) / len(retenus), max(c.demi for c in groupe)))
    r.appuis = [s for s, _ in points]
    for debut, fin, demi in le_long:
        points += [(debut, demi), (fin, demi)]
    points.sort()

    def sur_voile(x):
        return any(debut - 0.01 <= x <= fin + 0.01 for debut, fin, _ in le_long)

    if not points:
        r.travees = [Travee(0.0, r.longueur, False)]
        r.alertes.append("Aucun appui trouvé : calculée comme isostatique.")
    else:
        (premier, d1), (dernier, d2) = points[0], points[-1]
        if premier > max(d1 + TOL_NOEUD, LONGUEUR_MIN):
            r.travees.append(Travee(0.0, premier, True))
        for (x, _), (y, _) in zip(points, points[1:]):
            if y - x >= LONGUEUR_MIN and not sur_voile((x + y) / 2):
                r.travees.append(Travee(x, y, False))
        if r.longueur - dernier > max(d2 + TOL_NOEUD, LONGUEUR_MIN):
            r.travees.append(Travee(dernier, r.longueur, True))

    consoles = [t.longueur for t in r.travees if t.porte_a_faux]
    travees = [t.longueur for t in r.travees if not t.porte_a_faux]
    if not r.travees:
        r.type, r.critere = "Sur voile", "Posée sur un voile : non créée"
        return
    if consoles and not travees:
        r.type, r.critere = "Porte-à-faux", "L / 10"
        h = max(consoles) * RATIO_PORTE_A_FAUX
    elif consoles:
        r.type, r.critere = "Continue + console", "le plus grand de console / 10 et L max / 20"
        h = max(max(consoles) * RATIO_PORTE_A_FAUX, max(travees) * RATIO_CONTINUE)
    elif len(travees) == 1:
        r.type, r.critere = "Isostatique", "L / 15"
        h = travees[0] * RATIO_ISOSTATIQUE
    else:
        r.type, r.critere = "Continue", "L max / 20"
        h = max(travees) * RATIO_CONTINUE
    h_cm = math.ceil((h * 100 - 1e-6) / 5) * 5
    if h_cm > H_MAX_CM:
        r.alertes.append(f"Hauteur calculée de {h_cm} cm, limitée à {H_MAX_CM} cm.")
    r.h_cm = min(max(h_cm, H_MIN_CM), H_MAX_CM)


def _barres(r: Resultat, contacts, le_long) -> None:
    """Découpe du modèle : aux appuis et à chaque raccordement."""
    valeurs = [0.0, r.longueur, *(c.s for c in contacts), *(x for d, f, _ in le_long for x in (d, f))]
    noeuds: list[float] = []
    for v in sorted(valeurs):
        if not noeuds or v - noeuds[-1] > 0.02:
            noeuds.append(v)
    for x, y in zip(noeuds, noeuds[1:]):
        if any(debut - 0.01 <= (x + y) / 2 <= fin + 0.01 for debut, fin, _ in le_long):
            continue
        if y - x < LONGUEUR_MIN:
            r.alertes.append(f"Tronçon de {y - x:.2f} m non créé (moins de {LONGUEUR_MIN:.2f} m).")
            continue
        r.barres.append((x, y))
    r.raccords = [n for n in noeuds
                  if any(abs(c.s - n) <= 0.02 for c in contacts)
                  and all(abs(a - n) > TOL_NOEUD for a in r.appuis)]
