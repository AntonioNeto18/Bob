import math
import random
import time
from pathlib import Path

from PySide6.QtWidgets import QLabel
from PySide6.QtGui import QContextMenuEvent, QImage, QImageReader, QMovie, QPaintEvent, QPainter, QPixmap
from PySide6.QtCore import Signal, Qt, QPoint, QVariantAnimation

from src.config import Config
from src.desktop.ui.character_state import CharacterState
from src.desktop.ui.drag_detector import DragDetector


class Character(QLabel):
    """O personagem: desenha a animação do estado, a boca acompanhando a voz e o balanço.

    Não se move sozinho: avisa clique, arraste e menu por sinais, e quem move é a Interface.
    """

    clicked: Signal = Signal()
    drag_moved: Signal = Signal(QPoint)        # deslocamento desde o último movimento
    drag_finished: Signal = Signal()
    menu_requested: Signal = Signal(QPoint)    # posição global do clique direito

    # Ajustes do balanço
    ROCK_DURATION_MS: int = 1400   # duração total
    ROCK_MAX_ANGLE: float = 12.0   # inclinação máxima (graus) no primeiro balanço
    ROCK_SWINGS: float = 3.0       # quantas idas e voltas completas
    ROCK_DAMPING: float = 3.5      # quanto mais alto, mais rápido perde força
    ROCK_PIVOT_Y: float = 0.9      # ponto de giro: 0 = topo, 1 = base da imagem
    ROCK_ROLL: float = 0.25        # quanto ele "rola" para o lado ao inclinar

    # Boca acompanhando a voz (lipsync.webp: 1ª metade olhos abertos, 2ª metade piscando)
    LIPSYNC_FILE: str = "lipsync.webp"
    MOUTH_BOB: float = 0.02        # quanto ele "pula" (fração da altura) com a boca toda aberta
    BLINK_EVERY_S: tuple[float, float] = (2.5, 5.0)
    BLINK_S: float = 0.15

    def __init__(self, config: Config) -> None:
        """Monta o personagem, as animações e o tratamento do mouse."""
        super().__init__()
        self.config: Config = config
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # Clique e arraste: o DragDetector interpreta o mouse; aqui só repassamos os sinais
        self._drag: DragDetector = DragDetector(self)
        self._drag.clicked.connect(self.clicked)
        self._drag.drag_moved.connect(self.drag_moved)
        self._drag.drag_finished.connect(self.drag_finished)

        self._pixmap: QPixmap | None = None
        self._angle: float = 0.0  # inclinação atual em graus

        # Animação vai de 0 a 1; o ângulo é calculado em _on_rock_step
        self._rock_anim: QVariantAnimation = QVariantAnimation(self)
        self._rock_anim.setStartValue(0.0)
        self._rock_anim.setEndValue(1.0)
        self._rock_anim.setDuration(self.ROCK_DURATION_MS)
        self._rock_anim.valueChanged.connect(self._on_rock_step)
        self._rock_anim.finished.connect(self._on_rock_finished)

        # Toca a animação do estado atual; cada quadro novo vira o self._pixmap
        self._movie: QMovie = QMovie(self)
        self._movie.setCacheMode(QMovie.CacheMode.CacheAll)
        self._movie.frameChanged.connect(self._on_frame_changed)

        size: int = self.config.get("size", 200)
        self.setFixedSize(size, size)

        self._lipsync_frames: list[QPixmap] | None = None   # carregado na primeira fala
        self._lip_syncing: bool = False
        self._mouth: float = 0.0             # abertura atual da boca (0 a 1)
        self._next_blink: float = 0.0
        self._blink_until: float = 0.0

        self.state: CharacterState | None = None
        self.set_state(CharacterState.IDLE)

    # --- Estados e animações ---------------------------------------------

    def set_state(self, state: CharacterState) -> None:
        """Troca o estado e toca a animação correspondente."""
        if state == self.state:
            return
        self.state = state

        path: Path | None = self._animation_path(state)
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

    def reload(self) -> None:
        """Relê o tamanho, as animações e a imagem do config (depois de mudar as configurações)."""
        size: int = self.config.get("size", 200)
        self.setFixedSize(size, size)
        self._lipsync_frames = None  # os quadros guardados estavam no tamanho e na pasta antigos
        if self._lip_syncing:
            self._load_lipsync_frames()
        state: CharacterState = self.state or CharacterState.IDLE
        self.state = None  # força set_state a recarregar mesmo sendo o mesmo estado
        self.set_state(state)

    def _animation_path(self, state: CharacterState) -> Path | None:
        """Acha <pasta>/<estado>.webp, senão idle.webp, senão None (imagem estática)."""
        folder: Path | None = self.config.path("character_folder")
        if folder is None:
            return None
        for name in dict.fromkeys((state.name.lower(), CharacterState.IDLE.name.lower())):
            path: Path = folder / f"{name}.webp"
            if path.exists():
                return path
        return None

    def _on_frame_changed(self) -> None:
        """Usa o quadro novo da animação, a não ser que a boca esteja seguindo a voz."""
        if self._lip_syncing:
            return  # enquanto fala, quem escolhe o quadro é o volume da voz
        self._pixmap = self._movie.currentPixmap().scaled(
            self.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        self.update()  # o paintEvent desenha o quadro (com o balanço por cima)

    def load_static_image(self) -> None:
        """Mostra a imagem estática, levantando erro se ela faltar."""
        image_path: Path | None = self.config.path("assistant_image")

        if image_path is None or not image_path.exists():
            raise FileNotFoundError(f"Imagem do personagem não encontrada: {image_path}")
        pixmap: QPixmap = QPixmap(str(image_path))
        if pixmap.isNull():
            raise ValueError(f"Não foi possível carregar a imagem do personagem: {image_path}")

        # Mantém a proporção
        self._pixmap = pixmap.scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        self.update()

    # --- Boca sincronizada com a voz ---------------------------------------

    def start_lip_sync(self) -> None:
        """Passa a mostrar a boca seguindo set_mouth(), no lugar da animação do estado."""
        if self._load_lipsync_frames():
            self._lip_syncing = True
            self._mouth = 0.0
            self._next_blink = time.monotonic() + random.uniform(*self.BLINK_EVERY_S)
            self._show_mouth()

    def set_mouth(self, openness: float) -> None:
        """Abre a boca de 0 (fechada) a 1 (toda aberta)."""
        if not self._lip_syncing:
            return
        self._mouth = max(0.0, min(1.0, openness))
        self._show_mouth()

    def stop_lip_sync(self) -> None:
        """Volta para a animação do estado atual."""
        if not self._lip_syncing:
            return
        self._lip_syncing = False
        self._mouth = 0.0
        if self._movie.state() == QMovie.MovieState.Running:
            self._on_frame_changed()
        else:
            self.update()

    def _show_mouth(self) -> None:
        """Escolhe o quadro pela abertura da boca, piscando de vez em quando."""
        frames: list[QPixmap] = self._lipsync_frames or []
        if not frames:
            return
        now: float = time.monotonic()
        if now >= self._next_blink:
            self._blink_until = now + self.BLINK_S
            self._next_blink = now + random.uniform(*self.BLINK_EVERY_S)
        levels: int = len(frames) // 2
        index: int = round(self._mouth * (levels - 1))
        if now < self._blink_until:
            index += levels  # mesma boca, olhos fechados
        self._pixmap = frames[index]
        self.update()

    def _load_lipsync_frames(self) -> bool:
        """Carrega uma vez os quadros de lipsync.webp e diz se eles existem."""
        if self._lipsync_frames is None:
            frames: list[QPixmap] = []
            folder: Path | None = self.config.path("character_folder")
            path: Path | None = folder / self.LIPSYNC_FILE if folder else None
            if path is not None and path.exists():
                reader: QImageReader = QImageReader(str(path))
                while reader.canRead():
                    image: QImage = reader.read()
                    if image.isNull():
                        break
                    frames.append(QPixmap.fromImage(image).scaled(
                        self.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
            if len(frames) < 4:
                print(f"[character] {path} ausente ou incompleto: a boca não vai acompanhar a voz.")
                frames = []
            self._lipsync_frames = frames
        return bool(self._lipsync_frames)

    # --- Balanço (animação por código, funciona com qualquer estado) -----

    def shake(self) -> None:
        """Balança para os lados girando em torno da base, perdendo força aos poucos."""
        self._rock_anim.stop()  # clicar de novo reinicia o balanço
        self._rock_anim.start()

    def _on_rock_step(self, t: float) -> None:
        """Calcula a inclinação do balanço no instante t (de 0 a 1)."""
        # Seno amortecido: começa forte e vai morrendo, como um pêndulo de verdade
        amplitude: float = self.ROCK_MAX_ANGLE * math.exp(-self.ROCK_DAMPING * t)
        self._angle = amplitude * math.sin(2 * math.pi * self.ROCK_SWINGS * t)
        self.update()

    def _on_rock_finished(self) -> None:
        """Zera a inclinação no fim do balanço."""
        self._angle = 0.0
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        """Desenha o quadro atual com o balanço e o pulinho da fala."""
        if self._pixmap is None:
            return
        p: QPainter = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        w: int = self.width()
        h: int = self.height()
        pivot_x: float = w / 2
        pivot_y: float = h * self.ROCK_PIVOT_Y

        # Base arredondada "rola" no chão: inclinar também desloca para o lado
        roll: float = math.radians(self._angle) * h * self.ROCK_ROLL

        bob: float = -self._mouth * h * self.MOUTH_BOB if self._lip_syncing else 0.0  # pulinho ao falar

        p.translate(pivot_x + roll, pivot_y + bob)
        p.rotate(self._angle)
        p.translate(-pivot_x, -pivot_y)
        p.drawPixmap(
            (w - self._pixmap.width()) // 2,
            (h - self._pixmap.height()) // 2,
            self._pixmap,
        )
        p.end()

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        """Avisa que o botão direito foi clicado (para abrir o menu)."""
        self.menu_requested.emit(event.globalPos())
