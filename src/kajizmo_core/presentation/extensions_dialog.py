"""Dialogue listant les extensions détectées dans le dossier ``extensions/``."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from kajizmo_core.extensions.contract import LoadedExtension
from kajizmo_core.presentation.theme import MUTED, NAVY, SUCCESS, VERMILLON


class ExtensionsDialog(QDialog):
    """Affiche l'état des extensions découvertes au démarrage."""

    def __init__(
        self,
        extensions_dir: Path,
        loaded: list[LoadedExtension],
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._extensions_dir = extensions_dir
        self.setWindowTitle("Extensions KAJIZMO - RSA")
        self.resize(840, 460)

        n_active = sum(1 for e in loaded if e.status == "loaded")
        n_off = sum(1 for e in loaded if e.status == "disabled")
        n_err = sum(1 for e in loaded if e.status == "error")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        card = QFrame()
        card.setObjectName("Card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(14, 12, 14, 12)
        card_layout.setSpacing(10)

        header = QHBoxLayout()
        lbl_counts = QLabel(
            f"{n_active} active(s)   ·   {n_off} désactivée(s)   ·   {n_err} en erreur"
        )
        lbl_counts.setStyleSheet(f"color: {NAVY}; font-size: 13px; font-weight: 700;")
        header.addWidget(lbl_counts)
        header.addStretch()
        btn_open = QPushButton("Ouvrir le dossier extensions/")
        btn_open.clicked.connect(self._open_folder)
        header.addWidget(btn_open)
        card_layout.addLayout(header)

        lbl_info = QLabel(
            f"Dossier surveillé : {extensions_dir}\n"
            "Ajoutez, renommez (_préfixe) ou supprimez un sous-dossier puis relancez "
            "l'application pour activer ou retirer une extension."
        )
        lbl_info.setWordWrap(True)
        lbl_info.setStyleSheet(f"color: {MUTED}; font-size: 12px;")
        card_layout.addWidget(lbl_info)

        table = QTableWidget(len(loaded), 5)
        table.setHorizontalHeaderLabels(["Ordre", "Onglet", "Dossier / Description", "Version", "État"])
        table.setAlternatingRowColors(True)
        table.verticalHeader().setVisible(False)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        hdr = table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)

        for row, ext in enumerate(loaded):
            m = ext.manifest
            table.setItem(row, 0, QTableWidgetItem(str(m.order)))
            table.setItem(row, 1, QTableWidgetItem(m.tab_title))
            desc_text = m.folder.name if not m.description else f"{m.folder.name} — {m.description}"
            desc_item = QTableWidgetItem(desc_text)
            if m.description:
                desc_item.setToolTip(m.description)
            table.setItem(row, 2, desc_item)
            table.setItem(row, 3, QTableWidgetItem(m.version))

            if ext.status == "loaded":
                state_item = QTableWidgetItem("Active")
                state_item.setForeground(QBrush(QColor(SUCCESS)))
            elif ext.status == "disabled":
                state_item = QTableWidgetItem("Désactivée")
                state_item.setForeground(QBrush(QColor(MUTED)))
            else:
                state_item = QTableWidgetItem(f"Erreur : {ext.error or 'inconnue'}")
                state_item.setForeground(QBrush(QColor(VERMILLON)))
                state_item.setToolTip(ext.error or "")
            table.setItem(row, 4, state_item)

        card_layout.addWidget(table, stretch=1)
        layout.addWidget(card, stretch=1)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_close = QPushButton("Fermer")
        btn_close.setObjectName("PrimaryButton")
        btn_close.clicked.connect(self.accept)
        btn_row.addWidget(btn_close)
        layout.addLayout(btn_row)

    def _open_folder(self) -> None:
        self._extensions_dir.mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(str(self._extensions_dir))  # type: ignore[attr-defined]
