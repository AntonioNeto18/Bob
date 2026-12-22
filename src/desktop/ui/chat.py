from datetime import datetime
from pathlib import Path

from PySide6.QtWidgets import (QWidget, QLabel, QLineEdit, QPushButton, QScrollArea, QFrame,
                               QVBoxLayout, QHBoxLayout, QScrollBar)
from PySide6.QtGui import QPainter, QPainterPath, QColor, QPen, QFont, QPaintEvent, QPixmap
from PySide6.QtCore import Qt, QRectF, QPoint, Signal

from src.config import Config
from src.desktop.ui.drag_detector import DragDetector
from src.desktop.ui.speaker import Speaker

INK: str = "#2a2f55"     # contorno e texto, o mesmo dos balões
BLUE: str = "#5b78f0"    # o azul do Pingo
FONT_FAMILY: str = "Segoe UI"


def _font(size: int, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    """Cria a fonte do chat com o tamanho e o peso pedidos."""
    font: QFont = QFont(FONT_FAMILY)
    font.setPixelSize(size)
    font.setWeight(weight)
    return font


class Chat(QWidget):
    """Janela de conversa estilo WhatsApp: mensagens trocadas e campo para escrever.

    Só exibe e avisa o que aconteceu (sinais). Quem decide ONDE ela fica e
    quando abre ou fecha é a Interface. Arrasta-se pelo cabeçalho, igual ao personagem:
    a janela não se move sozinha, só emite drag_moved.
    """

    submitted: Signal = Signal(str)          # mensagem enviada (Enter ou botão)
    close_requested: Signal = Signal()       # clicou no X
    drag_moved: Signal = Signal(QPoint)      # deslocamento do arraste pelo cabeçalho
    drag_finished: Signal = Signal()

    WIDTH: int = 340
    HEIGHT: int = 480
    RADIUS: int = 18
    BORDER: int = 3
    SHADOW_OFFSET: int = 4
    HEADER_HEIGHT: int = 58
    BUBBLE_MAX_WIDTH: int = 230
    PLACEHOLDER: str = "Escreva uma mensagem..."
    PLACEHOLDER_BUSY: str = "O Pingo está pensando..."

    def __init__(self, config: Config) -> None:
        """Monta a janela com cabeçalho, lista de mensagens e campo de texto."""
        super().__init__()
        self.config: Config = config

        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
        # Janela transparente: o painel branco arredondado é desenhado no paintEvent
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(self.WIDTH + self.SHADOW_OFFSET, self.HEIGHT + self.SHADOW_OFFSET)

        # Preenchidos pelos _build_*
        self._status: QLabel
        self._drag: DragDetector
        self._list: QVBoxLayout
        self._empty_hint: QLabel
        self._input: QLineEdit
        self._send: QPushButton

        layout: QVBoxLayout = QVBoxLayout(self)
        inner: int = self.BORDER
        layout.setContentsMargins(inner, inner, inner + self.SHADOW_OFFSET, inner + self.SHADOW_OFFSET)
        layout.setSpacing(0)
        layout.addWidget(self._build_header())
        layout.addWidget(self._build_messages(), 1)
        layout.addWidget(self._build_input())

    # --- API usada pela Interface ----------------------------------------

    def add_message(self, text: str, speaker: Speaker) -> None:
        """Acrescenta uma mensagem no fim da conversa e rola até ela."""
        self._empty_hint.hide()
        row: QHBoxLayout = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        bubble: _MessageBubble = _MessageBubble(text, speaker, self.BUBBLE_MAX_WIDTH)
        if speaker is Speaker.USER:
            row.addStretch(1)   # mensagens suas à direita
            row.addWidget(bubble)
        else:
            row.addWidget(bubble)
            row.addStretch(1)   # do Pingo à esquerda
        self._list.insertLayout(self._list.count() - 1, row)  # antes do espaço elástico do fim

    def set_busy(self, busy: bool) -> None:
        """Mostra "digitando..." e desabilita o campo enquanto o Pingo pensa."""
        self._status.setText("digitando..." if busy else "online")
        self._input.setEnabled(not busy)
        self._send.setEnabled(not busy)
        self._input.setPlaceholderText(self.PLACEHOLDER_BUSY if busy else self.PLACEHOLDER)
        if not busy and self.isVisible():
            self._input.setFocus()

    def show_and_focus(self) -> None:
        """Mostra a janela já pronta para digitar."""
        self.show()
        self.raise_()
        self.activateWindow()  # janela Tool sem moldura: precisa ser ativada para receber o teclado
        self._input.setFocus()

    # --- Montagem ----------------------------------------------------------

    def _build_header(self) -> QWidget:
        """Monta o cabeçalho azul com avatar, nome, status e o botão de fechar."""
        header: QWidget = QWidget()
        header.setFixedHeight(self.HEADER_HEIGHT)
        row: QHBoxLayout = QHBoxLayout(header)
        row.setContentsMargins(14, 8, 10, 8)
        row.setSpacing(10)

        avatar: QLabel = QLabel()
        avatar.setFixedSize(40, 40)
        avatar.setPixmap(self._avatar_pixmap(40))
        row.addWidget(avatar)

        names: QVBoxLayout = QVBoxLayout()
        names.setSpacing(0)
        name: QLabel = QLabel(self.config.get("assistant_name", "Pingo"))
        name.setFont(_font(16, QFont.Weight.Bold))
        name.setStyleSheet("color: white;")
        self._status = QLabel("online")
        self._status.setFont(_font(12))
        self._status.setStyleSheet("color: #e4eaff;")
        names.addWidget(name)
        names.addWidget(self._status)
        row.addLayout(names, 1)

        # Os rótulos deixam o mouse passar: arrastar por cima deles arrasta a janela
        for label in (avatar, name, self._status):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

        close: QPushButton = QPushButton("✕")
        close.setFixedSize(32, 32)
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        close.setFont(_font(15, QFont.Weight.Bold))
        close.setToolTip("Fechar")
        close.setStyleSheet("""
            QPushButton { color: white; background: transparent; border: none; border-radius: 16px; }
            QPushButton:hover { background: rgba(255, 255, 255, 50); }
        """)
        close.clicked.connect(self.close_requested)
        row.addWidget(close)

        self._drag = DragDetector(header)  # o botão X recebe os próprios cliques; o resto arrasta
        self._drag.drag_moved.connect(self.drag_moved)
        self._drag.drag_finished.connect(self.drag_finished)
        return header

    def _build_messages(self) -> QScrollArea:
        """Monta a área rolável com as mensagens e a dica de conversa vazia."""
        scroll: QScrollArea = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("""
            QScrollArea, QScrollArea > QWidget > QWidget { background: white; }
            QScrollBar:vertical { width: 8px; background: transparent; margin: 4px 2px; }
            QScrollBar::handle:vertical { background: #c9d3f2; border-radius: 3px; min-height: 30px; }
            QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
            QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
        """)

        content: QWidget = QWidget()
        self._list = QVBoxLayout(content)
        self._list.setContentsMargins(12, 12, 12, 12)
        self._list.setSpacing(8)

        self._empty_hint = QLabel("Diga oi para o Pingo! 👋")
        self._empty_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_hint.setFont(_font(14))
        self._empty_hint.setStyleSheet("color: #8a90b0;")
        self._list.addWidget(self._empty_hint)
        self._list.addStretch(1)  # empurra as mensagens para cima

        scroll.setWidget(content)
        # Mensagem nova aumenta o conteúdo: rola até o fim, como num app de mensagens
        bar: QScrollBar = scroll.verticalScrollBar()
        bar.rangeChanged.connect(lambda _min, maximum: bar.setValue(maximum))
        return scroll

    def _build_input(self) -> QWidget:
        """Monta o campo de texto e o botão de enviar."""
        box: QWidget = QWidget()
        box.setStyleSheet("background: transparent;")
        row: QHBoxLayout = QHBoxLayout(box)
        row.setContentsMargins(10, 8, 10, 10)
        row.setSpacing(8)

        self._input = QLineEdit()
        self._input.setFont(_font(14))
        self._input.setPlaceholderText(self.PLACEHOLDER)
        self._input.setStyleSheet(f"""
            QLineEdit {{
                background: #f3f5fc; color: {INK};
                border: 2px solid #dbe2f7; border-radius: 18px;
                padding: 7px 14px; selection-background-color: #9fb8ff;
            }}
            QLineEdit:focus {{ border-color: {BLUE}; }}
            QLineEdit:disabled {{ color: #8a90b0; }}
        """)
        self._input.returnPressed.connect(self._submit)
        row.addWidget(self._input, 1)

        self._send = QPushButton("➤")
        self._send.setFixedSize(38, 38)
        self._send.setCursor(Qt.CursorShape.PointingHandCursor)
        self._send.setFont(_font(16, QFont.Weight.Bold))
        self._send.setToolTip("Enviar")
        self._send.setStyleSheet(f"""
            QPushButton {{ color: white; background: {BLUE}; border: none; border-radius: 19px; }}
            QPushButton:hover {{ background: #4a66dc; }}
            QPushButton:disabled {{ background: #b9c5ef; }}
        """)
        self._send.clicked.connect(self._submit)
        row.addWidget(self._send)
        return box

    def _avatar_pixmap(self, size: int) -> QPixmap:
        """Desenha o Pingo dentro de um círculo branco."""
        result: QPixmap = QPixmap(size, size)
        result.fill(Qt.GlobalColor.transparent)
        p: QPainter = QPainter(result)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("white"))
        p.drawEllipse(0, 0, size, size)
        image_path: Path | None = self.config.path("assistant_image")
        if image_path is not None and image_path.exists():
            inner: int = int(size * 0.8)
            face: QPixmap = QPixmap(str(image_path)).scaled(
                inner, inner, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            p.drawPixmap((size - face.width()) // 2, (size - face.height()) // 2 + 1, face)
        p.end()
        return result

    # --- Eventos -------------------------------------------------------------

    def _submit(self) -> None:
        """Envia o texto digitado e limpa o campo."""
        text: str = self._input.text().strip()
        if not text:
            return
        self._input.clear()
        self.submitted.emit(text)

    def paintEvent(self, event: QPaintEvent) -> None:
        """Desenha o painel branco arredondado com cabeçalho azul, sombra e contorno."""
        p: QPainter = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        b: float = self.BORDER / 2
        panel: QRectF = QRectF(b, b, self.WIDTH - self.BORDER, self.HEIGHT - self.BORDER)
        shape: QPainterPath = QPainterPath()
        shape.addRoundedRect(panel, self.RADIUS, self.RADIUS)

        # Sombra "chapada" deslocada, como nos balões
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 45))
        p.drawPath(shape.translated(self.SHADOW_OFFSET, self.SHADOW_OFFSET))

        p.setBrush(QColor("white"))
        p.drawPath(shape)

        # Cabeçalho azul: o mesmo contorno arredondado, cortado na altura do cabeçalho
        p.save()
        p.setClipRect(QRectF(0, 0, self.WIDTH, self.BORDER + self.HEADER_HEIGHT))
        p.setBrush(QColor(BLUE))
        p.drawPath(shape)
        p.restore()

        pen: QPen = QPen(QColor(INK), self.BORDER)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(shape)
        p.end()


