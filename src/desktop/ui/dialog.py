from PySide6.QtWidgets import QWidget, QLabel
from PySide6.QtGui import QPainter, QPainterPath, QPolygonF, QColor, QPen, QFont, QFontMetrics
from PySide6.QtCore import QTimer, Qt, QRect, QRectF, QPointF, Signal

from src.desktop.ui.speaker import Speaker
from src.desktop.ui.tail_direction import TailDirection


class Dialog(QWidget):
    """Balão de fala estilo cartoon: contorno, sombra e setinha.

    O visual depende de quem fala (Speaker): o Pingo fala em balões brancos,
    o usuário em balões azuis.

    O Dialog só sabe se desenhar e calcular o próprio tamanho.
    Quem decide ONDE ele fica e para onde a seta aponta é a Main (set_tail).
    """

    closed = Signal(object)  # emitido com o próprio Dialog quando ele some (timer ou hide())


    # Aparência
    MAX_TEXT_WIDTH = 240
    PADDING = 14
    RADIUS = 18
    BORDER = 3
    TAIL_HEIGHT = 16
    TAIL_WIDTH = 24
    SHADOW_OFFSET = 4
    BORDER_COLOR = QColor("#2a2f55")
    SHADOW_COLOR = QColor(0, 0, 0, 45)
    # (preenchimento, texto) por quem fala
    COLORS = {
        Speaker.PINGO: (QColor("white"), QColor("#2a2f55")),
        Speaker.USER: (QColor("#5b78f0"), QColor("white")),  # o azul do próprio Pingo
    }

    def __init__(self, config, speaker: Speaker = Speaker.PINGO):
        super().__init__()
        self.config = config
        self.speaker = speaker
        self.persistent = False  # True: não some sozinho (definido por quem cria o balão)
        self._fill_color, text_color = self.COLORS[speaker]

        self.setWindowFlags(
            Qt.FramelessWindowHint |
            Qt.WindowStaysOnTopHint |
            Qt.Tool
        )
        self.setAttribute(Qt.WA_TranslucentBackground)

        self._tail_direction = TailDirection.DOWN
        self._tail_x = 0.0

        font = QFont("Segoe UI")
        font.setPixelSize(15)
        font.setWeight(QFont.DemiBold)

        self.label = QLabel(self)
        self.label.setFont(font)
        self.label.setAlignment(Qt.AlignCenter)
        self.label.setWordWrap(True)
        self.label.setStyleSheet(f"color: {text_color.name()}; background: transparent;")

        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.hide)

    # --- API usada pela Main ---------------------------------------------

    def set_message(self, message):
        """Troca o texto e redimensiona o balão para caber nele."""
        self.label.setText(message)

        fm = QFontMetrics(self.label.font())
        text = fm.boundingRect(QRect(0, 0, self.MAX_TEXT_WIDTH, 10_000),
                               Qt.TextWordWrap | Qt.AlignCenter, message)
        self._body_w = text.width() + 2 + 2 * self.PADDING   # +2: folga contra quebra de linha por arredondamento
        self._body_h = text.height() + 2 * self.PADDING
        self._tail_x = self.BORDER + self._body_w / 2
        self._update_geometry()

    def set_tail(self, direction: TailDirection, x=0):
        self._tail_direction = direction
        min_x = self.BORDER + self.RADIUS + self.TAIL_WIDTH / 2
        max_x = self.BORDER + self._body_w - self.RADIUS - self.TAIL_WIDTH / 2
        self._tail_x = max(min_x, min(max_x, x))
        self._update_geometry()
        self.update()

    def popup(self, persistent=False):
        """Mostra o balão. persistent=True: não some sozinho (ex.: o "..." enquanto o Pingo pensa)."""
        self.show()
        self.raise_()
        if not persistent:
            self.timer.start(self.config.get("dialog_duration", 3000))

    def hideEvent(self, event):
        super().hideEvent(event)
        self.closed.emit(self)

    # --- Desenho ---------------------------------------------------------

    def _update_geometry(self):
        tail = 0 if self._tail_direction is TailDirection.NONE else self.TAIL_HEIGHT
        self.setFixedSize(
            self._body_w + 2 * self.BORDER + self.SHADOW_OFFSET,
            self._body_h + tail + 2 * self.BORDER + self.SHADOW_OFFSET,
        )
        self._layout_label()

    def _body_rect(self):
        top = self.BORDER + (self.TAIL_HEIGHT if self._tail_direction is TailDirection.UP else 0)
        return QRectF(self.BORDER, top, self._body_w, self._body_h)

    def _layout_label(self):
        body = self._body_rect().toRect()
        self.label.setGeometry(body.adjusted(self.PADDING, self.PADDING, -self.PADDING, -self.PADDING))

    def _bubble_path(self):
        body = self._body_rect()
        path = QPainterPath()
        path.addRoundedRect(body, self.RADIUS, self.RADIUS)
        if self._tail_direction is TailDirection.NONE:
            return path

        # Seta levemente torta para o lado: fica mais "desenhada à mão"
        half = self.TAIL_WIDTH / 2
        overlap = 4  # a base entra um pouco no corpo para a união ficar sem emenda
        if self._tail_direction is TailDirection.DOWN:
            base_y = body.bottom() - overlap
            tip = QPointF(self._tail_x - half * 0.6, body.bottom() + self.TAIL_HEIGHT)
        else:
            base_y = body.top() + overlap
            tip = QPointF(self._tail_x - half * 0.6, body.top() - self.TAIL_HEIGHT)

        tail = QPainterPath()
        tail.addPolygon(QPolygonF([
            QPointF(self._tail_x - half, base_y),
            QPointF(self._tail_x + half, base_y),
            tip,
        ]))
        tail.closeSubpath()
        return path.united(tail)  # um contorno só, sem linha entre corpo e seta

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = self._bubble_path()

        # Sombra "chapada" deslocada, bem estilo cartoon
        p.setPen(Qt.NoPen)
        p.setBrush(self.SHADOW_COLOR)
        p.drawPath(path.translated(self.SHADOW_OFFSET, self.SHADOW_OFFSET))

        pen = QPen(self.BORDER_COLOR, self.BORDER)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(self._fill_color)
        p.drawPath(path)
        p.end()
