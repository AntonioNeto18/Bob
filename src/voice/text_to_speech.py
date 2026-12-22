import asyncio
import re
import threading
from array import array
from collections.abc import Callable
from typing import Any

import edge_tts
import miniaudio
import pyaudio

# Emojis e símbolos que a voz leria em voz alta ("relógio despertador...") ou travaria nela
_EMOJI: re.Pattern[str] = re.compile(
    "[\U00010000-\U0010FFFF"  # emojis (😵 👋 💧...)
    "\u2190-\u21FF"            # setas
    "\u2300-\u23FF"            # símbolos técnicos (⏰ ⌛ ⏳...)
    "\u25A0-\u27BF"            # formas, símbolos diversos e dingbats (▶ ☀ ✨ ✅...)
    "\u2B00-\u2BFF"            # setas e símbolos extras (⭐ ⬆...)
    "\uFE0F\u200D]"            # modificadores que montam emojis compostos
)

_SENTENCE_END: re.Pattern[str] = re.compile(r"(?<=[.!?…])\s+")


def split_sentences(text: str, min_chars: int = 25) -> list[str]:
    """Divide o texto em frases, juntando as muito curtas à seguinte."""
    # Cada pedaço é um pedido ao serviço de voz (~1 s de custo fixo), então frases curtas se juntam
    sentences: list[str] = []
    for part in _SENTENCE_END.split(text.strip()):
        if sentences and len(sentences[-1]) < min_chars:
            sentences[-1] += " " + part
        else:
            sentences.append(part)
    return [s for s in sentences if s]


class TextToSpeech:
    """Fala com as vozes neurais da Microsoft (edge-tts) no alto-falante padrão. Sem Qt.

    O edge-tts devolve MP3; o miniaudio decodifica e o PyAudio toca. Para começar a falar
    rápido, as frases são geradas em paralelo e a primeira já toca enquanto as outras chegam.
    Ver as vozes disponíveis:  edge-tts --list-voices | findstr pt-BR
    """

    SAMPLE_RATE: int = 24000
    CHUNK_FRAMES: int = 1024      # ~43 ms: toca em pedaços para poder parar no meio e medir o volume
    PARALLEL_DOWNLOADS: int = 3   # frases geradas ao mesmo tempo

    def __init__(self, voice: str = "pt-BR-AntonioNeural", rate: str = "+0%", pitch: str = "+0Hz") -> None:
        """Escolhe a voz, a velocidade ("+20%") e o tom ("+5Hz")."""
        self.voice: str = voice
        self.rate: str = rate
        self.pitch: str = pitch
        self._stop: threading.Event = threading.Event()
        self._cancel: threading.Event = self._stop  # o pedido de parada que vale para a fala atual

    def speak(self, text: str, on_start: Callable[[], None] | None = None,
              on_level: Callable[[float], None] | None = None,
              cancel: threading.Event | None = None) -> None:
        """Gera e toca a fala, bloqueando até terminar ou ser cancelada."""
        # on_start: quando o som começa a sair. on_level: volume (0 a 1) ~23x por segundo, termina com 0.
        # cancel: Event só desta fala; sem ele, um stop() de antes desta fala é ignorado.
        text = self.clean(text)
        if not text:
            return
        if cancel is None:
            self._stop.clear()
            cancel = self._stop
        self._cancel = cancel
        if cancel.is_set():
            return
        asyncio.run(self._speak(split_sentences(text), on_start, on_level))

    def stop(self) -> None:
        """Interrompe a fala em andamento (pode ser chamado de qualquer thread)."""
        self._stop.set()
        self._cancel.set()

    def synthesize(self, text: str) -> bytes:
        """Gera o áudio PCM 16 bits mono da fala, sem tocar."""
        return asyncio.run(self._synthesize(text, asyncio.Semaphore(1)))

    @staticmethod
    def clean(text: str) -> str:
        """Tira emojis e espaços sobrando do texto."""
        return " ".join(_EMOJI.sub("", text).split())

    # --- Interno -------------------------------------------------------------

    async def _speak(self, sentences: list[str], on_start: Callable[[], None] | None,
                     on_level: Callable[[float], None] | None) -> None:
        """Baixa as frases em paralelo e toca uma após a outra assim que cada uma fica pronta."""
        limit: asyncio.Semaphore = asyncio.Semaphore(self.PARALLEL_DOWNLOADS)
        tasks: list[asyncio.Task[bytes]] = [asyncio.create_task(self._synthesize(s, limit)) for s in sentences]
        audio: pyaudio.PyAudio = pyaudio.PyAudio()
        stream: pyaudio.Stream | None = None
        try:
            for task in tasks:
                pcm: bytes | None = await self._wait(task)
                if pcm is None:  # stop() enquanto esperava o áudio
                    break
                if stream is None:
                    stream = audio.open(format=pyaudio.paInt16, channels=1, rate=self.SAMPLE_RATE,
                                        output=True, frames_per_buffer=self.CHUNK_FRAMES)
                    if on_start:
                        on_start()
                # Tocar bloqueia: vai para outra thread para as próximas frases continuarem baixando
                await asyncio.to_thread(self._play, stream, pcm, on_level)
                if self._cancel.is_set():
                    break
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            if stream is not None:
                stream.stop_stream()
                stream.close()
            audio.terminate()
            if on_level:
                on_level(0.0)

    async def _wait(self, task: asyncio.Task[bytes]) -> bytes | None:
        """Espera o áudio de uma frase, desistindo logo se a fala for cancelada."""
        while not task.done():
            if self._cancel.is_set():
                return None
            await asyncio.wait({task}, timeout=0.05)
        return None if self._cancel.is_set() else task.result()

    async def _synthesize(self, text: str, limit: asyncio.Semaphore) -> bytes:
        """Baixa o MP3 de uma frase do edge-tts e decodifica para PCM."""
        async with limit:
            communicate: edge_tts.Communicate = edge_tts.Communicate(
                text, self.voice, rate=self.rate, pitch=self.pitch)
            chunks: list[bytes] = []
            async for chunk in communicate.stream():
                if self._cancel.is_set():
                    return b""
                if chunk["type"] == "audio":
                    chunks.append(chunk["data"])
        mp3: bytes = b"".join(chunks)
        if not mp3:
            return b""
        decoded: Any = miniaudio.decode(
            mp3,
            output_format=miniaudio.SampleFormat.SIGNED16,
            nchannels=1,
            sample_rate=self.SAMPLE_RATE,
        )
        return bytes(decoded.samples.tobytes())

    def _play(self, stream: pyaudio.Stream, pcm: bytes, on_level: Callable[[float], None] | None) -> None:
        """Toca o áudio em pedaços, avisando o volume de cada um e parando se cancelado."""
        step: int = self.CHUNK_FRAMES * 2  # 2 bytes por amostra
        previous: float | None = None
        for start in range(0, len(pcm), step):
            if self._cancel.is_set():
                break
            chunk: bytes = pcm[start:start + step]
            stream.write(chunk)  # volta quando o trecho entra no buffer da placa de som
            if on_level:
                # O trecho anterior é o que está saindo do alto-falante agora
                if previous is not None:
                    on_level(previous)
                previous = self._level(chunk)

    @staticmethod
    def _level(chunk: bytes) -> float:
        """Calcula o volume médio do trecho, de 0 a 1."""
        samples: array[int] = array("h", chunk)
        if not samples:
            return 0.0
        return sum(map(abs, samples)) / len(samples) / 32768