class _MessageBubble(QFrame):
    """Uma mensagem do chat: texto e horário. Azul se for sua, clarinha se for do Pingo."""

    # fundo, cor do texto, cor do horário e canto "achatado"
    STYLES: dict[Speaker, tuple[str, str, str, str]] = {
        Speaker.USER: (BLUE, "white", "#dfe6ff", "border-bottom-right-radius: 4px;"),
        Speaker.PINGO: ("#eef1fb", INK, "#8a90b0", "border-bottom-left-radius: 4px;"),
    }

    def __init__(self, text: str, speaker: Speaker, max_width: int) -> None:
        """Monta o balão da mensagem com o texto e o horário."""
        super().__init__()
        background: str = self.STYLES[speaker][0]
        color: str = self.STYLES[speaker][1]
        time_color: str = self.STYLES[speaker][2]
        corner: str = self.STYLES[speaker][3]
        self.setObjectName("bubble")
        # O canto "achatado" do lado de quem fala lembra a pontinha do balão do WhatsApp
        self.setStyleSheet(f"#bubble {{ background: {background}; border-radius: 14px; {corner} }}")
        self.setMaximumWidth(max_width)

        layout: QVBoxLayout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 6)
        layout.setSpacing(2)

        message: QLabel = QLabel(text)
        message.setWordWrap(True)
        message.setFont(_font(14))
        message.setStyleSheet(f"color: {color}; background: transparent;")
        message.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)  # dá para copiar a resposta
        layout.addWidget(message)

        time: QLabel = QLabel(datetime.now().strftime("%H:%M"))
        time.setFont(_font(11))
        time.setStyleSheet(f"color: {time_color}; background: transparent;")
        time.setAlignment(Qt.AlignmentFlag.AlignRight)
        layout.addWidget(time)
