from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QObject, QEvent, QPoint, Qt, Signal


class DragDetector(QObject):
    """Transforma o mouse (botão esquerdo) sobre um widget em "clique" ou "arraste".

    Não move nada: só avisa o deslocamento. Quem decide para onde a janela vai
    (e até onde pode ir na tela) é quem recebe os sinais.
    Uso: DragDetector(widget). Os filhos que devem deixar arrastar por cima
    deles precisam de WA_TransparentForMouseEvents.
    """

    clicked = Signal()
    drag_moved = Signal(QPoint)   # deslocamento desde o último movimento
    drag_finished = Signal()

    def __init__(self, widget):
        super().__init__(widget)
        self._press_pos = None
        self._last_pos = None
        self._dragging = False
        widget.installEventFilter(self)

    def eventFilter(self, obj, event):
        kind = event.type()
        if kind == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
            self._press_pos = event.globalPosition().toPoint()
            self._last_pos = self._press_pos
            self._dragging = False
            return True

        if kind == QEvent.MouseMove and self._press_pos is not None and event.buttons() & Qt.LeftButton:
            pos = event.globalPosition().toPoint()
            if not self._dragging:
                # Só vira arraste depois de alguns pixels: um clique com a mão tremendo continua clique
                if (pos - self._press_pos).manhattanLength() < QApplication.startDragDistance():
                    return True
                self._dragging = True
            self.drag_moved.emit(pos - self._last_pos)
            self._last_pos = pos
            return True

        if kind == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton and self._press_pos is not None:
            if self._dragging:
                self.drag_finished.emit()
            else:
                self.clicked.emit()
            self._press_pos = None
            self._dragging = False
            return True

        return False
