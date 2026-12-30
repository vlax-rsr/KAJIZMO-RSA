"""Tests unitaires de l'extension verification_modele (nœuds isolés)."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
EXT_DIR = PROJECT_ROOT / "extensions" / "verification_modele"
for p in (str(SRC_DIR), str(EXT_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from checker import I_GOT_CONTOUR, analyser_noeuds_isoles, supprimer_noeuds


class _Col:
    def __init__(self, items):
        self._items = items

    @property
    def Count(self) -> int:
        return len(self._items)

    def Get(self, idx: int):
        return self._items[idx - 1]


def _node(nid: int, x: float, y: float, z: float, supported: bool = False):
    return SimpleNamespace(
        Number=nid,
        X=x,
        Y=y,
        Z=z,
        HasLabel=lambda _lt: 1 if supported else 0,
    )


def _bar(a: int, b: int):
    return SimpleNamespace(StartNode=a, EndNode=b)


def _panel(pts: list[tuple[float, float, float]]):
    segs = [SimpleNamespace(P1=SimpleNamespace(X=x, Y=y, Z=z)) for x, y, z in pts]
    geom = SimpleNamespace(Type=I_GOT_CONTOUR, Segments=_Col(segs))
    return SimpleNamespace(Main=SimpleNamespace(Geometry=geom))


def test_analyser_noeuds_isoles_distingue_barres_voiles_dalles_et_isoles() -> None:
    nodes = [
        _node(1, 0.0, 0.0, 0.0),           # sur barre
        _node(2, 0.0, 0.0, 3.0),           # sur barre
        _node(3, 3.0, 0.0, 3.0),           # sur voile vertical
        _node(4, 3.0, 2.5, 3.0),           # sur dalle horizontale
        _node(5, 10.0, 10.0, 3.5, False),  # isolé sans appui
        _node(6, 12.0, 10.0, 0.0, True),   # isolé avec appui
    ]
    bars = [_bar(1, 2)]
    panels = [
        _panel([(0, 0, 0), (6, 0, 0), (6, 0, 3), (0, 0, 3)]),   # voile
        _panel([(0, 0, 3), (6, 0, 3), (6, 5, 3), (0, 5, 3)]),   # dalle
    ]
    structure = SimpleNamespace(
        Nodes=SimpleNamespace(GetAll=lambda: _Col(nodes)),
        Bars=SimpleNamespace(GetAll=lambda: _Col(bars)),
        Objects=SimpleNamespace(GetAll=lambda: _Col(panels)),
    )

    rep = analyser_noeuds_isoles(structure)
    assert rep.total_noeuds == 6
    assert rep.total_barres == 1
    assert rep.total_panneaux == 2
    assert [n.id for n in rep.noeuds_isoles] == [5, 6]
    assert rep.noeuds_isoles[0].a_appui is False
    assert rep.noeuds_isoles[1].a_appui is True


def test_supprimer_noeuds_compte_et_collecte_erreurs() -> None:
    deleted: list[int] = []

    def _delete(nid: int) -> None:
        if nid == 99:
            raise RuntimeError("verrouillé")
        deleted.append(nid)

    structure = SimpleNamespace(Nodes=SimpleNamespace(Delete=_delete))
    ok, errs = supprimer_noeuds(structure, [5, 99, 6])
    assert ok == 2
    assert deleted == [5, 6]
    assert len(errs) == 1
    assert "99" in errs[0]
