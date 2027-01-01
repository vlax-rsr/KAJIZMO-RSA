"""Extension KAJIZMO-RSA : Implantation des éléments (DWG -> Robot)."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QVBoxLayout, QWidget

from interface import Fenetre
from journal import demarrer
from robot_poteaux import Robot


class ImplantationTab(QWidget):
    """Adaptateur d'onglet reliant ``interface.Fenetre`` au ``RobotConnector`` du noyau."""

    model_status_changed = Signal()

    def __init__(self, context) -> None:
        super().__init__()
        self._context = context
        demarrer(context.logs_dir / "implantation.log")

        def _fabrique_robot():
            if not context.is_connected_fn():
                raise RuntimeError("Connectez d'abord KAJIZMO-RSA à Robot.")
            return Robot(app=context.connector.application)

        self._inner = Fenetre(
            fabrique_robot=_fabrique_robot,
            auto_connect=False,
            progress_callback=context.report_progress_fn,
        )
        # Masquer le titre de fenêtre autonome et intégrer directement
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._inner)

    def set_connected(self, connected: bool) -> None:
        # La lecture du modèle est effectuée par on_refresh à l'ouverture de l'onglet.
        if not connected:
            self._inner._robot = None
            self._inner._etages = []
            self._inner._cache_robot = None
            self._inner._historique.clear()
            self._inner._maj_bouton_annuler()
            self._inner.etat_robot.setText("Non connecté — utilisez « Connecter » en haut.")
            self._inner._actualiser()

    def on_refresh(self) -> None:
        if self._context.is_connected_fn():
            self._inner.connecter()

    def on_disconnect(self) -> None:
        self.set_connected(False)


def create_tab(context) -> QWidget:
    """Point d'entrée requis par le chargeur d'extensions KAJIZMO-RSA."""
    return ImplantationTab(context)
