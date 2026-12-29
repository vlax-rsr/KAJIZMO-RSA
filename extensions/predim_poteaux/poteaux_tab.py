"""Onglet PySide6 — Prédimensionnement des poteaux (Phase 5).

Inclut :
- Extraction depuis Robot (Phase 1)
- Navigation par niveau
- Vue 2D interactive en plan (QGraphicsView) synchronisée avec le tableau
- Calcul BAEL 91 compression centrée (Phase 2)
- Saisie & validation des sections rectangulaires multiples de 5 cm (Phase 3)
- Réaffectation contrôlée des sections dans Robot (Phase 4)
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QGraphicsRectItem,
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

from poteau_service import PoteauService
from kajizmo_core.domain.models.poteaux import ModeleStructurel, Poteau
from predim_poteau import ResultatPredimPoteau
from kajizmo_core.presentation.theme import (
    LINE,
    MUTED,
    NAVY,
    SUCCESS,
    VERMILLON,
)

DIM_CHOICES_CM: tuple[int, ...] = tuple(range(15, 101, 5))
DEFAULT_INITIAL_DIM_CM = 25


def _initial_square_dim(aire_min_cm2: float) -> int:
    """Retourne le côté carré initial (>= 25 cm, multiple de 5, aire >= aire_min)."""
    for dim in DIM_CHOICES_CM:
        if dim < DEFAULT_INITIAL_DIM_CM:
            continue
        if dim * dim >= aire_min_cm2:
            return dim
    return DIM_CHOICES_CM[-1]


class _ColumnRectItem(QGraphicsRectItem):
    """Rectangle cliquable représentant un poteau en plan 2D."""

    def __init__(self, poteau_id: int, x: float, y: float, w: float, h: float, on_select) -> None:
        super().__init__(x, y, w, h)
        self.poteau_id = poteau_id
        self._on_select = on_select
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self._on_select(self.poteau_id)
        super().mousePressEvent(event)


class PoteauxPlanView(QGraphicsView):
    """Vue 2D en plan des poteaux d'un niveau."""

    poteau_selected = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setMinimumWidth(280)
        self.setStyleSheet(f"background: #FFFFFF; border: 1px solid {LINE}; border-radius: 6px;")

    def draw_level(
        self,
        poteaux: tuple[Poteau, ...],
        current_statuses: dict[int, bool],
        selected_id: int | None = None,
    ) -> None:
        self._scene.clear()
        if not poteaux:
            txt = QGraphicsSimpleTextItem("Aucun poteau à afficher.")
            txt.setBrush(QBrush(QColor(MUTED)))
            self._scene.addItem(txt)
            return

        scale = 32.0  # pixels par mètre
        pad = 36.0
        for p in poteaux:
            cx = p.x_plan_m * scale
            cy = -p.y_plan_m * scale  # axe Y vers le haut en plan
            w = max(18.0, (p.barre.section.largeur_cm / 100.0) * scale * 1.4)
            h = max(18.0, (p.barre.section.hauteur_cm / 100.0) * scale * 1.4)

            is_current_ok = current_statuses.get(p.id, True)
            is_sel = p.id == selected_id

            fill_color = QColor("#FFFFFF") if is_current_ok else QColor(VERMILLON)
            border_color = QColor(NAVY if is_sel else ("#000000" if is_current_ok else VERMILLON))
            border_width = 4.0 if is_sel else 1.5

            rect = _ColumnRectItem(p.id, cx - w / 2, cy - h / 2, w, h, self.poteau_selected.emit)
            rect.setBrush(QBrush(fill_color))
            rect.setPen(QPen(border_color, border_width))
            sec = p.barre.section
            rect.setToolTip(
                f"P{p.id} — Actuelle : {sec.largeur_cm:.0f} × {sec.hauteur_cm:.0f} cm"
                + ("" if is_current_ok else " (non vérifiée)")
            )
            self._scene.addItem(rect)

        bounds = self._scene.itemsBoundingRect().adjusted(-pad, -pad, pad, pad)
        self._scene.setSceneRect(bounds)
        self.fitInView(bounds, Qt.AspectRatioMode.KeepAspectRatio)


