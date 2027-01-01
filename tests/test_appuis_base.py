"""L’analyse des appuis ne parcourt que les nœuds à la cote de base."""

import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT / "src", ROOT / "extensions" / "verification_modele"):
    sys.path.insert(0, str(path))

from appuis_base import NOEUD, VOILE, analyser_base, creer_appuis


class Node:
    def __init__(self, number, z, support=""):
        self.Number, self.Z = number, z
        self.X = self.Y = 0
        self.support = support
        self.reads = 0

    def HasLabel(self, _kind):
        self.reads += 1
        return bool(self.support)

    def GetLabelName(self, _kind):
        return self.support

    def SetLabel(self, _kind, name):
        self.support = name


def make_structure(nodes):
    collection = SimpleNamespace(Count=len(nodes), Get=lambda i: nodes[i - 1])
    return SimpleNamespace(
        Nodes=SimpleNamespace(GetAll=lambda: collection, Get=lambda n: next(x for x in nodes if x.Number == n)),
        Objects=SimpleNamespace(GetAll=lambda: SimpleNamespace(Count=0)),
        Labels=SimpleNamespace(Exist=lambda *_: True),
    )


def test_analyse_uniquement_les_noeuds_a_la_cote():
    nodes = [Node(1, 0), Node(2, 3), Node(3, 0.01, "Base"), Node(4, -3)]
    result = analyser_base(make_structure(nodes), 0)
    assert [e.numero for e in result] == [1, 3]
    assert [n.reads for n in nodes] == [1, 0, 1, 0]
    assert result[0].manquant and not result[1].manquant


def test_creation_revalide_seulement_les_noeuds_selectionnes():
    nodes = [Node(1, 0), Node(2, 3), Node(3, 0, "Existant")]
    structure = make_structure(nodes)
    structure.Nodes.GetAll = lambda: (_ for _ in ()).throw(AssertionError("lecture globale"))
    count, errors = creer_appuis(structure, {(NOEUD, i, 0) for i in (1, 2, 3)}, 0, "Base")
    assert count == 1 and len(errors) == 2
    assert [n.support for n in nodes] == ["Base", "", "Existant"]


def test_voile_base_analyse_et_creation_sur_bord_inferieur():
    points = [(0, 0, 0), (4, 0, 0), (4, 0, 3), (0, 0, 3)]
    segments = [SimpleNamespace(P1=SimpleNamespace(X=x, Y=y, Z=z)) for x, y, z in points]
    edges = [Node(i + 1, 0) for i in range(4)]
    wall = SimpleNamespace(Number=12, Main=SimpleNamespace(
        Geometry=SimpleNamespace(Type=2, Segments=SimpleNamespace(
            Count=4, Get=lambda i: segments[i - 1])),
        Edges=SimpleNamespace(Get=lambda i: edges[i - 1])), Update=lambda: None)
    structure = make_structure([Node(1, 0)])
    structure.Objects = SimpleNamespace(GetAll=lambda: SimpleNamespace(Count=1, Get=lambda _: wall),
                                        Get=lambda _: wall)
    result = analyser_base(structure, 0)
    assert [e.cle for e in result] == [(NOEUD, 1, 0), (VOILE, 12, 1)]
    count, errors = creer_appuis(structure, {(VOILE, 12, 1), (VOILE, 12, 3)}, 0, "Base")
    assert count == 1 and len(errors) == 1
    assert [e.support for e in edges] == ["Base", "", "", ""]
