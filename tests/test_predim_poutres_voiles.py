"""Tests : prise en compte des voiles comme appuis dans le prédimensionnement des poutres."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
EXT_POUTRES = PROJECT_ROOT / "extensions" / "predim_poutres"
for p in (str(SRC_DIR), str(EXT_POUTRES)):
    if p not in sys.path:
        sys.path.insert(0, p)

from kajizmo_core.domain.models.poteaux import (
    Barre,
    Materiau,
    ModeleStructurel,
    Niveau,
    Noeud,
    Section,
)
from kajizmo_core.infrastructure.robot.robot_structure_extractor import (
    I_GOT_CONTOUR,
    _extraire_noeuds_voiles,
)
from predim_poutre import analyser_files_poutres


def _barre(bid: int, n1: Noeud, n2: Noeud, longueur: float) -> Barre:
    return Barre(
        id=bid,
        noeud_debut=n1,
        noeud_fin=n2,
        longueur_m=longueur,
        section=Section("P25x40", 25.0, 40.0),
        materiau=Materiau("BETON25", 25.0),
    )


def test_poutre_entre_poteau_et_voile_est_isostatique() -> None:
    n1 = Noeud(1, 0.0, 0.0, 3.0)
    n2 = Noeud(2, 4.5, 0.0, 3.0)
    modele = ModeleStructurel(
        nom_projet="test.rtd",
        noeuds=(n1, n2),
        barres=(_barre(10, n1, n2, 4.5),),
        niveaux=(Niveau("RDC", 0.0, 3.0),),
        poteaux=(),
        noeuds_appuyes=frozenset({1}),
        noeuds_voiles=frozenset({2}),
    )
    files = analyser_files_poutres(modele)
    assert len(files) == 1
    assert files[0].typologie == "Isostatique"


def test_poutre_sur_voile_intermediaire_est_continue() -> None:
    n1 = Noeud(1, 0.0, 0.0, 3.0)
    n2 = Noeud(2, 4.0, 0.0, 3.0)
    n3 = Noeud(3, 8.0, 0.0, 3.0)
    modele = ModeleStructurel(
        nom_projet="test.rtd",
        noeuds=(n1, n2, n3),
        barres=(_barre(1, n1, n2, 4.0), _barre(2, n2, n3, 4.0)),
        niveaux=(Niveau("RDC", 0.0, 3.0),),
        poteaux=(),
        noeuds_appuyes=frozenset({1, 3}),
        noeuds_voiles=frozenset({2}),
    )
    files = analyser_files_poutres(modele)
    assert len(files) == 1
    assert files[0].typologie == "Continue"
    assert len(files[0].travees) == 2
    assert files[0].h_indicative_cm == 20.0  # 4.0 / 20 = 20 cm


class _FakeCollection:
    def __init__(self, items):
        self._items = items

    @property
    def Count(self) -> int:
        return len(self._items)

    def Get(self, idx: int):
        return self._items[idx - 1]


def _fake_panel(points: list[tuple[float, float, float]]):
    segs = [SimpleNamespace(P1=SimpleNamespace(X=x, Y=y, Z=z)) for x, y, z in points]
    geom = SimpleNamespace(Type=I_GOT_CONTOUR, Segments=_FakeCollection(segs))
    return SimpleNamespace(Main=SimpleNamespace(Geometry=geom))


def test_extraire_noeuds_voiles_ignore_dalles_et_detecte_voiles() -> None:
    voile = _fake_panel([(0, 0, 0), (6, 0, 0), (6, 0, 3), (0, 0, 3)])
    dalle = _fake_panel([(0, 0, 3), (6, 0, 3), (6, 5, 3), (0, 5, 3)])
    structure = SimpleNamespace(Objects=SimpleNamespace(GetAll=lambda: _FakeCollection([voile, dalle])))

    nodes = {
        1: Noeud(1, 3.0, 0.0, 3.0),  # milieu de la tête du voile -> OUI
        2: Noeud(2, 3.0, 2.5, 3.0),  # milieu de la dalle -> NON
        3: Noeud(3, 6.0, 0.0, 3.0),  # angle du voile -> OUI
    }
    found = _extraire_noeuds_voiles(structure, nodes)
    assert found == {1, 3}
