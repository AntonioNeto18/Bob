from datetime import datetime
from pathlib import Path

from PySide6.QtWidgets import (QWidget, QLabel, QLineEdit, QPushButton, QScrollArea, QFrame,
                               QVBoxLayout, QHBoxLayout, QLayoutItem, QScrollBar)
from PySide6.QtGui import QPainter, QColor, QFont, QPaintEvent, QPixmap
from PySide6.QtCore import Qt, QPoint, Signal

from src.config import Config
from src.desktop.ui.drag_detector import DragDetector
from src.desktop.ui.speaker import Speaker
from src.desktop.ui.style import (BLUE, BLUE_HOVER, BORDER, FIELD_BG, FIELD_BORDER, INK, MUTED, SHADOW_OFFSET,
                                  SOFT_BLUE, GEAR_ICON, font, header_button, paint_panel)


class Chat(QWidget):
    """Janela de conversa estilo WhatsApp: mensagens trocadas e campo para escrever.

    Só exibe e avisa o que aconteceu (sinais). Quem decide ONDE ela fica e
    quando abre ou fecha é a Interface. Arrasta-se pelo cabeçalho, igual ao personagem:
    a janela não se move sozinha, só emite drag_moved.
    """

    submitted: Signal = Signal(str)          # mensagem enviada (Enter ou botão)
    close_requested: Signal = Signal()       # clicou no X
    settings_requested: Signal = Signal()    # clicou na engrenagem
    typing: Signal = Signal()                # digitou no campo de mensagem
    drag_moved: Signal = Signal(QPoint)      # deslocamento do arraste pelo cabeçalho
    drag_finished: Signal = Signal()

    WIDTH: int = 340
    HEIGHT: int = 480
    HEADER_HEIGHT: int = 58
    BUBBLE_MAX_WIDTH: int = 230
    PLACEHOLDER: str = "Escreva uma mensagem..."
    PLACEHOLDER_BUSY: str = "O {name} está pensando..."
    EMPTY_HINT: str = "Diga oi para o {name}! 👋"

    def __init__(self, config: Config) -> None:
        """Monta a janela com cabeçalho, lista de mensagens e campo de texto."""
        super().__init__()
        self.config: Config = config

        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
        # Janela transparente: o painel branco arredondado é desenhado no paintEvent
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(self.WIDTH + SHADOW_OFFSET, self.HEIGHT + SHADOW_OFFSET)

        # Preenchidos pelos _build_*
        self._avatar: QLabel
        self._name: QLabel
        self._status: QLabel
        self._drag: DragDetector
        self._list: QVBoxLayout
        self._empty_hint: QLabel
        self._input: QLineEdit
        self._send: QPushButton
        self._partial_row: QHBoxLayout | None = None  # a bolha do que você está falando, sempre a última
        self._partial_text: QLabel | None = None

        layout: QVBoxLayout = QVBoxLayout(self)
        layout.setContentsMargins(BORDER, BORDER, BORDER + SHADOW_OFFSET, BORDER + SHADOW_OFFSET)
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
            row.addStretch(1)   # do Bob à esquerda
        # Antes do espaço elástico do fim e, se houver, da bolha do que você está falando
        self._list.insertLayout(self._list.count() - 1 - (self._partial_row is not None), row)

    def set_partial(self, text: str) -> None:
        """Mostra (ou atualiza) o que você está falando, antes de terminar a frase; "" apaga."""
        if not text:
            self._remove_partial()
            return
        if self._partial_text is None:
            self._empty_hint.hide()
            bubble: _PartialBubble = _PartialBubble(self.BUBBLE_MAX_WIDTH)
            self._partial_text = bubble.text
            self._partial_row = QHBoxLayout()
            self._partial_row.setContentsMargins(0, 0, 0, 0)
            self._partial_row.addStretch(1)  # do seu lado, à direita
            self._partial_row.addWidget(bubble)
            self._list.insertLayout(self._list.count() - 1, self._partial_row)
        self._partial_text.setText(f"🎤 {text}…")

    @property
    def partial_text(self) -> str:
        """O texto parcial na tela ("" se não houver)."""
        return "" if self._partial_text is None else self._partial_text.text()

    def set_busy(self, busy: bool) -> None:
        """Mostra "digitando..." e desabilita o campo enquanto o Bob pensa."""
        self._status.setText("digitando..." if busy else "online")
        self._input.setEnabled(not busy)
        self._send.setEnabled(not busy)
        self._input.setPlaceholderText(self.PLACEHOLDER_BUSY.format(name=self._assistant_name()) if busy
                                       else self.PLACEHOLDER)
        if not busy and self.isVisible():
            self._input.setFocus()

    def show_and_focus(self) -> None:
        """Mostra a janela já pronta para digitar."""
        self.show()
        self.raise_()
        self.activateWindow()  # janela Tool sem moldura: precisa ser ativada para receber o teclado
        self._input.setFocus()

    def reload(self) -> None:
        """Relê o nome e a imagem do Bob (depois de mudar as configurações)."""
        self._name.setText(self._assistant_name())
        self._avatar.setPixmap(self._avatar_pixmap(40))
        self._empty_hint.setText(self.EMPTY_HINT.format(name=self._assistant_name()))

    # --- Montagem ----------------------------------------------------------

    def _build_header(self) -> QWidget:
        """Monta o cabeçalho azul com avatar, nome, status e os botões de configurações e fechar."""
        header: QWidget = QWidget()
        header.setFixedHeight(self.HEADER_HEIGHT)
        row: QHBoxLayout = QHBoxLayout(header)
        row.setContentsMargins(14, 8, 10, 8)
        row.setSpacing(10)

        self._avatar = QLabel()
        self._avatar.setFixedSize(40, 40)
        self._avatar.setPixmap(self._avatar_pixmap(40))
        row.addWidget(self._avatar)

        names: QVBoxLayout = QVBoxLayout()
        names.setSpacing(0)
        self._name = QLabel(self._assistant_name())
        self._name.setFont(font(16, QFont.Weight.Bold))
        self._name.setStyleSheet("color: white;")
        self._status = QLabel("online")
        self._status.setFont(font(12))
        self._status.setStyleSheet("color: #e4eaff;")
        names.addWidget(self._name)
        names.addWidget(self._status)
        row.addLayout(names, 1)

        # Os rótulos deixam o mouse passar: arrastar por cima deles arrasta a janela
        for label in (self._avatar, self._name, self._status):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

        settings: QPushButton = header_button("", "Configurações", GEAR_ICON)
        settings.clicked.connect(self.settings_requested)
        row.addWidget(settings)

        close: QPushButton = header_button("✕", "Fechar")
        close.clicked.connect(self.close_requested)
        row.addWidget(close)

        self._drag = DragDetector(header)  # os botões recebem os próprios cliques; o resto arrasta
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

        self._empty_hint = QLabel(self.EMPTY_HINT.format(name=self._assistant_name()))
        self._empty_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_hint.setFont(font(14))
        self._empty_hint.setStyleSheet(f"color: {MUTED};")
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
        self._input.setFont(font(14))
        self._input.setPlaceholderText(self.PLACEHOLDER)
        self._input.setStyleSheet(f"""
            QLineEdit {{
                background: {FIELD_BG}; color: {INK};
                border: 2px solid {FIELD_BORDER}; border-radius: 18px;
                padding: 7px 14px; selection-background-color: #9fb8ff;
            }}
            QLineEdit:focus {{ border-color: {BLUE}; }}
            QLineEdit:disabled {{ color: {MUTED}; }}
        """)
        self._input.returnPressed.connect(self._submit)
        self._input.textEdited.connect(self.typing)
        row.addWidget(self._input, 1)

        self._send = QPushButton("➤")
        self._send.setFixedSize(38, 38)
        self._send.setCursor(Qt.CursorShape.PointingHandCursor)
        self._send.setFont(font(16, QFont.Weight.Bold))
        self._send.setToolTip("Enviar")
        self._send.setStyleSheet(f"""
            QPushButton {{ color: white; background: {BLUE}; border: none; border-radius: 19px; }}
            QPushButton:hover {{ background: {BLUE_HOVER}; }}
            QPushButton:disabled {{ background: {SOFT_BLUE}; }}
        """)
        self._send.clicked.connect(self._submit)
        row.addWidget(self._send)
        return box

    def _avatar_pixmap(self, size: int) -> QPixmap:
        """Desenha o Bob dentro de um círculo branco."""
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

    def _remove_partial(self) -> None:
        """Tira a bolha do texto parcial."""
        if self._partial_row is None:
            return
        while self._partial_row.count():
            item: QLayoutItem | None = self._partial_row.takeAt(0)
            widget: QWidget | None = item.widget() if item is not None else None
            if widget is not None:
                widget.deleteLater()
        self._list.removeItem(self._partial_row)
        self._partial_row.deleteLater()
        self._partial_row = None
        self._partial_text = None
        if self._list.count() == 2:  # só a dica e o espaço elástico: nenhuma mensagem ainda
            self._empty_hint.show()

    def _assistant_name(self) -> str:
        """Devolve o nome do assistente configurado."""
        return str(self.config.get("assistant_name") or "Bob")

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
        paint_panel(self, self.WIDTH, self.HEIGHT, self.HEADER_HEIGHT)


