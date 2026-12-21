"""O "cérebro" do Pingo: conversa com o agente, voz e interrupções. Sem Qt.

Quem exibe (a interface do desktop, ou qualquer outra) só:
- chama os métodos públicos (send, interrupt, set_listening...), de qualquer thread;
- recebe os avisos num AssistantListener.

Por dentro, todas as decisões rodam numa única thread (a do loop asyncio do serviço),
então o estado nunca é disputado entre threads. O agente roda nesse mesmo loop
(o cliente HTTP dele fica preso ao loop em que foi criado), a fala tem uma thread
própria e a escuta usa a thread do SpeechToText.
"""
import asyncio
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from src.agent.pingo import Pingo
from src.assistant.state import AssistantState
from src.voice.interruption import is_stop_command, looks_like_echo
from src.voice.lip_sync import MouthFollower
from src.voice.speech_to_text import SpeechToText
from src.voice.text_to_speech import TextToSpeech


class AssistantListener:
    """Avisos do serviço. Sobrescreva o que precisar.

    ATENÇÃO: são chamados nas threads do serviço, não na de quem exibe.
    Uma interface gráfica deve repassá-los para a própria thread antes de mexer na tela.
    """

    def on_user_message(self, text):
        """O usuário disse ou digitou `text` (mostrar o balão dele)."""

    def on_state_changed(self, state):
        """Novo AssistantState."""

    def on_answer(self, text):
        """Resposta do Pingo para mostrar. Com voz, chega quando o som começa."""

    def on_notice(self, text):
        """Recado do Pingo que não é resposta (ex.: erro no microfone)."""

    def on_mouth(self, openness):
        """Abertura da boca de 0 a 1, ~23 vezes por segundo enquanto fala."""

    def on_listening_changed(self, enabled):
        """A escuta foi ligada ou desligada (ex.: desligada porque o microfone falhou)."""


