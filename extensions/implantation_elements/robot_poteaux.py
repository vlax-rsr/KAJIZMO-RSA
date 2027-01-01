"""Échanges avec Robot Structural Analysis (seul fichier qui utilise RobotOM)."""

from __future__ import annotations

import re
import subprocess
from collections import defaultdict
from dataclasses import dataclass, field
from itertools import product
from math import floor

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


class IndexNoeuds:
    """Recherche locale avec la même tolérance cartésienne que Robot._chercher."""

    def __init__(self, noeuds):
        self._cases = defaultdict(list)
        for ordre, noeud in enumerate(noeuds):
            _, x, y, z = noeud
            self._cases[self._cle(x, y, z)].append((ordre, noeud))

    @staticmethod
    def _cle(x, y, z):
        return floor(x / TOL), floor(y / TOL), floor(z / TOL)

    def chercher(self, x, y, z):
        a, b, c = self._cle(x, y, z)
        proches = [(ordre, n) for dx, dy, dz in product((-1, 0, 1), repeat=3)
                   for ordre, (n, nx, ny, nz) in self._cases.get((a + dx, b + dy, c + dz), ())
                   if abs(nx - x) < TOL and abs(ny - y) < TOL and abs(nz - z) < TOL]
        return [n for _, n in sorted(proches)]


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
    barres_ids: list[int] = field(default_factory=list)
    voiles_ids: list[int] = field(default_factory=list)
    dalles_ids: list[int] = field(default_factory=list)
    noeuds_ids: list[int] = field(default_factory=list)
    dalles_crees: int = 0
    dalles_ignores: int = 0
    etage_nom: str = ""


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
        if isinstance(noeuds, IndexNoeuds):
            return noeuds.chercher(x, y, z)
        return [n for n, nx, ny, nz in noeuds
                if abs(nx - x) < TOL and abs(ny - y) < TOL and abs(nz - z) < TOL]

    def deja_presents(
        self, poteaux, etage: Etage, *, noeuds=None, barres=None
    ) -> set[int]:
        """Numéros des poteaux du plan qui existent déjà dans cet étage."""
        if noeuds is None:
            noeuds = self._noeuds()
        if barres is None:
            barres = self._barres()
        if not isinstance(noeuds, IndexNoeuds):
            noeuds = IndexNoeuds(noeuds)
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

    def affecter_etage(self, etage: Etage, numeros: list[int]) -> None:
        """Affecte les numéros d'objets/barres créés à l'étage choisi dans Robot."""
        if not numeros:
            return
        structure = self.app.Project.Structure
        storeys = structure.Storeys
        cible = None
        for i in range(1, int(storeys.Count) + 1):
            st = storeys.Get(i)
            if str(st.Name) == etage.nom:
                cible = st
                break
        if cible is None:
            log.warning("Étage %r introuvable pour l'affectation de %s objet(s).", etage.nom, len(numeros))
            return

        # Utilise RobotSelection avec I_OT_OBJECT = -2 (indépendant de la langue : "1A134" FR / "1to134" EN)
        i_ot_object = -2
        try:
            a_retirer = set(int(n) for n in numeros)
            # Retire ces numéros des autres étages s'ils y ont été placés par défaut
            for i in range(1, int(storeys.Count) + 1):
                st = storeys.Get(i)
                if str(st.Name) == etage.nom:
                    continue
                texte = str(st.Objects or "").strip()
                if not texte:
                    continue
                sel = structure.Selections.Create(i_ot_object)
                sel.FromText(texte)
                changed = False
                for nid in a_retirer:
                    if sel.Contains(nid):
                        sel.ExcludeOne(nid)
                        changed = True
                if changed:
                    st.Objects = sel.ToText()

            # Ajoute ces numéros à l'étage cible
            sel_cible = structure.Selections.Create(i_ot_object)
            texte_cible = str(cible.Objects or "").strip()
            if texte_cible:
                sel_cible.FromText(texte_cible)
            for nid in a_retirer:
                sel_cible.AddOne(nid)
            cible.Objects = sel_cible.ToText()
            log.info("Affectation à l'étage %r : %s objet(s)", etage.nom, len(a_retirer))
        except Exception as err:  # noqa: BLE001
            log.warning("Affectation à l'étage %r impossible (%s).", etage.nom, err)

    def retirer_etage(self, etage_nom: str, numeros: list[int]) -> None:
        """Retire les numéros d'objets/barres indiqués de l'étage nommé dans Robot."""
        if not numeros or not etage_nom:
            return
        structure = self.app.Project.Structure
        storeys = structure.Storeys
        i_ot_object = -2
        try:
            a_retirer = set(int(n) for n in numeros)
            for i in range(1, int(storeys.Count) + 1):
                st = storeys.Get(i)
                if str(st.Name) != etage_nom:
                    continue
                texte = str(st.Objects or "").strip()
                if not texte:
                    return
                sel = structure.Selections.Create(i_ot_object)
                sel.FromText(texte)
                changed = False
                for nid in a_retirer:
                    if sel.Contains(nid):
                        sel.ExcludeOne(nid)
                        changed = True
                if changed:
                    st.Objects = sel.ToText()
                return
        except Exception as err:  # noqa: BLE001
            log.warning("Retrait de l'étage %r impossible (%s).", etage_nom, err)

    def annuler_lot(self, lot: dict) -> tuple[int, int, int, list[str]]:
        """Annule un lot d'implantation en ordre inverse sécurisé.

        Retourne ``(barres_supprimees, voiles_supprimes, noeuds_supprimes, erreurs)``.
        """
        structure = self.app.Project.Structure
        barres_ids = [int(x) for x in lot.get("barres_ids", ())]
        voiles_ids = [int(x) for x in lot.get("voiles_ids", ())]
        dalles_ids = [int(x) for x in lot.get("dalles_ids", ())]
        noeuds_ids = [int(x) for x in lot.get("noeuds_ids", ())]
        etage_nom = str(lot.get("etage_nom", ""))

        nb_barres = 0
        nb_voiles = 0
        nb_noeuds = 0
        erreurs: list[str] = []

        interactif = self.app.Interactive
        self.app.Interactive = 0
        try:
            # 1. Supprimer les barres (poutres + poteaux)
            for bid in reversed(barres_ids):
                try:
                    structure.Bars.Delete(bid)
                    nb_barres += 1
                except Exception as err:  # noqa: BLE001
                    erreurs.append(f"Barre {bid} : {err}")

            # 2. Supprimer les panneaux (voiles + dalles)
            for oid in reversed(voiles_ids + dalles_ids):
                try:
                    structure.Objects.Delete(oid)
                    nb_voiles += 1
                except Exception as err:  # noqa: BLE001
                    erreurs.append(f"Panneau {oid} : {err}")

            # 3. Retirer les IDs de l'étage
            self.retirer_etage(etage_nom, barres_ids + voiles_ids + dalles_ids)

            # 4. Ne supprimer que les nœuds du lot qui ne sont plus utilisés par aucune barre restante
            if noeuds_ids:
                utilises: set[int] = set()
                try:
                    bars_col = structure.Bars.GetAll()
                    for i in range(1, int(bars_col.Count) + 1):
                        b = bars_col.Get(i)
                        utilises.add(int(b.StartNode))
                        utilises.add(int(b.EndNode))
                except Exception:  # noqa: BLE001
                    utilises = set(noeuds_ids)  # prudence si lecture impossible

                for nid in reversed(noeuds_ids):
                    if nid in utilises:
                        continue
                    try:
                        structure.Nodes.Delete(nid)
                        nb_noeuds += 1
                    except Exception as err:  # noqa: BLE001
                        erreurs.append(f"Nœud {nid} : {err}")
        finally:
            self.app.Interactive = interactif
            self.app.Project.ViewMngr.Refresh()

        log.info(
            "Annulation lot %r : %s barre(s), %s voile(s), %s nœud(s) supprimé(s), %s erreur(s)",
            lot.get("label", ""),
            nb_barres,
            nb_voiles,
            nb_noeuds,
            len(erreurs),
        )
        return nb_barres, nb_voiles, nb_noeuds, erreurs

    def _charger_materiau(self, nom: str) -> None:
        if self._donnees(I_LT_MATERIAL, nom) is not None:
            return
        labels = self.app.Project.Structure.Labels
        etiquette = labels.Create(I_LT_MATERIAL, nom)
        etiquette.Data.LoadFromDBase(nom)
        labels.Store(etiquette)

    def creer(self, poteaux, etage: Etage, materiau: str) -> Bilan:
        bilan = Bilan(etage_nom=etage.nom)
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

            def noeud(x, y, z) -> tuple[int, bool]:
                existants = self._chercher(noeuds, x, y, z)
                if existants:
                    return existants[0], False
                numero = int(structure.Nodes.FreeNumber)
                structure.Nodes.Create(numero, x, y, z)
                noeuds.append((numero, x, y, z))
                return numero, True

            crees_ids: list[int] = []
            for p in a_creer:
                nouveaux_noeuds: list[int] = []
                barre_creee = False
                try:
                    b, h = (p.h_cm, p.b_cm) if INVERSER_B_H else (p.b_cm, p.h_cm)
                    if (b, h) not in sections:
                        sections[(b, h)] = self._preparer_section(b, h, materiau)
                    log.info("Poteau %s : (%s ; %s) %sx%s angle %s", p.numero, p.x, p.y, b, h, p.angle)
                    pied, pied_nouveau = noeud(p.x, p.y, etage.bas)
                    if pied_nouveau:
                        nouveaux_noeuds.append(pied)
                    tete, tete_nouveau = noeud(p.x, p.y, etage.haut)
                    if tete_nouveau:
                        nouveaux_noeuds.append(tete)
                    if pied == tete:
                        bilan.avertissements.append(f"Poteau {p.numero} : pied et tête confondus, ignoré.")
                        continue
                    numero = int(structure.Bars.FreeNumber)
                    structure.Bars.Create(numero, pied, tete)
                    barre_creee = True
                    crees_ids.append(numero)
                    bilan.barres_ids.append(numero)
                    bilan.noeuds_ids.extend(nouveaux_noeuds)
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
                    # Nettoyage des nœuds créés pour ce poteau si la barre n'a pas été créée
                    if not barre_creee:
                        for nid in nouveaux_noeuds:
                            try:
                                structure.Nodes.Delete(nid)
                                noeuds[:] = [item for item in noeuds if item[0] != nid]
                            except Exception:  # noqa: BLE001
                                pass
                    log.exception("Poteau %s : échec", p.numero)
                    bilan.erreurs.append(f"Poteau {p.numero} : {err}")
            self.affecter_etage(etage, crees_ids)
        finally:
            self.app.Interactive = interactif
            self.app.Project.ViewMngr.Refresh()
        return bilan
