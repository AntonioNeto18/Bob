import asyncio
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from src.agent.bob import Bob
from src.assistant.state import AssistantState
from src.config import Config
from src.voice.interruption import is_stop_command, looks_like_echo, strip_wake_word
from src.voice.lip_sync import MouthFollower
from src.voice.microphones import find_microphone
from src.voice.realtime_speech_to_text import RealtimeSpeechToText
from src.voice.realtime_text_to_speech import RealtimeTextToSpeech
from src.voice.speech_to_text import GoogleSpeechToText, SpeechToText
from src.voice.text_to_speech import TextToSpeech
from src.voice.tts_engines import EdgePcmEngine, KokoroEngine, kokoro_model_ready, rate_to_speed


class AssistantListener:
    """Avisos do AssistantService. Sobrescreva o que precisar.

    ATENÇÃO: são chamados nas threads do serviço, não na de quem exibe.
    Uma interface gráfica deve repassá-los para a própria thread antes de mexer na tela.
    """

    def on_user_message(self, text: str) -> None:
        """Avisa que o usuário disse ou digitou uma mensagem."""

    def on_state_changed(self, state: AssistantState) -> None:
        """Avisa que o assistente mudou de estado."""

    def on_answer(self, text: str) -> None:
        """Entrega a resposta do Bob para mostrar (com voz, quando o som começa)."""

    def on_notice(self, text: str) -> None:
        """Entrega um recado do Bob que não é resposta, como um erro no microfone."""

    def on_mouth(self, openness: float) -> None:
        """Informa a abertura da boca (0 a 1) enquanto ele fala."""

    def on_listening_changed(self, enabled: bool) -> None:
        """Avisa que a escuta foi ligada ou desligada."""

    def on_sleeping_changed(self, sleeping: bool) -> None:
        """Avisa que o assistente dormiu (sem interação por um tempo) ou acordou."""

    def on_partial_text(self, text: str) -> None:
        """Mostra o que o usuário está falando antes de terminar a frase ("" = apagar)."""


