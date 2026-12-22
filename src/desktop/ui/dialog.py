from PySide6.QtWidgets import QWidget, QLabel
from PySide6.QtGui import (QPainter, QPainterPath, QPolygonF, QColor, QPen, QFont, QFontMetrics,
                           QHideEvent, QPaintEvent)
from PySide6.QtCore import QTimer, Qt, QRect, QRectF, QPointF, Signal

from src.config import Config
from src.desktop.ui.tail_direction import TailDirection


class Dialog(QWidget):
    """Balão de fala estilo cartoon: contorno, sombra e setinha.

    O Dialog só sabe se desenhar e calcular o próprio tamanho.
    Quem decide ONDE ele fica e para onde a seta aponta é a Interface (set_tail).
    """

    closed: Signal = Signal(object)  # emitido com o próprio Dialog quando ele some (timer ou hide())

    # Aparência
    MAX_TEXT_WIDTH: int = 240
    PADDING: int = 14
    RADIUS: int = 18
    BORDER: int = 3
    TAIL_HEIGHT: int = 16
    TAIL_WIDTH: int = 24
    SHADOW_OFFSET: int = 4
    BORDER_COLOR: QColor = QColor("#2a2f55")
    SHADOW_COLOR: QColor = QColor(0, 0, 0, 45)
    FILL_COLOR: QColor = QColor("white")
    TEXT_COLOR: QColor = QColor("#2a2f55")

    def __init__(self, config: Config) -> None:
        """Cria o balão vazio, com o rótulo do texto e o timer que o esconde."""
        super().__init__()
        self.config: Config = config
        self.persistent: bool = False  # True: não some sozinho (definido por quem cria o balão)

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.WindowStaysOnTopHint |
            Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        self._tail_direction: TailDirection = TailDirection.DOWN
        self._tail_x: float = 0.0
        self._body_w: int = 0
        self._body_h: int = 0

        font: QFont = QFont("Segoe UI")
        font.setPixelSize(15)
        font.setWeight(QFont.Weight.DemiBold)

        self.label: QLabel = QLabel(self)
        self.label.setFont(font)
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label.setWordWrap(True)
        self.label.setStyleSheet(f"color: {self.TEXT_COLOR.name()}; background: transparent;")

        self.timer: QTimer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.hide)

    # --- API usada pela Interface ----------------------------------------

    def set_message(self, message: str) -> None:
        """Troca o texto e redimensiona o balão para caber nele."""
        self.label.setText(message)

        fm: QFontMetrics = QFontMetrics(self.label.font())
        text: QRect = fm.boundingRect(QRect(0, 0, self.MAX_TEXT_WIDTH, 10_000),
                                      Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignCenter, message)
        self._body_w = text.width() + 2 + 2 * self.PADDING   # +2: folga contra quebra de linha por arredondamento
        self._body_h = text.height() + 2 * self.PADDING
        self._tail_x = self.BORDER + self._body_w / 2
        self._update_geometry()

    def set_tail(self, direction: TailDirection, x: float = 0) -> None:
        """Define para onde a seta aponta e em que ponto horizontal ela sai."""
        self._tail_direction = direction
        min_x: float = self.BORDER + self.RADIUS + self.TAIL_WIDTH / 2
        max_x: float = self.BORDER + self._body_w - self.RADIUS - self.TAIL_WIDTH / 2
        self._tail_x = max(min_x, min(max_x, x))
        self._update_geometry()
        self.update()

    def popup(self, persistent: bool = False) -> None:
        """Mostra o balão e, se não for persistente, agenda o sumiço."""
        self.show()
        self.raise_()
        if not persistent:
            self.timer.start(self.config.get("dialog_duration", 3000))

    def hideEvent(self, event: QHideEvent) -> None:
        """Avisa que o balão sumiu."""
        super().hideEvent(event)
        self.closed.emit(self)

    # --- Desenho ---------------------------------------------------------

    def _update_geometry(self) -> None:
        """Ajusta o tamanho da janela ao corpo, à seta e à sombra."""
        tail: int = 0 if self._tail_direction is TailDirection.NONE else self.TAIL_HEIGHT
        self.setFixedSize(
            self._body_w + 2 * self.BORDER + self.SHADOW_OFFSET,
            self._body_h + tail + 2 * self.BORDER + self.SHADOW_OFFSET,
        )
        self._layout_label()

    def _body_rect(self) -> QRectF:
        """Devolve o retângulo do corpo do balão (sem a seta)."""
        top: int = self.BORDER + (self.TAIL_HEIGHT if self._tail_direction is TailDirection.UP else 0)
        return QRectF(self.BORDER, top, self._body_w, self._body_h)

    def _layout_label(self) -> None:
        """Encaixa o rótulo do texto dentro do corpo do balão."""
        body: QRect = self._body_rect().toRect()
        self.label.setGeometry(body.adjusted(self.PADDING, self.PADDING, -self.PADDING, -self.PADDING))

    def _bubble_path(self) -> QPainterPath:
        """Monta o contorno do balão com a seta, num caminho só."""
        body: QRectF = self._body_rect()
        path: QPainterPath = QPainterPath()
        path.addRoundedRect(body, self.RADIUS, self.RADIUS)
        if self._tail_direction is TailDirection.NONE:
            return path

        # Seta levemente torta para o lado: fica mais "desenhada à mão"
        half: float = self.TAIL_WIDTH / 2
        overlap: int = 4  # a base entra um pouco no corpo para a união ficar sem emenda
        base_y: float
        tip: QPointF
        if self._tail_direction is TailDirection.DOWN:
            base_y = body.bottom() - overlap
            tip = QPointF(self._tail_x - half * 0.6, body.bottom() + self.TAIL_HEIGHT)
        else:
            base_y = body.top() + overlap
            tip = QPointF(self._tail_x - half * 0.6, body.top() - self.TAIL_HEIGHT)

        tail: QPainterPath = QPainterPath()
        tail.addPolygon(QPolygonF([
            QPointF(self._tail_x - half, base_y),
            QPointF(self._tail_x + half, base_y),
            tip,
        ]))
        tail.closeSubpath()
        return path.united(tail)  # um contorno só, sem linha entre corpo e seta

    def paintEvent(self, event: QPaintEvent) -> None:
        """Desenha a sombra, o contorno e o fundo do balão."""
        p: QPainter = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        path: QPainterPath = self._bubble_path()

        # Sombra "chapada" deslocada, bem estilo cartoon
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.SHADOW_COLOR)
        p.drawPath(path.translated(self.SHADOW_OFFSET, self.SHADOW_OFFSET))

        pen: QPen = QPen(self.BORDER_COLOR, self.BORDER)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(self.FILL_COLOR)
        p.drawPath(path)
        p.end()
