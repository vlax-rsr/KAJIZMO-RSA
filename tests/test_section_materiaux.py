"""Comportement de la carte sans connexion à Robot."""

import os
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication, QMessageBox

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT / "src", ROOT / "extensions" / "verification_modele"):
    sys.path.insert(0, str(path))

import section_materiaux
from materiaux_robot import BilanMateriaux


def test_carte_repliee_depliee_et_confirmation(monkeypatch):
    app = QApplication.instance() or QApplication([])
    labels = SimpleNamespace(GetAvailableNames=lambda _: ("C25", "C30"),
                             GetMany=lambda _: SimpleNamespace(Count=0))
    robot = SimpleNamespace(Project=SimpleNamespace(Structure=SimpleNamespace(Labels=labels)))
    context = SimpleNamespace(connector=SimpleNamespace(application=robot),
                              is_connected_fn=lambda: True, report_progress_fn=lambda *_: None)
    calls = []

    class Service:
        def __init__(self, _app):
            pass

        def appliquer(self, name):
            calls.append(name)
            return BilanMateriaux(modifies=2)

    monkeypatch.setattr(section_materiaux, "MateriauxRobot", Service)
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.No)
    card = section_materiaux.SectionMateriaux(context)
    assert card._details.isHidden() and not card._apply.isEnabled()
    card.set_connected(True)
    card._toggle()
    assert not card._details.isHidden() and card._material.count() == 3
    assert card._subtitle.isHidden()
    card._material.setCurrentIndex(2)
    assert card._apply.isEnabled()
    card._appliquer()
    assert not calls
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Yes)
    changed = []
    card.model_status_changed.connect(lambda: changed.append(True))
    card._appliquer()
    assert calls == ["C30"] and changed
    assert not card._result.text()
    logged = []
    monkeypatch.setattr(section_materiaux, "_journaliser_erreur", lambda message: logged.append(message))
    monkeypatch.setattr(Service, "appliquer", lambda self, name: BilanMateriaux(erreurs=["Barre 42 : échec"]))
    card._appliquer()
    assert card._result.text() == section_materiaux.MESSAGE_ERREUR
    assert "Barre 42" not in card._result.text() and "Barre 42" in logged[0]
    card._toggle()
    assert card._details.isHidden() and card._subtitle.text() == section_materiaux.MESSAGE_ERREUR
    card.set_connected(False)
    assert not card._apply.isEnabled()
    card.deleteLater()
    app.processEvents()
