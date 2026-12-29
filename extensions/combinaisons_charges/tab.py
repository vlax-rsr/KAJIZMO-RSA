"""Onglet extension PySide6 : Combinaisons de charges (ELU/ELS & Personnalisée)."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QStackedLayout,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from kajizmo_core.domain.models import (
    LoadCaseFamily,
    OperationStatus,
    RobotLoadCase,
)
from kajizmo_core.infrastructure.robot.robot_connector import RobotConnectorError
from kajizmo_core.infrastructure.robot.robot_load_case_manager import (
    I_CN_EXPLOATATION,
    RobotLoadCaseError,
)
from kajizmo_core.presentation.theme import (
    DISABLED_TEXT,
    HOVER_FILL,
    INK,
    MUTED,
    VERMILLON,
)
from robot.robot_code_combination_manager import RobotCodeCombinationManager
from robot.robot_combination_manager import (
    I_CAT_COMB,
    RobotCombinationManager,
)
from services.code_combination_service import CodeCombinationService
from services.combination_orchestrator import CombinationOrchestrator
from services.custom_combination_manager import CustomCombinationManager
from services.selection_manager import SelectionManager


class CombinaisonsTab(QWidget):
    """Onglet complet de gestion des combinaisons ELU/ELS et personnalisées."""

    model_status_changed = Signal()

    def __init__(self, context) -> None:
        super().__init__()
        self._context = context
        self._comb_mgr = RobotCombinationManager(
            context.connector,
            context.project_manager,
        )
        self._code_mgr = RobotCodeCombinationManager(
            context.connector,
            context.project_manager,
            context.norm_manager,
        )
        self._selection_mgr = SelectionManager([])
        self._available_cases: list[RobotLoadCase] = []
        self._existing_elu_els = ()
        self._syncing_table = False
        self._syncing_custom_table = False
        self._custom_checked: dict[int, bool] = {}
        self._custom_coeffs: dict[int, str] = {}

        self._build_ui()
        self.set_connected(False)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        self._tabs = QTabWidget()
        self._tabs.addTab(self._build_elu_els_tab(), "ELU/ELS")
        self._tabs.addTab(self._build_custom_tab(), "Personnalisée")
        self._tabs.currentChanged.connect(self._on_tab_changed)
        root.addWidget(self._tabs)

    def _build_elu_els_tab(self) -> QWidget:
        page = QWidget()
        self._elu_els_stack = QStackedLayout(page)

        editor = QWidget()
        layout = QVBoxLayout(editor)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(10)

        actions = QHBoxLayout()
        btn_all = QPushButton("Tout sélectionner")
        btn_all.clicked.connect(self._select_all)
        btn_none = QPushButton("Vider")
        btn_none.clicked.connect(self._select_none)
        btn_perm = QPushButton("Permanentes")
        btn_perm.clicked.connect(lambda: self._select_family(LoadCaseFamily.PERMANENT))
        btn_expl = QPushButton("Exploitation")
        btn_expl.clicked.connect(lambda: self._select_family(LoadCaseFamily.EXPLOITATION))
        actions.addWidget(btn_all)
        actions.addWidget(btn_none)
        actions.addWidget(btn_perm)
        actions.addWidget(btn_expl)
        actions.addStretch()
        layout.addLayout(actions)

        self._tbl_cases = QTableWidget(0, 5)
        self._tbl_cases.setHorizontalHeaderLabels(
            ["", "ID", "Nom", "Nature Robot", "Famille"]
        )
        self._tbl_cases.setAlternatingRowColors(True)
        self._tbl_cases.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._tbl_cases.verticalHeader().setVisible(False)
        hdr = self._tbl_cases.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self._tbl_cases.setColumnWidth(0, 42)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self._tbl_cases.itemChanged.connect(self._on_case_check_changed)
        layout.addWidget(self._tbl_cases, stretch=1)

        bottom = QHBoxLayout()
        bottom.addStretch()
        self._btn_create_both = QPushButton("Créer les combinaisons")
        self._btn_create_both.setObjectName("PrimaryButton")
        self._btn_create_both.clicked.connect(self._on_create_elu_els)
        bottom.addWidget(self._btn_create_both)
        layout.addLayout(bottom)

        banner_page = QWidget()
        banner_outer = QVBoxLayout(banner_page)
        banner_outer.setContentsMargins(24, 24, 24, 24)
        banner_outer.addStretch()

        banner_card = QFrame()
        banner_card.setObjectName("Card")
        banner_layout = QVBoxLayout(banner_card)
        banner_layout.setContentsMargins(28, 26, 28, 26)
        banner_layout.setSpacing(12)

        self._lbl_existing_elu_els_title = QLabel(
            "Votre modèle contient déjà une combinaison de charges ELU/ELS"
        )
        self._lbl_existing_elu_els_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._lbl_existing_elu_els_title.setWordWrap(True)
        self._lbl_existing_elu_els_title.setStyleSheet(
            f"color: {VERMILLON}; font-size: 16px; font-weight: 700;"
        )
        banner_layout.addWidget(self._lbl_existing_elu_els_title)

        self._lbl_existing_elu_els_details = QLabel("")
        self._lbl_existing_elu_els_details.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._lbl_existing_elu_els_details.setWordWrap(True)
        self._lbl_existing_elu_els_details.setStyleSheet(f"color: {MUTED}; font-size: 12px;")
        banner_layout.addWidget(self._lbl_existing_elu_els_details)

        lbl_ask = QLabel("Voulez-vous changer la combinaison ?")
        lbl_ask.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_ask.setStyleSheet("font-size: 14px; font-weight: 600;")
        banner_layout.addWidget(lbl_ask)

        btn_yes_row = QHBoxLayout()
        btn_yes_row.addStretch()
        self._btn_recombine_yes = QPushButton("Oui")
        self._btn_recombine_yes.setObjectName("PrimaryButton")
        self._btn_recombine_yes.setMinimumWidth(120)
        self._btn_recombine_yes.clicked.connect(self._on_recombine_elu_els)
        btn_yes_row.addWidget(self._btn_recombine_yes)
        btn_yes_row.addStretch()
        banner_layout.addLayout(btn_yes_row)

        banner_outer.addWidget(banner_card)
        banner_outer.addStretch()

        self._elu_els_stack.addWidget(editor)
        self._elu_els_stack.addWidget(banner_page)
        self._elu_els_stack.setCurrentIndex(0)
        return page

    def _build_custom_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(10)

        top = QHBoxLayout()
        top.setSpacing(10)
        lbl_name = QLabel("Nom :")
        lbl_name.setObjectName("MutedLabel")
        self._edt_custom_name = QLineEdit()
        self._edt_custom_name.setPlaceholderText("Ex. COMB_PERSO_1")

        lbl_type = QLabel("Type :")
        lbl_type.setObjectName("MutedLabel")
        self._cmb_custom_type = QComboBox()
        self._cmb_custom_type.addItem("ELU (0)", 0)
        self._cmb_custom_type.addItem("ELS (1)", 1)
        self._cmb_custom_type.addItem("ACC (2)", 2)
        self._cmb_custom_type.addItem("SIS (3)", 3)

        lbl_nature = QLabel("Nature :")
        lbl_nature.setObjectName("MutedLabel")
        self._cmb_custom_nature = QComboBox()
        self._cmb_custom_nature.addItem("Permanente (0)", 0)
        self._cmb_custom_nature.addItem("Exploitation (1)", I_CN_EXPLOATATION)
        self._cmb_custom_nature.addItem("Vent (2)", 2)
        self._cmb_custom_nature.addItem("Neige (3)", 3)
        self._cmb_custom_nature.setCurrentIndex(1)

        top.addWidget(lbl_name)
        top.addWidget(self._edt_custom_name, stretch=1)
        top.addWidget(lbl_type)
        top.addWidget(self._cmb_custom_type)
        top.addWidget(lbl_nature)
        top.addWidget(self._cmb_custom_nature)
        layout.addLayout(top)

        self._tbl_custom = QTableWidget(0, 5)
        self._tbl_custom.setHorizontalHeaderLabels(["", "ID", "Nom", "Famille", "Coefficient"])
        self._tbl_custom.setAlternatingRowColors(True)
        self._tbl_custom.verticalHeader().setVisible(False)
        chdr = self._tbl_custom.horizontalHeader()
        chdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self._tbl_custom.setColumnWidth(0, 42)
        chdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        chdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        chdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        chdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self._tbl_custom.setColumnWidth(4, 140)
        self._tbl_custom.itemChanged.connect(self._on_custom_item_changed)
        layout.addWidget(self._tbl_custom, stretch=1)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self._btn_create_custom = QPushButton("Créer dans Robot")
        self._btn_create_custom.setObjectName("PrimaryButton")
        self._btn_create_custom.clicked.connect(self._on_create_custom)
        btn_row.addWidget(self._btn_create_custom)
        layout.addLayout(btn_row)
        return page

    # --- Cycle de vie extension ---

    def set_connected(self, connected: bool) -> None:
        self._btn_create_both.setEnabled(connected and bool(self._available_cases))
        self._btn_create_custom.setEnabled(connected and bool(self._available_cases))

    def on_refresh(self) -> None:
        if not self._context.is_connected_fn():
            return
        try:
            cases = self._context.load_case_manager.get_load_cases()
            self._available_cases = list(cases)
            self._selection_mgr = SelectionManager(cases)
            self._selection_mgr.select_all()
            self._custom_checked = {c.id: True for c in cases}
            self._custom_coeffs = {c.id: self._custom_coeffs.get(c.id, "1.00") for c in cases}
            self._existing_elu_els = self._comb_mgr.list_elu_els_combinations()
            self._populate_cases_table()
            self._populate_custom_table()
            self._update_elu_els_banner()
            self.set_connected(True)
        except (RobotConnectorError, RobotLoadCaseError) as err:
            QMessageBox.warning(self, "Erreur de lecture", str(err))

    def on_disconnect(self) -> None:
        self._available_cases = []
        self._existing_elu_els = ()
        self._selection_mgr = SelectionManager([])
        self._custom_checked = {}
        self._custom_coeffs = {}
        self._tbl_cases.setRowCount(0)
        self._tbl_custom.setRowCount(0)
        self._update_elu_els_banner()
        self.set_connected(False)

    # --- Helpers tableaux ---

    def _update_elu_els_banner(self) -> None:
        if self._context.is_connected_fn() and self._existing_elu_els:
            details = ", ".join(
                f"{r.name} (ID={r.number}, {'ELU' if r.combination_type == 0 else 'ELS'})"
                for r in self._existing_elu_els
            )
            self._lbl_existing_elu_els_details.setText(f"Détectées : {details}")
            self._elu_els_stack.setCurrentIndex(1)
        else:
            self._lbl_existing_elu_els_details.setText("")
            self._elu_els_stack.setCurrentIndex(0)

    def _populate_cases_table(self) -> None:
        self._syncing_table = True
        try:
            self._tbl_cases.setRowCount(len(self._available_cases))
            for row, case in enumerate(self._available_cases):
                chk = QTableWidgetItem()
                chk.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
                chk.setCheckState(
                    Qt.CheckState.Checked
                    if self._selection_mgr.is_selected(case.id)
                    else Qt.CheckState.Unchecked
                )
                chk.setData(Qt.ItemDataRole.UserRole, case.id)
                self._tbl_cases.setItem(row, 0, chk)
                for col, text in (
                    (1, str(case.id)),
                    (2, case.name),
                    (3, case.nature_label),
                    (4, case.family.value),
                ):
                    item = QTableWidgetItem(text)
                    item.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
                    self._tbl_cases.setItem(row, col, item)
        finally:
            self._syncing_table = False

    def _populate_custom_table(self) -> None:
        self._syncing_custom_table = True
        try:
            self._tbl_custom.setRowCount(len(self._available_cases))
            for row, case in enumerate(self._available_cases):
                checked = self._custom_checked.get(case.id, True)
                chk = QTableWidgetItem()
                chk.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
                chk.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
                chk.setData(Qt.ItemDataRole.UserRole, case.id)
                self._tbl_custom.setItem(row, 0, chk)
                for col, text in (
                    (1, str(case.id)),
                    (2, case.name),
                    (3, case.family.value),
                ):
                    item = QTableWidgetItem(text)
                    item.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
                    self._tbl_custom.setItem(row, col, item)
                coeff_item = QTableWidgetItem(self._custom_coeffs.get(case.id, "1.00"))
                self._tbl_custom.setItem(row, 4, coeff_item)
                self._apply_custom_row_state(row, checked)
        finally:
            self._syncing_custom_table = False

    def _apply_custom_row_state(self, row: int, checked: bool) -> None:
        fg = QBrush(QColor(INK if checked else DISABLED_TEXT))
        bg = QBrush(QColor(HOVER_FILL)) if not checked else QBrush()
        for col in range(self._tbl_custom.columnCount()):
            cell = self._tbl_custom.item(row, col)
            if cell is None:
                continue
            cell.setForeground(fg)
            if not checked:
                cell.setBackground(bg)
            else:
                cell.setData(Qt.ItemDataRole.BackgroundRole, None)
            if col == 4:
                if checked:
                    cell.setFlags(
                        Qt.ItemFlag.ItemIsSelectable
                        | Qt.ItemFlag.ItemIsEnabled
                        | Qt.ItemFlag.ItemIsEditable
                    )
                else:
                    cell.setFlags(Qt.ItemFlag.ItemIsEnabled)

    def _on_custom_item_changed(self, item: QTableWidgetItem) -> None:
        if self._syncing_custom_table:
            return
        row = item.row()
        chk = self._tbl_custom.item(row, 0)
        if chk is None:
            return
        case_id = chk.data(Qt.ItemDataRole.UserRole)
        if item.column() == 0:
            checked = item.checkState() == Qt.CheckState.Checked
            self._custom_checked[case_id] = checked
            self._syncing_custom_table = True
            try:
                self._apply_custom_row_state(row, checked)
            finally:
                self._syncing_custom_table = False
        elif item.column() == 4:
            self._custom_coeffs[case_id] = item.text()

    def _on_case_check_changed(self, item: QTableWidgetItem) -> None:
        if self._syncing_table or item.column() != 0:
            return
        case_id = item.data(Qt.ItemDataRole.UserRole)
        if item.checkState() == Qt.CheckState.Checked:
            self._selection_mgr.select(case_id)
        else:
            self._selection_mgr.deselect(case_id)

    def _on_tab_changed(self, index: int) -> None:
        if index == 1:
            self._populate_custom_table()

    def _select_all(self) -> None:
        self._selection_mgr.select_all()
        self._populate_cases_table()
        self._populate_custom_table()

    def _select_none(self) -> None:
        self._selection_mgr.clear()
        self._populate_cases_table()
        self._populate_custom_table()

    def _select_family(self, family: LoadCaseFamily) -> None:
        self._selection_mgr.clear()
        self._selection_mgr.select_by_family(family)
        self._populate_cases_table()
        self._populate_custom_table()

    # --- Création des combinaisons ---

    def _build_orchestrator(self) -> CombinationOrchestrator:
        custom_mgr = CustomCombinationManager(self._selection_mgr)
        code_service = CodeCombinationService(self._selection_mgr, self._code_mgr)
        return CombinationOrchestrator(
            selection_manager=self._selection_mgr,
            custom_manager=custom_mgr,
            custom_creator=self._comb_mgr,
            code_service=code_service,
            report_writer=self._context.report_writer,
        )

    def _on_recombine_elu_els(self) -> None:
        if not self._context.is_connected_fn() or not self._existing_elu_els:
            self._update_elu_els_banner()
            return
        try:
            _deleted, errors = self._comb_mgr.delete_combinations_safely(self._existing_elu_els)
        except Exception as err:  # noqa: BLE001
            QMessageBox.warning(self, "Suppression impossible", str(err))
            return

        if errors:
            QMessageBox.warning(
                self,
                "Suppression partielle",
                "Certaines combinaisons n'ont pas pu être supprimées :\n" + "\n".join(errors),
            )
            self._existing_elu_els = self._comb_mgr.list_elu_els_combinations()
            self._update_elu_els_banner()
            self.model_status_changed.emit()
            return

        self._existing_elu_els = ()
        self._on_create_elu_els()
        self.on_refresh()

    def _on_create_elu_els(self) -> None:
        orch = self._build_orchestrator()
        sid = self._context.session_id
        proj = self._context.get_project_name_fn()
        norm = self._context.get_norm_name_fn()

        rep_elu = orch.create_manual_elu(
            name="ELU", session_id=f"{sid}_elu", project_name=proj, norm_name=norm
        )
        rep_els = orch.create_manual_els(
            name="ELS", session_id=f"{sid}_els", project_name=proj, norm_name=norm
        )

        lines = []
        for label, rep in (("ELU", rep_elu), ("ELS", rep_els)):
            if rep.status == OperationStatus.SUCCESS and rep.created_combinations:
                c = rep.created_combinations[0]
                lines.append(f"✔ {label} créée (ID Robot={c.number})")
            else:
                err = "; ".join(rep.errors) or "erreur inconnue"
                lines.append(f"✖ {label} : {err}")

        if rep_elu.status == OperationStatus.SUCCESS and rep_els.status == OperationStatus.SUCCESS:
            QMessageBox.information(self, "Combinaisons créées", "\n".join(lines))
        else:
            QMessageBox.warning(self, "Résultat de la création", "\n".join(lines))

        self._existing_elu_els = self._comb_mgr.list_elu_els_combinations()
        self._update_elu_els_banner()
        self.model_status_changed.emit()

    def _on_create_custom(self) -> None:
        name = self._edt_custom_name.text().strip()
        if not name:
            QMessageBox.warning(self, "Nom manquant", "Veuillez saisir un nom de combinaison.")
            return

        checked_cases = [c for c in self._available_cases if self._custom_checked.get(c.id, False)]
        if not checked_cases:
            QMessageBox.warning(
                self, "Sélection vide", "Veuillez cocher au moins un cas de charge."
            )
            return

        factors: dict[int, float] = {}
        for case in checked_cases:
            raw = self._custom_coeffs.get(case.id, "").strip().replace(",", ".")
            try:
                factors[case.id] = float(raw)
            except ValueError:
                QMessageBox.warning(
                    self,
                    "Coefficient invalide",
                    f"Coefficient non numérique pour le cas {case.name!r} : {raw!r}.",
                )
                return

        temp_sel = SelectionManager(self._available_cases)
        for case in checked_cases:
            temp_sel.select(case.id)
        orch = CombinationOrchestrator(
            selection_manager=temp_sel,
            custom_manager=CustomCombinationManager(temp_sel),
            custom_creator=self._comb_mgr,
            code_service=CodeCombinationService(temp_sel, self._code_mgr),
            report_writer=self._context.report_writer,
        )
        rep = orch.create_custom_combination(
            name=name,
            factors=factors,
            combination_type=int(self._cmb_custom_type.currentData()),
            nature=int(self._cmb_custom_nature.currentData()),
            analyze_type=I_CAT_COMB,
            session_id=f"{self._context.session_id}_custom",
            project_name=self._context.get_project_name_fn(),
            norm_name=self._context.get_norm_name_fn(),
        )
        if rep.status == OperationStatus.SUCCESS and rep.created_combinations:
            c = rep.created_combinations[0]
            QMessageBox.information(
                self,
                "Combinaison créée",
                f"Combinaison {c.name!r} créée (ID Robot={c.number}).",
            )
            self.model_status_changed.emit()
        else:
            QMessageBox.warning(
                self,
                "Création refusée",
                "\n".join(rep.errors) or "Erreur inconnue.",
            )
