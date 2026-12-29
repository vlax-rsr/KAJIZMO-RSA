"""Échanges avec Robot Structural Analysis (seul fichier qui utilise RobotOM)."""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field

from journal import log

# Passer à True si, dans Robot, les dimensions B et H apparaissent inversées
INVERSER_B_H = False

# Constantes RobotOM
I_LT_NODE_SUPPORT = 0
I_LT_BAR_SECTION = 3
I_LT_MATERIAL = 8
I_BST_STANDARD = 0
I_BSST_CONCR_COL_R = -108
I_BSCDV_COL_H = 0
I_BSCDV_COL_B = 1

APPUI = "Base"
BLOQUES = ("UX", "UY", "UZ")
LIBRES = ("RX", "RY", "RZ")
TOL = 0.005  # m


class ErreurRobot(RuntimeError):
    """Problème de connexion ou condition qui empêche d'écrire sans risque."""


@dataclass(frozen=True)
class Etage:
    nom: str
    bas: float
    haut: float
    est_base: bool


@dataclass
class Bilan:
    crees: int = 0
    ignores: int = 0
    appuis: int = 0
    voiles_crees: int = 0
    voiles_ignores: int = 0
    appuis_lineaires: int = 0
    poutres_creees: int = 0
    barres_creees: int = 0
    barres_ignorees: int = 0
    avertissements: list[str] = field(default_factory=list)
    erreurs: list[str] = field(default_factory=list)


def _instances_robot() -> int:
    sortie = subprocess.run(
        ["tasklist", "/FI", "IMAGENAME eq robot.exe", "/NH"],
        capture_output=True, text=True, errors="replace", check=False,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ).stdout
    return sum(1 for ligne in sortie.splitlines() if ligne.lower().startswith("robot.exe"))


def _elements(collection):
    for i in range(1, collection.Count + 1):
        yield collection.Get(i)


