import threading
from collections.abc import Callable
from typing import Any

from RealtimeTTS import TextToAudioStream

from src.voice.text_to_speech import clean, level, split_sentences


class RealtimeTextToSpeech:
    """Fala pelo RealtimeTTS no alto-falante padrão, com o motor escolhido (Kokoro ou Edge). Sem Qt.

    O motor gera uma frase por vez e o RealtimeTTS já toca a primeira enquanto as outras são geradas.
    O som sai em pedaços de ~43 ms, o que dá para medir o volume de cada um (a boca) e parar no meio.
    """

    CHUNK_FRAMES: int = 1024      # ~43 ms a 24 kHz
    CANCEL_CHECK_S: float = 0.05  # de quanto em quanto tempo confere se a fala foi cancelada
    FIRST_PIECE_CHARS: int = 25   # o primeiro pedaço pode acabar numa vírgula, mas não ser só "Oi,"

    def __init__(self, engine: Any) -> None:
        """Recebe o motor (KokoroEngine ou EdgePcmEngine), que só é carregado em load()."""
        self.engine: Any = engine
        self._stream: Any = None
        self._load_lock: threading.Lock = threading.Lock()
        self._stop: threading.Event = threading.Event()
        self._cancel: threading.Event = self._stop  # o pedido de parada que vale para a fala atual
        self._on_start: Callable[[], None] | None = None
        self._on_chunk: Callable[[bytes], None] | None = None

    @property
    def name(self) -> str:
        """Nome do motor: "kokoro" ou "edge"."""
        return str(self.engine.engine_name)

    def load(self) -> None:
        """Carrega o motor (o Kokoro baixa o modelo na primeira vez) e prepara o som. Bloqueia."""
        with self._load_lock:
            if self._stream is not None:
                return
            self.engine.load()
            # "rule-based": o tokenizador padrão baixaria dados do NLTK pela internet na primeira fala
            self._stream = TextToAudioStream(
                self.engine,
                tokenizer="rule-based",
                language="pt",
                frames_per_buffer=self.CHUNK_FRAMES,
                on_audio_stream_start=self._stream_started,
            )

    def speak(self, text: str, on_start: Callable[[], None] | None = None,
              on_level: Callable[[float], None] | None = None,
              cancel: threading.Event | None = None) -> None:
        """Gera e toca a fala, bloqueando até terminar ou ser cancelada."""
        # on_start: quando o som começa a sair. on_level: volume (0 a 1) ~23x por segundo, termina com 0.
        # cancel: Event só desta fala; sem ele, um stop() de antes desta fala é ignorado.
        text = clean(text)
        if not text:
            return
        if cancel is None:
            self._stop.clear()
            cancel = self._stop
        self._cancel = cancel
        if cancel.is_set():
            return
        self.load()
        if cancel.is_set():
            return  # cancelada enquanto o modelo carregava
        started: threading.Event = threading.Event()
        previous: list[float] = []  # volume do pedaço anterior (lista para o callback poder trocar)

        def begin() -> None:
            """O primeiro pedaço vai sair: avisa uma vez só, se a fala ainda vale."""
            if not started.is_set() and not cancel.is_set():
                started.set()
                if on_start:
                    on_start()

        def chunk(pcm: bytes) -> None:
            """Um pedaço acabou de entrar no buffer da placa de som."""
            if cancel.is_set() or not on_level:
                return
            # O pedaço anterior é o que está saindo do alto-falante agora
            if previous:
                on_level(previous[0])
            previous[:] = [level(pcm)]

        try:
            self._play(text, begin, chunk, cancel, muted=False)
        finally:
            if on_level:
                on_level(0.0)
        if not started.is_set() and not cancel.is_set() and self.engine.error:
            raise RuntimeError(self.engine.error)  # nenhum som saiu: o motor falhou (ex.: sem internet)

    def stop(self) -> None:
        """Interrompe a fala em andamento (pode ser chamado de qualquer thread)."""
        self._stop.set()
        self._cancel.set()

    def synthesize(self, text: str) -> bytes:
        """Gera o áudio PCM 16 bits mono 24 kHz da fala, sem tocar nada."""
        text = clean(text)
        if not text:
            return b""
        self.load()
        chunks: list[bytes] = []
        self._play(text, None, chunks.append, threading.Event(), muted=True)
        if not chunks and self.engine.error:
            raise RuntimeError(self.engine.error)
        return b"".join(chunks)

    def shutdown(self) -> None:
        """Para a fala e libera o motor."""
        self.stop()
        if self._stream is not None:
            self.engine.shutdown()

    # --- Interno -------------------------------------------------------------

    def _play(self, text: str, on_start: Callable[[], None] | None, on_chunk: Callable[[bytes], None],
              cancel: threading.Event, muted: bool) -> None:
        """Toca o texto pelo RealtimeTTS, com uma thread vigiando o cancelamento."""
        stream: Any = self._stream
        self.engine.error = ""
        self._on_start = on_start
        self._on_chunk = on_chunk
        done: threading.Event = threading.Event()

        def watch() -> None:
            """Para o RealtimeTTS assim que a fala for cancelada."""
            while not done.wait(self.CANCEL_CHECK_S):
                if cancel.is_set() and stream.is_playing():
                    stream.stop()
                    return

        watcher: threading.Thread = threading.Thread(target=watch, name="tts-cancel", daemon=True)
        watcher.start()
        try:
            stream.feed(text)
            stream.play(
                tokenize_sentences=split_sentences,
                on_audio_chunk=self._chunk_played,
                minimum_sentence_length=1,  # o split_sentences já junta as frases curtas
                minimum_first_fragment_length=self.FIRST_PIECE_CHARS,
                muted=muted,
            )
        finally:
            done.set()
            watcher.join()
            self._on_start = None
            self._on_chunk = None

    def _stream_started(self) -> None:
        """Repassa o início do som para a fala atual."""
        if self._on_start:
            self._on_start()

    def _chunk_played(self, pcm: bytes) -> None:
        """Repassa cada pedaço tocado para a fala atual."""
        if self._on_chunk:
            self._on_chunk(pcm)
