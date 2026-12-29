"""Boîtes de dialogue secondaires accessibles depuis le menu [⋮]."""

from __future__ import annotations

import os
import platform
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QListWidget,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from kajizmo_core import __version__ as CORE_VERSION
from kajizmo_core.application.services.preferences_service import (
    PreferencesService,
)
from kajizmo_core.domain.models.project_preferences import (
    PreferenceDiffStatus,
)
from kajizmo_core.infrastructure.persistence.cov_parser import CovParseError
from kajizmo_core.presentation.theme import MUTED, NAVY, SUCCESS, VERMILLON


class _SmoothAboutHeader(QWidget):
    """En-tête avec dégradé bleu lisse se fondant dans le blanc/clair."""

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        grad = QLinearGradient(0, 0, 0, self.height())
        grad.setColorAt(0.00, QColor("#0F2A4A"))
        grad.setColorAt(0.38, QColor("#17365D"))
        grad.setColorAt(0.68, QColor("#4A74A5"))
        grad.setColorAt(0.88, QColor("#C4D4E4"))
        grad.setColorAt(1.00, QColor("#FFFFFF"))
        painter.fillRect(self.rect(), grad)


class AboutDialog(QDialog):
    """Fenêtre À propos épurée (logo, dégradé continu, environnement, auteur)."""

    def __init__(
        self,
        *,
        base_dir: Path | None = None,
        extensions_dir: Path | None = None,
        logs_dir: Path | None = None,
        active_extensions: list[str] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("À propos de KAJIZMO - RSA")
        self.setFixedSize(540, 356)
        self.setModal(True)
        self.setStyleSheet("AboutDialog { background-color: #FFFFFF; }")

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 14)
        root.setSpacing(10)

        # En-tête dégradé continu peint via QPainter
        header = _SmoothAboutHeader()
        header.setFixedHeight(124)
        hdr_layout = QHBoxLayout(header)
        hdr_layout.setContentsMargins(24, 14, 24, 30)
        hdr_layout.setSpacing(14)

        if base_dir is not None:
            logo_path = base_dir / "assets" / "kajizmo_rsa.png"
            if logo_path.is_file():
                lbl_logo = QLabel()
                lbl_logo.setPixmap(
                    QPixmap(str(logo_path)).scaled(
                        60,
                        60,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
                hdr_layout.addWidget(lbl_logo)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title = QLabel("KAJIZMO - RSA")
        title.setStyleSheet("color: #FFFFFF; font-size: 22px; font-weight: 700; letter-spacing: 1px;")
        subtitle = QLabel("Plateforme modulaire pour Autodesk Robot Structural Analysis 2026")
        subtitle.setStyleSheet("color: #DCE7F2; font-size: 12px;")
        title_col.addStretch()
        title_col.addWidget(title)
        title_col.addWidget(subtitle)
        title_col.addStretch()
        hdr_layout.addLayout(title_col, stretch=1)
        root.addWidget(header)

        # Informations techniques (sans chemins de dossiers)
        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(22, 0, 22, 0)
        body_layout.setSpacing(10)

        form = QFormLayout()
        form.setContentsMargins(4, 2, 4, 4)
        form.setHorizontalSpacing(18)
        form.setVerticalSpacing(8)

        py_ver = sys.version.split()[0]
        try:
            import PySide6

            qt_ver = PySide6.__version__
        except Exception:  # noqa: BLE001
            qt_ver = "?"
        try:
            import ezdxf

            ezdxf_ver = ezdxf.__version__
        except Exception:  # noqa: BLE001
            ezdxf_ver = "non installé"

        os_str = f"{platform.system()} {platform.release()} ({platform.architecture()[0]})"
        ext_list = active_extensions or []
        ext_str = (
            f"{len(ext_list)} active(s) — " + ", ".join(ext_list)
            if ext_list
            else "Aucune extension active"
        )

        rows = [
            ("Version du noyau", f"{CORE_VERSION} — Architecture à extensions"),
            ("Environnement", f"Python {py_ver}  |  PySide6 {qt_ver}  |  ezdxf {ezdxf_ver}"),
            ("Interface Robot", "RobotOM 26.0 (COM STA mono-thread)"),
            ("Système", os_str),
            ("Extensions actives", ext_str),
        ]
        for label, value in rows:
            lbl_k = QLabel(f"{label} :")
            lbl_k.setStyleSheet(f"color: {MUTED}; font-size: 12px; font-weight: 600;")
            lbl_v = QLabel(value)
            lbl_v.setWordWrap(True)
            lbl_v.setStyleSheet("font-size: 12px;")
            form.addRow(lbl_k, lbl_v)

        body_layout.addLayout(form)

        signature = QLabel("© 2026 Riana Stellia")
        signature.setAlignment(Qt.AlignmentFlag.AlignCenter)
        signature.setStyleSheet(f"color: {NAVY}; font-size: 13px; font-weight: 700; padding-top: 6px;")
        body_layout.addWidget(signature)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_close = QPushButton("Fermer")
        btn_close.setObjectName("PrimaryButton")
        btn_close.clicked.connect(self.accept)
        btn_row.addWidget(btn_close)
        body_layout.addLayout(btn_row)

        root.addWidget(body, stretch=1)


class PreferencesDialog(QDialog):
    """Gestion du profil .cov par défaut et application ciblée sur Robot."""

    def __init__(
        self,
        prefs_service: PreferencesService,
        *,
        is_connected: bool,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._prefs_service = prefs_service
        self._is_connected = is_connected
        self.changed = False

        self.setWindowTitle("Préférences du projet")
        self.resize(760, 440)
        self.setModal(True)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(10)

        card = QFrame()
        card.setObjectName("Card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(14, 12, 14, 12)
        card_layout.setSpacing(10)

        top = QHBoxLayout()
        self._lbl_profile = QLabel("")
        self._lbl_profile.setStyleSheet(f"color: {NAVY}; font-size: 13px; font-weight: 600;")
        top.addWidget(self._lbl_profile)
        top.addStretch()
        btn_reset = QPushButton("Revenir au défaut")
        btn_reset.clicked.connect(self._on_reset_default)
        top.addWidget(btn_reset)
        btn_change = QPushButton("Changer le .cov…")
        btn_change.clicked.connect(self._on_change_cov)
        top.addWidget(btn_change)
        card_layout.addLayout(top)

        self._table = QTableWidget(0, 4)
        self._table.setHorizontalHeaderLabels(
            ["Paramètre", "Projet actif", "Profil par défaut", "Statut"]
        )
        self._table.setAlternatingRowColors(True)
        self._table.verticalHeader().setVisible(False)
        hdr = self._table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        card_layout.addWidget(self._table, stretch=1)
        lbl_note = QLabel(
            "Certaines options du fichier .cov (maillage fin, unités détaillées) ne sont pas "
            "exposées par RobotOM 26.0 et restent gérées dans Robot."
        )
        lbl_note.setWordWrap(True)
        lbl_note.setStyleSheet(f"color: {MUTED}; font-size: 11px;")
        card_layout.addWidget(lbl_note)
        root.addWidget(card, stretch=1)

        btns = QHBoxLayout()
        btns.addStretch()

        btn_close = QPushButton("Fermer")
        btn_close.clicked.connect(self.accept)
        btns.addWidget(btn_close)

        self._btn_apply = QPushButton("Appliquer au projet")
        self._btn_apply.setObjectName("PrimaryButton")
        self._btn_apply.setEnabled(is_connected)
        self._btn_apply.clicked.connect(self._on_apply)
        btns.addWidget(self._btn_apply)
        root.addLayout(btns)

        self.refresh_comparison()

    def refresh_comparison(self) -> None:
        profile = self._prefs_service.get_active_profile()
        self._lbl_profile.setText(f"Profil actif : {profile.name}")

        if not self._is_connected:
            rows = [
                ("Norme combinaisons", "—", profile.combination_norm or "—", "Non connecté"),
                ("Norme BA (ferr. réel)", "—", profile.rc_real_norm or "—", "Non connecté"),
                ("Norme sismique", "—", profile.seismic_norm or "—", "Non connecté"),
                ("Base matériaux", "—", profile.material_database or "—", "Non connecté"),
                (
                    "Unités (.cov)",
                    "—",
                    f"Longueur={profile.length_unit or '?'}, Force={profile.force_unit or '?'}",
                    "Non exposé",
                ),
            ]
            self._table.setRowCount(len(rows))
            for r, vals in enumerate(rows):
                for c, text in enumerate(vals):
                    it = QTableWidgetItem(text)
                    it.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
                    self._table.setItem(r, c, it)
            return

        try:
            comp = self._prefs_service.compare_with_active_project()
        except Exception as err:  # noqa: BLE001
            QMessageBox.warning(self, "Erreur de lecture", str(err))
            return

        self._table.setRowCount(len(comp.items))
        for r, item in enumerate(comp.items):
            if item.status == PreferenceDiffStatus.CONFORME:
                status_label = "Conforme"
                color = SUCCESS
            elif item.status == PreferenceDiffStatus.DIFFERENT:
                status_label = "Différent"
                color = VERMILLON
            else:
                status_label = "Non exposé"
                color = MUTED

            vals = (
                item.label,
                item.current_value or "—",
                item.expected_value or "—",
                status_label,
            )
            for c, text in enumerate(vals):
                cell = QTableWidgetItem(text)
                cell.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
                if c == 3:
                    cell.setForeground(QBrush(QColor(color)))
                self._table.setItem(r, c, cell)

    def _on_change_cov(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Sélectionner un fichier de préférences (.cov)",
            "",
            "Profils Robot (*.cov);;Tous les fichiers (*.*)",
        )
        if not path:
            return
        try:
            profile = self._prefs_service.import_cov_file(path)
            self.changed = True
            self.refresh_comparison()
            QMessageBox.information(
                self,
                "Profil importé",
                f"Le profil {profile.name!r} a été copié en interne.\n"
                "Le fichier d'origine n'est plus requis.",
            )
        except CovParseError as err:
            QMessageBox.warning(self, "Fichier .cov invalide", str(err))

    def _on_reset_default(self) -> None:
        profile = self._prefs_service.reset_to_default()
        self.changed = True
        self.refresh_comparison()
        QMessageBox.information(
            self,
            "Profil réinitialisé",
            f"Retour au profil par défaut embarqué : {profile.name!r}.",
        )

    def _on_apply(self) -> None:
        reply = QMessageBox.question(
            self,
            "Confirmer l'application",
            "Appliquer les paramètres du profil actif sur le projet Robot ouvert ?\n\n"
            "Attention : un changement de norme peut invalider des résultats existants.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        res = self._prefs_service.apply_active_profile()
        self.changed = True
        self.refresh_comparison()

        if res.errors:
            QMessageBox.warning(
                self,
                "Application partielle",
                "Certains paramètres n'ont pas pu être appliqués :\n" + "\n".join(res.errors),
            )
        else:
            QMessageBox.information(
                self,
                "Préférences appliquées",
                f"Paramètres appliqués : {len(res.applied_keys)}.",
            )


class ReportsLogsDialog(QDialog):
    """Fenêtre de consultation lecture seule des rapports et journaux de session."""

    def __init__(self, logs_dir: Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._logs_dir = logs_dir
        self._reports_dir = logs_dir / "reports"
        self.setWindowTitle("Rapports & Journaux")
        self.resize(900, 620)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        # Zone supérieure : Rapports
        reports_card = QFrame()
        reports_card.setObjectName("Card")
        rep_layout = QVBoxLayout(reports_card)
        rep_layout.setContentsMargins(14, 10, 14, 12)
        rep_layout.setSpacing(8)

        rep_header = QHBoxLayout()
        lbl_rep = QLabel("Historique des rapports")
        lbl_rep.setObjectName("SectionTitle")
        rep_header.addWidget(lbl_rep)
        rep_header.addStretch()
        btn_refresh = QPushButton("Rafraîchir")
        btn_refresh.clicked.connect(self.refresh_all)
        rep_header.addWidget(btn_refresh)
        rep_layout.addLayout(rep_header)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        self._list_reports = QListWidget()
        self._list_reports.currentItemChanged.connect(self._on_report_selected)
        self._txt_report = QPlainTextEdit()
        self._txt_report.setReadOnly(True)
        splitter.addWidget(self._list_reports)
        splitter.addWidget(self._txt_report)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 2)
        rep_layout.addWidget(splitter)

        root.addWidget(reports_card, stretch=3)

        # Zone inférieure : Journaux
        logs_card = QFrame()
        logs_card.setObjectName("Card")
        logs_layout = QVBoxLayout(logs_card)
        logs_layout.setContentsMargins(14, 10, 14, 12)
        logs_layout.setSpacing(8)

        logs_header = QHBoxLayout()
        lbl_logs = QLabel("Journaux d'exécution")
        lbl_logs.setObjectName("SectionTitle")
        logs_header.addWidget(lbl_logs)
        logs_header.addStretch()

        lbl_file = QLabel("Fichier :")
        lbl_file.setObjectName("MutedLabel")
        logs_header.addWidget(lbl_file)

        self._cmb_log_file = QComboBox()
        self._cmb_log_file.addItems(["application.log", "errors.log", "implantation.log"])
        self._cmb_log_file.currentTextChanged.connect(self._reload_logs)
        logs_header.addWidget(self._cmb_log_file)

        lbl_level = QLabel("Niveau :")
        lbl_level.setObjectName("MutedLabel")
        logs_header.addWidget(lbl_level)

        self._cmb_level = QComboBox()
        self._cmb_level.addItems(["TOUS", "INFO", "WARNING", "ERROR", "CRITICAL"])
        self._cmb_level.currentTextChanged.connect(self._reload_logs)
        logs_header.addWidget(self._cmb_level)

        btn_open = QPushButton("Ouvrir dossier")
        btn_open.clicked.connect(self._open_logs_folder)
        logs_header.addWidget(btn_open)
        logs_layout.addLayout(logs_header)

        self._txt_logs = QPlainTextEdit()
        self._txt_logs.setReadOnly(True)
        logs_layout.addWidget(self._txt_logs)

        root.addWidget(logs_card, stretch=2)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_close = QPushButton("Fermer")
        btn_close.clicked.connect(self.accept)
        btn_row.addWidget(btn_close)
        root.addLayout(btn_row)

        self.refresh_all()

    def refresh_all(self) -> None:
        self._list_reports.clear()
        self._txt_report.clear()
        if self._reports_dir.is_dir():
            files = sorted(
                self._reports_dir.glob("*.txt"),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            for path in files:
                self._list_reports.addItem(path.name)
            if files:
                self._list_reports.setCurrentRow(0)
        self._reload_logs()

    def _on_report_selected(self, current, _previous) -> None:
        if current is None:
            self._txt_report.clear()
            return
        path = self._reports_dir / current.text()
        if path.is_file():
            self._txt_report.setPlainText(path.read_text(encoding="utf-8", errors="replace"))

    def _reload_logs(self) -> None:
        filename = self._cmb_log_file.currentText() if hasattr(self, "_cmb_log_file") else "application.log"
        app_log = self._logs_dir / filename
        if not app_log.is_file():
            self._txt_logs.setPlainText(f"Aucun journal disponible ({filename}).")
            return
        level = self._cmb_level.currentText()
        lines = app_log.read_text(encoding="utf-8", errors="replace").splitlines()
        if level != "TOUS":
            lines = [line for line in lines if f"| {level}" in line]
        self._txt_logs.setPlainText("\n".join(lines[-200:]))

    def _open_logs_folder(self) -> None:
        self._logs_dir.mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(str(self._logs_dir))  # type: ignore[attr-defined]
