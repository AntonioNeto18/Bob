"""Escuta pelo microfone e transcreve com o reconhecedor de voz do Google.

Sem Qt: pode ser usado pelo desktop e pelo CLI.
Atenção: o áudio de cada frase captada é enviado ao Google para ser transcrito.
"""
import speech_recognition as sr


class SpeechToText:
    def __init__(self, language="pt-BR", pause_threshold=0.8, phrase_time_limit=15):
        """
        language: idioma do reconhecimento (ex.: "pt-BR").
        pause_threshold: segundos de silêncio que encerram uma frase.
        phrase_time_limit: duração máxima de uma frase, em segundos.
        """
        self.language = language
        self.phrase_time_limit = phrase_time_limit

        self.recognizer = sr.Recognizer()
        self.recognizer.pause_threshold = pause_threshold
        self.recognizer.dynamic_energy_threshold = True  # se adapta ao barulho do ambiente

        self.paused = False  # True: descarta o que ouvir (ex.: enquanto o Pingo fala, para não ouvir a si mesmo)
        self._stop_listening = None

    @property
    def is_listening(self):
        return self._stop_listening is not None

    def start(self, on_text, on_error=None):
        """Começa a escutar continuamente, numa thread própria.

        on_text(texto): chamado a cada frase reconhecida (na thread de escuta!).
        on_error(mensagem): chamado se o serviço do Google falhar (na thread de escuta!).
        Levanta OSError se não houver microfone.
        """
        if self.is_listening:
            return

        microphone = sr.Microphone()
        with microphone as source:
            self.recognizer.adjust_for_ambient_noise(source, duration=0.5)  # calibra com o ruído de fundo

        def on_audio(recognizer, audio):
            if self.paused:
                return
            text = self._recognize(audio, on_error)
            # Confere de novo: a fala pode ter começado logo antes de pausar
            if text and not self.paused:
                on_text(text)

        self._stop_listening = self.recognizer.listen_in_background(
            microphone, on_audio, phrase_time_limit=self.phrase_time_limit
        )

    def stop(self):
        if self._stop_listening is not None:
            self._stop_listening(wait_for_stop=False)
            self._stop_listening = None

    def listen_once(self, timeout=5):
        """Escuta uma única frase (bloqueia). Retorna o texto, ou None se não entendeu nada."""
        with sr.Microphone() as source:
            self.recognizer.adjust_for_ambient_noise(source, duration=0.5)
            try:
                audio = self.recognizer.listen(source, timeout=timeout, phrase_time_limit=self.phrase_time_limit)
            except sr.WaitTimeoutError:
                return None
        return self._recognize(audio)

    def transcribe_file(self, path):
        """Transcreve um arquivo de áudio (WAV/AIFF/FLAC). Útil para testes sem microfone."""
        with sr.AudioFile(str(path)) as source:
            audio = self.recognizer.record(source)
        return self._recognize(audio)

    def _recognize(self, audio, on_error=None):
        try:
            return self.recognizer.recognize_google(audio, language=self.language).strip() or None
        except sr.UnknownValueError:
            return None  # barulho, ou fala que não deu para entender
        except sr.RequestError as e:  # sem internet, serviço fora do ar etc.
            if on_error is None:
                raise
            on_error(f"Falha no reconhecimento de voz: {e}")
            return None