class AssistantService:
    ECHO_WINDOW_S = 3.0  # depois de falar, ainda chegam transcrições da própria voz (o Google demora ~1 s)
    AGENT_ERROR = "Ops, não consegui pensar agora 😵 Tente de novo daqui a pouco."
    MIC_ERROR = "Não consegui usar o microfone 🎤"

    def __init__(self, config, listener):
        self._config = config
        self._listener = listener

        self._state = AssistantState.IDLE
        self._pingo = None            # criado na primeira pergunta, já dentro do loop
        self._speech_pending = None   # resposta esperando o áudio ficar pronto
        self._speech_cancel = None    # threading.Event da última fala pedida
        self._playing = None          # threading.Event da fala cujo som está saindo agora
        self._spoken_text = ""        # o que está falando (ou acabou de falar), para filtrar o eco
        self._spoken_until = 0.0      # até quando (time.monotonic) o eco ainda pode chegar
        self._closed = False

        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_forever, name="assistant", daemon=True)
        self._speech = ThreadPoolExecutor(max_workers=1, thread_name_prefix="speech")
        self._stt = SpeechToText(language=config.get("speech_language", "pt-BR"))
        self._tts = TextToSpeech(
            voice=config.get("tts_voice", "pt-BR-AntonioNeural"),
            rate=config.get("tts_rate", "+20%"),
            pitch=config.get("tts_pitch", "+15Hz"),
        )

    # --- API pública (pode ser chamada de qualquer thread) -----------------

    def start(self):
        self._thread.start()
        if self.listening_enabled:  # continua de onde parou na última vez
            self._call(self._start_listening)

    @property
    def listening_enabled(self):
        return bool(self._config.get("listen_enabled"))

    @property
    def speaking_enabled(self):
        return bool(self._config.get("speak_enabled"))

    def send(self, text):
        """Mensagem digitada pelo usuário."""
        self._call(self._on_user_message, text)

    def interrupt(self):
        """Cala o Pingo. Devolve False se não havia nada para interromper."""
        busy = self._speaking or self._speech_pending is not None
        if busy:
            self._call(self._stop_speech)
        return busy

    def set_listening(self, enabled):
        self._call(self._set_listening, enabled)

    def set_speaking(self, enabled):
        self._call(self._set_speaking, enabled)

    def shutdown(self, timeout=5.0):
        """Para tudo. Espera uma resposta em andamento por até `timeout` segundos."""
        if self._closed:
            return
        self._closed = True
        self._stt.stop()
        self._cancel_speech()
        self._speech.shutdown(wait=True, cancel_futures=True)
        if self._thread.is_alive():
            try:
                asyncio.run_coroutine_threadsafe(self._finish_tasks(), self._loop).result(timeout)
            except Exception:
                pass
            self._loop.call_soon_threadsafe(self._loop.stop)
            self._thread.join(timeout)
        if not self._thread.is_alive():
            self._loop.close()

    # --- Tudo abaixo roda na thread do serviço ------------------------------

    def _call(self, func, *args):
        """Agenda `func` na thread do serviço."""
        if self._closed or self._loop.is_closed():
            return
        self._loop.call_soon_threadsafe(func, *args)

    def _set_state(self, state):
        if state != self._state:
            self._state = state
            self._listener.on_state_changed(state)

    # Conversa

    def _on_user_message(self, text):
        if self._speaking:
            self._cancel_speech()  # pergunta nova: para de falar a anterior
        self._listener.on_user_message(text)
        self._set_state(AssistantState.THINKING)
        self._loop.create_task(self._ask(text))

    async def _ask(self, text):
        try:
            if self._pingo is None:
                self._pingo = Pingo(self._config)  # pode falhar (ex.: falta GROQ_API_KEY)
            answer = await self._pingo.chat(text)
        except Exception as e:
            print(f"[pingo] {type(e).__name__}: {e}")
            self._set_state(AssistantState.IDLE)
            self._listener.on_notice(self.AGENT_ERROR)
            return
        if self.speaking_enabled:
            self._speech_pending = answer
            self._speech_cancel = cancel = threading.Event()
            self._speech.submit(self._speak, answer, cancel)
        else:
            self._show_answer(answer, AssistantState.IDLE)

    def _show_answer(self, text, state):
        self._set_state(state)
        self._listener.on_answer(text)

    def _show_pending_answer(self, state=AssistantState.IDLE):
        """A resposta que esperava a voz aparece (o som começou, falhou ou foi cancelado)."""
        text, self._speech_pending = self._speech_pending, None
        if text is not None:
            self._show_answer(text, state)

    async def _finish_tasks(self):
        tasks = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
        await asyncio.gather(*tasks, return_exceptions=True)

    # Fala

    def _speak(self, text, cancel):
        """Roda na thread de fala."""
        mouth = MouthFollower()
        try:
            self._tts.speak(
                text,
                on_start=lambda: self._call(self._on_speech_started, text, cancel),
                on_level=lambda level: self._listener.on_mouth(mouth.update(level)),
                cancel=cancel,
            )
        except Exception as e:  # ex.: sem internet
            print(f"[voz] {type(e).__name__}: {e}")
        finally:
            self._call(self._on_speech_finished, cancel)

    def _on_speech_started(self, text, cancel):
        if cancel.is_set():
            return  # foi cancelada enquanto o aviso vinha para cá
        self._playing = cancel
        self._spoken_text = text
        self._show_pending_answer(AssistantState.SPEAKING)

    def _on_speech_finished(self, cancel):
        if cancel is self._speech_cancel:
            self._show_pending_answer()  # falhou (ex.: sem internet) ou foi cancelada antes do som
        if cancel is self._playing:  # (um aviso atrasado de uma fala antiga não mexe na atual)
            self._playing = None
            self._spoken_until = time.monotonic() + self.ECHO_WINDOW_S
            if self._state == AssistantState.SPEAKING:
                self._set_state(AssistantState.IDLE)

    @property
    def _speaking(self):
        return self._playing is not None

    def _cancel_speech(self):
        for cancel in (self._speech_cancel, self._playing):
            if cancel is not None:
                cancel.set()

    def _stop_speech(self):
        """Cala. Se a voz ainda nem começou, a resposta aparece só em texto."""
        self._cancel_speech()
        self._show_pending_answer()

    def _set_speaking(self, enabled):
        self._config.set("speak_enabled", enabled)
        if not enabled:
            self._stop_speech()  # para no meio da frase

    # Escuta

    def _set_listening(self, enabled):
        self._config.set("listen_enabled", enabled)
        if enabled:
            self._start_listening()
        else:
            self._stt.stop()
        self._listener.on_listening_changed(enabled)

    def _start_listening(self):
        if self._stt.is_listening:
            return
        # A calibração do microfone leva ~0,5 s: roda fora da thread do serviço
        threading.Thread(target=self._run_listener, name="listen-start", daemon=True).start()

    def _run_listener(self):
        try:
            self._stt.start(
                on_text=lambda text: self._call(self._on_heard, text),
                on_error=lambda message: self._call(self._on_listening_failed, message),
            )
        except Exception as e:  # ex.: OSError quando não há microfone
            self._call(self._on_listening_failed, f"{type(e).__name__}: {e}")

    def _on_heard(self, text):
        if self._speech_pending is not None or self._in_echo_window():
            # Escutando durante a própria fala: é você interrompendo ou é eco?
            if is_stop_command(text, self._config.get("assistant_name", "Pingo")):
                self._stop_speech()  # "para", "chega"...: só cala
                return
            if self._config.get("echo_filter", True) and looks_like_echo(text, self._spoken_text):
                return  # o microfone pegou a voz do próprio Pingo
            self._stop_speech()  # é você: para de falar e escuta a pergunta nova
        if self._state == AssistantState.THINKING:
            return  # ainda respondendo a pergunta anterior
        self._on_user_message(text)

    def _in_echo_window(self):
        return self._speaking or time.monotonic() < self._spoken_until

    def _on_listening_failed(self, message):
        print(f"[voz] {message}")
        if self._stt.is_listening:
            return  # falha pontual (ex.: internet caiu um instante): continua escutando
        # Não conseguiu nem começar (ex.: sem microfone): desliga a opção
        self._config.set("listen_enabled", False)
        self._listener.on_listening_changed(False)
        self._listener.on_notice(self.MIC_ERROR)
