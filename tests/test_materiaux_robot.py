"""Tests de l’uniformisation avec une simulation de RobotOM."""

import sys
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "extensions" / "verification_modele"))
from materiaux_robot import MateriauxRobot


class Collection:
    def __init__(self, items):
        self.items = list(items)

    @property
    def Count(self):
        return len(self.items)

    def Get(self, index):
        return self.items[index - 1]


class Labels:
    def __init__(self):
        self.data = {
            (8, "C25"): SimpleNamespace(MaterialName="C25"),
            (3, "P30"): SimpleNamespace(MaterialName="C25", width=0.3),
            (2, "D20"): SimpleNamespace(MaterialName="C25", thickness=0.2),
        }

    def GetAvailableNames(self, _type):
        return ("C25", "C30")

    def GetMany(self, _type):
        return Collection([SimpleNamespace(Name="C25")])

    def Exist(self, type_label, name):
        return (type_label, name) in self.data

    def Get(self, type_label, name):
        return SimpleNamespace(Data=self.data[type_label, name])

    def Create(self, type_label, name):
        data = SimpleNamespace(LoadFromDBase=lambda _name: None)
        return SimpleNamespace(Data=data, key=(type_label, name))

    def CreateLike(self, type_label, name, source):
        return SimpleNamespace(Data=deepcopy(self.data[type_label, source]), key=(type_label, name))

    def Store(self, label):
        self.data[label.key] = label.Data


class Element:
    def __init__(self, number, labels, fail=False, geometry=2):
        self.Number = number
        self.Main = SimpleNamespace(Geometry=SimpleNamespace(Type=geometry))
        self.labels = dict(labels)
        self.fail = fail
        self.updated = False

    def HasLabel(self, kind):
        return kind in self.labels

    def GetLabelName(self, kind):
        return self.labels[kind]

    def SetLabel(self, kind, name):
        if self.fail:
            raise RuntimeError("élément verrouillé")
        self.labels[kind] = name

    def Update(self):
        self.updated = True


def make_service(bars, panels):
    labels = Labels()
    structure = SimpleNamespace(
        Labels=labels,
        Bars=SimpleNamespace(GetAll=lambda: Collection(bars), Get=lambda n: next(b for b in bars if b.Number == n)),
        Objects=SimpleNamespace(GetAll=lambda: Collection(panels), Get=lambda n: next(p for p in panels if p.Number == n)),
    )
    app = SimpleNamespace(Project=SimpleNamespace(Structure=structure), Interactive=-1)
    return MateriauxRobot(app, {
        "I_LT_MATERIAL": 8, "I_LT_BAR_SECTION": 3, "I_LT_PANEL_THICKNESS": 2,
    }), app, labels


def test_uniformise_sans_modifier_les_attributs_partages():
    bars = [Element(1, {3: "P30", 8: "C25"}), Element(2, {3: "P30", 8: "C25"})]
    panel = Element(3, {2: "D20"})
    service, app, labels = make_service(bars, [Element(1, {}, geometry=1), panel])
    result = service.appliquer("C30")
    assert result.modifies == 3 and not result.erreurs
    assert bars[0].labels[3] == bars[1].labels[3] == "P30"
    assert labels.data[3, "P30"].MaterialName == "C25"
    assert labels.data[3, bars[0].labels[3]].width == 0.3
    assert labels.data[2, panel.labels[2]].thickness == 0.2 and panel.updated
    assert app.Interactive == -1
    again = service.appliquer("C30")
    assert again.conformes == 3 and again.modifies == 0 and not again.erreurs


def test_erreur_partielle_et_restauration_du_mode():
    bars = [Element(1, {3: "P30", 8: "C25"}, fail=True), Element(2, {3: "P30", 8: "C25"})]
    service, app, _ = make_service(bars, [Element(4, {})])
    result = service.appliquer("C30")
    assert result.modifies == 1 and len(result.erreurs) == 2
    assert app.Interactive == -1


def test_refuse_un_materiau_inconnu_avant_ecriture():
    import pytest

    service, app, labels = make_service([Element(1, {3: "P30"})], [])
    with pytest.raises(ValueError):
        service.appliquer("inconnu")
    assert len(labels.data) == 3 and app.Interactive == -1