class PoteauxTab(QWidget):
    """Onglet complet de prédimensionnement des poteaux intégré à KAJIZMO-RSA."""

    model_status_changed = Signal()

    def __init__(self, poteau_service: PoteauService, is_connected_fn, parent: QWidget | None = None, progress_callback=None) -> None:
        super().__init__(parent)
        self._service = poteau_service
        self._is_connected_fn = is_connected_fn
        self._progress = progress_callback or (lambda _pct, _msg="": None)

        self._modele: ModeleStructurel | None = None
        self._results: dict[int, ResultatPredimPoteau] = {}
        self._user_dims: dict[int, tuple[float, float]] = {}  # id -> (b_cm, h_cm)
        self._statuses: dict[int, bool] = {}  # état de la section de réaffectation
        self._current_statuses: dict[int, bool] = {}  # état de la section actuelle dans Robot
        self._selected_id: int | None = None
        self._syncing = False

        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 12)
        root.setSpacing(10)

        # Barre d'actions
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

        # Zone principale : Tableau à gauche + Vue 2D à droite
        splitter = QSplitter(Qt.Orientation.Horizontal)

        self._table = QTableWidget(0, 6)
        self._table.setHorizontalHeaderLabels(
            ["ID", "Section actuelle", "Section min (cm²)", "a (cm)", "b (cm)", "État"]
        )
        self._table.setAlternatingRowColors(True)
        self._table.verticalHeader().setVisible(False)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        hdr = self._table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(3, 95)
        self._table.setColumnWidth(4, 95)
        self._table.setColumnWidth(5, 64)
        self._table.itemSelectionChanged.connect(self._on_table_selection_changed)
        splitter.addWidget(self._table)

        self._plan_view = PoteauxPlanView()
        self._plan_view.poteau_selected.connect(self._select_poteau_from_plan)
        splitter.addWidget(self._plan_view)

        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        root.addWidget(splitter, stretch=1)

        # Barre inférieure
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
        self._btn_assign.setEnabled(connected and bool(self._modele))
        if not connected:
            self._modele = None
            self._results.clear()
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

        try:
            is_calculated = self._service.est_modele_calcule()
        except Exception as err:  # noqa: BLE001
            QMessageBox.warning(self, "Vérification impossible", str(err))
            return

        if not is_calculated:
            reply = QMessageBox.question(
                self,
                "Modèle non calculé",
                "Le modèle Robot n'est pas calculé.\n"
                "Voulez-vous lancer le calcul maintenant ?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if reply != QMessageBox.StandardButton.Yes:
                QMessageBox.warning(
                    self,
                    "Extraction impossible",
                    "Extraction impossible : le modèle doit être calculé.",
                )
                return

            try:
                QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
                QApplication.processEvents()
                ok = self._service.calculer_modele()
            except Exception as err:  # noqa: BLE001
                QMessageBox.warning(self, "Erreur de calcul", str(err))
                return
            finally:
                QApplication.restoreOverrideCursor()
                self.model_status_changed.emit()

            if not ok:
                QMessageBox.warning(
                    self,
                    "Extraction impossible",
                    "Le calcul s'est terminé sans résultats disponibles.",
                )
                return

        progress = QProgressDialog("Initialisation de l'extraction…", None, 0, 100, self)
        progress.setWindowTitle("Extraction depuis Robot")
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
            self._progress(100, "Prédim. poteaux terminé")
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
        self._results.clear()
        self._user_dims.clear()
        self._statuses.clear()
        self._current_statuses.clear()

        for p in modele.poteaux:
            res = self._service.calculer_poteau(p)
            self._results[p.id] = res
            sec = p.barre.section
            self._current_statuses[p.id] = (sec.aire_cm2 + 1e-6) >= res.section_min_cm2
            dim_init = float(_initial_square_dim(res.section_min_cm2))
            self._user_dims[p.id] = (dim_init, dim_init)
            self._statuses[p.id] = self._service.valider_section(
                dim_init, dim_init, res.section_min_cm2
            ).valide

        levels = sorted({p.niveau_nom for p in modele.poteaux})
        self._cmb_level.blockSignals(True)
        self._cmb_level.clear()
        self._cmb_level.addItems(levels)
        self._cmb_level.blockSignals(False)

        self._lbl_summary.setText(
            f"{len(modele.poteaux)} poteaux | {len(levels)} niveau(x)"
        )
        self._btn_assign.setEnabled(bool(modele.poteaux))
        self._refresh_current_level()
        self.model_status_changed.emit()

    def _current_level_poteaux(self) -> tuple[Poteau, ...]:
        if self._modele is None:
            return ()
        niv = self._cmb_level.currentText()
        if not niv:
            return self._modele.poteaux
        return self._modele.poteaux_par_niveau(niv)

    def _on_level_changed(self, _text: str) -> None:
        self._refresh_current_level()

    def _refresh_current_level(self) -> None:
        poteaux = self._current_level_poteaux()
        self._syncing = True
        try:
            self._table.setRowCount(len(poteaux))
            for row, p in enumerate(poteaux):
                res = self._results[p.id]
                a_cm, b_cm = self._user_dims[p.id]
                val = self._service.valider_section(a_cm, b_cm, res.section_min_cm2)
                self._statuses[p.id] = val.valide

                sec = p.barre.section
                sec_txt = (
                    f"{sec.largeur_cm:.0f} × {sec.hauteur_cm:.0f} cm"
                    if sec.largeur_cm > 0 and sec.hauteur_cm > 0
                    else sec.nom
                )
                is_current_ok = self._current_statuses.get(p.id, True)
                readonly_vals = (
                    (0, f"P{p.id}"),
                    (1, sec_txt),
                    (2, f"{res.section_min_cm2:.1f}"),
                )
                for col, text in readonly_vals:
                    it = QTableWidgetItem(text)
                    it.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
                    it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    it.setData(Qt.ItemDataRole.UserRole, p.id)
                    if col == 1:
                        it.setToolTip(
                            f"Aire actuelle : {sec.aire_cm2:.1f} cm² | "
                            f"Requise : {res.section_min_cm2:.1f} cm²"
                        )
                        if not is_current_ok:
                            it.setForeground(QBrush(QColor(VERMILLON)))
                            fnt = QFont("Segoe UI", 10, QFont.Weight.Bold)
                            it.setFont(fnt)
                    self._table.setItem(row, col, it)

                for col, val_cm in ((3, a_cm), (4, b_cm)):
                    cmb = self._make_dim_combo(p.id, row, col, int(round(val_cm)))
                    self._table.setCellWidget(row, col, cmb)

                status_it = self._make_status_item(val.valide, p.id)
                self._table.setItem(row, 5, status_it)
                self._table.setRowHeight(row, 38)
        finally:
            self._syncing = False

        self._plan_view.draw_level(poteaux, self._current_statuses, self._selected_id)

    def _make_dim_combo(self, poteau_id: int, row: int, col: int, current_cm: int) -> QComboBox:
        cmb = QComboBox()
        for v in DIM_CHOICES_CM:
            cmb.addItem(f"{v}", v)
        idx = cmb.findData(current_cm)
        if idx < 0:
            idx = cmb.findData(DEFAULT_INITIAL_DIM_CM)
        cmb.setCurrentIndex(max(0, idx))
        cmb.currentIndexChanged.connect(
            lambda _i, pid=poteau_id, r=row, c=col, box=cmb: self._on_dim_combo_changed(
                pid, r, c, box
            )
        )
        return cmb

    def _on_dim_combo_changed(self, poteau_id: int, row: int, col: int, cmb: QComboBox) -> None:
        if self._syncing:
            return
        new_val = float(cmb.currentData())
        a_cm, b_cm = self._user_dims[poteau_id]
        if col == 3:
            a_cm = new_val
        else:
            b_cm = new_val

        self._user_dims[poteau_id] = (a_cm, b_cm)
        res = self._results[poteau_id]
        val = self._service.valider_section(a_cm, b_cm, res.section_min_cm2)
        self._statuses[poteau_id] = val.valide

        self._syncing = True
        try:
            self._table.setItem(row, 5, self._make_status_item(val.valide, poteau_id))
        finally:
            self._syncing = False
        # Le plan reflète uniquement la section actuelle (aucun impact des listes déroulantes).

    def _make_status_item(self, valide: bool, poteau_id: int) -> QTableWidgetItem:
        status_it = QTableWidgetItem("✓" if valide else "✗")
        status_it.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
        status_it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        font = QFont("Segoe UI", 13, QFont.Weight.Bold)
        status_it.setFont(font)
        status_it.setForeground(QBrush(QColor(SUCCESS if valide else VERMILLON)))
        status_it.setData(Qt.ItemDataRole.UserRole, poteau_id)
        return status_it

    def _on_table_selection_changed(self) -> None:
        rows = self._table.selectionModel().selectedRows()
        if not rows:
            return
        it = self._table.item(rows[0].row(), 0)
        if it is not None:
            self._selected_id = it.data(Qt.ItemDataRole.UserRole)
            self._plan_view.draw_level(self._current_level_poteaux(), self._current_statuses, self._selected_id)

    def _select_poteau_from_plan(self, poteau_id: int) -> None:
        self._selected_id = poteau_id
        for row in range(self._table.rowCount()):
            it = self._table.item(row, 0)
            if it is not None and it.data(Qt.ItemDataRole.UserRole) == poteau_id:
                self._table.selectRow(row)
                break
        self._plan_view.draw_level(self._current_level_poteaux(), self._current_statuses, self._selected_id)

    def _on_assign(self) -> None:
        poteaux = self._current_level_poteaux()
        if not poteaux:
            return
        invalids = [f"P{p.id}" for p in poteaux if not self._statuses.get(p.id, False)]
        if invalids:
            QMessageBox.warning(
                self,
                "Sections invalides",
                f"Corrigez les sections invalides avant réaffectation : {', '.join(invalids)}.",
            )
            return

        reply = QMessageBox.question(
            self,
            "Confirmer la réaffectation",
            f"Réaffecter les sections des {len(poteaux)} poteau(x) du niveau dans Robot ?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        choix = [(p.id, self._user_dims[p.id][0], self._user_dims[p.id][1]) for p in poteaux]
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
                f"{len(res.assigned)} poteau(x) mis à jour dans Robot "
                f"({len(res.created_labels)} nouvelle(s) section(s) créée(s)).",
            )
        self.model_status_changed.emit()
