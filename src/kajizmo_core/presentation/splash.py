"""Écran de démarrage (splash screen) affichant le logo KAJIZMO-RSA."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QProgressBar,
    QVBoxLayout,
    QWidget,
)


class KajizmoSplashScreen(QWidget):
    """Carte de démarrage sans bordure avec logo K, dégradé bleu et jauge fine."""

    def __init__(self, base_dir: Path) -> None:
        super().__init__(
            None,
            Qt.WindowType.SplashScreen
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(420, 260)

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 28, 28, 22)
        root.setSpacing(10)

        lbl_logo = QLabel()
        lbl_logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo_path = base_dir / "assets" / "kajizmo_rsa.png"
        if logo_path.is_file():
            lbl_logo.setPixmap(
                QPixmap(str(logo_path)).scaled(
                    84,
                    84,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
        root.addStretch()
        root.addWidget(lbl_logo)

        lbl_title = QLabel("KAJIZMO - RSA")
        lbl_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_title.setStyleSheet(
            "color: #FFFFFF; font-size: 22px; font-weight: 700; letter-spacing: 1.5px; "
            "background: transparent; border: none;"
        )
        root.addWidget(lbl_title)

        lbl_sub = QLabel("Calcul de structure & automatisation Robot")
        lbl_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_sub.setStyleSheet(
            "color: #DCE7F2; font-size: 12px; background: transparent; border: none;"
        )
        root.addWidget(lbl_sub)

        root.addStretch()

        self._lbl_msg = QLabel("Démarrage…")
        self._lbl_msg.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._lbl_msg.setStyleSheet(
            "color: #DCE7F2; font-size: 11px; background: transparent; border: none;"
        )
        root.addWidget(self._lbl_msg)

        self._progress = QProgressBar()
        self._progress.setRange(0, 100)
        self._progress.setValue(0)
        self._progress.setTextVisible(False)
        self._progress.setFixedHeight(6)
        self._progress.setStyleSheet(
            "QProgressBar { background-color: rgba(255, 255, 255, 45); border: none; border-radius: 3px; }"
            "QProgressBar::chunk { background-color: #FFFFFF; border-radius: 3px; }"
        )
        root.addWidget(self._progress)

        self._center_on_screen()

    def _center_on_screen(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is not None:
            geo = screen.availableGeometry()
            self.move(
                geo.center().x() - self.width() // 2,
                geo.center().y() - self.height() // 2,
            )

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(0.5, 0.5, self.width() - 1, self.height() - 1, 16, 16)
        grad = QLinearGradient(0, 0, 0, self.height())
        grad.setColorAt(0.0, QColor("#0F2A4A"))
        grad.setColorAt(0.55, QColor("#17365D"))
        grad.setColorAt(1.0, QColor("#24508A"))
        painter.fillPath(path, grad)
        painter.setPen(QColor(255, 255, 255, 45))
        painter.drawPath(path)

    def set_step(self, percent: int, message: str) -> None:
        self._progress.setValue(max(0, min(100, percent)))
        self._lbl_msg.setText(message)
        QApplication.processEvents()
