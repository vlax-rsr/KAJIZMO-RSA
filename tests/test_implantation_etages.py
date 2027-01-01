"""Tests unitaires : affectation des éléments créés à l'étage choisi."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

PROJECT_ROOT = Path(__file__).resolve().parents[1]
EXT_IMP = PROJECT_ROOT / "extensions" / "implantation_elements"
if str(EXT_IMP) not in sys.path:
    sys.path.insert(0, str(EXT_IMP))

from robot_poteaux import Etage, Robot


class _FakeSelection:
    def __init__(self) -> None:
        self._items: set[int] = set()

    def FromText(self, text: str) -> None:
        self._items = set()
        for part in text.split():
            if part.isdigit():
                self._items.add(int(part))

    def Contains(self, nid: int) -> bool:
        return nid in self._items

    def ExcludeOne(self, nid: int) -> None:
        self._items.discard(nid)

    def AddOne(self, nid: int) -> None:
        self._items.add(nid)

    def ToText(self) -> str:
        return " ".join(str(x) for x in sorted(self._items))


class _FakeStoreys:
    def __init__(self, items) -> None:
        self._items = items

    @property
    def Count(self) -> int:
        return len(self._items)

    def Get(self, idx: int):
        return self._items[idx - 1]


def test_affecter_etage_deplace_les_nouveaux_objets_vers_etage_cible() -> None:
    st_rdc = SimpleNamespace(Name="RDC", Objects="1 2 10 11")
    st_et1 = SimpleNamespace(Name="Etage 1", Objects="20")
    structure = SimpleNamespace(
        Storeys=_FakeStoreys([st_rdc, st_et1]),
        Selections=SimpleNamespace(Create=lambda _t: _FakeSelection()),
    )
    app = SimpleNamespace(Project=SimpleNamespace(Structure=structure))
    robot = Robot(app=app)

    robot.affecter_etage(Etage("Etage 1", 0.0, 3.5, False), [10, 11])

    assert st_rdc.Objects == "1 2"
    assert st_et1.Objects == "10 11 20"


def test_annuler_lot_supprime_en_ordre_inverse_et_garde_noeuds_utilises() -> None:
    deleted_bars: list[int] = []
    deleted_objs: list[int] = []
    deleted_nodes: list[int] = []

    class _Col:
        def __init__(self, items) -> None:
            self._items = items

        @property
        def Count(self) -> int:
            return len(self._items)

        def Get(self, idx: int):
            return self._items[idx - 1]

    # Nœud 101 reste utilisé par une barre préexistante (99) -> ne doit PAS être supprimé
    st_et1 = SimpleNamespace(Name="Etage 1", Objects="10 11 20")
    structure = SimpleNamespace(
        Bars=SimpleNamespace(
            Delete=lambda bid: deleted_bars.append(bid),
            GetAll=lambda: _Col([SimpleNamespace(StartNode=101, EndNode=5)]),
        ),
        Objects=SimpleNamespace(Delete=lambda oid: deleted_objs.append(oid)),
        Nodes=SimpleNamespace(Delete=lambda nid: deleted_nodes.append(nid)),
        Storeys=_FakeStoreys([st_et1]),
        Selections=SimpleNamespace(Create=lambda _t: _FakeSelection()),
    )
    app = SimpleNamespace(
        Interactive=1,
        Project=SimpleNamespace(
            Structure=structure,
            ViewMngr=SimpleNamespace(Refresh=lambda: None),
        ),
    )
    robot = Robot(app=app)

    nb_b, nb_v, nb_n, errs = robot.annuler_lot(
        {
            "label": "Test lot",
            "etage_nom": "Etage 1",
            "barres_ids": [10, 11],
            "voiles_ids": [20],
            "dalles_ids": [30],
            "noeuds_ids": [101, 102],
        }
    )

    assert (nb_b, nb_v, nb_n, errs) == (2, 2, 1, [])
    assert deleted_bars == [11, 10]
    assert deleted_objs == [30, 20]
    assert deleted_nodes == [102]
    assert st_et1.Objects == ""
    assert app.Interactive == 1


def test_nettoyer_contour_et_aire_polygone() -> None:
    from lecture_dwg import _aire_polygone, _nettoyer_contour

    brut = [
        (0.0, 0.0),
        (2.0, 0.0),  # point colinéaire redondant
        (4.0, 0.0),
        (4.0, 0.002),  # quasi-doublon
        (4.0, 3.0),
        (0.0, 3.0),
        (0.0, 0.0),  # point de fermeture
    ]
    propre = _nettoyer_contour(brut)
    assert len(propre) == 4
    assert abs(_aire_polygone(propre) - 12.0) < 1e-6


def test_dalle_deja_presente() -> None:
    from lecture_dwg import DallePlan
    from robot_dalles import _deja_presente

    dalle = DallePlan("D1", ((0.0, 0.0), (4.0, 0.0), (4.0, 3.0), (0.0, 3.0)), 12.0)
    existantes = [(3.5, 2.0, 1.5, 12.0)]
    assert _deja_presente(dalle, 3.5, existantes) is True
    assert _deja_presente(dalle, 7.0, existantes) is False
    assert _deja_presente(dalle, 3.5, [(3.5, 2.0, 1.5, 20.0)]) is False
