import math
import random
import time

from PySide6.QtWidgets import QLabel, QApplication
from PySide6.QtGui import QPixmap, QPainter, QMovie, QImageReader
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

    # Sincronia da boca com a voz (lipsync.webp: 1ª metade olhos abertos, 2ª metade piscando)
    LIPSYNC_FILE = "lipsync.webp"
    MOUTH_SILENCE = 0.008     # volume abaixo disso = boca fechada (pausas entre palavras)
    MOUTH_FALL = 0.45         # quanto a boca fecha por trecho (~43 ms): abre na hora, fecha suave
    MOUTH_BOB = 0.02          # quanto ele "pula" (fração da altura) com a boca toda aberta
    BLINK_EVERY_S = (2.5, 5.0)
    BLINK_S = 0.15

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

        self._lipsync_frames = None   # carregado na primeira fala
        self._lip_syncing = False
        self._mouth = 0.0             # abertura atual da boca (0 a 1)
        self._voice_peak = 0.0        # volume mais alto recente, para a escala se adaptar à voz
        self._next_blink = 0.0
        self._blink_until = 0.0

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
        if self._lip_syncing:
            return  # enquanto fala, quem escolhe o quadro é o volume da voz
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

    # --- Boca sincronizada com a voz ---------------------------------------

    def start_lip_sync(self):
        """A partir de agora a boca segue set_mouth(), no lugar da animação do estado."""
        if self._load_lipsync_frames():
            self._lip_syncing = True
            self._mouth = 0.0
            self._voice_peak = 0.12  # volume típico de pico da voz; se ajusta sozinho
            self._next_blink = time.monotonic() + random.uniform(*self.BLINK_EVERY_S)
            self._show_mouth()

    def set_mouth(self, level):
        """level: volume do trecho de voz tocando agora (0 a 1)."""
        if not self._lip_syncing:
            return
        self._voice_peak = max(level, self._voice_peak * 0.995)
        target = 0.0
        if level > self.MOUTH_SILENCE:
            target = min(1.0, level / (self._voice_peak * 0.6))
        # Abre na hora (as sílabas são rápidas), mas fecha aos poucos para não tremer
        self._mouth = target if target > self._mouth else self._mouth * self.MOUTH_FALL + target * (1 - self.MOUTH_FALL)
        self._show_mouth()

    def stop_lip_sync(self):
        """Volta para a animação do estado atual."""
        if not self._lip_syncing:
            return
        self._lip_syncing = False
        self._mouth = 0.0
        if self._movie.state() == QMovie.Running:
            self._on_frame_changed()
        else:
            self.update()

    def _show_mouth(self):
        now = time.monotonic()
        if now >= self._next_blink:
            self._blink_until = now + self.BLINK_S
            self._next_blink = now + random.uniform(*self.BLINK_EVERY_S)
        levels = len(self._lipsync_frames) // 2
        index = round(self._mouth * (levels - 1))
        if now < self._blink_until:
            index += levels  # mesma boca, olhos fechados
        self._pixmap = self._lipsync_frames[index]
        self.update()

    def _load_lipsync_frames(self):
        if self._lipsync_frames is None:
            self._lipsync_frames = []
            folder = self.config.path("character_folder")
            path = folder / self.LIPSYNC_FILE if folder else None
            if path is not None and path.exists():
                reader = QImageReader(str(path))
                while reader.canRead():
                    image = reader.read()
                    if image.isNull():
                        break
                    self._lipsync_frames.append(QPixmap.fromImage(image).scaled(
                        self.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))
            if len(self._lipsync_frames) < 4:
                print(f"[character] {path} ausente ou incompleto: a boca não vai acompanhar a voz.")
                self._lipsync_frames = []
        return bool(self._lipsync_frames)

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

        bob = -self._mouth * h * self.MOUTH_BOB if self._lip_syncing else 0.0  # pulinho ao falar

        p.translate(pivot_x + roll, pivot_y + bob)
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
