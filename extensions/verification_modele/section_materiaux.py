"""Carte de modification globale des matériaux dans la vérification du modèle."""

import logging

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox, QFrame, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout, QWidget,
)

from entete_repliable import EnteteRepliable
from materiaux_robot import MateriauxRobot, noms_disponibles
from kajizmo_core.infrastructure.logging_config import get_logger, log_event
from kajizmo_core.presentation.theme import MUTED, NAVY, SUCCESS, VERMILLON

_logger = get_logger("verification_modele.materiaux")
MESSAGE_ERREUR = "Des erreurs ont été constatées. Veuillez consulter le journal (logs/errors.log)."


def _journaliser_erreur(message: str, *, exception: bool = False) -> None:
    log_event(_logger, logging.ERROR, message, mission="VERIF", step="MATERIAUX",
              exc_info=exception)


class SectionMateriaux(QFrame):
    toggled = Signal()
    model_status_changed = Signal()

    def __init__(self, context) -> None:
        super().__init__()
        self._context = context
        self._busy = False
        self._expanded = False
        self._connected = False
        self.setObjectName("Card")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        header = EnteteRepliable()
        header.clicked.connect(self._toggle)
        row = QHBoxLayout(header)
        row.setContentsMargins(14, 12, 14, 12)
        row.setSpacing(10)
        self._arrow = QLabel("▸")
        self._arrow.setFixedWidth(16)
        self._arrow.setStyleSheet(f"color: {NAVY}; font-size: 14px; font-weight: 700;")
        row.addWidget(self._arrow)
        self._dot = QLabel("○")
        self._dot.setFixedWidth(16)
        self._dot.setStyleSheet(f"color: {MUTED};")
        row.addWidget(self._dot)
        text = QVBoxLayout()
        text.setSpacing(2)
        title = QLabel("Modification des matériaux")
        title.setStyleSheet(f"color: {NAVY}; font-size: 13px; font-weight: 700;")
        text.addWidget(title)
        self._subtitle = QLabel("Cette opération modifiera les matériaux de tous les éléments "
                                "du modèle dans Robot.")
        self._subtitle.setWordWrap(True)
        self._subtitle.setStyleSheet(f"color: {MUTED}; font-size: 12px;")
        text.addWidget(self._subtitle)
        row.addLayout(text, stretch=1)
        layout.addWidget(header)

        self._details = QWidget()
        details = QVBoxLayout(self._details)
        details.setContentsMargins(14, 4, 14, 12)
        details.setSpacing(8)
        material_row = QHBoxLayout()
        material_row.setSpacing(10)
        material_row.addWidget(QLabel("Matériau cible"), alignment=Qt.AlignmentFlag.AlignVCenter)
        self._material = QComboBox()
        self._material.addItem("Sélectionner un matériau", None)
        self._material.currentIndexChanged.connect(self._update_button)
        material_row.addWidget(self._material, stretch=1)
        details.addLayout(material_row)
        self._result = QLabel()
        self._result.setWordWrap(True)
        details.addWidget(self._result)
        actions = QHBoxLayout()
        actions.addStretch()
        self._apply = QPushButton("Appliquer")
        self._apply.setObjectName("PrimaryButton")
        self._apply.clicked.connect(self._appliquer)
        actions.addWidget(self._apply)
        details.addLayout(actions)
        self._details.hide()
        layout.addWidget(self._details)
        self._update_button()

    def _toggle(self) -> None:
        self._expanded = not self._expanded
        self._details.setVisible(self._expanded)
        self._subtitle.setVisible(not self._expanded)
        self._arrow.setText("▾" if self._expanded else "▸")
        if self._expanded and self._connected:
            self._charger()
        self.toggled.emit()

    def set_connected(self, connected: bool) -> None:
        was_connected = self._connected
        self._connected = connected
        if not connected:
            self.invalider()
        elif self._expanded and not was_connected:
            self._charger()
        self._update_button()

    def invalider(self) -> None:
        self._material.clear()
        self._material.addItem("Sélectionner un matériau", None)
        self._dot.setText("○")
        self._dot.setStyleSheet(f"color: {MUTED};")
        self._subtitle.setText("Cette opération modifiera les matériaux de tous les éléments "
                               "du modèle dans Robot.")
        self._result.clear()
        self._update_button()

    def rafraichir(self) -> None:
        self.invalider()
        if self._connected and self._expanded:
            self._charger()

    def _charger(self) -> None:
        # I_LT_MATERIAL vaut 8 dans RobotOM, comme dans l’implantation des éléments.
        try:
            labels = self._context.connector.application.Project.Structure.Labels
            names = noms_disponibles(labels, 8)
            selected = self._material.currentData()
            self._material.clear()
            self._material.addItem("Sélectionner un matériau", None)
            for name in names:
                self._material.addItem(name, name)
            index = self._material.findData(selected) if selected else 0
            self._material.setCurrentIndex(max(0, index))
            if names:
                self._result.clear()
            else:
                self._result.setText("Aucun matériau disponible dans Robot.")
        except Exception as err:  # noqa: BLE001
            self.invalider()
            _journaliser_erreur(f"Lecture des matériaux impossible : {err}", exception=True)
            self._result.setText(MESSAGE_ERREUR)
        self._update_button()

    def _update_button(self, *_args) -> None:
        # Les signaux de la liste peuvent arriver pendant la construction de la carte.
        if hasattr(self, "_apply"):
            self._apply.setEnabled(self._connected and not self._busy
                                   and bool(self._material.currentData()))

    def _appliquer(self) -> None:
        name = self._material.currentData()
        if not name or self._busy or not self._context.is_connected_fn():
            return
        answer = QMessageBox.question(
            self, "Confirmer la modification des matériaux",
            f"Appliquer « {name} » à tous les éléments du modèle actif dans Robot ?\n\n"
            "Enregistrez une copie du modèle avant de continuer.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._busy = True
        self._update_button()
        try:
            self._context.report_progress_fn(None, "Modification des matériaux…")
            bilan = MateriauxRobot(self._context.connector.application).appliquer(name)
            self._dot.setText("⚠" if bilan.erreurs else "✓")
            self._dot.setStyleSheet(f"color: {VERMILLON if bilan.erreurs else SUCCESS};")
            self._subtitle.setText(MESSAGE_ERREUR if bilan.erreurs else
                                   f"Matériau appliqué : {name}")
            if bilan.erreurs:
                for erreur in bilan.erreurs:
                    _journaliser_erreur(f"Matériau cible {name} : {erreur}")
            self._result.setText(MESSAGE_ERREUR if bilan.erreurs else "")
        except Exception as err:  # noqa: BLE001
            self._dot.setText("⚠")
            self._dot.setStyleSheet(f"color: {VERMILLON};")
            self._subtitle.setText(MESSAGE_ERREUR)
            _journaliser_erreur(f"Modification du matériau {name} interrompue : {err}", exception=True)
            self._result.setText(MESSAGE_ERREUR)
        finally:
            self._busy = False
            self._update_button()
            self._context.report_progress_fn(-1, "")
            # Même en cas d’erreur, Robot peut avoir accepté des écritures précédentes.
            self.model_status_changed.emit()