class _MessageBubble(QFrame):
    """Uma mensagem do chat: texto e horário. Azul se for sua, clarinha se for do Bob."""

    # fundo, cor do texto, cor do horário e canto "achatado"
    STYLES: dict[Speaker, tuple[str, str, str, str]] = {
        Speaker.USER: (BLUE, "white", "#dfe6ff", "border-bottom-right-radius: 4px;"),
        Speaker.BOB: ("#eef1fb", INK, MUTED, "border-bottom-left-radius: 4px;"),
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
        message.setFont(font(14))
        message.setStyleSheet(f"color: {color}; background: transparent;")
        message.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)  # dá para copiar a resposta
        layout.addWidget(message)

        time: QLabel = QLabel(datetime.now().strftime("%H:%M"))
        time.setFont(font(11))
        time.setStyleSheet(f"color: {time_color}; background: transparent;")
        time.setAlignment(Qt.AlignmentFlag.AlignRight)
        layout.addWidget(time)


class _PartialBubble(QFrame):
    """A bolha provisória do que você está falando: clarinha, tracejada e em itálico, sem horário."""

    def __init__(self, max_width: int) -> None:
        """Monta a bolha vazia; o texto é trocado pelo Chat a cada atualização."""
        super().__init__()
        self.setObjectName("partial")
        self.setStyleSheet(f"#partial {{ background: {FIELD_BG}; border: 2px dashed {SOFT_BLUE};"
                           " border-radius: 14px; border-bottom-right-radius: 4px; }")
        self.setMaximumWidth(max_width)
        layout: QVBoxLayout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        self.text: QLabel = QLabel()
        self.text.setWordWrap(True)
        italic: QFont = font(14)
        italic.setItalic(True)
        self.text.setFont(italic)
        self.text.setStyleSheet(f"color: {MUTED}; background: transparent;")
        layout.addWidget(self.text)
