"""Onglet PySide6 — Prédimensionnement des poutres.

Placé avant l'onglet ``Prédim. poteaux`` dans ``KAJIZMO-RSA``.
- Extraction géométrique (ne nécessite pas que le modèle soit calculé)
- Regroupement analytique des files continues bout à bout
- Listes déroulantes multiples de 5 cm : b (15..100 cm), h (20..150 cm)
- Vue 2D des poutres à droite (blanc/noir, rouge si hauteur actuelle < h_min, gras si sélectionnée)
"""

from __future__ import annotations

import math

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QGraphicsPolygonItem,
    QGraphicsScene,
    QGraphicsSimpleTextItem,
    QGraphicsView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QProgressDialog,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtCore import QPointF

from poutre_service import PoutreService
from kajizmo_core.domain.models.poteaux import ModeleStructurel
from kajizmo_core.domain.models.poutres import FilePoutre
from kajizmo_core.presentation.theme import (
    LINE,
    MUTED,
    NAVY,
    SUCCESS,
    VERMILLON,
)

BEAM_B_CHOICES_CM: tuple[int, ...] = tuple(range(15, 101, 5))
BEAM_H_CHOICES_CM: tuple[int, ...] = tuple(range(20, 151, 5))


class _BeamPolyItem(QGraphicsPolygonItem):
    """Segment épais cliquable représentant une poutre en plan 2D."""

    def __init__(self, file_id: str, poly: QPolygonF, on_select) -> None:
        super().__init__(poly)
        self.file_id = file_id
        self._on_select = on_select
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self._on_select(self.file_id)
        super().mousePressEvent(event)


class PoutresPlanView(QGraphicsView):
    """Vue 2D en plan des poutres d'un niveau."""

    file_selected = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setMinimumWidth(280)
        self.setStyleSheet(f"background: #FFFFFF; border: 1px solid {LINE}; border-radius: 6px;")

    def draw_level(
        self,
        files: tuple[FilePoutre, ...],
        current_statuses: dict[str, bool],
        selected_file_id: str | None = None,
    ) -> None:
        self._scene.clear()
        if not files:
            txt = QGraphicsSimpleTextItem("Aucune poutre à afficher.")
            txt.setBrush(QBrush(QColor(MUTED)))
            self._scene.addItem(txt)
            return

        scale = 32.0
        pad = 36.0
        half_thick = 5.0

        for f in files:
            is_ok = current_statuses.get(f.id_file, True)
            is_sel = f.id_file == selected_file_id
            fill_color = QColor("#FFFFFF") if is_ok else QColor(VERMILLON)
            border_color = QColor(NAVY if is_sel else ("#000000" if is_ok else VERMILLON))
            border_width = 3.5 if is_sel else 1.4

            for p in f.poutres:
                x1 = p.barre.noeud_debut.x * scale
                y1 = -p.barre.noeud_debut.y * scale
                x2 = p.barre.noeud_fin.x * scale
                y2 = -p.barre.noeud_fin.y * scale
                dx, dy = x2 - x1, y2 - y1
                L = math.hypot(dx, dy)
                if L < 1e-6:
                    continue
                nx, ny = -dy / L * half_thick, dx / L * half_thick
                poly = QPolygonF(
                    [
                        QPointF(x1 + nx, y1 + ny),
                        QPointF(x2 + nx, y2 + ny),
                        QPointF(x2 - nx, y2 - ny),
                        QPointF(x1 - nx, y1 - ny),
                    ]
                )
                item = _BeamPolyItem(f.id_file, poly, self.file_selected.emit)
                item.setBrush(QBrush(fill_color))
                item.setPen(QPen(border_color, border_width))
                sec = f.section_actuelle
                item.setToolTip(
                    f"{f.id_file} ({f.typologie}) — Actuelle : "
                    f"{sec.largeur_cm:.0f} × {sec.hauteur_cm:.0f} cm | "
                    f"h_min = {f.h_min_cm:.1f} cm"
                )
                self._scene.addItem(item)

        bounds = self._scene.itemsBoundingRect().adjusted(-pad, -pad, pad, pad)
        self._scene.setSceneRect(bounds)
        self.fitInView(bounds, Qt.AspectRatioMode.KeepAspectRatio)


