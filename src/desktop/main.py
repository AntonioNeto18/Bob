import time

from PySide6.QtWidgets import QWidget, QVBoxLayout, QMenu, QApplication
from PySide6.QtGui import QAction
from PySide6.QtCore import Qt, QPoint, QRect, QThread, Signal

from src.config import Config
from src.core.character_state import CharacterState
from src.desktop.pingo_worker import PingoWorker
from src.desktop.ui.character import Character
from src.desktop.ui.chat_input import ChatInput
from src.desktop.ui.dialog_stack import DialogStack
from src.desktop.ui.speaker import Speaker
from src.desktop.voice_bridge import VoiceInput, VoiceOutput
from src.voice.interruption import is_stop_command, looks_like_echo


class Main(QWidget):
    ask_pingo = Signal(str)   # leva a pergunta para o PingoWorker, na outra thread
    speak_text = Signal(str)  # leva a resposta para o VoiceOutput, na outra thread

    CHAT_GAP = 6            # espaço entre o personagem e o campo de texto
    ECHO_WINDOW_S = 3.0  # depois de falar, ainda chegam transcrições da própria voz (o Google demora ~1 s)

    def __init__(self):
        super().__init__()
        self.config = Config()  # uma única instância, compartilhada com os filhos
        self.character = Character(self.config)
        self.dialogs = DialogStack(self.config, self)
        self.chat_input = ChatInput()

        self._drag_target = None
        self._thinking = None  # balão "..." enquanto o Pingo pensa

        # O agente roda numa thread própria: a interface continua viva enquanto o modelo pensa
        self._agent_thread = QThread(self)
        self.worker = PingoWorker(self.config)
        self.worker.moveToThread(self._agent_thread)
        self._agent_thread.start()
        QApplication.instance().aboutToQuit.connect(self._stop_agent)

        # Voz: a escuta tem thread própria (SpeechToText); a fala roda numa QThread
        self.voice_in = VoiceInput(self.config, self)
        self._voice_thread = QThread(self)
        self.voice_out = VoiceOutput(self.config)
        self.voice_out.moveToThread(self._voice_thread)
        self._voice_thread.start()
        self._speaking = False
        self._speech_pending = None  # resposta esperando o áudio ficar pronto (o "..." continua)
        self._spoken_text = ""      # o que o Pingo está falando (ou acabou de falar), para filtrar o eco
        self._spoken_until = 0.0    # até quando (time.monotonic) o eco ainda pode chegar
        QApplication.instance().aboutToQuit.connect(self._stop_voice)

        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool  # não aparece na barra de tarefas
        )

        self.load_gui()
        self.load_connections()
        self.move_to_corner()

        if self.config.get("listen_enabled"):  # continua de onde parou na última vez
            self.voice_in.start()

    def load_gui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.character)
        self.adjustSize()

    def load_connections(self):
        self.character.clicked.connect(self.on_character_clicked)
        self.character.drag_moved.connect(self.on_character_dragged)
        self.character.drag_finished.connect(self.save_position)
        self.character.menu_requested.connect(self.show_menu)
        self.dialogs.emptied.connect(self.on_dialogs_emptied)

        self.chat_input.submitted.connect(self.on_user_message)
        self.chat_input.closed.connect(self.position_dialogs)  # o campo sumiu: balões voltam para perto do Pingo

        self.ask_pingo.connect(self.worker.ask)  # sinal entre threads (nunca chamar worker.ask direto)
        self.worker.answered.connect(self.on_answer)
        self.worker.failed.connect(self.on_agent_error)

        self.voice_in.heard.connect(self.on_heard)
        self.voice_in.failed.connect(self.on_listening_failed)
        self.speak_text.connect(self.voice_out.speak)  # sinal entre threads
        self.voice_out.started.connect(self.on_speech_started)
        self.voice_out.level.connect(self.character.set_mouth)
        self.voice_out.finished.connect(self.on_speech_finished)
        self.voice_out.failed.connect(lambda message: print(f"[voz] {message}"))

    def move_to_corner(self):
        """Usa a última posição salva (puxada para dentro da tela, se preciso) ou o canto inferior direito."""
        saved = self.config.get("position")
        if saved:
            # Se a tela mudou (resolução, monitor desconectado), é puxado de volta para dentro
            self.move(self.clamp_to_screen(QPoint(*saved)))
            return
        screen = QApplication.primaryScreen().availableGeometry()  # desconta a barra de tarefas
        margin = self.config.get("margin", 20)
        self.move(
            screen.right() - self.width() - margin,
            screen.bottom() - self.height() - margin,
        )

    def clamp_to_screen(self, pos):
        center = pos + QPoint(self.width() // 2, self.height() // 2)
        screen = QApplication.screenAt(center) or self.screen() or QApplication.primaryScreen()
        area = screen.availableGeometry()  # desconta a barra de tarefas

        x = max(area.left(), min(pos.x(), area.right() - self.width() + 1))
        y = max(area.top(), min(pos.y(), area.bottom() - self.height() + 1))
        return QPoint(x, y)

    def save_position(self):
        self._drag_target = None  # fim do arraste
        self.config.set("position", [self.x(), self.y()])

    def reset_position(self):
        self.config.config_data.pop("position", None)
        self.config.save_config()
        self.move_to_corner()

    # --- Reações aos sinais do Character ---------------------------------

    def on_character_clicked(self):
        """Clicar no Pingo abre o chat; clicar de novo fecha. Se ele estiver falando, só interrompe."""
        self.character.shake()
        if self._speaking or self._speech_pending is not None:
            self.stop_speech()
            return
        if self.chat_input.isVisible():
            self.chat_input.hide()
            return
        self.position_chat_input()
        self.chat_input.show_and_focus()
        self.position_dialogs()  # os balões passam a ficar depois do campo de texto

    def on_character_dragged(self, delta):
        if self._drag_target is None:  # primeiro movimento do arraste
            self._drag_target = self.pos()
        self._drag_target += delta
        self.move(self.clamp_to_screen(self._drag_target))
        if self.chat_input.isVisible():
            self.position_chat_input()
        if self.dialogs:
            self.position_dialogs()

    # --- Chat com o agente -----------------------------------------------

    def on_user_message(self, text):
        if self._speaking:
            self.voice_out.stop()  # pergunta nova (digitada ou falada): ele para de falar a anterior
        self.dialogs.push(text, *self._dialog_anchor(), speaker=Speaker.USER)
        self._thinking = self.dialogs.push("...", *self._dialog_anchor(), persistent=True)
        self.character.set_state(CharacterState.LISTENING)  # "pensando"
        self.chat_input.set_busy(True)
        self.ask_pingo.emit(text)

    def on_answer(self, text):
        if self.config.get("speak_enabled"):
            # O balão só aparece quando o som começar (on_speech_started): gerar a voz leva ~1 s
            self._speech_pending = text
            self.speak_text.emit(text)
            return
        self._finish_thinking()
        self.say(text)

    def _show_pending_answer(self):
        """Tira o "..." e mostra a resposta que estava esperando a voz."""
        text, self._speech_pending = self._speech_pending, None
        if text is not None:
            self._finish_thinking()
            self.say(text)

    def on_agent_error(self, message):
        print(f"[pingo] {message}")
        self._finish_thinking()
        self.say("Ops, não consegui pensar agora 😵 Tente de novo daqui a pouco.")

    def _finish_thinking(self):
        if self._thinking is not None:
            self.dialogs.remove(self._thinking)
            self._thinking = None
        self.chat_input.set_busy(False)

    def position_chat_input(self):
        """Campo de texto colado ao personagem: acima dele, ou abaixo se não couber."""
        char = self._character_rect()
        screen = self._screen_area()
        w, h = self.chat_input.width(), self.chat_input.height()
        margin = DialogStack.SCREEN_MARGIN

        x = char.center().x() - w // 2
        x = max(screen.left() + margin, min(x, screen.right() - w - margin))
        y = char.top() - self.CHAT_GAP - h
        if y < screen.top():
            y = char.bottom() + self.CHAT_GAP
        self.chat_input.move(x, y)

    # --- Voz ----------------------------------------------------------------

    def set_listening(self, enabled):
        self.config.set("listen_enabled", enabled)
        if enabled:
            self.voice_in.start()
        else:
            self.voice_in.stop()

    def set_speaking(self, enabled):
        self.config.set("speak_enabled", enabled)
        if not enabled:
            self.stop_speech()  # para no meio da frase

    def stop_speech(self):
        """Cala o Pingo. Se a voz ainda nem começou, a resposta aparece só em texto."""
        self.voice_out.stop()
        self._show_pending_answer()

    def on_heard(self, text):
        if self._in_echo_window() or self._speech_pending is not None:
            # Escutando durante a própria fala: é você interrompendo ou é eco?
            if is_stop_command(text, self.config.get("assistant_name", "Pingo")):
                self.stop_speech()  # "para", "chega"...: só cala
                return
            if self.config.get("echo_filter", True) and looks_like_echo(text, self._spoken_text):
                return  # o microfone pegou a voz do próprio Pingo
            self.stop_speech()  # é você: para de falar e escuta a pergunta nova
        if self._thinking is not None:
            return  # ainda respondendo a pergunta anterior
        self.on_user_message(text)

    def _in_echo_window(self):
        return self._speaking or time.monotonic() < self._spoken_until

    def on_listening_failed(self, message):
        print(f"[voz] {message}")
        if self.voice_in.is_listening:
            return  # falha pontual (ex.: internet caiu um instante): continua escutando
        # Não conseguiu nem começar (ex.: sem microfone): desmarca a opção
        self.config.set("listen_enabled", False)
        self.say("Não consegui usar o microfone 🎤")

    def on_speech_started(self, text):
        # O som começou: agora sim o balão aparece, junto com a voz
        # A escuta continua ligada (para poder interromper); o eco é filtrado em on_heard
        self._show_pending_answer()
        self._speaking = True
        self._spoken_text = text
        self.character.set_state(CharacterState.TALKING)
        self.character.start_lip_sync()  # a boca segue o volume da voz

    def on_speech_finished(self):
        self._show_pending_answer()  # falhou (ex.: sem internet) ou foi interrompida antes do som
        self._speaking = False
        self._spoken_until = time.monotonic() + self.ECHO_WINDOW_S
        self.character.stop_lip_sync()
        # Calado, não fica mexendo a boca só porque o balão ainda está na tela
        if self._thinking is None:  # se já está pensando numa pergunta nova, continua "pensando"
            self.character.set_state(CharacterState.IDLE)

    def _stop_voice(self):
        self.voice_in.stop()
        self.voice_out.stop()
        self._voice_thread.quit()
        self._voice_thread.wait(3000)

    def _stop_agent(self):
        self._agent_thread.quit()
        # Espera uma resposta em andamento terminar (até 5 s); só fecha o loop se ele parou mesmo
        if self._agent_thread.wait(5000):
            self.worker.shutdown()

    # --- Balão de fala ---------------------------------------------------

    def say(self, message):
        """Mostra um balão novo; os anteriores sobem na pilha."""
        self.dialogs.push(message, *self._dialog_anchor())
        self.character.set_state(CharacterState.TALKING)

    def on_dialogs_emptied(self):
        if self._speaking:
            return  # os balões sumiram, mas a voz ainda está falando
        # Só volta a ficar parado quando o último balão some
        self.character.set_state(CharacterState.IDLE)

    def position_dialogs(self):
        self.dialogs.layout(*self._dialog_anchor())

    def _dialog_anchor(self):
        """De onde a pilha de balões parte e a área útil da tela, em coordenadas da TELA.

        Com o chat aberto, os balões ficam depois do campo de texto (não por cima dele).
        """
        anchor = self._character_rect()
        if self.chat_input.isVisible():
            anchor = anchor.united(self.chat_input.geometry())
        return anchor, self._screen_area()

    def _character_rect(self):
        return QRect(self.mapToGlobal(self.character.geometry().topLeft()), self.character.size())

    def _screen_area(self):
        return (self.screen() or QApplication.primaryScreen()).availableGeometry()

    def show_menu(self, global_pos):
        menu = QMenu(self)

        listen = QAction("Ouvir", menu, checkable=True)
        listen.setChecked(bool(self.config.get("listen_enabled")))
        listen.toggled.connect(self.set_listening)
        menu.addAction(listen)

        speak = QAction("Falar respostas", menu, checkable=True)
        speak.setChecked(bool(self.config.get("speak_enabled")))
        speak.toggled.connect(self.set_speaking)
        menu.addAction(speak)

        menu.addSeparator()
        menu.addAction("Voltar para o canto", self.reset_position)
        menu.addSeparator()
        menu.addAction("Sair", QApplication.quit)
        menu.exec(global_pos)