class AssistantService:
    """O "cérebro" do Bob: conversa com o agente, voz e interrupções. Sem Qt.

    Os métodos públicos podem ser chamados de qualquer thread; os avisos saem pelo
    AssistantListener. Por dentro, todas as decisões rodam numa única thread (a do loop
    asyncio do serviço), então o estado nunca é disputado entre threads. O agente roda
    nesse mesmo loop, a fala tem uma thread própria e a escuta usa a do motor de escuta.
    """

    ECHO_WINDOW_S: float = 3.0  # depois de falar, ainda chegam transcrições da própria voz (o Google demora ~1 s)
    AGENT_ERROR: str = "Ops, não consegui pensar agora 😵 Tente de novo daqui a pouco."
    MIC_ERROR: str = "Não consegui usar o microfone 🎤"
    STT_FALLBACK: str = "Não consegui carregar o Whisper, então vou te ouvir pelo Google por enquanto 🎧"
    STT_KEYS: tuple[str, ...] = ("speech_language", "stt_engine", "stt_model", "microphone")  # mudou: recria a escuta
    TTS_FALLBACK: str = "Não consegui carregar a voz do PC, então vou falar pela internet por enquanto 🔊"
    TTS_DOWNLOADING: str = "Baixando a minha voz (~120 MB), só na primeira vez ⏳"
    TTS_KEYS: tuple[str, ...] = ("tts_engine", "kokoro_voice", "tts_voice", "tts_rate", "tts_pitch")  # mudou: recria a voz
    TTS_SWAP_WAIT_S: float = 2.0  # quanto a thread de fala espera o serviço trocar a voz que não carregou

    def __init__(self, config: Config, listener: AssistantListener) -> None:
        """Prepara o serviço (threads, voz e escuta), sem começar nada ainda."""
        self._config: Config = config
        self._listener: AssistantListener = listener

        self._state: AssistantState = AssistantState.IDLE
        self._bob: Bob | None = None                  # criado na primeira pergunta, já dentro do loop
        self._speech_pending: str | None = None           # resposta esperando o áudio ficar pronto
        self._speech_cancel: threading.Event | None = None  # Event da última fala pedida
        self._playing: threading.Event | None = None      # Event da fala cujo som está saindo agora
        self._spoken_text: str = ""                       # o que está falando (ou falou), para filtrar o eco
        self._spoken_until: float = 0.0                   # até quando (time.monotonic) o eco ainda pode chegar
        self._closed: bool = False
        self._sleeping: bool = False
        self._sleep_timer: asyncio.TimerHandle | None = None  # contagem para dormir, recomeçada a cada interação
        self._partial_shown: bool = False                 # há um texto parcial na tela
        self._stt_starting: SpeechToText | None = None    # escuta carregando (o Whisper leva alguns segundos)

        self._loop: asyncio.AbstractEventLoop = asyncio.new_event_loop()
        self._thread: threading.Thread = threading.Thread(
            target=self._loop.run_forever, name="assistant", daemon=True)
        self._speech: ThreadPoolExecutor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="speech")
        self._stt: SpeechToText = self._make_stt()
        self._stt_settings: tuple[Any, ...] = self._current_stt_settings()  # com o que a escuta foi criada
        self._tts: TextToSpeech = self._make_tts()
        self._tts_settings: tuple[Any, ...] = self._current_tts_settings()  # com o que a voz foi criada

    # --- API pública (pode ser chamada de qualquer thread) -----------------

    def start(self) -> None:
        """Sobe a thread do serviço e religa a escuta se ela estava ligada."""
        self._thread.start()
        self._call(self._touch)  # começa a contar o tempo para dormir
        self._call(self._load_tts)  # o Kokoro leva alguns segundos: carrega antes da primeira resposta
        if self.listening_enabled:  # continua de onde parou na última vez
            self._call(self._start_listening)

    @property
    def listening_enabled(self) -> bool:
        """Diz se a opção "Ouvir" está ligada."""
        return bool(self._config.get("listen_enabled"))

    @property
    def speaking_enabled(self) -> bool:
        """Diz se a opção "Falar respostas" está ligada."""
        return bool(self._config.get("speak_enabled"))

    @property
    def sleeping(self) -> bool:
        """Diz se o assistente está dormindo."""
        return self._sleeping

    def notify_activity(self) -> None:
        """Avisa que o usuário mexeu no assistente (clique, arraste, digitação): acorda e recomeça a contagem."""
        self._call(self._touch)

    def send(self, text: str) -> None:
        """Envia uma mensagem digitada pelo usuário."""
        self._call(self._on_user_message, text)

    def interrupt(self) -> bool:
        """Cala o Bob e diz se havia algo para interromper."""
        busy: bool = self._speaking or self._speech_pending is not None
        if busy:
            self._call(self._stop_speech)
        return busy

    def set_listening(self, enabled: bool) -> None:
        """Liga ou desliga a escuta pelo microfone."""
        self._call(self._set_listening, enabled)

    def set_speaking(self, enabled: bool) -> None:
        """Liga ou desliga a fala das respostas."""
        self._call(self._set_speaking, enabled)

    def reload_settings(self) -> None:
        """Passa a usar as configurações salvas agora (voz, microfone, modelo e memória)."""
        self._call(self._reload_settings)

    def shutdown(self, timeout: float = 5.0) -> None:
        """Para tudo, esperando uma resposta em andamento por até `timeout` segundos."""
        if self._closed:
            return
        self._closed = True
        self._stt.stop()
        self._cancel_speech()
        self._tts.shutdown()  # antes de esperar a thread de fala: cancela um download do Kokoro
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

    def _call(self, func: Callable[..., Any], *args: Any) -> None:
        """Agenda a função na thread do serviço."""
        if self._closed or self._loop.is_closed():
            return
        self._loop.call_soon_threadsafe(func, *args)

    def _set_state(self, state: AssistantState) -> None:
        """Muda o estado e avisa, se for diferente do atual."""
        if state != self._state:
            self._state = state
            self._listener.on_state_changed(state)
            self._touch()  # pensando ou falando ele não dorme; ao terminar, a contagem recomeça

    # Conversa

    def _on_user_message(self, text: str) -> None:
        """Recebe uma pergunta: para a fala anterior, avisa e chama o agente."""
        if self._speaking:
            self._cancel_speech()  # pergunta nova: para de falar a anterior
        self._listener.on_user_message(text)
        self._set_state(AssistantState.THINKING)
        self._loop.create_task(self._ask(text))

    async def _ask(self, text: str) -> None:
        """Pergunta ao agente e encaminha a resposta para a voz ou direto para a tela."""
        try:
            if self._bob is None:
                self._bob = Bob(self._config)  # pode falhar (ex.: falta GROQ_API_KEY)
            answer: str = await self._bob.chat(text)
        except Exception as e:
            print(f"[bob] {type(e).__name__}: {e}")
            self._set_state(AssistantState.IDLE)
            self._listener.on_notice(self.AGENT_ERROR)
            return
        if self.speaking_enabled:
            # A resposta só é mostrada quando o som começar: gerar a voz leva ~1 s
            cancel: threading.Event = threading.Event()
            self._speech_pending = answer
            self._speech_cancel = cancel
            self._speech.submit(self._speak, answer, cancel)
        else:
            self._show_answer(answer, AssistantState.IDLE)

    def _show_answer(self, text: str, state: AssistantState) -> None:
        """Muda o estado e entrega a resposta para mostrar."""
        self._set_state(state)
        self._listener.on_answer(text)

    def _show_pending_answer(self, state: AssistantState = AssistantState.IDLE) -> None:
        """Mostra a resposta que esperava a voz (o som começou, falhou ou foi cancelado)."""
        text: str | None = self._speech_pending
        self._speech_pending = None
        if text is not None:
            self._show_answer(text, state)

    async def _finish_tasks(self) -> None:
        """Espera as tarefas em andamento no loop terminarem."""
        tasks: list[asyncio.Task[Any]] = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
        await asyncio.gather(*tasks, return_exceptions=True)

    # Fala

    def _speak(self, text: str, cancel: threading.Event) -> None:
        """Fala a resposta na thread de fala, avisando o início, a boca e o fim."""
        mouth: MouthFollower = MouthFollower()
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

    def _on_speech_started(self, text: str, cancel: threading.Event) -> None:
        """O som começou: marca que está falando e mostra a resposta."""
        if cancel.is_set():
            return  # foi cancelada enquanto o aviso vinha para cá
        self._playing = cancel
        self._spoken_text = text
        self._show_pending_answer(AssistantState.SPEAKING)

    def _on_speech_finished(self, cancel: threading.Event) -> None:
        """A fala terminou: garante a resposta na tela e volta a esperar."""
        if cancel is self._speech_cancel:
            self._show_pending_answer()  # falhou (ex.: sem internet) ou foi cancelada antes do som
        if cancel is self._playing:  # (um aviso atrasado de uma fala antiga não mexe na atual)
            self._playing = None
            self._spoken_until = time.monotonic() + self.ECHO_WINDOW_S
            if self._state == AssistantState.SPEAKING:
                self._set_state(AssistantState.IDLE)

    @property
    def _speaking(self) -> bool:
        """Diz se o som de alguma fala está saindo agora."""
        return self._playing is not None

    def _cancel_speech(self) -> None:
        """Cancela a fala pedida e a que está tocando."""
        for cancel in (self._speech_cancel, self._playing):
            if cancel is not None:
                cancel.set()

    def _stop_speech(self) -> None:
        """Cala; se a voz ainda nem começou, a resposta aparece só em texto."""
        self._cancel_speech()
        self._show_pending_answer()

    def _set_speaking(self, enabled: bool) -> None:
        """Salva a opção de falar e, ao desligar, cala na hora."""
        self._config.set("speak_enabled", enabled)
        if not enabled:
            self._stop_speech()  # para no meio da frase

    def _make_tts(self, engine: str | None = None) -> TextToSpeech:
        """Cria a voz com o motor pedido ou o da configuração (ainda sem carregar)."""
        engine = engine or self._config.get("tts_engine", "kokoro")
        rate: str = self._config.get("tts_rate", "+20%")
        if engine == "kokoro":
            return RealtimeTextToSpeech(KokoroEngine(
                voice=self._config.get("kokoro_voice", "pm_alex"),
                speed=rate_to_speed(rate),
            ))
        return RealtimeTextToSpeech(EdgePcmEngine(
            voice=self._config.get("tts_voice", "pt-BR-AntonioNeural"),
            rate=rate,
            pitch=self._config.get("tts_pitch", "+15Hz"),
        ))

    def _current_tts_settings(self) -> tuple[Any, ...]:
        """As configurações que, se mudarem, exigem recriar a voz."""
        return tuple(self._config.get(key) for key in self.TTS_KEYS)

    def _load_tts(self) -> None:
        """Manda carregar a voz atual na thread de fala, antes de qualquer fala que vier depois."""
        tts: TextToSpeech = self._tts
        if tts.name == "kokoro" and not kokoro_model_ready():
            self._listener.on_notice(self.TTS_DOWNLOADING)
        self._speech.submit(self._load_tts_now, tts)

    def _load_tts_now(self, tts: TextToSpeech) -> None:
        """Carrega a voz (roda na thread de fala) e, se falhar, pede ao serviço para trocá-la."""
        try:
            tts.load()
        except Exception as e:
            if self._closed:
                return  # fechando o app (ex.: download cancelado)
            swapped: threading.Event = threading.Event()
            self._call(self._on_tts_failed, tts, f"{type(e).__name__}: {e}", swapped)
            # Segura a thread de fala até a troca: a resposta que espera na fila já sai pela voz nova
            swapped.wait(self.TTS_SWAP_WAIT_S)

    def _on_tts_failed(self, tts: TextToSpeech, message: str, swapped: threading.Event) -> None:
        """A voz não carregou: se era o Kokoro, fala pelo Edge nesta sessão; senão, só registra."""
        try:
            if tts is not self._tts:
                print(f"[voz] {message}")
                return  # já foi trocada: a falha não importa mais
            if tts.name == "kokoro":
                print(f"[voz] O Kokoro não carregou: {message}")
                self._tts = self._make_tts("edge")
                self._listener.on_notice(self.TTS_FALLBACK)
                self._load_tts()
                return
            print(f"[voz] {message}")
        finally:
            swapped.set()

    def _reload_settings(self) -> None:
        """Recria a voz, o microfone e o agente que foram montados com as configurações antigas."""
        if self._tts_settings != self._current_tts_settings():  # recarregar o Kokoro custa segundos
            self._stop_speech()  # a fala atual era da voz antiga
            old: TextToSpeech = self._tts
            self._speech.submit(old.shutdown)  # depois da fala que está terminando
            self._tts = self._make_tts()
            self._tts_settings = self._current_tts_settings()
            self._load_tts()
        self._bob = None  # recriado na próxima pergunta, com o modelo, a instrução e a memória novos
        if self._stt_settings != self._current_stt_settings():
            self._stt.stop()
            self._clear_partial()
            self._stt = self._make_stt()
            self._stt_settings = self._current_stt_settings()
        if self.listening_enabled:
            self._start_listening()  # não faz nada se já estiver ouvindo
        else:
            self._stt.stop()
        self._listener.on_listening_changed(self.listening_enabled)
        self._touch()  # o tempo para dormir pode ter mudado

    # Sono

    def _touch(self) -> None:
        """Registra uma interação: acorda, se estiver dormindo, e recomeça a contagem para dormir."""
        if self._sleeping:
            self._sleeping = False
            self._listener.on_sleeping_changed(False)
        if self._sleep_timer is not None:
            self._sleep_timer.cancel()
            self._sleep_timer = None
        seconds: float = float(self._config.get("sleep_after", 40) or 0)
        if seconds > 0:  # 0 = nunca dorme
            self._sleep_timer = self._loop.call_later(seconds, self._fall_asleep)

    def _fall_asleep(self) -> None:
        """Dorme se ainda estiver parado; se estiver ocupado (pensando ou falando), conta de novo."""
        self._sleep_timer = None
        if self._state != AssistantState.IDLE or self._speaking or self._speech_pending is not None:
            self._touch()
            return
        self._sleeping = True
        self._listener.on_sleeping_changed(True)

    # Escuta

    def _make_stt(self, engine: str | None = None) -> SpeechToText:
        """Cria o motor de escuta da configuração (ou o pedido), com idioma e microfone."""
        language: str = self._config.get("speech_language", "pt-BR")
        device_index: int | None = self._find_microphone()
        if (engine or self._config.get("stt_engine", "realtime")) == "google":
            return GoogleSpeechToText(language=language, device_index=device_index)
        return RealtimeSpeechToText(language=language, model=self._config.get("stt_model", "small"),
                                    device_index=device_index)

    def _find_microphone(self) -> int | None:
        """Índice do microfone escolhido; se ele sumiu (ou der erro), o padrão do Windows."""
        try:
            return find_microphone(self._config.get("microphone", ""))
        except Exception as e:  # PyAudio sem dispositivos de áudio
            print(f"[voz] Não deu para listar os microfones: {type(e).__name__}: {e}")
            return None

    def _current_stt_settings(self) -> tuple[Any, ...]:
        """Os valores da config com que a escuta é montada."""
        return tuple(self._config.get(key) for key in self.STT_KEYS)

    def _set_listening(self, enabled: bool) -> None:
        """Salva a opção de ouvir e liga ou desliga o microfone."""
        self._config.set("listen_enabled", enabled)
        if enabled:
            self._start_listening()
        else:
            self._stt.stop()
            self._clear_partial()
        self._listener.on_listening_changed(enabled)

    def _start_listening(self) -> None:
        """Liga a escuta numa thread à parte (calibrar ou carregar o Whisper demora)."""
        if self._stt.is_listening or self._stt_starting is self._stt:
            return  # já ouvindo, ou já carregando
        self._stt_starting = self._stt
        threading.Thread(target=self._run_listener, args=(self._stt,), name="listen-start", daemon=True).start()

    def _run_listener(self, stt: SpeechToText) -> None:
        """Liga o motor (bloqueia enquanto carrega), mandando o que ouvir para a thread do serviço."""
        try:
            stt.start(
                on_text=lambda text: self._call(self._on_heard, text, stt),
                on_error=lambda message: self._call(self._on_listening_failed, message),
                on_partial=lambda text: self._call(self._on_partial, text, stt),
            )
        except Exception as e:  # ex.: OSError quando não há microfone, Whisper que não carregou
            self._call(self._on_start_failed, stt, f"{type(e).__name__}: {e}")
            return
        self._call(self._on_started, stt)

    def _on_started(self, stt: SpeechToText) -> None:
        """A escuta terminou de carregar: desliga de novo se ela foi desligada ou trocada no meio."""
        if self._stt_starting is stt:
            self._stt_starting = None
        if stt is not self._stt or not self.listening_enabled:
            stt.stop()

    def _on_start_failed(self, stt: SpeechToText, message: str) -> None:
        """A escuta não ligou: se era o RealtimeSTT, tenta o Google nesta sessão; senão, avisa."""
        if self._stt_starting is stt:
            self._stt_starting = None
        if stt is not self._stt or not self.listening_enabled:
            print(f"[voz] {message}")
            return  # já foi trocada ou desligada: a falha não importa mais
        if isinstance(stt, RealtimeSpeechToText):
            print(f"[voz] O RealtimeSTT não iniciou: {message}")
            self._stt = self._make_stt("google")
            self._listener.on_notice(self.STT_FALLBACK)
            self._start_listening()
            return
        self._on_listening_failed(message)

    def _on_partial(self, text: str, stt: SpeechToText) -> None:
        """Mostra o que está sendo falado, se não for eco da própria voz nem chegar fora de hora."""
        if stt is not self._stt or not self._config.get("stt_partial", True):
            return
        if self._state == AssistantState.THINKING and self._speech_pending is None:
            return  # pensando numa pergunta: o que vier agora é ignorado (ver _on_heard)
        if self._speech_pending is not None or self._in_echo_window():
            if self._wake_command(text) is None and self._config.get("echo_filter", True):
                return  # durante a própria fala, o parcial seria quase sempre o eco dele
        self._partial_shown = True
        self._listener.on_partial_text(text)
        self._touch()

    def _clear_partial(self) -> None:
        """Apaga o texto parcial da tela, se houver."""
        if self._partial_shown:
            self._partial_shown = False
            self._listener.on_partial_text("")

    def _on_heard(self, text: str, stt: SpeechToText | None = None) -> None:
        """Decide o que fazer com a frase ouvida: eco, comando de parar, interrupção ou pergunta."""
        if stt is not None and stt is not self._stt:
            return  # chegou de uma escuta que já foi trocada
        self._clear_partial()  # a frase terminou: o parcial dá lugar a ela (ou some, se for eco)
        # Escuta tudo, sem precisar de palavra de ativação. Ela só serve para furar o filtro de eco:
        # "Bob, ..." nunca é descartado como eco, mesmo parecido com o que ele está falando.
        called: str | None = self._wake_command(text)
        if self._speech_pending is not None or self._in_echo_window():
            # Escutando durante a própria fala: é você interrompendo ou é eco?
            if is_stop_command(text if called is None else called, self._config.get("assistant_name", "Bob")):
                self._stop_speech()  # "para", "chega", "Bob, para"...: só cala
                return
            if called is None and self._config.get("echo_filter", True) and looks_like_echo(text, self._spoken_text):
                return  # o microfone pegou a voz do próprio Bob
            self._stop_speech()  # é você: para de falar e escuta a pergunta nova
            if called == "":
                return  # só "Bob!": ele para e fica esperando o pedido
        if self._state == AssistantState.THINKING:
            return  # ainda respondendo a pergunta anterior
        self._on_user_message(text)

    def _wake_command(self, text: str) -> str | None:
        """Devolve o pedido que vem depois da palavra de ativação, ou None se ela não foi dita."""
        wake_words: list[str] = self._config.get("wake_words", [])
        called: str | None = strip_wake_word(text, wake_words)
        # Se a própria fala do Bob começa com a palavra ("Bob aqui!"), o eco dela também começaria:
        # nesse caso só vale como chamado se não parecer eco
        if (called is not None and strip_wake_word(self._spoken_text, wake_words) is not None
                and looks_like_echo(text, self._spoken_text)):
            return None
        return called

    def _in_echo_window(self) -> bool:
        """Diz se ainda pode chegar eco: falando agora ou há menos de ECHO_WINDOW_S."""
        return self._speaking or time.monotonic() < self._spoken_until

    def _on_listening_failed(self, message: str) -> None:
        """Trata uma falha da escuta: ignora se for pontual, desliga se nem começou."""
        print(f"[voz] {message}")
        if self._stt.is_listening:
            return  # falha pontual (ex.: internet caiu um instante): continua escutando
        self._config.set("listen_enabled", False)
        self._listener.on_listening_changed(False)
        self._listener.on_notice(self.MIC_ERROR)