class PoutresTab(QWidget):
    """Onglet complet de prédimensionnement des poutres intégré à KAJIZMO-RSA."""

    model_status_changed = Signal()

    def __init__(self, poutre_service: PoutreService, is_connected_fn, parent: QWidget | None = None, progress_callback=None) -> None:
        super().__init__(parent)
        self._service = poutre_service
        self._is_connected_fn = is_connected_fn
        self._progress = progress_callback or (lambda _pct, _msg="": None)

        self._modele: ModeleStructurel | None = None
        self._files: tuple[FilePoutre, ...] = ()
        self._files_by_id: dict[str, FilePoutre] = {}
        self._user_dims: dict[str, tuple[float, float]] = {}  # id_file -> (b_cm, h_cm)
        self._statuses: dict[str, bool] = {}  # état de la section de réaffectation
        self._current_statuses: dict[str, bool] = {}  # état de la section actuelle
        self._selected_file_id: str | None = None
        self._syncing = False

        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 12)
        root.setSpacing(10)

        top = QHBoxLayout()
        self._btn_extract = QPushButton("Extraire depuis Robot")
        self._btn_extract.setObjectName("PrimaryButton")
        self._btn_extract.clicked.connect(self._on_extract)
        top.addWidget(self._btn_extract)

        lbl_niv = QLabel("Niveau :")
        lbl_niv.setObjectName("MutedLabel")
        top.addSpacing(12)
        top.addWidget(lbl_niv)

        self._cmb_level = QComboBox()
        self._cmb_level.setMinimumWidth(160)
        self._cmb_level.currentTextChanged.connect(self._on_level_changed)
        top.addWidget(self._cmb_level)

        top.addStretch()
        self._lbl_summary = QLabel("Aucun modèle extrait")
        self._lbl_summary.setStyleSheet(f"color: {MUTED}; font-size: 12px;")
        top.addWidget(self._lbl_summary)
        root.addLayout(top)

        splitter = QSplitter(Qt.Orientation.Horizontal)

        self._table = QTableWidget(0, 7)
        self._table.setHorizontalHeaderLabels(
            ["File", "Typologie", "Section actuelle", "h_min (cm)", "b (cm)", "h (cm)", "État"]
        )
        self._table.setAlternatingRowColors(True)
        self._table.verticalHeader().setVisible(False)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        hdr = self._table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeMode.Fixed)
        hdr.setSectionResizeMode(6, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(4, 88)
        self._table.setColumnWidth(5, 88)
        self._table.setColumnWidth(6, 56)
        self._table.itemSelectionChanged.connect(self._on_table_selection_changed)
        splitter.addWidget(self._table)

        self._plan_view = PoutresPlanView()
        self._plan_view.file_selected.connect(self._select_file_from_plan)
        splitter.addWidget(self._plan_view)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        root.addWidget(splitter, stretch=1)

        bottom = QHBoxLayout()
        bottom.addStretch()
        self._btn_assign = QPushButton("Réaffecter dans Robot")
        self._btn_assign.setObjectName("PrimaryButton")
        self._btn_assign.setEnabled(False)
        self._btn_assign.clicked.connect(self._on_assign)
        bottom.addWidget(self._btn_assign)
        root.addLayout(bottom)

    def set_connected(self, connected: bool) -> None:
        self._btn_extract.setEnabled(connected)
        self._btn_assign.setEnabled(connected and bool(self._files))
        if not connected:
            self._modele = None
            self._files = ()
            self._files_by_id.clear()
            self._user_dims.clear()
            self._statuses.clear()
            self._current_statuses.clear()
            self._cmb_level.clear()
            self._table.setRowCount(0)
            self._plan_view.draw_level((), {})
            self._lbl_summary.setText("Aucun modèle extrait")

    def _on_extract(self) -> None:
        if not self._is_connected_fn():
            QMessageBox.warning(self, "Non connecté", "Veuillez d'abord vous connecter à Robot.")
            return

        progress = QProgressDialog("Initialisation de l'extraction…", None, 0, 100, self)
        progress.setWindowTitle("Extraction des poutres")
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(0)
        progress.setMinimumWidth(380)
        progress.setValue(0)
        progress.show()
        QApplication.processEvents()

        def _on_progress(percent: int, message: str) -> None:
            progress.setValue(percent)
            progress.setLabelText(f"{message}  ({percent}%)")
            self._progress(percent, message)
            QApplication.processEvents()

        try:
            modele = self._service.extraire_modele(progress_callback=_on_progress)
            self._progress(96, "Analyse des files de poutres…")
            files = self._service.analyser_files(modele)
            self._progress(100, "Prédim. poutres terminé")
        except Exception as err:  # noqa: BLE001
            self._progress(-1, "")
            progress.close()
            QMessageBox.warning(self, "Extraction impossible", str(err))
            return
        finally:
            progress.close()
            from PySide6.QtCore import QTimer
            QTimer.singleShot(900, lambda: self._progress(-1, ""))

        self._modele = modele
        self._files = files
        self._files_by_id = {f.id_file: f for f in files}
        self._user_dims.clear()
        self._statuses.clear()
        self._current_statuses.clear()

        for f in files:
            h_cur = f.section_actuelle.hauteur_cm
            self._current_statuses[f.id_file] = (h_cur + 1e-6) >= f.h_min_cm
            b_init = float(f.b_indicative_cm)
            h_init = float(f.h_indicative_cm)
            self._user_dims[f.id_file] = (b_init, h_init)
            self._statuses[f.id_file] = self._service.valider_section(
                b_init, h_init, f.h_min_cm
            ).valide

        levels = sorted({f.niveau_nom for f in files})
        self._cmb_level.blockSignals(True)
        self._cmb_level.clear()
        self._cmb_level.addItems(levels)
        self._cmb_level.blockSignals(False)

        nb_bars = sum(len(f.poutres) for f in files)
        self._lbl_summary.setText(
            f"{len(files)} file(s) ({nb_bars} barre(s)) | {len(levels)} niveau(x)"
        )
        self._btn_assign.setEnabled(bool(files))
        self._refresh_current_level()

    def _current_level_files(self) -> tuple[FilePoutre, ...]:
        if not self._files:
            return ()
        niv = self._cmb_level.currentText()
        if not niv:
            return self._files
        return tuple(f for f in self._files if f.niveau_nom == niv)

    def _on_level_changed(self, _text: str) -> None:
        self._refresh_current_level()

    def _refresh_current_level(self) -> None:
        files = self._current_level_files()
        self._syncing = True
        try:
            self._table.setRowCount(len(files))
            for row, f in enumerate(files):
                b_cm, h_cm = self._user_dims[f.id_file]
                val = self._service.valider_section(b_cm, h_cm, f.h_min_cm)
                self._statuses[f.id_file] = val.valide
                is_cur_ok = self._current_statuses.get(f.id_file, True)

                sec = f.section_actuelle
                sec_txt = (
                    f"{sec.largeur_cm:.0f} × {sec.hauteur_cm:.0f} cm"
                    if sec.largeur_cm > 0 and sec.hauteur_cm > 0
                    else sec.nom
                )
                readonly_vals = (
                    (0, f.id_file),
                    (1, f.typologie),
                    (2, sec_txt),
                    (3, f"{f.h_min_cm:.1f}"),
                )
                for col, text in readonly_vals:
                    it = QTableWidgetItem(text)
                    it.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
                    it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    it.setData(Qt.ItemDataRole.UserRole, f.id_file)
                    if col == 2:
                        it.setToolTip(
                            f"{f.critere} — h actuelle : {sec.hauteur_cm:.0f} cm | "
                            f"h_min : {f.h_min_cm:.1f} cm"
                        )
                        if not is_cur_ok:
                            it.setForeground(QBrush(QColor(VERMILLON)))
                            it.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
                    self._table.setItem(row, col, it)

                self._table.setCellWidget(
                    row, 4, self._make_dim_combo(f.id_file, row, 4, int(round(b_cm)), BEAM_B_CHOICES_CM)
                )
                self._table.setCellWidget(
                    row, 5, self._make_dim_combo(f.id_file, row, 5, int(round(h_cm)), BEAM_H_CHOICES_CM)
                )
                self._table.setItem(row, 6, self._make_status_item(val.valide, f.id_file))
                self._table.setRowHeight(row, 38)
        finally:
            self._syncing = False

        self._plan_view.draw_level(files, self._current_statuses, self._selected_file_id)

    def _make_dim_combo(
        self,
        file_id: str,
        row: int,
        col: int,
        current_cm: int,
        choices: tuple[int, ...],
    ) -> QComboBox:
        cmb = QComboBox()
        for v in choices:
            cmb.addItem(f"{v}", v)
        idx = cmb.findData(current_cm)
        cmb.setCurrentIndex(max(0, idx))
        cmb.currentIndexChanged.connect(
            lambda _i, fid=file_id, r=row, c=col, box=cmb: self._on_dim_combo_changed(
                fid, r, c, box
            )
        )
        return cmb

    def _on_dim_combo_changed(self, file_id: str, row: int, col: int, cmb: QComboBox) -> None:
        if self._syncing:
            return
        new_val = float(cmb.currentData())
        b_cm, h_cm = self._user_dims[file_id]
        if col == 4:
            b_cm = new_val
        else:
            h_cm = new_val
        self._user_dims[file_id] = (b_cm, h_cm)

        f = self._files_by_id[file_id]
        val = self._service.valider_section(b_cm, h_cm, f.h_min_cm)
        self._statuses[file_id] = val.valide

        self._syncing = True
        try:
            self._table.setItem(row, 6, self._make_status_item(val.valide, file_id))
        finally:
            self._syncing = False

    def _make_status_item(self, valide: bool, file_id: str) -> QTableWidgetItem:
        it = QTableWidgetItem("✓" if valide else "✗")
        it.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
        it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        it.setFont(QFont("Segoe UI", 13, QFont.Weight.Bold))
        it.setForeground(QBrush(QColor(SUCCESS if valide else VERMILLON)))
        it.setData(Qt.ItemDataRole.UserRole, file_id)
        return it

    def _on_table_selection_changed(self) -> None:
        rows = self._table.selectionModel().selectedRows()
        if not rows:
            return
        it = self._table.item(rows[0].row(), 0)
        if it is not None:
            self._selected_file_id = it.data(Qt.ItemDataRole.UserRole)
            self._plan_view.draw_level(
                self._current_level_files(), self._current_statuses, self._selected_file_id
            )

    def _select_file_from_plan(self, file_id: str) -> None:
        self._selected_file_id = file_id
        for row in range(self._table.rowCount()):
            it = self._table.item(row, 0)
            if it is not None and it.data(Qt.ItemDataRole.UserRole) == file_id:
                self._table.selectRow(row)
                break
        self._plan_view.draw_level(
            self._current_level_files(), self._current_statuses, self._selected_file_id
        )

    def _on_assign(self) -> None:
        files = self._current_level_files()
        if not files:
            return
        invalids = [f.id_file for f in files if not self._statuses.get(f.id_file, False)]
        if invalids:
            QMessageBox.warning(
                self,
                "Sections invalides",
                f"Corrigez les sections invalides avant réaffectation : {', '.join(invalids)}.",
            )
            return

        total_bars = sum(len(f.bar_ids) for f in files)
        reply = QMessageBox.question(
            self,
            "Confirmer la réaffectation",
            f"Réaffecter les sections des {len(files)} file(s) ({total_bars} poutre(s)) dans Robot ?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        choix: list[tuple[int, float, float]] = []
        for f in files:
            b_cm, h_cm = self._user_dims[f.id_file]
            for bar_id in f.bar_ids:
                choix.append((bar_id, b_cm, h_cm))

        try:
            res = self._service.reaffecter_sections(choix)
        except Exception as err:  # noqa: BLE001
            QMessageBox.warning(self, "Erreur de réaffectation", str(err))
            return

        if res.errors:
            QMessageBox.warning(
                self,
                "Réaffectation partielle",
                f"Affectées : {len(res.assigned)}\nErreurs :\n" + "\n".join(res.errors),
            )
        else:
            QMessageBox.information(
                self,
                "Réaffectation réussie",
                f"{len(res.assigned)} poutre(s) mise(s) à jour dans Robot "
                f"({len(res.created_labels)} nouvelle(s) section(s) créée(s)).",
            )
        self.model_status_changed.emit()
