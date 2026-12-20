from PySide6.QtWidgets import QWidget, QLineEdit, QVBoxLayout
from PySide6.QtGui import QFont
from PySide6.QtCore import Qt, Signal


class ChatInput(QWidget):
    """Campo de texto estilo cartoon para conversar com o Pingo.

    Só sabe se desenhar e avisar o que aconteceu (sinais).
    Quem decide ONDE ele fica é a Main.
    """

    submitted = Signal(str)  # Enter com texto
    closed = Signal()        # o campo foi escondido (Esc ou hide())

    WIDTH = 280
    PLACEHOLDER = "Pergunte algo ao Pingo..."
    PLACEHOLDER_BUSY = "O Pingo está pensando..."

    def __init__(self):
        super().__init__()

        self.setWindowFlags(
            Qt.FramelessWindowHint |
            Qt.WindowStaysOnTopHint |
            Qt.Tool
        )
        # A janela é transparente; o visual fica no QLineEdit (filho), que o Qt pinta normalmente
        self.setAttribute(Qt.WA_TranslucentBackground)

        font = QFont("Segoe UI")
        font.setPixelSize(15)
        font.setWeight(QFont.DemiBold)

        self.line = QLineEdit()
        self.line.setFont(font)
        self.line.setPlaceholderText(self.PLACEHOLDER)
        self.line.setStyleSheet("""
            QLineEdit {
                background: white;
                color: #2a2f55;
                border: 3px solid #2a2f55;
                border-radius: 18px;
                padding: 7px 14px;
                selection-background-color: #9fb8ff;
            }
            QLineEdit:disabled {
                background: #eef1f8;
                color: #8a90b0;
            }
        """)
        self.line.returnPressed.connect(self._on_return)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.line)

        self.setFixedWidth(self.WIDTH)
        self.adjustSize()

    # --- API usada pela Main ---------------------------------------------

    def show_and_focus(self):
        self.show()
        self.raise_()
        self.activateWindow()  # janela Tool sem moldura: precisa ser ativada para receber o teclado
        self.line.setFocus()

    def set_busy(self, busy):
        """Enquanto o Pingo pensa, o campo fica desabilitado (sem perguntas acumuladas)."""
        self.line.setEnabled(not busy)
        self.line.setPlaceholderText(self.PLACEHOLDER_BUSY if busy else self.PLACEHOLDER)
        if not busy and self.isVisible():
            self.show_and_focus()

    # --- Eventos ---------------------------------------------------------

    def _on_return(self):
        text = self.line.text().strip()
        if not text:
            return
        self.line.clear()
        self.submitted.emit(text)

    def keyPressEvent(self, event):
        # O QLineEdit não usa o Esc, então ele chega aqui
        if event.key() == Qt.Key_Escape:
            self.hide()
            return
        super().keyPressEvent(event)

    def hideEvent(self, event):
        super().hideEvent(event)
        self.closed.emit()
