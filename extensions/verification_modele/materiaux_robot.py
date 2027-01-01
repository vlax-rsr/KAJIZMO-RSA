"""Uniformisation des matériaux des barres et panneaux du modèle Robot actif."""

from __future__ import annotations

from dataclasses import dataclass, field
from uuid import uuid4

from conversion_bardages import robot_constants

I_GOT_CONTOUR = 2  # Les objets Robot comprennent aussi les barres.


@dataclass
class BilanMateriaux:
    modifies: int = 0
    conformes: int = 0
    erreurs: list[str] = field(default_factory=list)


def _noms(collection) -> list[str]:
    if isinstance(collection, (tuple, list)):
        return [str(n) for n in collection if str(n).strip()]
    return [str(collection.Get(i)) for i in range(1, int(collection.Count) + 1)
            if str(collection.Get(i)).strip()]


def noms_disponibles(labels, material: int) -> list[str]:
    noms = set(_noms(labels.GetAvailableNames(material)))
    # Les matériaux personnalisés du projet peuvent être absents de la base active.
    projet = labels.GetMany(material)
    noms.update(str(projet.Get(i).Name) for i in range(1, int(projet.Count) + 1))
    return sorted((n for n in noms if n.strip()), key=str.casefold)


class MateriauxRobot:
    """Les attributs partagés sont copiés pour conserver leurs autres propriétés."""

    def __init__(self, app, constants: dict[str, int] | None = None) -> None:
        self.app = app
        self.structure = app.Project.Structure
        self.labels = self.structure.Labels
        self.constants = constants if constants is not None else robot_constants(app)
        self.material = self.constants["I_LT_MATERIAL"]
        self.section = self.constants["I_LT_BAR_SECTION"]
        self.thickness = self.constants["I_LT_PANEL_THICKNESS"]

    def disponibles(self) -> list[str]:
        return noms_disponibles(self.labels, self.material)

    def _assurer_materiau(self, nom: str) -> None:
        if self.labels.Exist(self.material, nom):
            return
        label = self.labels.Create(self.material, nom)
        label.Data.LoadFromDBase(nom)
        self.labels.Store(label)
        if not self.labels.Exist(self.material, nom):
            raise ValueError(f"Matériau « {nom} » introuvable dans le projet.")

    def _copie(self, type_label: int, source: str, nom: str) -> str:
        # CreateLike copie aussi les paramètres propres aux sections et épaisseurs.
        for _ in range(10):
            destination = f"KAJIZMO_{uuid4().hex[:12]}"
            if not self.labels.Exist(type_label, destination):
                break
        else:
            raise RuntimeError("Impossible de réserver un nom d’attribut.")
        label = self.labels.CreateLike(type_label, destination, source)
        label.Data.MaterialName = nom
        self.labels.Store(label)
        if str(self.labels.Get(type_label, destination).Data.MaterialName) != nom:
            raise ValueError(f"Matériau non confirmé pour « {destination} ».")
        return destination

    def appliquer(self, nom: str) -> BilanMateriaux:
        if not nom or nom not in self.disponibles():
            raise ValueError("Sélectionnez un matériau disponible dans Robot.")
        bilan = BilanMateriaux()
        # Lire les deux collections avant toute écriture pour éviter une application incomplète
        # si l’accès à l’une des collections échoue.
        bars = self.structure.Bars.GetAll()
        objects = self.structure.Objects.GetAll()
        bar_ids = [int(bars.Get(i).Number) for i in range(1, int(bars.Count) + 1)]
        obj_ids = [int(objects.Get(i).Number) for i in range(1, int(objects.Count) + 1)]
        if not bar_ids and not obj_ids:
            return bilan
        previous = self.app.Interactive
        copies: dict[tuple[int, str], str] = {}
        try:
            self.app.Interactive = 0
            self._assurer_materiau(nom)
            for kind, ids, server, label_type in (
                ("Barre", bar_ids, self.structure.Bars, self.section),
                ("Objet", obj_ids, self.structure.Objects, self.thickness),
            ):
                for number in ids:
                    try:
                        element = server.Get(number)
                        if kind == "Objet" and int(element.Main.Geometry.Type) != I_GOT_CONTOUR:
                            continue  # Les barres sont déjà traitées par Structure.Bars.
                        has_label = kind == "Objet" and bool(element.HasLabel(label_type))
                        if not has_label and kind == "Objet":
                            # Un contour ou bardage sans épaisseur n’a pas de matériau structural.
                            bilan.erreurs.append(f"Objet {number} : aucune épaisseur structurale.")
                            continue
                        changed = False
                        if has_label and kind == "Objet":
                            source = str(element.GetLabelName(label_type))
                            data = self.labels.Get(label_type, source).Data
                            if str(data.MaterialName) != nom:
                                key = (label_type, source)
                                if key not in copies:
                                    copies[key] = self._copie(label_type, source, nom)
                                element.SetLabel(label_type, copies[key])
                                if str(element.GetLabelName(label_type)) != copies[key]:
                                    raise ValueError("Attribut non confirmé par Robot.")
                                changed = True
                        if kind == "Barre":
                            # Robot permet d’affecter le matériau à la barre directement.
                            # La section et ses propriétés restent inchangées.
                            actual = (str(element.GetLabelName(self.material))
                                      if bool(element.HasLabel(self.material)) else "")
                            if actual != nom:
                                element.SetLabel(self.material, nom)
                                changed = True
                            if str(element.GetLabelName(self.material)) != nom:
                                raise ValueError("Matériau de barre non confirmé par Robot.")
                        else:
                            if changed:
                                element.Update()
                            current = str(element.GetLabelName(label_type))
                            if str(self.labels.Get(label_type, current).Data.MaterialName) != nom:
                                raise ValueError("Matériau de panneau non confirmé par Robot.")
                        if changed:
                            bilan.modifies += 1
                        else:
                            bilan.conformes += 1
                    except Exception as err:  # noqa: BLE001
                        bilan.erreurs.append(f"{kind} {number} : {err}")
        finally:
            try:
                self.app.Interactive = previous
            except Exception as err:  # noqa: BLE001
                bilan.erreurs.append(f"Restauration du mode interactif impossible : {err}")
        return bilan
