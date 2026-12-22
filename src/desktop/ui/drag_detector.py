from PySide6.QtWidgets import QApplication, QWidget
from PySide6.QtCore import QObject, QEvent, QPoint, Qt, Signal
from PySide6.QtGui import QMouseEvent


class DragDetector(QObject):
    """Transforma o mouse (botão esquerdo) sobre um widget em "clique" ou "arraste".

    Não move nada: só avisa o deslocamento. Quem decide para onde a janela vai é quem
    recebe os sinais. Filhos que devem deixar arrastar por cima precisam de
    WA_TransparentForMouseEvents.
    """

    clicked: Signal = Signal()
    drag_moved: Signal = Signal(QPoint)   # deslocamento desde o último movimento
    drag_finished: Signal = Signal()

    def __init__(self, widget: QWidget) -> None:
        """Passa a observar o mouse do widget."""
        super().__init__(widget)
        self._press_pos: QPoint | None = None
        self._last_pos: QPoint = QPoint()
        self._dragging: bool = False
        widget.installEventFilter(self)

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        """Interpreta apertar, mover e soltar o botão esquerdo como clique ou arraste."""
        kind: QEvent.Type = event.type()
        if not isinstance(event, QMouseEvent):
            return False

        if kind == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = event.globalPosition().toPoint()
            self._last_pos = self._press_pos
            self._dragging = False
            return True

        if kind == QEvent.Type.MouseMove and self._press_pos is not None and event.buttons() & Qt.MouseButton.LeftButton:
            pos: QPoint = event.globalPosition().toPoint()
            if not self._dragging:
                # Só vira arraste depois de alguns pixels: um clique com a mão tremendo continua clique
                if (pos - self._press_pos).manhattanLength() < QApplication.startDragDistance():
                    return True
                self._dragging = True
            self.drag_moved.emit(pos - self._last_pos)
            self._last_pos = pos
            return True

        if kind == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton and self._press_pos is not None:
            if self._dragging:
                self.drag_finished.emit()
            else:
                self.clicked.emit()
            self._press_pos = None
            self._dragging = False
            return True

        return False
