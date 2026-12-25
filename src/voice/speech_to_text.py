from collections.abc import Callable
from pathlib import Path
from typing import Protocol

import speech_recognition as sr


class SpeechToText(Protocol):
    """O que o serviço espera de um motor de escuta: ligar, desligar e entregar o texto ouvido."""

    language: str

    @property
    def is_listening(self) -> bool:
        """Diz se a escuta contínua está ligada."""
        ...

    def start(self, on_text: Callable[[str], None], on_error: Callable[[str], None] | None = None,
              on_partial: Callable[[str], None] | None = None) -> None:
        """Começa a escutar; os avisos chegam na thread do motor, não em quem chamou."""
        ...

    def stop(self) -> None:
        """Para a escuta, sem travar quem chamou."""
        ...


class GoogleSpeechToText:
    """Escuta pelo microfone e transcreve com o reconhecedor de voz do Google. Sem Qt.

    Atenção: o áudio de cada frase captada é enviado ao Google para ser transcrito.
    Não tem texto parcial: a frase só chega depois que você termina de falar.
    """

    def __init__(self, language: str = "pt-BR", pause_threshold: float = 0.8,
                 phrase_time_limit: float = 15, device_index: int | None = None) -> None:
        """Prepara o reconhecedor (idioma, silêncio que encerra a frase, duração máxima e microfone)."""
        self.language: str = language
        self.phrase_time_limit: float = phrase_time_limit
        self.device_index: int | None = device_index  # None = microfone padrão do Windows

        self.recognizer: sr.Recognizer = sr.Recognizer()
        self.recognizer.pause_threshold = pause_threshold
        self.recognizer.dynamic_energy_threshold = True  # se adapta ao barulho do ambiente

        self.paused: bool = False  # True: descarta o que ouvir
        self._stop_listening: Callable[..., None] | None = None

    @property
    def is_listening(self) -> bool:
        """Diz se a escuta contínua está ligada."""
        return self._stop_listening is not None

    def start(self, on_text: Callable[[str], None], on_error: Callable[[str], None] | None = None,
              on_partial: Callable[[str], None] | None = None) -> None:
        """Começa a escutar continuamente numa thread própria (levanta OSError sem microfone)."""
        # on_text e on_error são chamados NA THREAD DE ESCUTA, não em quem chamou start().
        # on_partial é ignorado: o Google só devolve a frase inteira.
        if self.is_listening:
            return

        microphone: sr.Microphone = sr.Microphone(device_index=self.device_index)
        with microphone as source:
            self.recognizer.adjust_for_ambient_noise(source, duration=0.5)  # calibra com o ruído de fundo

        def on_audio(recognizer: sr.Recognizer, audio: sr.AudioData) -> None:
            """Transcreve uma frase captada e entrega o texto."""
            if self.paused:
                return
            text: str | None = self._recognize(audio, on_error)
            # Confere de novo: a fala pode ter começado logo antes de pausar
            if text and not self.paused:
                on_text(text)

        self._stop_listening = self.recognizer.listen_in_background(
            microphone, on_audio, phrase_time_limit=self.phrase_time_limit
        )

    def stop(self) -> None:
        """Para a escuta contínua."""
        if self._stop_listening is not None:
            self._stop_listening(wait_for_stop=False)
            self._stop_listening = None

    def listen_once(self, timeout: float = 5) -> str | None:
        """Escuta uma única frase (bloqueia) e devolve o texto, ou None se não entendeu."""
        with sr.Microphone(device_index=self.device_index) as source:
            self.recognizer.adjust_for_ambient_noise(source, duration=0.5)
            try:
                audio: sr.AudioData = self.recognizer.listen(
                    source, timeout=timeout, phrase_time_limit=self.phrase_time_limit)
            except sr.WaitTimeoutError:
                return None
        return self._recognize(audio)

    def transcribe_file(self, path: Path | str) -> str | None:
        """Transcreve um arquivo de áudio (WAV/AIFF/FLAC), útil para testes sem microfone."""
        with sr.AudioFile(str(path)) as source:
            audio: sr.AudioData = self.recognizer.record(source)
        return self._recognize(audio)

    def _recognize(self, audio: sr.AudioData,
                   on_error: Callable[[str], None] | None = None) -> str | None:
        """Manda o áudio ao Google e devolve o texto, ou None se não deu para entender."""
        try:
            text: str = self.recognizer.recognize_google(audio, language=self.language)
            return text.strip() or None
        except sr.UnknownValueError:
            return None  # barulho, ou fala que não deu para entender
        except sr.RequestError as e:  # sem internet, serviço fora do ar etc.
            if on_error is None:
                raise
            on_error(f"Falha no reconhecimento de voz: {e}")
            return None
