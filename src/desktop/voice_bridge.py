"""Ponte entre as classes de voz (sem Qt, em src/voice) e a interface.

As classes de voz trabalham em threads próprias; aqui elas viram sinais do Qt,
que chegam com segurança na thread da interface.
"""
import threading

from PySide6.QtCore import QObject, Signal, Slot

from src.voice.speech_to_text import SpeechToText
from src.voice.text_to_speech import TextToSpeech


class VoiceInput(QObject):
    """Escuta contínua. Fica na thread da interface; o SpeechToText escuta na dele."""

    heard = Signal(str)    # frase reconhecida
    started = Signal()     # microfone calibrado e escutando
    failed = Signal(str)   # sem microfone, sem internet etc.

    def __init__(self, config, parent=None):
        super().__init__(parent)
        self._stt = SpeechToText(language=config.get("speech_language", "pt-BR"))

    @property
    def is_listening(self):
        return self._stt.is_listening

    def start(self):
        # A calibração do microfone leva ~0,5 s: roda fora da thread da interface
        threading.Thread(target=self._start, daemon=True).start()

    def _start(self):
        try:
            self._stt.start(on_text=self.heard.emit, on_error=self.failed.emit)
        except Exception as e:  # ex.: OSError quando não há microfone
            self.failed.emit(f"{type(e).__name__}: {e}")
        else:
            self.started.emit()

    def stop(self):
        self._stt.stop()

    def pause(self):
        """Descarta o que ouvir (ex.: enquanto o Pingo fala)."""
        self._stt.paused = True

    def resume(self):
        self._stt.paused = False


class VoiceOutput(QObject):
    """Fala as respostas. Vive numa QThread: chame `speak` SEMPRE por um sinal."""

    started = Signal(str)   # texto que começou a sair no alto-falante
    level = Signal(float)   # volume do trecho tocando agora (0 a 1), para mexer a boca
    finished = Signal()     # sempre emitido, mesmo se falhou, foi interrompido ou nem tocou
    failed = Signal(str)

    def __init__(self, config):
        super().__init__()
        self._config = config
        self._tts = TextToSpeech(
            voice=config.get("tts_voice", "pt-BR-AntonioNeural"),
            rate=config.get("tts_rate", "+20%"),
            pitch=config.get("tts_pitch", "+15Hz"),
        )

    @Slot(str)
    def speak(self, text):
        if not self._config.get("speak_enabled"):
            self.finished.emit()  # a opção foi desmarcada enquanto esta fala esperava na fila
            return
        try:
            # bloqueia esta thread (não a interface) até terminar
            self._tts.speak(text, on_start=lambda: self.started.emit(text), on_level=self.level.emit)
        except Exception as e:  # ex.: sem internet
            self.failed.emit(f"{type(e).__name__}: {e}")
        finally:
            self.finished.emit()

    def stop(self):
        """Interrompe a fala atual. Seguro de chamar da thread da interface."""
        self._tts.stop()
