import re
import threading
from array import array
from collections.abc import Callable
from typing import Protocol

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


class TextToSpeech(Protocol):
    """O que o serviço espera de uma voz: carregar, falar avisando o volume, parar e gerar sem tocar."""

    @property
    def name(self) -> str:
        """Nome do motor da voz."""
        ...

    def load(self) -> None:
        """Prepara a voz (pode demorar); erros sobem como exceção."""
        ...

    def speak(self, text: str, on_start: Callable[[], None] | None = None,
              on_level: Callable[[float], None] | None = None,
              cancel: threading.Event | None = None) -> None:
        """Gera e toca a fala, bloqueando até terminar ou ser cancelada."""
        ...

    def stop(self) -> None:
        """Interrompe a fala em andamento (pode ser chamado de qualquer thread)."""
        ...

    def synthesize(self, text: str) -> bytes:
        """Gera o áudio PCM 16 bits mono 24 kHz da fala, sem tocar."""
        ...

    def shutdown(self) -> None:
        """Para a fala e libera o que a voz carregou."""
        ...


def split_sentences(text: str, min_chars: int = 25) -> list[str]:
    """Divide o texto em frases, juntando as muito curtas à seguinte."""
    # Cada pedaço é gerado de uma vez (no Edge, ~1 s de custo fixo por pedido), então frases curtas se juntam
    sentences: list[str] = []
    for part in _SENTENCE_END.split(text.strip()):
        if sentences and len(sentences[-1]) < min_chars:
            sentences[-1] += " " + part
        else:
            sentences.append(part)
    return [s for s in sentences if s]


def clean(text: str) -> str:
    """Tira emojis e espaços sobrando do texto."""
    return " ".join(_EMOJI.sub("", text).split())


def level(chunk: bytes) -> float:
    """Calcula o volume médio de um trecho de PCM 16 bits, de 0 a 1."""
    samples: array[int] = array("h", chunk[:len(chunk) // 2 * 2])
    if not samples:
        return 0.0
    return sum(map(abs, samples)) / len(samples) / 32768
