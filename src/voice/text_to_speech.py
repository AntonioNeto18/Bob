"""Fala um texto com as vozes neurais da Microsoft (edge-tts) e toca no alto-falante padrão.

Sem Qt: pode ser usado pelo desktop e pelo CLI.
O edge-tts devolve MP3; o miniaudio decodifica e o PyAudio toca.
Ver as vozes disponíveis:  edge-tts --list-voices | findstr pt-BR

Para começar a falar rápido, o texto é dividido em frases: todas são geradas em
paralelo e a primeira já toca enquanto as outras ainda chegam (cada pedido ao
serviço custa ~1 s, e um texto longo de uma vez só demora bem mais).
"""
import asyncio
import re
import threading
from array import array

import edge_tts
import miniaudio
import pyaudio

# Emojis e símbolos que a voz leria em voz alta ("relógio despertador...") ou travaria nela
_EMOJI = re.compile(
    "[\U00010000-\U0010FFFF"  # emojis (😵 👋 💧...)
    "\u2190-\u21FF"            # setas
    "\u2300-\u23FF"            # símbolos técnicos (⏰ ⌛ ⏳...)
    "\u25A0-\u27BF"            # formas, símbolos diversos e dingbats (▶ ☀ ✨ ✅...)
    "\u2B00-\u2BFF"            # setas e símbolos extras (⭐ ⬆...)
    "\uFE0F\u200D]"            # modificadores que montam emojis compostos
)

_SENTENCE_END = re.compile(r"(?<=[.!?…])\s+")


def split_sentences(text, min_chars=25):
    """'Oi! Tudo bem? Faltam 5 dias.' -> ['Oi! Tudo bem?', 'Faltam 5 dias.']

    Frases muito curtas são juntadas à seguinte: cada pedaço é um pedido ao serviço.
    """
    sentences = []
    for part in _SENTENCE_END.split(text.strip()):
        if sentences and len(sentences[-1]) < min_chars:
            sentences[-1] += " " + part
        else:
            sentences.append(part)
    return [s for s in sentences if s]


class TextToSpeech:
    SAMPLE_RATE = 24000
    CHUNK_FRAMES = 1024      # ~43 ms: toca em pedaços para poder parar no meio e medir o volume
    PARALLEL_DOWNLOADS = 3   # frases geradas ao mesmo tempo

    def __init__(self, voice="pt-BR-AntonioNeural", rate="+0%", pitch="+0Hz"):
        """
        voice: nome da voz (ex.: "pt-BR-AntonioNeural", "pt-BR-FranciscaNeural").
        rate: velocidade relativa ao normal ("+20%" mais rápido, "-10%" mais devagar).
        pitch: tom relativo ao normal ("+5Hz" mais agudo, "-5Hz" mais grave).
        """
        self.voice = voice
        self.rate = rate
        self.pitch = pitch
        self._stop = threading.Event()
        self._cancel = self._stop  # o pedido de parada que vale para a fala atual

    def speak(self, text, on_start=None, on_level=None, cancel=None):
        """Gera e toca a fala. BLOQUEIA até terminar (ou até stop()).

        on_start(): chamado quando o som começa a sair (não antes: gerar leva ~1 s).
        on_level(nível): volume do trecho tocando agora, de 0 a 1, ~23 vezes por segundo
            (serve para mexer a boca do personagem junto com a voz). Termina com 0.
        cancel: threading.Event só desta fala. Com ele, quem pediu a fala pode cancelá-la
            antes mesmo de ela começar (sem ele, um stop() de antes desta fala é ignorado).
        Precisa de internet. Levanta exceção se o serviço de voz falhar.
        """
        text = self.clean(text)
        if not text:
            return
        if cancel is None:
            self._stop.clear()  # um stop() antigo (de antes desta fala) não vale para ela
            cancel = self._stop
        self._cancel = cancel
        if cancel.is_set():
            return
        asyncio.run(self._speak(split_sentences(text), on_start, on_level))

    def stop(self):
        """Interrompe a fala em andamento. Pode ser chamado de qualquer thread."""
        self._stop.set()
        self._cancel.set()

    def synthesize(self, text):
        """Texto -> áudio PCM 16 bits mono (bytes), sem tocar."""
        return asyncio.run(self._synthesize(text, asyncio.Semaphore(1)))

    @staticmethod
    def clean(text):
        return " ".join(_EMOJI.sub("", text).split())

    # --- Interno -------------------------------------------------------------

    async def _speak(self, sentences, on_start, on_level):
        limit = asyncio.Semaphore(self.PARALLEL_DOWNLOADS)
        tasks = [asyncio.create_task(self._synthesize(s, limit)) for s in sentences]
        audio = pyaudio.PyAudio()
        stream = None
        try:
            for task in tasks:
                pcm = await self._wait(task)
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

    async def _wait(self, task):
        """Espera o áudio de uma frase, desistindo logo se stop() for chamado."""
        while not task.done():
            if self._cancel.is_set():
                return None
            await asyncio.wait({task}, timeout=0.05)
        return None if self._cancel.is_set() else task.result()

    async def _synthesize(self, text, limit):
        async with limit:
            communicate = edge_tts.Communicate(text, self.voice, rate=self.rate, pitch=self.pitch)
            chunks = []
            async for chunk in communicate.stream():
                if self._cancel.is_set():
                    return b""
                if chunk["type"] == "audio":
                    chunks.append(chunk["data"])
        mp3 = b"".join(chunks)
        if not mp3:
            return b""
        decoded = miniaudio.decode(
            mp3,
            output_format=miniaudio.SampleFormat.SIGNED16,
            nchannels=1,
            sample_rate=self.SAMPLE_RATE,
        )
        return decoded.samples.tobytes()

    def _play(self, stream, pcm, on_level):
        step = self.CHUNK_FRAMES * 2  # 2 bytes por amostra
        previous = None
        for start in range(0, len(pcm), step):
            if self._cancel.is_set():
                break
            chunk = pcm[start:start + step]
            stream.write(chunk)  # volta quando o trecho entra no buffer da placa de som
            if on_level:
                # O trecho anterior é o que está saindo do alto-falante agora
                if previous is not None:
                    on_level(previous)
                previous = self._level(chunk)

    @staticmethod
    def _level(chunk):
        """Volume médio do trecho, de 0 a 1."""
        samples = array("h", chunk)
        if not samples:
            return 0.0
        return sum(map(abs, samples)) / len(samples) / 32768
