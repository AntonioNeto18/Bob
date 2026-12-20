import math

from PySide6.QtWidgets import QLabel, QApplication
from PySide6.QtGui import QPixmap, QPainter, QMovie
from PySide6.QtCore import Signal, Qt, QPoint, QVariantAnimation

from src.core.character_state import CharacterState

class Character(QLabel):
    clicked = Signal()
    drag_moved = Signal(QPoint)        # deslocamento desde o último movimento
    drag_finished = Signal()
    menu_requested = Signal(QPoint)    # posição global do clique direito

    # Ajustes do balanço
    ROCK_DURATION_MS = 1400   # duração total
    ROCK_MAX_ANGLE = 12.0     # inclinação máxima (graus) no primeiro balanço
    ROCK_SWINGS = 3.0         # quantas idas e voltas completas
    ROCK_DAMPING = 3.5        # quanto mais alto, mais rápido perde força
    ROCK_PIVOT_Y = 0.9        # ponto de giro: 0 = topo, 1 = base da imagem
    ROCK_ROLL = 0.25          # quanto ele "rola" para o lado ao inclinar

    def __init__(self, config):
        super().__init__()
        self.config = config
        self.setAlignment(Qt.AlignCenter)

        self._press_pos = None
        self._last_pos = None
        self._dragging = False

        self._pixmap = None
        self._angle = 0.0  # inclinação atual em graus

        # Animação vai de 0 a 1; o ângulo é calculado em _on_rock_step
        self._rock_anim = QVariantAnimation(self)
        self._rock_anim.setStartValue(0.0)
        self._rock_anim.setEndValue(1.0)
        self._rock_anim.setDuration(self.ROCK_DURATION_MS)
        self._rock_anim.valueChanged.connect(self._on_rock_step)
        self._rock_anim.finished.connect(self._on_rock_finished)

        # Toca a animação do estado atual; cada quadro novo vira o self._pixmap
        self._movie = QMovie(self)
        self._movie.setCacheMode(QMovie.CacheAll)
        self._movie.frameChanged.connect(self._on_frame_changed)

        size = self.config.get("size", 200)
        self.setFixedSize(size, size)

        self.state = None
        self.set_state(CharacterState.IDLE)

    # --- Estados e animações ---------------------------------------------

    def set_state(self, state):
        """Troca o estado e toca a animação correspondente."""
        if state == self.state:
            return
        self.state = state

        path = self._animation_path(state)
        self._movie.stop()
        if path is None:
            self.load_static_image()
            return
        self._movie.setFileName(str(path))
        if not self._movie.isValid():
            print(f"[character] Animação inválida: {path}. Usando imagem estática.")
            self.load_static_image()
            return
        self._movie.start()

    def _animation_path(self, state):
        """<pasta>/<estado>.webp; se não existir, idle.webp; se não, None (imagem estática)."""
        folder = self.config.path("character_folder")
        if folder is None:
            return None
        for name in dict.fromkeys((state.name.lower(), CharacterState.IDLE.name.lower())):
            path = folder / f"{name}.webp"
            if path.exists():
                return path
        return None

    def _on_frame_changed(self):
        self._pixmap = self._movie.currentPixmap().scaled(
            self.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.update()  # o paintEvent desenha o quadro (com o balanço por cima)

    def load_static_image(self):
        image_path = self.config.path("assistant_image")

        if image_path is None or not image_path.exists():
            raise FileNotFoundError(f"Imagem do personagem não encontrada: {image_path}")
        pixmap = QPixmap(str(image_path))
        if pixmap.isNull():
            raise ValueError(f"Não foi possível carregar a imagem do personagem: {image_path}")

        # Mantém a proporção
        self._pixmap = pixmap.scaled(self.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.update()

    # --- Balanço (animação por código, funciona com qualquer estado) -----

    def shake(self):
        """Balança para os lados girando em torno da base, perdendo força aos poucos."""
        self._rock_anim.stop()  # clicar de novo reinicia o balanço
        self._rock_anim.start()

    def _on_rock_step(self, t):
        # Seno amortecido: começa forte e vai morrendo, como um pêndulo de verdade
        amplitude = self.ROCK_MAX_ANGLE * math.exp(-self.ROCK_DAMPING * t)
        self._angle = amplitude * math.sin(2 * math.pi * self.ROCK_SWINGS * t)
        self.update()

    def _on_rock_finished(self):
        self._angle = 0.0
        self.update()

    def paintEvent(self, event):
        if self._pixmap is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.setRenderHint(QPainter.Antialiasing)

        w, h = self.width(), self.height()
        pivot_x, pivot_y = w / 2, h * self.ROCK_PIVOT_Y

        # Base arredondada "rola" no chão: inclinar também desloca para o lado
        roll = math.radians(self._angle) * h * self.ROCK_ROLL

        p.translate(pivot_x + roll, pivot_y)
        p.rotate(self._angle)
        p.translate(-pivot_x, -pivot_y)
        p.drawPixmap(
            (w - self._pixmap.width()) // 2,
            (h - self._pixmap.height()) // 2,
            self._pixmap,
        )
        p.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._press_pos = event.globalPosition().toPoint()
            self._last_pos = self._press_pos
            self._dragging = False

    def mouseMoveEvent(self, event):
        if self._press_pos is None or not (event.buttons() & Qt.LeftButton):
            return
        pos = event.globalPosition().toPoint()
        
        if not self._dragging:
            if (pos - self._press_pos).manhattanLength() < QApplication.startDragDistance():
                return
            self._dragging = True
        self.drag_moved.emit(pos - self._last_pos)
        self._last_pos = pos

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.LeftButton or self._press_pos is None:
            return
        if self._dragging:
            self.drag_finished.emit()
        else:
            self.clicked.emit()
        self._press_pos = None
        self._dragging = False

    def contextMenuEvent(self, event):
        self.menu_requested.emit(event.globalPos())
