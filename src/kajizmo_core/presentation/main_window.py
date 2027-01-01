"""Fenêtre principale (noyau) PySide6 — KAJIZMO-RSA.

Architecture modulaire à extensions :
- Le noyau gère uniquement l'en-tête, la connexion Robot STA unique, le calcul global,
  les préférences projet (.cov), les logs/rapports et le chargement dynamique des onglets.
- Chaque outil métier est une extension déposée dans ``extensions/<nom>/``.
- Supprimer un sous-dossier dans ``extensions/`` retire l'onglet au lancement suivant.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from time import perf_counter

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import (
    QAction,
    QColor,
    QIcon,
    QLinearGradient,
    QPainter,
    QPixmap,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QStatusBar,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from kajizmo_core.application.services.preferences_service import PreferencesService
from kajizmo_core.extensions.contract import ExtensionContext, LoadedExtension
from kajizmo_core.extensions.loader import load_extensions
from kajizmo_core.infrastructure.logging_config import (
    get_logger,
    log_event,
    setup_logging,
    shutdown_logging,
)
from kajizmo_core.infrastructure.performance import measure_operation
from kajizmo_core.infrastructure.persistence.profile_store import ProfileStore
from kajizmo_core.infrastructure.reporting.report_writer import ReportWriter
from kajizmo_core.infrastructure.robot.robot_connector import (
    RobotConnector,
    RobotConnectorError,
)
from kajizmo_core.infrastructure.robot.robot_load_case_manager import (
    RobotLoadCaseManager,
)
from kajizmo_core.infrastructure.robot.robot_norm_manager import (
    RobotNormError,
    RobotNormManager,
)
from kajizmo_core.infrastructure.robot.robot_preferences_manager import (
    RobotPreferencesManager,
)
from kajizmo_core.infrastructure.robot.robot_project_manager import (
    RobotProjectError,
    RobotProjectManager,
)
from kajizmo_core.infrastructure.robot.robot_section_assigner import (
    RobotSectionAssigner,
)
from kajizmo_core.infrastructure.robot.robot_structure_extractor import (
    RobotStructureExtractor,
)
from kajizmo_core.presentation.dialogs import (
    AboutDialog,
    PreferencesDialog,
    ReportsLogsDialog,
)
from kajizmo_core.presentation.extensions_dialog import ExtensionsDialog
from kajizmo_core.presentation.theme import (
    MUTED,
    SUCCESS,
    VERMILLON,
    build_stylesheet,
)


def _runtime_base_dir() -> Path:
    """Retourne le dossier persistant de l'application (à côté du .exe si packagé)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[3]


