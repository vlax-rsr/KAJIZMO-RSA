"""Carte de vérification et de conversion des planchers en bardages."""

from __future__ import annotations

import logging

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox, QFrame, QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPushButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from conversion_bardages import CladdingConverter, robot_constants, save_snapshot
from entete_repliable import EnteteRepliable
from kajizmo_core.infrastructure.logging_config import get_logger, log_event
from kajizmo_core.presentation.theme import MUTED, NAVY, SUCCESS, VERMILLON

DIRECTIONS = {
    "Deux directions": "Two-way",
    "Direction X locale": "One-way X",
    "Direction Y locale": "One-way Y",
}


class SectionBardages(QFrame):
    toggled = Signal()
    model_status_changed = Signal()

    def __init__(self, context) -> None:
        super().__init__()
        self._context = context
        self._constants = None
        self._panels = {}
        self._levels = {}
        self._checked = set()
        self._updating = False
        self._busy = False
        self.expanded = False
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
        row.addWidget(self._dot)
        text = QVBoxLayout()
        text.setSpacing(2)
        top = QHBoxLayout()
        title = QLabel("Conversion en bardages")
        title.setStyleSheet(f"color: {NAVY}; font-size: 13px; font-weight: 700;")
        top.addWidget(title)
        self._status = QLabel()
        top.addWidget(self._status)
        top.addStretch()
        text.addLayout(top)
        subtitle = QLabel("Identifier les planchers et distribuer leurs charges")
        subtitle.setStyleSheet(f"color: {MUTED}; font-size: 12px;")
        text.addWidget(subtitle)
        row.addLayout(text, stretch=1)
        self._analyse = QPushButton("Analyser")
        self._analyse.setObjectName("PrimaryButton")
        self._analyse.clicked.connect(self._analyze)
        row.addWidget(self._analyse)
        layout.addWidget(header)

        self._details = QWidget()
        details = QVBoxLayout(self._details)
        details.setContentsMargins(14, 4, 14, 12)
        details.setSpacing(8)
        options = QHBoxLayout()
        options.setSpacing(10)
        options.addWidget(QLabel("Direction des charges"))
        self._direction = QComboBox()
        self._direction.addItems(DIRECTIONS)
        options.addWidget(self._direction)
        options.addWidget(QLabel("Niveau"))
        self._level = QComboBox()
        self._level.addItem("Tous les niveaux")
        self._level.currentTextChanged.connect(self._filter)
        options.addWidget(self._level)
        options.addStretch()
        for label, checked in (("Tout sélectionner", True), ("Vider", False)):
            button = QPushButton(label)
            button.clicked.connect(lambda _=False, c=checked: self._check_visible(c))
            options.addWidget(button)
        details.addLayout(options)
        self._table = QTableWidget(0, 4)
        self._table.setHorizontalHeaderLabels(["", "ID", "Niveau", "Z (m)"])
        self._table.verticalHeader().setVisible(False)
        self._table.setAlternatingRowColors(True)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self._table.setColumnWidth(0, 42)
        self._table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self._table.horizontalHeader().setStretchLastSection(True)
        self._table.itemChanged.connect(self._item_changed)
        details.addWidget(self._table, stretch=1)
        bottom = QHBoxLayout()
        self._count = QLabel()
        self._count.setStyleSheet(f"color: {MUTED};")
        bottom.addWidget(self._count, stretch=1)
        self._convert = QPushButton("Convertir les planchers sélectionnés")
        self._convert.setObjectName("PrimaryButton")
        self._convert.clicked.connect(self._convert_checked)
        bottom.addWidget(self._convert)
        details.addLayout(bottom)
        self._details.setVisible(False)
        layout.addWidget(self._details, stretch=1)
        self.invalider()
        self.set_connected(False)

    def _toggle(self) -> None:
        self.expanded = not self.expanded
        self._details.setVisible(self.expanded)
        self._arrow.setText("▾" if self.expanded else "▸")
        self.toggled.emit()

    def set_connected(self, connected: bool) -> None:
        if not connected:
            self._constants = None
        self._analyse.setEnabled(connected and not self._busy)
        self._convert.setEnabled(connected and bool(self._checked) and not self._busy)
        if not connected:
            self._status.setText("Connectez Robot pour analyser")

    def invalider(self) -> None:
        self._panels = {}
        self._levels = {}
        self._checked = set()
        self._updating = True
        self._table.setRowCount(0)
        self._level.clear()
        self._level.addItem("Tous les niveaux")
        self._updating = False
        self._analyse.setText("Analyser")
        self._status.setText("À analyser")
        self._dot.setText("○")
        self._dot.setStyleSheet(f"color: {MUTED}; font-size: 13px; font-weight: 700;")
        self._status.setStyleSheet(f"color: {MUTED}; font-size: 12px; font-weight: 600;")
        self._update_count()

    def _converter(self) -> CladdingConverter:
        app = self._context.connector.application
        if self._constants is None:
            self._constants = robot_constants(app)
        return CladdingConverter(app, self._constants)

    def _analyze(self) -> None:
        if self._busy or not self._context.is_connected_fn():
            return
        self._busy = True
        self.invalider()
        self._analyse.setEnabled(False)
        try:
            self._context.report_progress_fn(None, "Analyse des planchers…")
            converter = self._converter()
            result = converter.list_floors()
            self._levels = converter.floor_levels(result.panels)
            self._panels = {p.number: p for p in result.panels}
            self._updating = True
            try:
                self._level.addItems(sorted(set(self._levels.values())))
            finally:
                self._updating = False
            self._filter()
            self._status.setText(f"{len(self._panels)} plancher(s) détecté(s)")
            self._dot.setText("✓")
            self._dot.setStyleSheet(f"color: {SUCCESS}; font-size: 13px; font-weight: 700;")
            self._analyse.setText("Réanalyser")
            if result.rejected:
                QMessageBox.warning(
                    self, "Analyse des planchers",
                    f"{len(result.rejected)} élément(s) écarté(s).\n" + "\n".join(result.rejected[:10]),
                )
        except Exception as err:  # noqa: BLE001
            self.invalider()
            self._status.setText("Erreur d’analyse")
            self._dot.setText("⚠")
            self._dot.setStyleSheet(f"color: {VERMILLON};")
            QMessageBox.warning(self, "Analyse impossible", str(err))
        finally:
            self._busy = False
            self.set_connected(self._context.is_connected_fn())
            self._context.report_progress_fn(-1, "")

    def _filter(self, _text=None) -> None:
        if self._updating:
            return
        level = self._level.currentText()
        numbers = sorted(self._panels, key=lambda n: (self._panels[n].elevation, n))
        if level != "Tous les niveaux":
            numbers = [n for n in numbers if self._levels.get(n) == level]
        self._updating = True
        try:
            self._table.setRowCount(len(numbers))
            for row, number in enumerate(numbers):
                item = QTableWidgetItem()
                item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
                item.setData(Qt.ItemDataRole.UserRole, number)
                item.setCheckState(
                    Qt.CheckState.Checked if number in self._checked else Qt.CheckState.Unchecked
                )
                self._table.setItem(row, 0, item)
                values = (str(number), self._levels.get(number, "Non associé"),
                          f"{self._panels[number].elevation:.3f}".replace(".", ","))
                for col, value in enumerate(values, 1):
                    self._table.setItem(row, col, QTableWidgetItem(value))
        finally:
            self._updating = False
        self._update_count()

    def _item_changed(self, item) -> None:
        if self._updating or item.column() != 0:
            return
        number = int(item.data(Qt.ItemDataRole.UserRole))
        if item.checkState() == Qt.CheckState.Checked:
            self._checked.add(number)
        else:
            self._checked.discard(number)
        self._update_count()

    def _check_visible(self, checked: bool) -> None:
        for row in range(self._table.rowCount()):
            item = self._table.item(row, 0)
            if item is not None:
                item.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)

    def _update_count(self) -> None:
        self._count.setText(f"{len(self._panels)} plancher(s) · {len(self._checked)} sélectionné(s)")
        self._convert.setEnabled(
            self._context.is_connected_fn() and bool(self._checked) and not self._busy
        )

    def _convert_checked(self) -> None:
        if self._busy or not self._checked or not self._context.is_connected_fn():
            return
        panels = [self._panels[n] for n in sorted(self._checked)]
        direction = self._direction.currentText()
        answer = QMessageBox.question(
            self, "Confirmer la conversion en bardages",
            f"Convertir {len(panels)} plancher(s) en bardages ?\n\n"
            f"Direction des charges : {direction}.\n"
            "Le modèle actif sera modifié. Enregistrez une copie avant de continuer.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._busy = True
        self.set_connected(True)
        try:
            self._context.report_progress_fn(None, "Conversion en bardages…")
            converter = self._converter()
            save_snapshot(
                self._context.logs_dir / "reports" / "bardages", panels, DIRECTIONS[direction]
            )
            def trace(message: str) -> None:
                log_event(
                    get_logger("conversion_bardages"), logging.INFO, message,
                    mission="BARDAGES", step="CONVERSION",
                )

            result = converter.convert(panels, DIRECTIONS[direction], trace=trace)
            self.invalider()
            self.model_status_changed.emit()
            if result.errors:
                QMessageBox.warning(
                    self, "Conversion incomplète",
                    f"{len(result.converted)} sur {len(panels)} plancher(s) converti(s).\n\n"
                    + "\n".join(result.errors[:15]),
                )
            else:
                QMessageBox.information(
                    self, "Conversion en bardages",
                    f"✓ {len(result.converted)} plancher(s) converti(s) en bardages.\n"
                    f"Direction des charges : {direction}.",
                )
        except Exception as err:  # noqa: BLE001
            self.invalider()
            self.model_status_changed.emit()
            QMessageBox.warning(self, "Conversion impossible", str(err))
        finally:
            self._busy = False
            self.set_connected(self._context.is_connected_fn())
            self._context.report_progress_fn(-1, "")
