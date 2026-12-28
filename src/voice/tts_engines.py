# Motores de voz para o RealtimeTTS: cada um transforma uma frase em PCM 16 bits mono e o põe na fila
# que o TextToAudioStream toca. Os motores que já vêm no RealtimeTTS não servem aqui: o Kokoro dele
# exige Python < 3.13, e o Edge dele entrega MP3 para o mpv (que o Windows não tem) sem volume por trecho.
import asyncio
import os
import re
import ssl
import threading
import urllib.request
from pathlib import Path
from typing import Any

import certifi
import edge_tts
import miniaudio
import numpy as np
import pyaudio
from RealtimeTTS import BaseEngine

SAMPLE_RATE: int = 24000  # os dois motores falam em 24 kHz

KOKORO_DIR: Path = Path.home() / ".cache" / "bob" / "kokoro"
KOKORO_RELEASE: str = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
# O modelo int8 é 3x menor e ~5x mais rápido na CPU que o fp32, com a mesma voz aos ouvidos
KOKORO_FILES: tuple[str, ...] = ("kokoro-v1.0.int8.onnx", "voices-v1.0.bin")
SSL_CONTEXT: ssl.SSLContext = ssl.create_default_context(cafile=certifi.where())

_PERCENT: re.Pattern[str] = re.compile(r"^\s*([+-]?\d+)\s*%\s*$")


def rate_to_speed(rate: str) -> float:
    """Converte a velocidade do Edge ("+20%") na do Kokoro (1.2)."""
    match: re.Match[str] | None = _PERCENT.match(rate)
    if match is None:
        return 1.0
    return min(max(1 + int(match.group(1)) / 100, 0.5), 2.0)


def kokoro_model_ready(folder: Path = KOKORO_DIR) -> bool:
    """Diz se os arquivos do Kokoro já foram baixados."""
    return all((folder / name).exists() for name in KOKORO_FILES)


def ensure_kokoro_model(folder: Path = KOKORO_DIR, cancel: threading.Event | None = None) -> tuple[Path, Path]:
    """Baixa os arquivos do Kokoro que faltarem (~120 MB na primeira vez) e devolve os caminhos."""
    # cancel: fechar o app no meio do download não precisa esperar ele terminar
    folder.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for name in KOKORO_FILES:
        path: Path = folder / name
        if not path.exists():
            print(f"[voz] Baixando {name} do Kokoro...")
            partial: Path = path.with_suffix(path.suffix + ".part")
            # Baixa num .part e só renomeia no fim: um download interrompido não vira um modelo quebrado
            with urllib.request.urlopen(KOKORO_RELEASE + name, context=SSL_CONTEXT, timeout=30) as response, \
                    open(partial, "wb") as file:
                while block := response.read(1 << 20):
                    if cancel is not None and cancel.is_set():
                        raise InterruptedError("download do Kokoro cancelado")
                    file.write(block)
            os.replace(partial, path)
        paths.append(path)
    return paths[0], paths[1]