class _BrumeMarineCanvas(QWidget):
    """Fond pleine page « brume marine » (dégradé bleu doux sans filigrane)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        h = max(1, self.height())
        grad = QLinearGradient(0, 0, 0, h)
        grad.setColorAt(0.00, QColor("#0F2A4A"))
        grad.setColorAt(0.24, QColor("#1E4474"))
        grad.setColorAt(0.55, QColor("#8FAAC6"))
        grad.setColorAt(0.84, QColor("#DCE4EC"))
        grad.setColorAt(1.00, QColor("#E9EDF0"))
        painter.fillRect(self.rect(), grad)


class MainWindow(QMainWindow):
    """Noyau hôte PySide6 qui charge dynamiquement les extensions."""

    def __init__(
        self,
        base_dir: Path,
        logs_dir: Path,
        session_id: str,
        extensions_dir: Path | None = None,
    ) -> None:
        super().__init__()
        self._base_dir = base_dir
        self._logs_dir = logs_dir
        self._session_id = session_id
        self._extensions_dir = extensions_dir or (base_dir / "extensions")
        self._logger = get_logger("main_window")

        # Infrastructure Robot partagée (thread STA unique — Option A)
        self._connector = RobotConnector()
        self._project_mgr = RobotProjectManager(self._connector)
        self._norm_mgr = RobotNormManager(self._connector, self._project_mgr)
        self._case_mgr = RobotLoadCaseManager(self._connector, self._project_mgr)
        self._extractor = RobotStructureExtractor(self._connector, self._project_mgr)
        self._assigner = RobotSectionAssigner(self._connector, self._project_mgr)
        self._prefs_store = ProfileStore(base_dir / "config")
        self._prefs_mgr = RobotPreferencesManager(self._connector, self._project_mgr)
        self._prefs_service = PreferencesService(self._prefs_store, self._prefs_mgr)
        self._report_writer = ReportWriter(logs_dir / "reports")

        self._current_project_name: str | None = None
        self._current_norm_name: str | None = None
        self._loaded_extensions: list[LoadedExtension] = []
        self._updated_widgets: set[QWidget] = set()
        self._refreshing = False
        self._connecting = False

        self.setWindowTitle("KAJIZMO - RSA")
        icon_path = self._base_dir / "assets" / "kajizmo_rsa.ico"
        if not icon_path.is_file():
            icon_path = self._base_dir / "assets" / "kajizmo_rsa.png"
        if icon_path.is_file():
            self.setWindowIcon(QIcon(str(icon_path)))
        self.resize(1100, 740)
        self.setMinimumSize(820, 580)

        with measure_operation("STARTUP", "BUILD_UI"):
            self._build_ui()
        with measure_operation("STARTUP", "LOAD_EXTENSIONS"):
            self._load_all_extensions()
        self._module_tabs.currentChanged.connect(self._on_tab_changed)
        self._update_connection_ui(connected=False)

    def _build_ui(self) -> None:
        central = _BrumeMarineCanvas()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # 1. Fine barre supérieure transparente (uniquement le menu ⋮ à droite)
        top_strip = QHBoxLayout()
        top_strip.setContentsMargins(14, 6, 12, 0)
        top_strip.addStretch()

        self._btn_menu = QToolButton()
        self._btn_menu.setObjectName("MenuDots")
        self._btn_menu.setText("⋮")
        self._btn_menu.setFixedWidth(40)
        self._btn_menu.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(self._btn_menu)
        act_prefs = QAction("Préférences du projet", self)
        act_prefs.triggered.connect(self._open_preferences_dialog)
        act_exts = QAction("Extensions", self)
        act_exts.triggered.connect(self._open_extensions_dialog)
        act_reports = QAction("Rapports & Journaux", self)
        act_reports.triggered.connect(self._open_reports_dialog)
        act_about = QAction("À propos", self)
        act_about.triggered.connect(self._open_about_dialog)
        menu.addAction(act_prefs)
        menu.addAction(act_exts)
        menu.addSeparator()
        menu.addAction(act_reports)
        menu.addSeparator()
        menu.addAction(act_about)
        self._btn_menu.setMenu(menu)
        top_strip.addWidget(self._btn_menu)
        root.addLayout(top_strip)

        # 2. Corps principal
        body = QVBoxLayout()
        body.setContentsMargins(14, 4, 14, 10)
        body.setSpacing(10)

        session_card = QFrame()
        session_card.setObjectName("Card")
        sess_layout = QHBoxLayout(session_card)
        sess_layout.setContentsMargins(14, 10, 14, 10)
        sess_layout.setSpacing(8)

        self._btn_connect = QPushButton("Connecter")
        self._btn_connect.setObjectName("PrimaryButton")
        self._btn_connect.clicked.connect(self._on_connect)
        self._btn_refresh = QPushButton("Rafraîchir")
        self._btn_refresh.clicked.connect(self._on_refresh)
        self._btn_disconnect = QPushButton("Déconnecter")
        self._btn_disconnect.setObjectName("DangerButton")
        self._btn_disconnect.clicked.connect(self._on_disconnect)
        self._btn_calculate = QPushButton("Calculer")
        self._btn_calculate.setObjectName("PrimaryButton")
        self._btn_calculate.clicked.connect(self._on_calculate)
        sess_layout.addWidget(self._btn_connect)
        sess_layout.addWidget(self._btn_refresh)
        sess_layout.addWidget(self._btn_disconnect)
        sess_layout.addStretch()
        sess_layout.addWidget(self._btn_calculate)
        body.addWidget(session_card)

        # 3. Zone des onglets (remplie dynamiquement par les extensions)
        self._module_tabs = QTabWidget()
        body.addWidget(self._module_tabs, stretch=1)

        # Jauge de chargement fixe (hauteur constante : aucun déplacement de widgets)
        prog_row = QHBoxLayout()
        prog_row.setContentsMargins(2, 0, 2, 0)
        prog_row.setSpacing(10)
        self._lbl_progress = QLabel("")
        self._lbl_progress.setFixedHeight(18)
        self._lbl_progress.setStyleSheet(f"color: {MUTED}; font-size: 11px; font-weight: 500;")
        self._progress_bar = QProgressBar()
        self._progress_bar.setRange(0, 100)
        self._progress_bar.setValue(0)
        self._progress_bar.setFixedSize(210, 14)
        self._progress_bar.setTextVisible(True)
        self._progress_bar.setFormat("%p%")
        self._progress_bar.setStyleSheet(
            "QProgressBar { background-color: #E6ECF1; border: 1px solid #C8D5E1; border-radius: 7px; "
            "font-size: 10px; font-weight: 700; color: #17365D; text-align: center; }"
            "QProgressBar::chunk { background-color: #9EC0E2; border-radius: 6px; }"
        )
        self._progress_bar.setVisible(False)
        self._progress_slot = QWidget()
        self._progress_slot.setFixedSize(210, 18)
        slot_layout = QHBoxLayout(self._progress_slot)
        slot_layout.setContentsMargins(0, 0, 0, 0)
        slot_layout.addWidget(self._progress_bar)
        prog_row.addWidget(self._lbl_progress, stretch=1)
        prog_row.addWidget(self._progress_slot)
        body.addLayout(prog_row)

        root.addLayout(body, stretch=1)

        # 4. Barre d'état uniformisée (ligne de 2 px + pastilles fixes sans déplacement)
        self._status_bar = QStatusBar()
        self._status_bar.setSizeGripEnabled(False)
        self.setStatusBar(self._status_bar)

        self._lbl_status = QLabel("○ DÉCONNECTÉ")
        self._lbl_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._lbl_status.setFixedSize(134, 24)

        self._lbl_project = QLabel("")
        self._lbl_project.setStyleSheet(
            f"color: {MUTED}; font-size: 12px; font-weight: 600; padding: 0 10px;"
        )

        self._lbl_calc_status = QLabel("")
        self._lbl_calc_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._lbl_calc_status.setFixedSize(156, 24)

        self._btn_pref_warning = QPushButton("")
        self._btn_pref_warning.setFlat(True)
        self._btn_pref_warning.setFixedSize(188, 24)
        self._btn_pref_warning.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_pref_warning.clicked.connect(self._open_preferences_dialog)

        left_pad = QWidget()
        left_pad.setFixedWidth(10)
        status_gap = QWidget()
        status_gap.setFixedWidth(8)
        right_pad = QWidget()
        right_pad.setFixedWidth(10)
        self._status_bar.addWidget(left_pad)
        self._status_bar.addWidget(self._lbl_status)
        self._status_bar.addWidget(self._lbl_project, stretch=1)
        self._status_bar.addPermanentWidget(self._lbl_calc_status)
        self._status_bar.addPermanentWidget(status_gap)
        self._status_bar.addPermanentWidget(self._btn_pref_warning)
        self._status_bar.addPermanentWidget(right_pad)

    # --- Chargement des extensions ---

    def _make_extension_context(self, extension_dir: Path) -> ExtensionContext:
        return ExtensionContext(
            connector=self._connector,
            project_manager=self._project_mgr,
            norm_manager=self._norm_mgr,
            load_case_manager=self._case_mgr,
            structure_extractor=self._extractor,
            section_assigner=self._assigner,
            report_writer=self._report_writer,
            logs_dir=self._logs_dir,
            session_id=self._session_id,
            extension_dir=extension_dir,
            is_connected_fn=lambda: self._connector.is_connected,
            get_project_name_fn=lambda: self._current_project_name,
            get_norm_name_fn=lambda: self._current_norm_name,
            notify_model_changed_fn=self._on_model_changed,
            report_progress_fn=self.set_progress,
        )

    def set_progress(self, percent: int | None, message: str = "") -> None:
        """Met à jour la jauge de chargement globale (None = indéterminée, <0 = masquer)."""
        if percent is not None and percent < 0:
            self._progress_bar.setVisible(False)
            self._progress_bar.setRange(0, 100)
            self._progress_bar.setValue(0)
            self._lbl_progress.setText("")
            return
        self._lbl_progress.setText(message)
        if percent is None:
            self._progress_bar.setRange(0, 0)
            self._progress_bar.setTextVisible(False)
        else:
            self._progress_bar.setRange(0, 100)
            self._progress_bar.setValue(max(0, min(100, int(percent))))
            self._progress_bar.setTextVisible(True)
        self._progress_bar.setVisible(True)
        QApplication.processEvents()

    def clear_progress_later(self, delay_ms: int = 900) -> None:
        QTimer.singleShot(delay_ms, lambda: self.set_progress(-1))

    def _load_all_extensions(self) -> None:
        self._loaded_extensions = load_extensions(
            self._extensions_dir,
            self._make_extension_context,
        )
        active = [ext for ext in self._loaded_extensions if ext.status == "loaded" and ext.widget is not None]
        if not active:
            empty = QWidget()
            v = QVBoxLayout(empty)
            v.addStretch()
            lbl = QLabel(
                f"Aucune extension chargée.\n\n"
                f"Déposez un dossier d'extension valide dans :\n{self._extensions_dir}"
            )
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setStyleSheet(f"color: {MUTED}; font-size: 13px;")
            v.addWidget(lbl)
            v.addStretch()
            self._module_tabs.addTab(empty, "Extensions")
            return

        for ext in active:
            widget = ext.widget
            # Empêche un onglet de forcer l'étirement vertical de la fenêtre
            widget.setMinimumHeight(0)
            widget.setSizePolicy(
                QSizePolicy.Policy.Expanding,
                QSizePolicy.Policy.Ignored,
            )
            self._module_tabs.addTab(widget, ext.manifest.tab_title)
            signal = getattr(widget, "model_status_changed", None)
            if signal is not None and hasattr(signal, "connect"):
                signal.connect(self._on_model_changed)

    def _active_widgets(self) -> list[QWidget]:
        return [
            ext.widget
            for ext in self._loaded_extensions
            if ext.status == "loaded" and ext.widget is not None
        ]

    # --- Connexion, calcul et rafraîchissement ---

    def _update_connection_ui(self, connected: bool) -> None:
        self._btn_connect.setEnabled(not connected)
        self._btn_refresh.setEnabled(connected)
        self._btn_disconnect.setEnabled(connected)
        self._btn_calculate.setEnabled(connected)

        for widget in self._active_widgets():
            fn = getattr(widget, "set_connected", None)
            if callable(fn):
                try:
                    fn(connected)
                except Exception as err:  # noqa: BLE001
                    log_event(
                        self._logger,
                        logging.WARNING,
                        f"Erreur set_connected({connected}) sur {type(widget).__name__}: {err}",
                        mission="EXT",
                        step="LIFECYCLE",
                    )

        if connected:
            self._status_bar.setStyleSheet(
                f"QStatusBar {{ background-color: #FFFFFF; border-top: 2px solid {SUCCESS}; min-height: 36px; padding: 3px 16px; }}"
            )
            self._lbl_status.setText("● CONNECTÉ")
            self._lbl_status.setStyleSheet(
                "background-color: #E6F4EC; color: #146337; border: 1px solid #9FD3B6; "
                "border-radius: 12px; font-size: 11px; font-weight: 700; padding: 0 10px;"
            )
        else:
            self._status_bar.setStyleSheet(
                f"QStatusBar {{ background-color: #FFFFFF; border-top: 2px solid {VERMILLON}; min-height: 36px; padding: 3px 16px; }}"
            )
            self._lbl_status.setText("○ DÉCONNECTÉ")
            self._lbl_status.setStyleSheet(
                "background-color: #FBE4E4; color: #A6261C; border: 1px solid #E5B4B0; "
                "border-radius: 12px; font-size: 11px; font-weight: 700; padding: 0 10px;"
            )
            self._lbl_project.setText("")
            self._lbl_calc_status.setText("")
            self._lbl_calc_status.setStyleSheet("background: transparent; border: none;")
            self._btn_pref_warning.setText("")
            self._btn_pref_warning.setStyleSheet("background: transparent; border: none;")
            self._btn_pref_warning.setEnabled(False)

    def _is_model_calculated(self) -> bool:
        return self._extractor.is_model_calculated()

    def _update_calc_indicator(self) -> None:
        if not self._connector.is_connected:
            self._lbl_calc_status.setText("")
            self._lbl_calc_status.setStyleSheet("background: transparent; border: none;")
            return
        try:
            calculated = self._is_model_calculated()
        except Exception:  # noqa: BLE001
            self._lbl_calc_status.setText("")
            self._lbl_calc_status.setStyleSheet("background: transparent; border: none;")
            return

        if calculated:
            self._lbl_calc_status.setText("● Modèle calculé")
            self._lbl_calc_status.setStyleSheet(
                "background-color: #E6F4EC; color: #146337; border: 1px solid #9FD3B6; "
                "border-radius: 12px; font-size: 11px; font-weight: 700; padding: 0 8px;"
            )
        else:
            self._lbl_calc_status.setText("● Non calculé")
            self._lbl_calc_status.setStyleSheet(
                "background-color: #FBE4E4; color: #A6261C; border: 1px solid #E5B4B0; "
                "border-radius: 12px; font-size: 11px; font-weight: 700; padding: 0 8px;"
            )

    def _update_preferences_indicator(self) -> None:
        if not self._connector.is_connected:
            self._btn_pref_warning.setText("")
            self._btn_pref_warning.setStyleSheet("background: transparent; border: none;")
            self._btn_pref_warning.setEnabled(False)
            return
        try:
            comp = self._prefs_service.compare_with_active_project()
        except Exception:  # noqa: BLE001
            self._btn_pref_warning.setText("")
            self._btn_pref_warning.setStyleSheet("background: transparent; border: none;")
            self._btn_pref_warning.setEnabled(False)
            return

        self._btn_pref_warning.setEnabled(True)
        if comp.is_conformant:
            self._btn_pref_warning.setText("✓ Préf. conformes")
            self._btn_pref_warning.setStyleSheet(
                "background-color: #E6F4EC; color: #146337; border: 1px solid #9FD3B6; "
                "border-radius: 12px; font-size: 11px; font-weight: 700; padding: 0 8px;"
            )
        else:
            self._btn_pref_warning.setText("⚠ Paramètres différents")
            self._btn_pref_warning.setStyleSheet(
                "background-color: #FBE4E4; color: #A6261C; border: 1px solid #E5B4B0; "
                "border-radius: 12px; font-size: 11px; font-weight: 700; padding: 0 8px;"
            )

    def _on_connect(self) -> None:
        if self._connecting or self._connector.is_connected:
            return
        self._connecting = True
        self._btn_connect.setEnabled(False)
        try:
            self.set_progress(15, "Connexion à Robot Structural Analysis…")
            self._updated_widgets.clear()
            with self._measure_step("CONNECT"):
                self._connector.connect()
            with measure_operation("SESSION", "INITIAL_REFRESH"):
                self._refresh_session(all_tabs=False)
        except RobotConnectorError as err:
            self.set_progress(-1)
            QMessageBox.warning(self, "Connexion impossible", str(err))
            self._update_connection_ui(False)
        finally:
            self._connecting = False
            self._btn_connect.setEnabled(not self._connector.is_connected)

    def _measure_step(self, step: str):
        return measure_operation("SESSION", step)

    def _on_model_changed(self) -> None:
        # Les autres onglets seront relus à leur prochaine ouverture.
        source = self.sender()
        self._updated_widgets.clear()
        if source in self._active_widgets():
            self._updated_widgets.add(source)
        for widget in self._active_widgets():
            if widget is not source:
                fn = getattr(widget, "on_model_changed", None)
                if callable(fn):
                    with measure_operation("EXT", f"{type(widget).__name__}.MODEL_CHANGED"):
                        fn()
        self._update_calc_indicator()

    def _on_tab_changed(self, _index: int) -> None:
        widget = self._module_tabs.currentWidget()
        if (
            self._refreshing or not self._connector.is_connected
            or widget not in self._active_widgets() or widget in self._updated_widgets
        ):
            return
        self._refreshing = True
        try:
            self.set_progress(None, "Actualisation de l’onglet…")
            self._refresh_widget(widget)
            self.set_progress(100, "Onglet actualisé")
            self.clear_progress_later(900)
        finally:
            self._refreshing = False

    def _refresh_widget(self, widget: QWidget) -> None:
        fn = getattr(widget, "on_refresh", None)
        if callable(fn):
            try:
                with self._measure_step(f"TAB_{type(widget).__name__}"):
                    fn()
            except Exception as err:  # noqa: BLE001
                self._updated_widgets.discard(widget)
                log_event(
                    self._logger, logging.WARNING,
                    f"Erreur on_refresh() sur {type(widget).__name__}: {err}",
                    mission="EXT", step="REFRESH",
                )
                return
        self._updated_widgets.add(widget)

    def _on_calculate(self) -> None:
        if not self._connector.is_connected:
            return
        try:
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            self.set_progress(None, "Calcul Robot en cours…")
            with measure_operation("SESSION", "CALCULATE"):
                ok = self._extractor.calculate_model()
            self.set_progress(100, "Calcul terminé" if ok else "Calcul incomplet")
        except Exception as err:  # noqa: BLE001
            self.set_progress(-1)
            QMessageBox.warning(self, "Erreur de calcul", str(err))
            return
        finally:
            QApplication.restoreOverrideCursor()
            self._update_calc_indicator()
            self.clear_progress_later(1200)

        if ok:
            QMessageBox.information(
                self,
                "Calcul terminé",
                "Le calcul Robot est terminé : les résultats sont disponibles.",
            )
        else:
            QMessageBox.warning(
                self,
                "Calcul incomplet",
                "Le calcul s'est terminé mais aucun résultat n'est disponible.",
            )

    def _on_refresh(self) -> None:
        with measure_operation("SESSION", "REFRESH_ALL"):
            self._refresh_session(all_tabs=True)

    def _refresh_session(self, *, all_tabs: bool) -> None:
        if not self._connector.is_connected or self._refreshing:
            return
        self._refreshing = True
        initial_widget = self._module_tabs.currentWidget()
        try:
            self._refresh_session_content(all_tabs=all_tabs)
        finally:
            self._refreshing = False
            if self._module_tabs.currentWidget() is not initial_widget:
                QTimer.singleShot(0, lambda: self._on_tab_changed(self._module_tabs.currentIndex()))

    def _refresh_session_content(self, *, all_tabs: bool) -> None:
        try:
            self.set_progress(10, "Lecture des informations du projet…")
            with self._measure_step("PROJECT"):
                proj = self._project_mgr.get_project_info()
            self._current_project_name = proj.file_name or "(non enregistré)"
            self._lbl_project.setText(f"Projet : {self._current_project_name}")

            self.set_progress(25, "Lecture de la norme active…")
            with self._measure_step("NORM"):
                norm = self._norm_mgr.get_norm_info()
            self._current_norm_name = norm.combination_norm_name
        except (RobotConnectorError, RobotProjectError, RobotNormError) as err:
            self.set_progress(-1)
            QMessageBox.warning(self, "Erreur de lecture", str(err))
            return

        self._update_connection_ui(True)
        widgets = self._active_widgets() if all_tabs else [self._module_tabs.currentWidget()]
        total = max(1, len(widgets))
        for idx, widget in enumerate(widgets, start=1):
            pct = 30 + int(55 * idx / total)
            self.set_progress(pct, f"Actualisation de l'onglet {idx}/{total}…")
            if widget in self._active_widgets():
                self._refresh_widget(widget)
        self.set_progress(92, "Vérification des préférences et de l'état du calcul…")
        with self._measure_step("PREFERENCES"):
            self._update_preferences_indicator()
        with self._measure_step("CALC_STATUS"):
            self._update_calc_indicator()
        self.set_progress(100, "Interface actualisée")
        self.clear_progress_later(900)

    def _on_disconnect(self) -> None:
        self._updated_widgets.clear()
        for widget in self._active_widgets():
            fn = getattr(widget, "on_disconnect", None)
            if callable(fn):
                try:
                    fn()
                except Exception as err:  # noqa: BLE001
                    log_event(
                        self._logger,
                        logging.WARNING,
                        f"Erreur on_disconnect() sur {type(widget).__name__}: {err}",
                        mission="EXT",
                        step="DISCONNECT",
                    )
        if self._connector.is_connected and not self._connector.has_unexpected_instance:
            self._connector.disconnect()
        self._current_project_name = None
        self._current_norm_name = None
        self._lbl_project.setText("")
        self._update_connection_ui(False)

    # --- Menu [⋮] ---

    def _open_preferences_dialog(self) -> None:
        dlg = PreferencesDialog(
            self._prefs_service,
            is_connected=self._connector.is_connected,
            parent=self,
        )
        dlg.exec()
        if dlg.changed:
            self._update_preferences_indicator()

    def _open_extensions_dialog(self) -> None:
        dlg = ExtensionsDialog(self._extensions_dir, self._loaded_extensions, parent=self)
        dlg.exec()

    def _open_reports_dialog(self) -> None:
        dlg = ReportsLogsDialog(self._logs_dir, parent=self)
        dlg.exec()

    def _open_about_dialog(self) -> None:
        active_titles = [
            ext.manifest.tab_title
            for ext in self._loaded_extensions
            if ext.status == "loaded"
        ]
        dlg = AboutDialog(
            base_dir=self._base_dir,
            extensions_dir=self._extensions_dir,
            logs_dir=self._logs_dir,
            active_extensions=active_titles,
            parent=self,
        )
        dlg.exec()

    def closeEvent(self, event) -> None:  # noqa: N802
        for widget in self._active_widgets():
            fn = getattr(widget, "shutdown", None)
            if callable(fn):
                try:
                    fn()
                except Exception:  # noqa: BLE001
                    pass
        if self._connector.is_connected and not self._connector.has_unexpected_instance:
            self._connector.disconnect()
        super().closeEvent(event)


def run_gui(*, started_at: float | None = None) -> int:
    """Point d'entrée de l'interface graphique PySide6 avec écran de démarrage."""
    gui_started = perf_counter()
    from kajizmo_core.presentation.splash import KajizmoSplashScreen

    base_dir = _runtime_base_dir()
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyleSheet(build_stylesheet(base_dir / "assets"))
    icon_path = base_dir / "assets" / "kajizmo_rsa.ico"
    if not icon_path.is_file():
        icon_path = base_dir / "assets" / "kajizmo_rsa.png"
    if icon_path.is_file():
        app.setWindowIcon(QIcon(str(icon_path)))

    log_info = setup_logging(base_dir / "logs", console_level=logging.WARNING)
    if started_at is not None:
        log_event(get_logger("startup"), logging.INFO, "Imports et initialisation avant journalisation",
                  mission="STARTUP", step="PRE_LOGGING", duration_ms=(perf_counter() - started_at) * 1000)
    splash = KajizmoSplashScreen(base_dir)
    splash.show()
    splash.set_step(15, "Initialisation des journaux…")
    splash.set_step(45, "Chargement du noyau et des extensions…")
    with measure_operation("STARTUP", "MAIN_WINDOW"):
        window = MainWindow(
            base_dir=base_dir,
            logs_dir=log_info.logs_dir,
            session_id=log_info.session_id,
        )
    splash.set_step(100, "Prêt")
    window.show()
    startup_start = started_at if started_at is not None else gui_started
    log_event(get_logger("startup"), logging.INFO, "Fenêtre affichée", mission="STARTUP",
              step="WINDOW_SHOWN", duration_ms=(perf_counter() - startup_start) * 1000)

    def finish_splash():
        splash.close()
        log_event(get_logger("startup"), logging.INFO, "Écran de démarrage fermé", mission="STARTUP",
                  step="SPLASH_CLOSED", duration_ms=(perf_counter() - startup_start) * 1000)

    QTimer.singleShot(450, finish_splash)
    try:
        return app.exec()
    finally:
        shutdown_logging()
