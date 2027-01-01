"""En-tête cliquable des cartes de vérification."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QWidget


class EnteteRepliable(QFrame):
    clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)
