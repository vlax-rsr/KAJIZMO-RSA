"""Carte accordéon « Appuis à la base » de l'onglet Vérification du modèle."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox, QDoubleSpinBox, QFrame, QHBoxLayout, QHeaderView, QLabel, QMessageBox,
    QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from appuis_base import APPUI_DEFAUT, analyser_base, cote_base, creer_appuis, noms_appuis
from entete_repliable import EnteteRepliable
from kajizmo_core.presentation.theme import MUTED, NAVY, SUCCESS, VERMILLON


class SectionAppuisBase(QFrame):
    toggled = Signal()
    model_status_changed = Signal()
    analysis_invalidated = Signal()

    def __init__(self, context) -> None:
        super().__init__()
        self._context = context
        self._cote_manuelle = False
        self.expanded = False
        self.setObjectName("Card")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._header = EnteteRepliable()
        self._header.clicked.connect(self._basculer)
        entete = QHBoxLayout(self._header)
        entete.setContentsMargins(14, 12, 14, 12)
        entete.setSpacing(10)
        self._arrow = QLabel("▸")
        self._arrow.setFixedWidth(16)
        self._arrow.setStyleSheet(f"color: {NAVY}; font-size: 14px; font-weight: 700;")
        entete.addWidget(self._arrow)
        self._dot = QLabel("○")
        self._dot.setFixedWidth(16)
        entete.addWidget(self._dot)
        text_col = QVBoxLayout()
        text_col.setSpacing(2)
        top_line = QHBoxLayout()
        top_line.setSpacing(10)
        title = QLabel("Appuis à la base")
        title.setStyleSheet(f"color: {NAVY}; font-size: 13px; font-weight: 700;")
        top_line.addWidget(title)
        self._lbl = QLabel()
        top_line.addWidget(self._lbl)
        top_line.addStretch()
        text_col.addLayout(top_line)
        subtitle = QLabel("Créer les appuis manquants aux nœuds et aux pieds des voiles")
        subtitle.setStyleSheet(f"color: {MUTED}; font-size: 12px;")
        text_col.addWidget(subtitle)
        entete.addLayout(text_col, stretch=1)
        self._btn_analyse = QPushButton("Analyser")
        self._btn_analyse.setObjectName("PrimaryButton")
        self._btn_analyse.clicked.connect(self._analyser_demande)
        entete.addWidget(self._btn_analyse)
        self._btn_creer = QPushButton("Créer les appuis")
        self._btn_creer.setObjectName("PrimaryButton")
        self._btn_creer.clicked.connect(self._creer)
        entete.addWidget(self._btn_creer)
        layout.addWidget(self._header)

        self._details = QWidget()
        self._details.setVisible(False)
        details = QVBoxLayout(self._details)
        details.setContentsMargins(14, 4, 14, 12)
        details.setSpacing(8)

        options = QHBoxLayout()
        options.addWidget(QLabel("Cote de base (m)"))
        self._cote = QDoubleSpinBox()
        self._cote.setRange(-1000.0, 1000.0)
        self._cote.setDecimals(2)
        self._cote.setKeyboardTracking(False)
        self._cote.valueChanged.connect(self._cote_modifiee)
        options.addWidget(self._cote)
        options.addWidget(QLabel("Type d'appui"))
        self._types = QComboBox()
        self._types.setMinimumWidth(160)
        options.addWidget(self._types)
        options.addStretch()
        details.addLayout(options)
        actions = QHBoxLayout()
        actions.setSpacing(8)
        for texte, coche in (("Tout sélectionner", True), ("Vider", False)):
            bouton = QPushButton(texte)
            bouton.clicked.connect(lambda _=False, c=coche: self._cocher(c))
            actions.addWidget(bouton)
        actions.addStretch()
        details.addLayout(actions)

        self._table = QTableWidget(0, 7)
        self._table.setHorizontalHeaderLabels(
            ["", "Élément", "N°", "X (m)", "Y (m)", "Z (m)", "Appui actuel"]
        )
        self._table.verticalHeader().setVisible(False)
        self._table.setAlternatingRowColors(True)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        hdr = self._table.horizontalHeader()
        hdr.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(0, 42)
        hdr.setStretchLastSection(True)
        self._table.itemChanged.connect(lambda _item: self._maj_bouton())
        details.addWidget(self._table, stretch=1)
        layout.addWidget(self._details, stretch=1)
        self.reinitialiser()

    def _structure(self):
        return self._context.connector.application.Project.Structure

    def _basculer(self) -> None:
        self.expanded = not self.expanded
        self._details.setVisible(self.expanded)
        self._arrow.setText("▾" if self.expanded else "▸")
        self.toggled.emit()

    def _etat(self, texte: str, couleur: str) -> None:
        self._lbl.setText(texte)
        self._lbl.setStyleSheet(f"color: {couleur}; font-size: 12px; font-weight: 600;")
        symbole = "✓" if couleur == SUCCESS else "⚠" if couleur == VERMILLON else "○"
        self._dot.setText(symbole)
        self._dot.setStyleSheet(f"color: {couleur}; font-size: 13px; font-weight: 700;")

    def reinitialiser(self) -> None:
        self._cote_manuelle = False
        self.invalider()
        self._etat("Connectez Robot pour analyser", MUTED)

    def set_connected(self, connected: bool) -> None:
        self._btn_analyse.setEnabled(connected)

    def _analyser_demande(self) -> None:
        if not self._context.is_connected_fn():
            return
        self._btn_analyse.setEnabled(False)
        try:
            self._context.report_progress_fn(None, "Analyse des appuis à la base…")
            if self.analyser():
                self._btn_analyse.setText("Réanalyser")
        finally:
            self._btn_analyse.setEnabled(self._context.is_connected_fn())
            self._context.report_progress_fn(-1, "")

    def invalider(self) -> None:
        self._table.setRowCount(0)
        self._btn_creer.setEnabled(False)
        self._etat("À analyser", MUTED)
        self._btn_analyse.setText("Analyser")

    def _cote_modifiee(self, _valeur: float) -> None:
        self._cote_manuelle = True
        self.invalider()
        self.analysis_invalidated.emit()

    def analyser(self) -> bool:
        if not self._context.is_connected_fn():
            return False
        try:
            structure = self._structure()
            if not self._cote_manuelle:
                self._cote.blockSignals(True)
                try:
                    self._cote.setValue(cote_base(structure))
                finally:
                    self._cote.blockSignals(False)
            choisi = self._types.currentText() or APPUI_DEFAUT
            self._types.clear()
            self._types.addItems(noms_appuis(structure))
            self._types.setCurrentText(choisi)
            self._remplir(analyser_base(structure, self._cote.value()))
            return True
        except Exception as err:  # noqa: BLE001
            self._table.setRowCount(0)
            self._btn_creer.setEnabled(False)
            self._etat(f"Erreur de lecture : {err}", VERMILLON)
            return False

    def _remplir(self, elements) -> None:
        self._table.blockSignals(True)
        self._table.setRowCount(len(elements))
        for ligne, e in enumerate(elements):
            coche = QTableWidgetItem()
            coche.setData(Qt.ItemDataRole.UserRole, e.cle)
            if e.manquant:
                coche.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
                coche.setCheckState(
                    Qt.CheckState.Checked if e.manquant else Qt.CheckState.Unchecked
                )
            else:
                coche.setFlags(Qt.ItemFlag.NoItemFlags)
            self._table.setItem(ligne, 0, coche)
            etat = e.appui or ("Aucun" if e.lisible else "Lecture impossible : à vérifier")
            valeurs = (
                e.type, f"{e.numero} · bord {e.bord}" if e.bord else str(e.numero),
                *(f"{v:.3f}".replace(".", ",") for v in (e.x, e.y, e.z)),
                etat,
            )
            for col, texte in enumerate(valeurs, start=1):
                self._table.setItem(ligne, col, QTableWidgetItem(texte))
        self._table.blockSignals(False)

        manquants = sum(e.manquant for e in elements)
        illisibles = sum(not e.lisible for e in elements)
        if not elements:
            self._etat("Aucun nœud ni bord de voile à cette cote", MUTED)
        elif manquants or illisibles:
            self._etat(
                f"{manquants} manquant(s), {illisibles} à vérifier, sur {len(elements)}", VERMILLON
            )
        else:
            self._etat(f"✓ Les {len(elements)} éléments de base sont appuyés", SUCCESS)
        self._maj_bouton()

    def _lignes_cochables(self):
        for ligne in range(self._table.rowCount()):
            item = self._table.item(ligne, 0)
            if item is not None and item.flags() & Qt.ItemFlag.ItemIsUserCheckable:
                yield item

    def _selection(self) -> set[tuple[str, int, int]]:
        return {
            tuple(i.data(Qt.ItemDataRole.UserRole))
            for i in self._lignes_cochables()
            if i.checkState() == Qt.CheckState.Checked
        }

    def _cocher(self, coche: bool) -> None:
        for item in self._lignes_cochables():
            item.setCheckState(Qt.CheckState.Checked if coche else Qt.CheckState.Unchecked)
        self._maj_bouton()

    def _maj_bouton(self) -> None:
        self._btn_creer.setEnabled(self._context.is_connected_fn() and bool(self._selection()))

    def _creer(self) -> None:
        cles = self._selection()
        nom = self._types.currentText()
        if not cles or not self._context.is_connected_fn():
            return
        reponse = QMessageBox.question(
            self, "Confirmer la création",
            f"Créer l'appui « {nom} » sur {len(cles)} élément(s) à la cote "
            f"{self._cote.value():.2f} m ?\n\nLe modèle devra être recalculé.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reponse != QMessageBox.StandardButton.Yes:
            return
        self._context.report_progress_fn(None, "Création des appuis à la base…")
        app = self._context.connector.application
        interactif = None
        try:
            interactif = app.Interactive
            app.Interactive = 0
            crees, erreurs = creer_appuis(app.Project.Structure, cles, self._cote.value(), nom)
            app.Project.ViewMngr.Refresh()
        except Exception as err:  # noqa: BLE001
            self._context.report_progress_fn(-1, "")
            QMessageBox.critical(self, "Création impossible", str(err))
            return
        finally:
            if interactif is not None:
                app.Interactive = interactif
        self.model_status_changed.emit()
        self._context.report_progress_fn(100, f"{crees} appui(s) créé(s)")
        QTimer.singleShot(1000, lambda: self._context.report_progress_fn(-1, ""))
        message = f"Appuis créés : {crees}"
        if erreurs:
            message += "\n\n" + "\n".join(erreurs[:15])
            QMessageBox.warning(self, "Terminé avec remarques", message)
        else:
            QMessageBox.information(self, "Appuis créés", message)