class Robot:
    def __init__(self, app=None) -> None:
        if app is None:
            instances = _instances_robot()
            if instances != 1:
                raise ErreurRobot(
                    f"Il faut exactement une instance de Robot ouverte (trouvé : {instances})."
                )
            from win32com.client import dynamic

            app = dynamic.Dispatch("Robot.Application")
        self.app = app

    # ---------------------------------------------------------------- lecture
    def etages(self) -> list[Etage]:
        serveur = self.app.Project.Structure.Storeys
        base = float(serveur.BaseLevel)
        liste = []
        for e in _elements(serveur):
            bas = float(e.Level)  # l'API renvoie la BASE de l'étage
            liste.append(Etage(str(e.Name), bas, bas + float(e.Height), abs(bas - base) < TOL))
        return liste

    def materiaux(self) -> list[str]:
        noms = self.app.Project.Structure.Labels.GetAvailableNames(I_LT_MATERIAL)
        liste = [str(n) for n in _elements(noms)]
        # Les bétons en tête de liste
        return sorted(liste, key=lambda n: (not re.match(r"(?i)BETON|C\d+/", n), n.upper()))

    def _noeuds(self) -> list[tuple[int, float, float, float]]:
        tous = self.app.Project.Structure.Nodes.GetAll()
        return [(int(n.Number), float(n.X), float(n.Y), float(n.Z)) for n in _elements(tous)]

    def _barres(self) -> set[frozenset[int]]:
        tous = self.app.Project.Structure.Bars.GetAll()
        return {frozenset((int(b.StartNode), int(b.EndNode))) for b in _elements(tous)}

    @staticmethod
    def _chercher(noeuds, x, y, z) -> list[int]:
        return [n for n, nx, ny, nz in noeuds
                if abs(nx - x) < TOL and abs(ny - y) < TOL and abs(nz - z) < TOL]

    def deja_presents(self, poteaux, etage: Etage) -> set[int]:
        """Numéros des poteaux du plan qui existent déjà dans cet étage."""
        noeuds, barres = self._noeuds(), self._barres()
        presents = set()
        for p in poteaux:
            pieds = self._chercher(noeuds, p.x, p.y, etage.bas)
            tetes = self._chercher(noeuds, p.x, p.y, etage.haut)
            if any(frozenset((a, b)) in barres for a in pieds for b in tetes):
                presents.add(p.numero)
        return presents

    # --------------------------------------------------------------- écriture
    def _donnees(self, type_label: int, nom: str):
        """Données d'une étiquette chargée dans le modèle, sinon None."""
        labels = self.app.Project.Structure.Labels
        try:
            if not labels.Exist(type_label, nom):
                return None
            etiquette = labels.Get(type_label, nom)
            return None if etiquette is None else etiquette.Data
        except Exception:  # noqa: BLE001
            return None

    def _preparer_appui(self, bilan: Bilan) -> None:
        donnees = self._donnees(I_LT_NODE_SUPPORT, APPUI)
        if donnees is not None:
            conforme = (all(getattr(donnees, d) for d in BLOQUES)
                        and not any(getattr(donnees, d) for d in LIBRES))
            if not conforme:
                bilan.avertissements.append(
                    f"L'appui « {APPUI} » existant a d'autres réglages que prévu : "
                    "il est utilisé sans être modifié. Vérifiez-le."
                )
            return
        labels = self.app.Project.Structure.Labels
        etiquette = labels.Create(I_LT_NODE_SUPPORT, APPUI)
        donnees = etiquette.Data
        for d in BLOQUES:
            setattr(donnees, d, -1)
        for d in LIBRES:
            setattr(donnees, d, 0)
        labels.Store(etiquette)
        bilan.avertissements.append(f"Appui « {APPUI} » créé dans le modèle.")

    def _preparer_section(self, b_cm: int, h_cm: int, materiau: str) -> str:
        """Retourne le nom d'une section conforme, en la créant au besoin."""
        labels = self.app.Project.Structure.Labels
        racine = f"C R{b_cm}x{h_cm}"
        for nom in (racine, f"{racine} {materiau}"):
            donnees = self._donnees(I_LT_BAR_SECTION, nom)
            if donnees is None:
                etiquette = labels.Create(I_LT_BAR_SECTION, nom)
                donnees = etiquette.Data
                donnees.Type = I_BST_STANDARD
                donnees.ShapeType = I_BSST_CONCR_COL_R
                donnees.MaterialName = materiau
                beton = donnees.Concrete
                beton.SetValue(I_BSCDV_COL_B, b_cm / 100)
                beton.SetValue(I_BSCDV_COL_H, h_cm / 100)
                beton.CalcGeometry()
                labels.Store(etiquette)
                return nom
            if (abs(float(donnees.Concrete.GetValue(I_BSCDV_COL_B)) - b_cm / 100) < TOL
                    and abs(float(donnees.Concrete.GetValue(I_BSCDV_COL_H)) - h_cm / 100) < TOL
                    and str(donnees.MaterialName) == materiau):
                return nom
        raise ErreurRobot(f"Des sections « {racine} » différentes existent déjà.")

    def _charger_materiau(self, nom: str) -> None:
        if self._donnees(I_LT_MATERIAL, nom) is not None:
            return
        labels = self.app.Project.Structure.Labels
        etiquette = labels.Create(I_LT_MATERIAL, nom)
        etiquette.Data.LoadFromDBase(nom)
        labels.Store(etiquette)

    def creer(self, poteaux, etage: Etage, materiau: str) -> Bilan:
        bilan = Bilan()
        structure = self.app.Project.Structure
        presents = self.deja_presents(poteaux, etage)  # relu juste avant d'écrire
        a_creer = [p for p in poteaux if p.numero not in presents]
        bilan.ignores = len(presents)
        if not a_creer:
            return bilan

        interactif = self.app.Interactive
        self.app.Interactive = 0  # évite les boîtes de dialogue bloquantes
        try:
            try:
                self._charger_materiau(materiau)
            except Exception as err:  # noqa: BLE001
                bilan.avertissements.append(
                    f"Matériau {materiau} non chargé explicitement ({err}). À vérifier."
                )
            if etage.est_base:
                self._preparer_appui(bilan)

            noeuds = self._noeuds()
            sections: dict[tuple[int, int], str] = {}

            def noeud(x, y, z) -> int:
                existants = self._chercher(noeuds, x, y, z)
                if existants:
                    return existants[0]
                numero = int(structure.Nodes.FreeNumber)
                structure.Nodes.Create(numero, x, y, z)
                noeuds.append((numero, x, y, z))
                return numero

            for p in a_creer:
                try:
                    b, h = (p.h_cm, p.b_cm) if INVERSER_B_H else (p.b_cm, p.h_cm)
                    if (b, h) not in sections:
                        sections[(b, h)] = self._preparer_section(b, h, materiau)
                    log.info("Poteau %s : (%s ; %s) %sx%s angle %s", p.numero, p.x, p.y, b, h, p.angle)
                    pied = noeud(p.x, p.y, etage.bas)
                    tete = noeud(p.x, p.y, etage.haut)
                    numero = int(structure.Bars.FreeNumber)
                    structure.Bars.Create(numero, pied, tete)
                    bilan.crees += 1
                    barre = structure.Bars.Get(numero)
                    barre.SetLabel(I_LT_BAR_SECTION, sections[(b, h)])
                    barre.Gamma = p.angle
                    barre.SetLabel(I_LT_MATERIAL, materiau)
                    lu = str(barre.GetLabelName(I_LT_MATERIAL))
                    if lu != materiau:
                        bilan.erreurs.append(f"Barre {numero} : matériau {lu!r} au lieu de {materiau!r}.")

                    if etage.est_base:
                        n = structure.Nodes.Get(pied)
                        if not n.HasLabel(I_LT_NODE_SUPPORT):
                            n.SetLabel(I_LT_NODE_SUPPORT, APPUI)
                            bilan.appuis += 1
                        elif str(n.GetLabelName(I_LT_NODE_SUPPORT)) != APPUI:
                            bilan.avertissements.append(
                                f"Nœud {pied} : autre appui conservé "
                                f"({n.GetLabelName(I_LT_NODE_SUPPORT)})."
                            )
                except Exception as err:  # noqa: BLE001
                    log.exception("Poteau %s : échec", p.numero)
                    bilan.erreurs.append(f"Poteau {p.numero} : {err}")
        finally:
            self.app.Interactive = interactif
            self.app.Project.ViewMngr.Refresh()
        return bilan
