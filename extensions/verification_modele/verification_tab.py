"""Onglet extension PySide6 : Vérification du modèle (contrôles accordéon)."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from checker import NoeudIsole, RapportNoeudsIsoles, analyser_noeuds_isoles, supprimer_noeuds
from kajizmo_core.presentation.theme import MUTED, NAVY, SUCCESS, VERMILLON
from section_appuis import SectionAppuisBase
from section_bardages import SectionBardages
from section_materiaux import SectionMateriaux
from entete_repliable import EnteteRepliable


class VerificationModeleTab(QWidget):
    """Onglet extensible de vérification du modèle Robot (commence par Nœuds isolés)."""

    model_status_changed = Signal()

    def __init__(self, context) -> None:
        super().__init__()
        self._context = context
        self._rapport: RapportNoeudsIsoles | None = None
        self._expanded = False
        self._syncing_table = False
        self._analyzing = False
        self._analysed = False

        self._build_ui()
        self.set_connected(False)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(10)

        title = QLabel("Vérification du modèle")
        title.setStyleSheet(f"color: {NAVY}; font-size: 15px; font-weight: 700;")
        root.addWidget(title)

        # Carte accordéon : Nœuds isolés
        self._card = QFrame()
        self._card.setObjectName("Card")
        card_layout = QVBoxLayout(self._card)
        card_layout.setContentsMargins(0, 0, 0, 0)
        card_layout.setSpacing(0)

        # En-tête cliquable (flèche + titre + compteur + sous-titre | Supprimer à droite)
        self._header = EnteteRepliable()
        self._header.clicked.connect(self._toggle_details)
        hdr_layout = QHBoxLayout(self._header)
        hdr_layout.setContentsMargins(14, 12, 14, 12)
        hdr_layout.setSpacing(10)

        self._lbl_arrow = QLabel("▸")
        self._lbl_arrow.setFixedWidth(16)
        self._lbl_arrow.setStyleSheet(f"color: {NAVY}; font-size: 14px; font-weight: 700;")
        hdr_layout.addWidget(self._lbl_arrow)

        self._lbl_dot = QLabel("○")
        self._lbl_dot.setFixedWidth(16)
        self._lbl_dot.setStyleSheet(f"color: {MUTED}; font-size: 13px; font-weight: 700;")
        hdr_layout.addWidget(self._lbl_dot)

        text_col = QVBoxLayout()
        text_col.setSpacing(2)

        top_line = QHBoxLayout()
        top_line.setSpacing(10)
        lbl_name = QLabel("Nœuds isolés")
        lbl_name.setStyleSheet(f"color: {NAVY}; font-size: 13px; font-weight: 700;")
        top_line.addWidget(lbl_name)

        self._lbl_count = QLabel("Connectez Robot pour analyser")
        self._lbl_count.setStyleSheet(f"color: {MUTED}; font-size: 12px; font-weight: 600;")
        top_line.addWidget(self._lbl_count)
        top_line.addStretch()
        text_col.addLayout(top_line)

        lbl_sub = QLabel("Supprimer les nœuds isolés")
        lbl_sub.setStyleSheet(f"color: {MUTED}; font-size: 12px;")
        text_col.addWidget(lbl_sub)

        hdr_layout.addLayout(text_col, stretch=1)

        self._btn_analyse = QPushButton("Analyser")
        self._btn_analyse.setObjectName("PrimaryButton")
        self._btn_analyse.clicked.connect(self._analyser_noeuds)
        hdr_layout.addWidget(self._btn_analyse)
        self._btn_delete = QPushButton("Supprimer")
        self._btn_delete.setObjectName("DangerButton")
        self._btn_delete.setEnabled(False)
        self._btn_delete.clicked.connect(self._on_delete_selected)
        hdr_layout.addWidget(self._btn_delete)

        card_layout.addWidget(self._header)

        # Zone de détail repliable (masquée par défaut)
        self._details_widget = QWidget()
        self._details_widget.setVisible(False)
        det_layout = QVBoxLayout(self._details_widget)
        det_layout.setContentsMargins(14, 4, 14, 12)
        det_layout.setSpacing(8)

        actions_row = QHBoxLayout()
        actions_row.setSpacing(8)
        btn_all = QPushButton("Tout sélectionner")
        btn_all.clicked.connect(lambda: self._set_all_checked(True))
        btn_none = QPushButton("Vider")
        btn_none.clicked.connect(lambda: self._set_all_checked(False))
        actions_row.addWidget(btn_all)
        actions_row.addWidget(btn_none)
        actions_row.addStretch()
        det_layout.addLayout(actions_row)

        self._table = QTableWidget(0, 7)
        self._table.setHorizontalHeaderLabels(
            ["", "ID", "X (m)", "Y (m)", "Z (m)", "Appui", "Raison"]
        )
        self._table.setAlternatingRowColors(True)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.verticalHeader().setVisible(False)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        hdr = self._table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(0, 42)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(6, QHeaderView.ResizeMode.Stretch)
        self._table.itemChanged.connect(self._on_item_changed)
        det_layout.addWidget(self._table, stretch=1)

        card_layout.addWidget(self._details_widget, stretch=1)
        root.addWidget(self._card)
        # Carte accordéon : Appuis à la base
        self._appuis = SectionAppuisBase(self._context)
        self._appuis.toggled.connect(self._update_stretch)
        self._appuis.model_status_changed.connect(self._on_appuis_changed)
        root.addWidget(self._appuis)
        self._bardages = SectionBardages(self._context)
        self._bardages.toggled.connect(self._update_stretch)
        self._bardages.model_status_changed.connect(self._on_appuis_changed)
        root.addWidget(self._bardages)
        self._materiaux = SectionMateriaux(self._context)
        self._materiaux.toggled.connect(self._update_stretch)
        self._materiaux.model_status_changed.connect(self._on_appuis_changed)
        root.addWidget(self._materiaux)
        self._stretch_item_idx = root.count()
        root.addStretch(1)

    # --- Cycle de vie extension ---

    def set_connected(self, connected: bool) -> None:
        if not connected:
            self._invalidate_analysis()
            self._appuis.reinitialiser()
        self._appuis.set_connected(connected)
        self._bardages.set_connected(connected)
        self._materiaux.set_connected(connected)
        self._btn_analyse.setEnabled(connected and not self._analyzing)
        if not connected:
            self._lbl_count.setText("Connectez Robot pour analyser")

    def on_refresh(self) -> None:
        # Le rafraîchissement global invalide les résultats sans lancer de lecture lourde.
        self._invalidate_analysis()
        self._materiaux.rafraichir()

    def on_model_changed(self) -> None:
        self._invalidate_analysis()
        self._materiaux.rafraichir()

    def _invalidate_analysis(self) -> None:
        self._analysed = False
        self._rapport = None
        self._table.setRowCount(0)
        self._btn_delete.setEnabled(False)
        self._lbl_dot.setText("○")
        self._lbl_dot.setStyleSheet(f"color: {MUTED}; font-size: 13px; font-weight: 700;")
        self._lbl_count.setText("À analyser")
        self._lbl_count.setStyleSheet(f"color: {MUTED}; font-size: 12px; font-weight: 600;")
        self._appuis.invalider()
        self._btn_analyse.setText("Analyser")
        self._bardages.invalider()

    def _on_appuis_changed(self) -> None:
        self._invalidate_analysis()
        self.model_status_changed.emit()

    def _analyser_noeuds(self) -> None:
        if not self._context.is_connected_fn() or self._analyzing:
            return
        self._analyzing = True
        self._btn_analyse.setEnabled(False)
        self._rapport = None
        self._table.setRowCount(0)
        self._btn_delete.setEnabled(False)
        try:
            self._analysed = self._refresh_isolated()
            self._btn_analyse.setText("Réanalyser" if self._analysed else "Analyser")
        finally:
            self._analyzing = False
            self._btn_analyse.setEnabled(self._context.is_connected_fn())
            self._context.report_progress_fn(-1, "")

    def _refresh_isolated(self) -> bool:
        try:
            self._context.report_progress_fn(None, "Vérification des nœuds isolés…")
            structure = self._context.connector.application.Project.Structure
            self._rapport = analyser_noeuds_isoles(structure)
            self._populate_table(self._rapport.noeuds_isoles)
            self._update_summary()
            return True
        except Exception as err:  # noqa: BLE001
            self._lbl_dot.setText("⚠")
            self._lbl_dot.setStyleSheet(f"color: {VERMILLON}; font-size: 13px; font-weight: 700;")
            self._lbl_count.setText(f"Erreur de lecture : {err}")
            self._lbl_count.setStyleSheet(f"color: {VERMILLON}; font-size: 12px; font-weight: 600;")
            self._btn_delete.setEnabled(False)
            return False

    def on_disconnect(self) -> None:
        self.set_connected(False)

    # --- Interactions UI ---

    def _toggle_details(self) -> None:
        self._expanded = not self._expanded
        self._details_widget.setVisible(self._expanded)
        self._lbl_arrow.setText("▾" if self._expanded else "▸")
        self._update_stretch()

    def _update_stretch(self) -> None:
        root = self.layout()
        if isinstance(root, QVBoxLayout):
            root.setStretchFactor(self._card, 1 if self._expanded else 0)
            root.setStretchFactor(self._appuis, 1 if self._appuis.expanded else 0)
            root.setStretchFactor(self._bardages, 1 if self._bardages.expanded else 0)
            ouvert = self._expanded or self._appuis.expanded or self._bardages.expanded
            root.setStretch(self._stretch_item_idx, 0 if ouvert else 1)

    def _populate_table(self, noeuds: tuple[NoeudIsole, ...]) -> None:
        self._syncing_table = True
        try:
            self._table.setRowCount(len(noeuds))
            for row, n in enumerate(noeuds):
                chk = QTableWidgetItem()
                chk.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
                # Par sécurité, un nœud portant un appui est décoché par défaut
                chk.setCheckState(
                    Qt.CheckState.Unchecked if n.a_appui else Qt.CheckState.Checked
                )
                chk.setData(Qt.ItemDataRole.UserRole, n.id)
                self._table.setItem(row, 0, chk)

                vals = (
                    str(n.id),
                    f"{n.x:.3f}".replace(".", ","),
                    f"{n.y:.3f}".replace(".", ","),
                    f"{n.z:.3f}".replace(".", ","),
                    "Oui" if n.a_appui else "Non",
                    n.raison,
                )
                for col, text in enumerate(vals, start=1):
                    item = QTableWidgetItem(text)
                    item.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
                    if col == 5 and n.a_appui:
                        item.setForeground(QBrush(QColor(VERMILLON)))
                    self._table.setItem(row, col, item)
        finally:
            self._syncing_table = False

    def _checked_ids(self) -> list[int]:
        ids: list[int] = []
        for row in range(self._table.rowCount()):
            chk = self._table.item(row, 0)
            if chk is not None and chk.checkState() == Qt.CheckState.Checked:
                nid = chk.data(Qt.ItemDataRole.UserRole)
                if nid is not None:
                    ids.append(int(nid))
        return ids

    def _set_all_checked(self, checked: bool) -> None:
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        self._syncing_table = True
        try:
            for row in range(self._table.rowCount()):
                chk = self._table.item(row, 0)
                if chk is not None:
                    chk.setCheckState(state)
        finally:
            self._syncing_table = False
        self._update_delete_button()

    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        if self._syncing_table or item.column() != 0:
            return
        self._update_delete_button()

    def _update_delete_button(self) -> None:
        connected = self._context.is_connected_fn()
        nb = len(self._checked_ids())
        self._btn_delete.setEnabled(connected and nb > 0)

    def _update_summary(self) -> None:
        if self._rapport is None:
            return
        n_iso = len(self._rapport.noeuds_isoles)
        n_tot = self._rapport.total_noeuds
        if n_iso == 0:
            self._lbl_dot.setText("✓")
            self._lbl_dot.setStyleSheet(f"color: {SUCCESS}; font-size: 13px; font-weight: 700;")
            self._lbl_count.setText(f"0 détecté sur {n_tot} nœuds")
            self._lbl_count.setStyleSheet(f"color: {SUCCESS}; font-size: 12px; font-weight: 600;")
        else:
            self._lbl_dot.setText("●")
            self._lbl_dot.setStyleSheet(f"color: {VERMILLON}; font-size: 13px; font-weight: 700;")
            self._lbl_count.setText(f"{n_iso} détecté(s) sur {n_tot} nœuds")
            self._lbl_count.setStyleSheet(f"color: {VERMILLON}; font-size: 12px; font-weight: 700;")
        self._update_delete_button()

    def _on_delete_selected(self) -> None:
        if not self._context.is_connected_fn():
            return
        ids = self._checked_ids()
        if not ids:
            return
        rep = QMessageBox.question(
            self,
            "Confirmer la suppression",
            f"Supprimer {len(ids)} nœud(s) isolé(s) dans le modèle Robot actif ?\n\n"
            "Cette action modifie le modèle ouvert (travaillez de préférence sur une copie).",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if rep != QMessageBox.StandardButton.Yes:
            return

        self._context.report_progress_fn(None, f"Suppression de {len(ids)} nœud(s) isolé(s)…")
        app = self._context.connector.application
        interactif = None
        try:
            interactif = app.Interactive
            app.Interactive = 0  # accepte automatiquement l'avertissement Robot (recalcul requis)
            supprimes, erreurs = supprimer_noeuds(app.Project.Structure, ids)
            app.Project.ViewMngr.Refresh()
        except Exception as err:  # noqa: BLE001
            self._context.report_progress_fn(-1, "")
            QMessageBox.critical(self, "Suppression impossible", str(err))
            return
        finally:
            if interactif is not None:
                try:
                    app.Interactive = interactif
                except Exception:  # noqa: BLE001
                    pass

        self._invalidate_analysis()
        self.model_status_changed.emit()
        self._context.report_progress_fn(100, f"{supprimes} nœud(s) supprimé(s)")
        QTimer.singleShot(1000, lambda: self._context.report_progress_fn(-1, ""))

        if erreurs:
            QMessageBox.warning(
                self,
                "Suppression partielle",
                f"Supprimés : {supprimes}\nErreurs ({len(erreurs)}) :\n" + "\n".join(erreurs[:15]),
            )
        else:
            QMessageBox.information(
                self,
                "Nœuds supprimés",
                f"{supprimes} nœud(s) isolé(s) ont été supprimé(s) avec succès.",
            )
