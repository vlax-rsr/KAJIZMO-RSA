"""L’index conserve les résultats et l’ordre de la recherche Robot existante."""

import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "extensions" / "implantation_elements"))
from robot_poteaux import IndexNoeuds, Robot, TOL


def test_index_identique_a_la_recherche_lineaire():
    rng = random.Random(42)
    nodes = [(i, *(rng.uniform(-0.02, 0.02) for _ in range(3))) for i in range(500)]
    nodes += [(501, 0, 0, 0), (502, TOL, 0, 0), (503, -TOL, 0, 0)]
    index = IndexNoeuds(nodes)
    for point in [(0, 0, 0), (TOL, 0, 0), (-TOL, 0, 0)] + [n[1:] for n in nodes[:100]]:
        assert Robot._chercher(index, *point) == Robot._chercher(nodes, *point)


def test_connexion_sans_plan_ne_lit_pas_tous_les_elements(monkeypatch):
    import os
    from types import SimpleNamespace

    import pytest

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    from interface import Fenetre
    from robot_poteaux import Etage

    app = QApplication.instance() or QApplication([])
    robot = SimpleNamespace(etages=lambda: [Etage("RDC", 0, 3, True)], materiaux=lambda: ["C30"])
    window = Fenetre(fabrique_robot=lambda: robot, auto_connect=False)
    monkeypatch.setattr(window, "_recharger_cache_robot", lambda: pytest.fail("Lecture prématurée"))
    window.connecter()
    assert window._cache_robot is None
    assert window.liste_materiaux.currentText() == "C30"
    window.deleteLater()
    app.processEvents()