class KokoroEngine(BaseEngine):
    """Voz Kokoro rodando no próprio PC (kokoro-onnx, na CPU). Sem internet depois do download."""

    def __init__(self, voice: str = "pm_alex", speed: float = 1.0) -> None:
        """Escolhe a voz (pm_alex, pm_santa, pf_dora) e a velocidade (1.0 = normal)."""
        self.voice: str = voice
        self.speed: float = speed
        self.error: str = ""  # último erro de síntese: o RealtimeTTS só registra no log
        self._kokoro: Any = None
        self._closing: threading.Event = threading.Event()

    def post_init(self) -> None:
        """Dá nome ao motor (o RealtimeTTS chama logo depois de criar)."""
        self.engine_name: str = "kokoro"

    def load(self) -> None:
        """Baixa o modelo se precisar e carrega na memória (bloqueia por alguns segundos)."""
        from kokoro_onnx import Kokoro  # importa só aqui: carregar o onnxruntime demora

        model: Path
        voices: Path
        model, voices = ensure_kokoro_model(cancel=self._closing)
        kokoro: Any = Kokoro(str(model), str(voices))
        if self.voice not in kokoro.get_voices():
            raise ValueError(f"A voz {self.voice!r} não existe no Kokoro")
        self._kokoro = kokoro

    def shutdown(self) -> None:
        """Cancela um download em andamento e solta o modelo."""
        self._closing.set()
        self._kokoro = None

    def get_stream_info(self) -> tuple[int, int, int]:
        """Formato do áudio que este motor entrega: PCM 16 bits, mono, 24 kHz."""
        return pyaudio.paInt16, 1, SAMPLE_RATE

    def synthesize(self, text: str, sentence_count: int = 0) -> bool:
        """Gera a fala de uma frase e põe o PCM na fila do RealtimeTTS."""
        super().synthesize(text, sentence_count)
        try:
            samples: Any
            rate: int
            samples, rate = self._kokoro.create(text, voice=self.voice, speed=self.speed, lang="pt-br")
        except Exception as e:
            self.error = f"{type(e).__name__}: {e}"
            return False
        if self.stop_synthesis_event.is_set():
            return True  # parada não é falha: com False o RealtimeTTS espera 0,2 s para tentar de novo
        pcm: Any = (np.clip(samples, -1.0, 1.0) * 32767).astype(np.int16)
        self.queue.put(pcm.tobytes())
        return True


class EdgePcmEngine(BaseEngine):
    """Vozes neurais da Microsoft (edge-tts), pela internet, decodificadas para PCM com o miniaudio."""

    def __init__(self, voice: str = "pt-BR-AntonioNeural", rate: str = "+0%", pitch: str = "+0Hz") -> None:
        """Escolhe a voz, a velocidade ("+20%") e o tom ("+5Hz")."""
        # Ver as vozes disponíveis:  edge-tts --list-voices | findstr pt-BR
        self.voice: str = voice
        self.rate: str = rate
        self.pitch: str = pitch
        self.error: str = ""

    def post_init(self) -> None:
        """Dá nome ao motor (o RealtimeTTS chama logo depois de criar)."""
        self.engine_name: str = "edge"

    def load(self) -> None:
        """Não há nada para carregar: a voz é gerada no servidor da Microsoft."""

    def get_stream_info(self) -> tuple[int, int, int]:
        """Formato do áudio que este motor entrega: PCM 16 bits, mono, 24 kHz."""
        return pyaudio.paInt16, 1, SAMPLE_RATE

    def synthesize(self, text: str, sentence_count: int = 0) -> bool:
        """Baixa o MP3 da frase, decodifica e põe o PCM na fila do RealtimeTTS."""
        super().synthesize(text, sentence_count)
        try:
            mp3: bytes = asyncio.run(self._download(text))
        except Exception as e:  # ex.: sem internet
            self.error = f"{type(e).__name__}: {e}"
            return False
        if self.stop_synthesis_event.is_set():
            return True  # parada não é falha: com False o RealtimeTTS espera 0,2 s para tentar de novo
        if not mp3:
            return False
        decoded: Any = miniaudio.decode(
            mp3,
            output_format=miniaudio.SampleFormat.SIGNED16,
            nchannels=1,
            sample_rate=SAMPLE_RATE,
        )
        self.queue.put(bytes(decoded.samples.tobytes()))
        return True

    async def _download(self, text: str) -> bytes:
        """Baixa o MP3 de uma frase, desistindo se a fala for interrompida."""
        communicate: edge_tts.Communicate = edge_tts.Communicate(text, self.voice, rate=self.rate, pitch=self.pitch)
        chunks: list[bytes] = []
        async for chunk in communicate.stream():
            if self.stop_synthesis_event.is_set():
                return b""
            if chunk["type"] == "audio":
                chunks.append(chunk["data"])
        return b"".join(chunks)
