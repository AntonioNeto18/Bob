"""Janela do Pingo: só exibe e posiciona. As decisões ficam no AssistantService."""
from PySide6.QtWidgets import QWidget, QVBoxLayout, QMenu, QApplication
from PySide6.QtGui import QAction
from PySide6.QtCore import Qt, QPoint, QRect

from src.assistant.service import AssistantService
from src.assistant.state import AssistantState
from src.config import Config
from src.desktop.service_bridge import ServiceBridge
from src.desktop.ui.character import Character
from src.desktop.ui.character_state import CharacterState
from src.desktop.ui.chat import Chat
from src.desktop.ui.dialog_stack import DialogStack
from src.desktop.ui.speaker import Speaker


class Interface(QWidget):
    def __init__(self):
        super().__init__()
        self.config = Config()  # uma única instância, compartilhada com os filhos
        self.character = Character(self.config)
        self.dialogs = DialogStack(self.config, self)
        self.chat = Chat(self.config)

        self._drag_target = None              # posição "desejada" do personagem durante o arraste
        self._chat_drag_target = None         # idem, da janela de chat
        self._thinking = None                 # balão "..." enquanto o Pingo pensa
        self._state = AssistantState.IDLE     # último estado avisado pelo serviço

        self._events = ServiceBridge()        # avisos do serviço, já na thread da interface
        self.service = AssistantService(self.config, self._events)
        QApplication.instance().aboutToQuit.connect(self.service.shutdown)

        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool  # não aparece na barra de tarefas
        )

        self.load_gui()
        self.load_connections()
        self.move_to_corner()
        self.place_chat()
        self.service.start()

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

        self.chat.submitted.connect(self.service.send)
        self.chat.close_requested.connect(self.chat.hide)
        self.chat.drag_moved.connect(self.on_chat_dragged)
        self.chat.drag_finished.connect(self.save_chat_position)

        self._events.user_message.connect(self.show_user_message)
        self._events.state_changed.connect(self.on_state_changed)
        self._events.answer.connect(self.say)
        self._events.notice.connect(self.say)
        self._events.mouth.connect(self.character.set_mouth)

    # --- Posição das janelas -----------------------------------------------

    def move_to_corner(self):
        """Personagem: última posição salva (puxada para dentro da tela, se preciso) ou canto inferior direito."""
        saved = self.config.get("position")
        if saved:
            # Se a tela mudou (resolução, monitor desconectado), é puxado de volta para dentro
            self.move(self.clamp_to_screen(self, QPoint(*saved)))
            return
        screen = QApplication.primaryScreen().availableGeometry()  # desconta a barra de tarefas
        margin = self.config.get("margin", 20)
        self.move(
            screen.right() - self.width() - margin,
            screen.bottom() - self.height() - margin,
        )

    def place_chat(self):
        """Chat: última posição salva ou canto inferior esquerdo."""
        saved = self.config.get("chat_position")
        if saved:
            self.chat.move(self.clamp_to_screen(self.chat, QPoint(*saved)))
            return
        screen = QApplication.primaryScreen().availableGeometry()
        margin = self.config.get("margin", 20)
        self.chat.move(screen.left() + margin, screen.bottom() - self.chat.height() - margin)

    @staticmethod
    def clamp_to_screen(window, pos):
        """Puxa `pos` para que `window` caiba inteira na tela onde está o centro dela."""
        center = pos + QPoint(window.width() // 2, window.height() // 2)
        screen = QApplication.screenAt(center) or window.screen() or QApplication.primaryScreen()
        area = screen.availableGeometry()  # desconta a barra de tarefas

        x = max(area.left(), min(pos.x(), area.right() - window.width() + 1))
        y = max(area.top(), min(pos.y(), area.bottom() - window.height() + 1))
        return QPoint(x, y)

    def save_position(self):
        self._drag_target = None  # fim do arraste
        self.config.set("position", [self.x(), self.y()])

    def save_chat_position(self):
        self._chat_drag_target = None
        self.config.set("chat_position", [self.chat.x(), self.chat.y()])

    def reset_position(self):
        """Personagem e chat voltam para os cantos padrão."""
        self.config.unset("position")
        self.config.unset("chat_position")
        self.move_to_corner()
        self.place_chat()
        if self.dialogs:
            self.position_dialogs()

    # --- Reações ao personagem e ao chat -----------------------------------

    def on_character_clicked(self):
        """Clicar no Pingo abre o chat; clicar de novo fecha. Se ele estiver falando, só interrompe."""
        self.character.shake()
        if self.service.interrupt():
            return
        if self.chat.isVisible():
            self.chat.hide()
        else:
            self.chat.show_and_focus()

    def on_character_dragged(self, delta):
        if self._drag_target is None:  # primeiro movimento do arraste
            self._drag_target = self.pos()
        self._drag_target += delta
        self.move(self.clamp_to_screen(self, self._drag_target))
        if self.dialogs:
            self.position_dialogs()

    def on_chat_dragged(self, delta):
        if self._chat_drag_target is None:
            self._chat_drag_target = self.chat.pos()
        self._chat_drag_target += delta
        self.chat.move(self.clamp_to_screen(self.chat, self._chat_drag_target))

    # --- Avisos do serviço -------------------------------------------------

    def show_user_message(self, text):
        """Mensagem sua (digitada ou falada): vai só para o chat, sem balão em cima do Pingo."""
        self.chat.add_message(text, Speaker.USER)

    def on_state_changed(self, state):
        self._state = state
        self.chat.set_busy(state == AssistantState.THINKING)

        if state == AssistantState.THINKING:
            if self._thinking is None:
                self._thinking = self.dialogs.push("...", *self._dialog_anchor(), persistent=True)
            self.character.set_state(CharacterState.LISTENING)  # animação de "pensando"
            return

        if self._thinking is not None:
            self.dialogs.remove(self._thinking)
            self._thinking = None
        if state == AssistantState.SPEAKING:
            self.character.set_state(CharacterState.TALKING)
            self.character.start_lip_sync()  # a boca segue a voz (sinal mouth)
        else:
            self.character.stop_lip_sync()
            self.character.set_state(CharacterState.IDLE)

    def say(self, message):
        """Fala do Pingo: balão em cima dele (os anteriores sobem) e mensagem no chat."""
        self.dialogs.push(message, *self._dialog_anchor())
        self.chat.add_message(message, Speaker.PINGO)
        if self._state == AssistantState.IDLE:
            self.character.set_state(CharacterState.TALKING)  # sem voz: "fala" enquanto o balão estiver aberto

    def on_dialogs_emptied(self):
        if self._state == AssistantState.IDLE:  # só volta a ficar parado quando o último balão some
            self.character.set_state(CharacterState.IDLE)

    # --- Posição dos balões ------------------------------------------------

    def position_dialogs(self):
        self.dialogs.layout(*self._dialog_anchor())

    def _dialog_anchor(self):
        """De onde a pilha de balões parte (o personagem) e a área útil da tela, em coordenadas da TELA."""
        return self._character_rect(), self._screen_area()

    def _character_rect(self):
        return QRect(self.mapToGlobal(self.character.geometry().topLeft()), self.character.size())

    def _screen_area(self):
        return (self.screen() or QApplication.primaryScreen()).availableGeometry()

    # --- Menu --------------------------------------------------------------

    def show_menu(self, global_pos):
        menu = QMenu(self)

        listen = QAction("Ouvir", menu, checkable=True)
        listen.setChecked(self.service.listening_enabled)
        listen.toggled.connect(self.service.set_listening)
        menu.addAction(listen)

        speak = QAction("Falar respostas", menu, checkable=True)
        speak.setChecked(self.service.speaking_enabled)
        speak.toggled.connect(self.service.set_speaking)
        menu.addAction(speak)

        menu.addSeparator()
        menu.addAction("Voltar para o canto", self.reset_position)
        menu.addSeparator()
        menu.addAction("Sair", QApplication.quit)
        menu.exec(global_pos)
