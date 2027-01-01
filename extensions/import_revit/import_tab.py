"""Onglet extension PySide6 : Import multi-niveaux depuis Revit (projet_kajizmo.json)."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from kajizmo_core.presentation.theme import MUTED, NAVY, SUCCESS, VERMILLON
from manifest_reader import ManifestError, RevitLevelEntry, RevitProjectManifest, read_manifest


def _ensure_implantation_path(extension_dir: Path) -> None:
    imp_dir = extension_dir.parent / "implantation_elements"
    if not imp_dir.is_dir():
        raise RuntimeError(
            "L'extension 'implantation_elements' est requise pour réutiliser "
            "les modules DWG/Robot."
        )
    s = str(imp_dir)
    if s not in sys.path:
        sys.path.insert(0, s)


class ImportRevitTab(QWidget):
    """Importe tous les niveaux d'un projet Revit depuis projet_kajizmo.json."""

    model_status_changed = Signal()

    def __init__(self, context) -> None:
        super().__init__()
        self._context = context
        self._manifest: RevitProjectManifest | None = None
        self._robot = None
        self._etages_robot = []
        self._historique: list[dict] = []
        self._syncing = False

        _ensure_implantation_path(context.extension_dir)
        self._build_ui()
        self.set_connected(False)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(10)

        # Barre de configuration : Manifeste JSON | Matériau
        top_row = QHBoxLayout()
        top_row.setSpacing(8)
        top_row.addWidget(QLabel("Manifeste Revit :"))
        self._edt_manifest = QLineEdit(readOnly=True)
        self._edt_manifest.setPlaceholderText("Sélectionner projet_kajizmo.json (Exports DWG/)…")
        top_row.addWidget(self._edt_manifest, stretch=2)
        btn_browse = QPushButton("Parcourir…")
        btn_browse.clicked.connect(self._on_browse)
        top_row.addWidget(btn_browse)

        top_row.addSpacing(8)
        top_row.addWidget(QLabel("Matériau :"))
        self._cmb_mat = QComboBox()
        self._cmb_mat.setMinimumWidth(140)
        top_row.addWidget(self._cmb_mat)
        root.addLayout(top_row)

        # Options d'import
        opts_row = QHBoxLayout()
        opts_row.setSpacing(12)
        opts_row.addWidget(QLabel("Éléments :"))
        self._chk_poteaux = QCheckBox("Poteaux", checked=True)
        self._chk_voiles = QCheckBox("Voiles", checked=True)
        self._chk_poutres = QCheckBox("Poutres", checked=True)
        self._chk_dalles = QCheckBox("Sols / Dalles", checked=True)
        for chk in (self._chk_poteaux, self._chk_voiles, self._chk_poutres, self._chk_dalles):
            opts_row.addWidget(chk)

        opts_row.addWidget(QLabel("Ép. dalle :"))
        self._spn_dalle_cm = QSpinBox()
        self._spn_dalle_cm.setRange(8, 100)
        self._spn_dalle_cm.setSingleStep(5)
        self._spn_dalle_cm.setValue(20)
        self._spn_dalle_cm.setSuffix(" cm")
        self._spn_dalle_cm.setFixedWidth(82)
        opts_row.addWidget(self._spn_dalle_cm)

        opts_row.addSpacing(12)
        self._chk_create_storeys = QCheckBox(
            "Créer les étages manquants dans Robot", checked=True
        )
        opts_row.addWidget(self._chk_create_storeys)
        opts_row.addStretch()

        self._lbl_summary = QLabel("Aucun manifeste chargé.")
        self._lbl_summary.setStyleSheet(f"color: {MUTED}; font-size: 12px; font-weight: 600;")
        opts_row.addWidget(self._lbl_summary)
        root.addLayout(opts_row)

        # Carte tableau des niveaux
        card = QFrame()
        card.setObjectName("Card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(10, 10, 10, 10)
        card_layout.setSpacing(8)

        sel_row = QHBoxLayout()
        btn_all = QPushButton("Tout sélectionner")
        btn_all.clicked.connect(lambda: self._set_all_checked(True))
        btn_none = QPushButton("Vider")
        btn_none.clicked.connect(lambda: self._set_all_checked(False))
        sel_row.addWidget(btn_all)
        sel_row.addWidget(btn_none)
        sel_row.addStretch()
        card_layout.addLayout(sel_row)

        self._table = QTableWidget(0, 6)
        self._table.setHorizontalHeaderLabels(
            ["", "Niveau", "Cote basse (m)", "Cote haute (m)", "Fichier DWG", "État dans Robot"]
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
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        self._table.itemChanged.connect(self._on_item_changed)
        card_layout.addWidget(self._table, stretch=1)
        root.addWidget(card, stretch=1)

        # Barre inférieure : Annuler | Importer dans Robot
        bottom = QHBoxLayout()
        bottom.addStretch()
        self._btn_undo = QPushButton("↶ Annuler")
        self._btn_undo.setObjectName("DangerButton")
        self._btn_undo.setEnabled(False)
        self._btn_undo.clicked.connect(self._on_undo)
        bottom.addWidget(self._btn_undo)

        self._btn_import = QPushButton("Importer dans Robot")
        self._btn_import.setObjectName("PrimaryButton")
        self._btn_import.setEnabled(False)
        self._btn_import.clicked.connect(self._on_import)
        bottom.addWidget(self._btn_import)
        root.addLayout(bottom)

    # --- Cycle de vie extension ---

    def set_connected(self, connected: bool) -> None:
        if not connected:
            self._robot = None
            self._etages_robot = []
            self._cmb_mat.clear()
            self._historique.clear()
            self._update_buttons()
            self._populate_table()

    def on_refresh(self) -> None:
        if not self._context.is_connected_fn():
            return
        from robot_poteaux import Robot

        ancien_mat = self._cmb_mat.currentText() or "BETON25"
        try:
            self._robot = Robot(app=self._context.connector.application)
            self._etages_robot = self._robot.etages()
            mats = self._robot.materiaux()
        except Exception as err:  # noqa: BLE001
            self._robot = None
            self._etages_robot = []
            QMessageBox.warning(self, "Erreur Robot", str(err))
            return

        self._cmb_mat.clear()
        self._cmb_mat.addItems(mats)
        self._cmb_mat.setCurrentIndex(max(0, self._cmb_mat.findText(ancien_mat)))
        self._populate_table()
        self._update_buttons()

    def on_disconnect(self) -> None:
        self.set_connected(False)

    # --- Manifeste & tableau ---

    def _on_browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Choisir le manifeste Revit",
            "",
            "Manifeste KAJIZMO (projet_kajizmo.json *.json);;Tous les fichiers (*.*)",
        )
        if not path:
            return
        self.load_manifest(path)

    def load_manifest(self, path: str) -> None:
        try:
            self._manifest = read_manifest(path)
        except ManifestError as err:
            self._manifest = None
            self._edt_manifest.setText("")
            self._lbl_summary.setText("Manifeste invalide.")
            self._populate_table()
            self._update_buttons()
            QMessageBox.warning(self, "Manifeste invalide", str(err))
            return

        self._edt_manifest.setText(str(self._manifest.manifest_path))
        self._lbl_summary.setText(
            f"{self._manifest.project} — {len(self._manifest.levels)} niveau(x)"
        )
        self._populate_table()
        self._update_buttons()

    def _find_robot_storey(self, level: RevitLevelEntry):
        for e in self._etages_robot:
            if e.nom == level.name:
                return e
        for e in self._etages_robot:
            if abs(e.bas - level.bottom_m) < 0.05 and abs(e.haut - level.top_m) < 0.05:
                return e
        return None

    def _populate_table(self) -> None:
        self._syncing = True
        try:
            levels = self._manifest.levels if self._manifest else ()
            self._table.setRowCount(len(levels))
            for row, lv in enumerate(levels):
                chk = QTableWidgetItem()
                chk.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
                chk.setCheckState(
                    Qt.CheckState.Checked if lv.dwg_exists else Qt.CheckState.Unchecked
                )
                chk.setData(Qt.ItemDataRole.UserRole, row)
                self._table.setItem(row, 0, chk)

                if not lv.dwg_exists:
                    etat_txt, color = "DWG introuvable", VERMILLON
                elif self._robot is None:
                    etat_txt, color = "Non connecté", MUTED
                elif self._find_robot_storey(lv) is not None:
                    etat_txt, color = "Étage présent", SUCCESS
                else:
                    etat_txt, color = "Étage à créer", NAVY

                vals = (
                    lv.name,
                    f"{lv.bottom_m:.2f}".replace(".", ","),
                    f"{lv.top_m:.2f}".replace(".", ","),
                    lv.dwg_path.name,
                    etat_txt,
                )
                for col, txt in enumerate(vals, start=1):
                    it = QTableWidgetItem(txt)
                    it.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
                    if col == 5:
                        it.setForeground(QBrush(QColor(color)))
                    self._table.setItem(row, col, it)
        finally:
            self._syncing = False

    def _selected_levels(self) -> list[RevitLevelEntry]:
        if not self._manifest:
            return []
        out: list[RevitLevelEntry] = []
        for row in range(self._table.rowCount()):
            chk = self._table.item(row, 0)
            if chk is not None and chk.checkState() == Qt.CheckState.Checked:
                lv = self._manifest.levels[row]
                if lv.dwg_exists:
                    out.append(lv)
        return out

    def _set_all_checked(self, checked: bool) -> None:
        if not self._manifest:
            return
        self._syncing = True
        try:
            for row, lv in enumerate(self._manifest.levels):
                chk = self._table.item(row, 0)
                if chk is not None:
                    want = checked and lv.dwg_exists
                    chk.setCheckState(Qt.CheckState.Checked if want else Qt.CheckState.Unchecked)
        finally:
            self._syncing = False
        self._update_buttons()

    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        if self._syncing or item.column() != 0:
            return
        self._update_buttons()

    def _update_buttons(self) -> None:
        ready = (
            self._robot is not None
            and bool(self._cmb_mat.currentText())
            and bool(self._selected_levels())
        )
        self._btn_import.setEnabled(ready)
        self._btn_undo.setEnabled(self._robot is not None and bool(self._historique))
        if self._historique:
            self._btn_undo.setToolTip(f"Annuler : {self._historique[-1]['label']}")
        else:
            self._btn_undo.setToolTip("Aucun import à annuler.")

    # --- Import multi-niveaux & annulation ---

    def _ensure_storey(self, level: RevitLevelEntry):
        from robot_poteaux import Etage

        existant = self._find_robot_storey(level)
        if existant is not None:
            return existant
        if not self._chk_create_storeys.isChecked():
            return Etage(level.name, level.bottom_m, level.top_m, level.is_base)
        storeys = self._robot.app.Project.Structure.Storeys
        storeys.Create(level.name, level.bottom_m, level.height_m)
        self._etages_robot = self._robot.etages()
        return self._find_robot_storey(level) or Etage(
            level.name, level.bottom_m, level.top_m, level.is_base
        )

    def _on_import(self) -> None:
        levels = self._selected_levels()
        materiau = self._cmb_mat.currentText()
        if not (self._robot and levels and materiau):
            return

        rep = QMessageBox.question(
            self,
            "Confirmer l'import Revit",
            f"Importer {len(levels)} niveau(x) en {materiau} dans Robot ?\n\n"
            + "\n".join(f"• {lv.name} ({lv.bottom_m:.2f} → {lv.top_m:.2f} m)" for lv in levels),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if rep != QMessageBox.StandardButton.Yes:
            return

        from lecture_dwg import lire_plan
        import predim
        import robot_dalles
        import robot_poutres
        import robot_voiles

        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        lots: list[dict] = []
        tot_p, tot_v, tot_b, tot_d = 0, 0, 0, 0
        erreurs: list[str] = []
        ep_dalle = int(self._spn_dalle_cm.value())

        try:
            for idx, lv in enumerate(levels, start=1):
                base_pct = int(95 * (idx - 1) / len(levels))
                self._context.report_progress_fn(
                    base_pct, f"Import {lv.name} ({idx}/{len(levels)}) — lecture DWG…"
                )
                try:
                    etage = self._ensure_storey(lv)
                    plan = lire_plan(str(lv.dwg_path))
                    poteaux = plan.poteaux if self._chk_poteaux.isChecked() else ()
                    voiles = plan.voiles if self._chk_voiles.isChecked() else ()
                    dalles = plan.dalles if self._chk_dalles.isChecked() else ()
                    poutres = (
                        predim.analyser(plan.poutres, plan.poteaux, plan.voiles)
                        if self._chk_poutres.isChecked()
                        else ()
                    )
                    hauteurs = {r.numero: r.h_cm for r in poutres if r.h_cm is not None}

                    bilan = self._robot.creer(poteaux, etage, materiau)
                    if voiles:
                        robot_voiles.creer(self._robot, voiles, etage, materiau, bilan)
                    if poutres:
                        robot_poutres.creer(
                            self._robot, poutres, hauteurs, plan.poteaux, etage, materiau, bilan
                        )
                    if dalles:
                        robot_dalles.creer(
                            self._robot, dalles, etage, materiau, bilan, epaisseur_cm=ep_dalle
                        )

                    tot_p += bilan.crees
                    tot_v += bilan.voiles_crees
                    tot_b += bilan.barres_creees
                    tot_d += bilan.dalles_crees
                    erreurs.extend(f"[{lv.name}] {e}" for e in bilan.erreurs)
                    if bilan.barres_ids or bilan.voiles_ids or bilan.dalles_ids:
                        lots.append(
                            {
                                "label": lv.name,
                                "etage_nom": etage.nom,
                                "barres_ids": list(bilan.barres_ids),
                                "voiles_ids": list(bilan.voiles_ids),
                                "dalles_ids": list(bilan.dalles_ids),
                                "noeuds_ids": list(dict.fromkeys(bilan.noeuds_ids)),
                            }
                        )
                except Exception as err:  # noqa: BLE001
                    erreurs.append(f"[{lv.name}] {err}")
        finally:
            QApplication.restoreOverrideCursor()

        if lots:
            self._historique.append(
                {
                    "label": (
                        f"{len(lots)} niveau(x) — {tot_p} poteaux, {tot_v} voiles, "
                        f"{tot_b} barres, {tot_d} dalles"
                    ),
                    "lots": lots,
                }
            )
        self._populate_table()
        self._update_buttons()
        self.model_status_changed.emit()
        self._context.report_progress_fn(100, "Import Revit terminé")
        QTimer.singleShot(1200, lambda: self._context.report_progress_fn(-1, ""))

        resume = (
            f"Niveaux traités : {len(levels)}\n"
            f"Poteaux créés : {tot_p}\n"
            f"Panneaux de voile créés : {tot_v}\n"
            f"Barres de poutre créées : {tot_b}\n"
            f"Dalles créées : {tot_d}"
        )
        if erreurs:
            resume += f"\n\nErreurs ({len(erreurs)}) :\n" + "\n".join(erreurs[:12])
            QMessageBox.warning(self, "Import terminé avec erreurs", resume)
        else:
            QMessageBox.information(self, "Import Revit terminé", resume)

    def _on_undo(self) -> None:
        if not (self._robot and self._historique):
            return
        entry = self._historique[-1]
        rep = QMessageBox.question(
            self,
            "Annuler l'import Revit",
            f"Annuler le dernier import ?\n\n{entry['label']}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if rep != QMessageBox.StandardButton.Yes:
            return

        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        self._context.report_progress_fn(None, "Annulation de l'import Revit…")
        nb_b, nb_v, nb_n = 0, 0, 0
        errs: list[str] = []
        try:
            for lot in reversed(entry["lots"]):
                b, v, n, e = self._robot.annuler_lot(lot)
                nb_b += b
                nb_v += v
                nb_n += n
                errs.extend(e)
        finally:
            QApplication.restoreOverrideCursor()

        self._historique.pop()
        self._update_buttons()
        self.model_status_changed.emit()
        self._context.report_progress_fn(100, "Import Revit annulé")
        QTimer.singleShot(1000, lambda: self._context.report_progress_fn(-1, ""))

        msg = f"Barres supprimées : {nb_b}\nVoiles supprimés : {nb_v}\nNœuds supprimés : {nb_n}"
        if errs:
            msg += f"\n\nErreurs ({len(errs)}) :\n" + "\n".join(errs[:10])
            QMessageBox.warning(self, "Annulation partielle", msg)
        else:
            QMessageBox.information(self, "Import annulé", msg)
