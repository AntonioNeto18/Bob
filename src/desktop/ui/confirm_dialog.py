from typing import Literal, TypeAlias

from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget
from PySide6.QtGui import QFont, QPaintEvent
from PySide6.QtCore import QPoint, Qt

from src.desktop.ui.drag_detector import DragDetector
from src.desktop.ui.style import (BLUE, BLUE_HOVER, BORDER, FIELD_BORDER, INK, SHADOW_OFFSET, font, header_button,
                                  paint_panel)

ButtonStyle: TypeAlias = Literal["primary", "secondary", "danger"]

BUTTON_STYLES: dict[ButtonStyle, str] = {
    "primary": f"""
        QPushButton {{ color: white; background: {BLUE}; border: none; border-radius: 17px; padding: 0 18px; }}
        QPushButton:hover {{ background: {BLUE_HOVER}; }}
    """,
    "secondary": f"""
        QPushButton {{ color: {INK}; background: white; border: 2px solid {FIELD_BORDER}; border-radius: 17px;
                       padding: 0 16px; }}
        QPushButton:hover {{ border-color: {BLUE}; color: {BLUE}; }}
    """,
    "danger": """
        QPushButton { color: #d94a5c; background: white; border: 2px solid #f2c9cf; border-radius: 17px;
                      padding: 0 16px; }
        QPushButton:hover { border-color: #d94a5c; }
    """,
}


class ConfirmDialog(QDialog):
    """Janela de pergunta no visual do Bob, que fica na frente da janela que a abriu até ser respondida.

    exec() bloqueia a janela de trás; depois, choice diz o índice do botão clicado (-1 se fechou no X ou Esc).
    """

    WIDTH: int = 360
    HEADER_HEIGHT: int = 50

    def __init__(self, parent: QWidget, title: str, text: str, buttons: list[tuple[str, ButtonStyle]]) -> None:
        """Monta a janela com o título no cabeçalho, o texto e um botão para cada resposta."""
        super().__init__(parent)
        self.choice: int = -1
        self._drag_start: QPoint | None = None

        # Janela filha da de trás: o Windows a mantém na frente dela, e o modal impede mexer lá até responder
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint
                            | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setModal(True)
        self.setWindowTitle(title)
        self.setFixedWidth(self.WIDTH + SHADOW_OFFSET)

        layout: QVBoxLayout = QVBoxLayout(self)
        layout.setContentsMargins(BORDER, BORDER, BORDER + SHADOW_OFFSET, BORDER + SHADOW_OFFSET)
        layout.setSpacing(0)
        layout.addWidget(self._build_header(title))
        layout.addWidget(self._build_body(text))
        layout.addWidget(self._build_buttons(buttons))
        self.adjustSize()
        self.setFixedHeight(self.sizeHint().height())

    def exec(self) -> int:
        """Mostra centralizada na janela de trás e espera a resposta."""
        parent: QWidget | None = self.parentWidget()
        if parent is not None:
            center: QPoint = parent.mapToGlobal(parent.rect().center())
            self.move(center - QPoint(self.width() // 2, self.height() // 2))
        return super().exec()

    # --- Montagem ----------------------------------------------------------

    def _build_header(self, title: str) -> QWidget:
        """Monta o cabeçalho azul com o título e o X."""
        header: QWidget = QWidget()
        header.setFixedHeight(self.HEADER_HEIGHT)
        row: QHBoxLayout = QHBoxLayout(header)
        row.setContentsMargins(18, 6, 8, 6)
        label: QLabel = QLabel(title)
        label.setFont(font(15, QFont.Weight.Bold))
        label.setStyleSheet("color: white;")
        label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)  # arrastar por cima arrasta a janela
        row.addWidget(label, 1)
        close: QPushButton = header_button("✕", "Fechar")
        close.clicked.connect(self.reject)
        row.addWidget(close)

        drag: DragDetector = DragDetector(header)
        drag.drag_moved.connect(lambda delta: self.move(self.pos() + delta))
        return header

    def _build_body(self, text: str) -> QWidget:
        """Monta o texto da pergunta."""
        label: QLabel = QLabel(text)
        label.setWordWrap(True)
        label.setFont(font(14))
        label.setStyleSheet(f"color: {INK}; background: transparent;")
        label.setContentsMargins(20, 18, 20, 8)
        return label

    def _build_buttons(self, buttons: list[tuple[str, ButtonStyle]]) -> QWidget:
        """Monta a fileira de botões, com o principal (o primeiro) à direita."""
        box: QWidget = QWidget()
        row: QHBoxLayout = QHBoxLayout(box)
        row.setContentsMargins(16, 10, 16, 16)
        row.setSpacing(8)
        row.addStretch(1)
        created: list[QPushButton] = []
        for index, (text, style) in enumerate(buttons):
            button: QPushButton = QPushButton(text)
            button.setFixedHeight(34)
            button.setFont(font(13, QFont.Weight.Bold if style == "primary" else QFont.Weight.DemiBold))
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setStyleSheet(BUTTON_STYLES[style])
            button.clicked.connect(lambda _checked=False, i=index: self._choose(i))
            created.append(button)
        for button in reversed(created):  # o primeiro botão (a resposta principal) fica na ponta direita
            row.addWidget(button)
        if created:
            created[0].setDefault(True)  # Enter escolhe a resposta principal
            created[0].setFocus()
        return box

    # --- Eventos -------------------------------------------------------------

    def _choose(self, index: int) -> None:
        """Guarda o botão clicado e fecha."""
        self.choice = index
        self.accept()

    def paintEvent(self, event: QPaintEvent) -> None:
        """Desenha o painel branco arredondado com cabeçalho azul, sombra e contorno."""
        paint_panel(self, self.width() - SHADOW_OFFSET, self.height() - SHADOW_OFFSET, self.HEADER_HEIGHT)
