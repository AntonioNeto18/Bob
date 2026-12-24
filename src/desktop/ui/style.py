from PySide6.QtWidgets import QPushButton, QWidget
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPen
from PySide6.QtCore import QRectF, QSize, Qt

from src.config import ASSETS_DIR

# Visual compartilhado pelas janelas do Bob (chat e configurações): painel branco arredondado,
# cabeçalho azul, contorno escuro e sombra "chapada" estilo cartoon, como nos balões.

INK: str = "#2a2f55"          # contorno e texto, o mesmo dos balões
BLUE: str = "#5b78f0"         # o azul do Bob
BLUE_HOVER: str = "#4a66dc"
SOFT_BLUE: str = "#b9c5ef"    # botão desabilitado
FIELD_BG: str = "#f3f5fc"     # fundo dos campos
FIELD_BORDER: str = "#dbe2f7"
MUTED: str = "#8a90b0"        # textos secundários
FONT_FAMILY: str = "Segoe UI"
GEAR_ICON: str = str(ASSETS_DIR / "ui" / "gear.svg")  # ícone, porque o caractere ⚙ vira emoji colorido
RADIUS: int = 18
BORDER: int = 3
SHADOW_OFFSET: int = 4


def font(size: int, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    """Cria a fonte das janelas com o tamanho e o peso pedidos."""
    result: QFont = QFont(FONT_FAMILY)
    result.setPixelSize(size)
    result.setWeight(weight)
    return result


def header_button(text: str, tooltip: str, icon: str = "") -> QPushButton:
    """Cria um botão redondo e transparente para o cabeçalho azul (X, engrenagem)."""
    button: QPushButton = QPushButton(text)
    if icon:
        button.setIcon(QIcon(icon))
        button.setIconSize(QSize(18, 18))
    button.setFixedSize(32, 32)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setFont(font(15, QFont.Weight.Bold))
    button.setToolTip(tooltip)
    button.setStyleSheet("""
        QPushButton { color: white; background: transparent; border: none; border-radius: 16px; }
        QPushButton:hover { background: rgba(255, 255, 255, 50); }
    """)
    return button


def paint_panel(widget: QWidget, width: int, height: int, header_height: int) -> None:
    """Desenha o painel branco arredondado com cabeçalho azul, sombra e contorno."""
    p: QPainter = QPainter(widget)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    b: float = BORDER / 2
    panel: QRectF = QRectF(b, b, width - BORDER, height - BORDER)
    shape: QPainterPath = QPainterPath()
    shape.addRoundedRect(panel, RADIUS, RADIUS)

    # Sombra "chapada" deslocada, como nos balões
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(0, 0, 0, 45))
    p.drawPath(shape.translated(SHADOW_OFFSET, SHADOW_OFFSET))

    p.setBrush(QColor("white"))
    p.drawPath(shape)

    # Cabeçalho azul: o mesmo contorno arredondado, cortado na altura do cabeçalho
    p.save()
    p.setClipRect(QRectF(0, 0, width, BORDER + header_height))
    p.setBrush(QColor(BLUE))
    p.drawPath(shape)
    p.restore()

    pen: QPen = QPen(QColor(INK), BORDER)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(shape)
    p.end()
