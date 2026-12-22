from PySide6.QtWidgets import QWidget, QVBoxLayout, QMenu, QApplication
from PySide6.QtGui import QAction, QScreen
from PySide6.QtCore import Qt, QCoreApplication, QPoint, QRect

from src.assistant.service import AssistantService
from src.assistant.state import AssistantState
from src.config import Config
from src.desktop.service_bridge import ServiceBridge
from src.desktop.ui.character import Character
from src.desktop.ui.character_state import CharacterState
from src.desktop.ui.chat import Chat
from src.desktop.ui.dialog import Dialog
from src.desktop.ui.dialog_stack import DialogStack
from src.desktop.ui.speaker import Speaker


class Interface(QWidget):
    """Janela do Pingo: só exibe e posiciona. As decisões ficam no AssistantService."""

    def __init__(self) -> None:
        """Cria o personagem, os balões, o chat e liga tudo ao serviço."""
        super().__init__()
        self.config: Config = Config()  # uma única instância, compartilhada com os filhos
        self.character: Character = Character(self.config)
        self.dialogs: DialogStack = DialogStack(self.config, self)
        self.chat: Chat = Chat(self.config)

        self._drag_target: QPoint | None = None        # posição "desejada" do personagem durante o arraste
        self._chat_drag_target: QPoint | None = None   # idem, da janela de chat
        self._thinking: Dialog | None = None           # balão "..." enquanto o Pingo pensa
        self._state: AssistantState = AssistantState.IDLE  # último estado avisado pelo serviço

        self._events: ServiceBridge = ServiceBridge()  # avisos do serviço, já na thread da interface
        self.service: AssistantService = AssistantService(self.config, self._events)
        app: QCoreApplication | None = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self.service.shutdown)

        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool  # não aparece na barra de tarefas
        )

        self.load_gui()
        self.load_connections()
        self.move_to_corner()
        self.place_chat()
        self.service.start()

    def load_gui(self) -> None:
        """Coloca o personagem na janela."""
        layout: QVBoxLayout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.character)
        self.adjustSize()

    def load_connections(self) -> None:
        """Liga os sinais do personagem, do chat e do serviço às reações da interface."""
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

    def move_to_corner(self) -> None:
        """Põe o personagem na última posição salva ou no canto inferior direito."""
        saved: list[int] | None = self.config.get("position")
        if saved:
            # Se a tela mudou (resolução, monitor desconectado), é puxado de volta para dentro
            self.move(self.clamp_to_screen(self, QPoint(*saved)))
            return
        screen: QRect = QApplication.primaryScreen().availableGeometry()  # desconta a barra de tarefas
        margin: int = self.config.get("margin", 20)
        self.move(
            screen.right() - self.width() - margin,
            screen.bottom() - self.height() - margin,
        )

    def place_chat(self) -> None:
        """Põe o chat na última posição salva ou no canto inferior esquerdo."""
        saved: list[int] | None = self.config.get("chat_position")
        if saved:
            self.chat.move(self.clamp_to_screen(self.chat, QPoint(*saved)))
            return
        screen: QRect = QApplication.primaryScreen().availableGeometry()
        margin: int = self.config.get("margin", 20)
        self.chat.move(screen.left() + margin, screen.bottom() - self.chat.height() - margin)

    @staticmethod
    def clamp_to_screen(window: QWidget, pos: QPoint) -> QPoint:
        """Puxa a posição para que a janela caiba inteira na tela onde está o centro dela."""
        center: QPoint = pos + QPoint(window.width() // 2, window.height() // 2)
        screen: QScreen = QApplication.screenAt(center) or window.screen() or QApplication.primaryScreen()
        area: QRect = screen.availableGeometry()  # desconta a barra de tarefas

        x: int = max(area.left(), min(pos.x(), area.right() - window.width() + 1))
        y: int = max(area.top(), min(pos.y(), area.bottom() - window.height() + 1))
        return QPoint(x, y)

    def save_position(self) -> None:
        """Salva a posição do personagem no fim do arraste."""
        self._drag_target = None  # fim do arraste
        self.config.set("position", [self.x(), self.y()])

    def save_chat_position(self) -> None:
        """Salva a posição do chat no fim do arraste."""
        self._chat_drag_target = None
        self.config.set("chat_position", [self.chat.x(), self.chat.y()])

    def reset_position(self) -> None:
        """Devolve o personagem e o chat para os cantos padrão."""
        self.config.unset("position")
        self.config.unset("chat_position")
        self.move_to_corner()
        self.place_chat()
        if self.dialogs:
            self.position_dialogs()

    # --- Reações ao personagem e ao chat -----------------------------------

    def on_character_clicked(self) -> None:
        """Abre ou fecha o chat, ou só interrompe o Pingo se ele estiver falando."""
        self.character.shake()
        if self.service.interrupt():
            return
        if self.chat.isVisible():
            self.chat.hide()
        else:
            self.chat.show_and_focus()

    def on_character_dragged(self, delta: QPoint) -> None:
        """Move o personagem (e os balões) junto com o arraste."""
        if self._drag_target is None:  # primeiro movimento do arraste
            self._drag_target = self.pos()
        self._drag_target += delta
        self.move(self.clamp_to_screen(self, self._drag_target))
        if self.dialogs:
            self.position_dialogs()

    def on_chat_dragged(self, delta: QPoint) -> None:
        """Move o chat junto com o arraste pelo cabeçalho."""
        if self._chat_drag_target is None:
            self._chat_drag_target = self.chat.pos()
        self._chat_drag_target += delta
        self.chat.move(self.clamp_to_screen(self.chat, self._chat_drag_target))

    # --- Avisos do serviço -------------------------------------------------

    def show_user_message(self, text: str) -> None:
        """Mostra a mensagem do usuário só no chat, sem balão em cima do Pingo."""
        self.chat.add_message(text, Speaker.USER)

    def on_state_changed(self, state: AssistantState) -> None:
        """Troca a animação, o balão "..." e o chat conforme o estado do serviço."""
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

    def say(self, message: str) -> None:
        """Mostra a fala do Pingo num balão em cima dele e no chat."""
        self.dialogs.push(message, *self._dialog_anchor())
        self.chat.add_message(message, Speaker.PINGO)
        if self._state == AssistantState.IDLE:
            self.character.set_state(CharacterState.TALKING)  # sem voz: "fala" enquanto o balão estiver aberto

    def on_dialogs_emptied(self) -> None:
        """Volta o personagem a ficar parado quando o último balão some."""
        if self._state == AssistantState.IDLE:
            self.character.set_state(CharacterState.IDLE)

    # --- Posição dos balões ------------------------------------------------

    def position_dialogs(self) -> None:
        """Reposiciona a pilha de balões em volta do personagem."""
        self.dialogs.layout(*self._dialog_anchor())

    def _dialog_anchor(self) -> tuple[QRect, QRect]:
        """Devolve o retângulo do personagem e a área útil da tela, em coordenadas da tela."""
        return self._character_rect(), self._screen_area()

    def _character_rect(self) -> QRect:
        """Devolve o retângulo do personagem em coordenadas da tela."""
        return QRect(self.mapToGlobal(self.character.geometry().topLeft()), self.character.size())

    def _screen_area(self) -> QRect:
        """Devolve a área útil da tela onde o personagem está."""
        return (self.screen() or QApplication.primaryScreen()).availableGeometry()

    # --- Menu --------------------------------------------------------------

    def show_menu(self, global_pos: QPoint) -> None:
        """Abre o menu do botão direito."""
        menu: QMenu = QMenu(self)

        listen: QAction = QAction("Ouvir", menu, checkable=True)
        listen.setChecked(self.service.listening_enabled)
        listen.toggled.connect(self.service.set_listening)
        menu.addAction(listen)

        speak: QAction = QAction("Falar respostas", menu, checkable=True)
        speak.setChecked(self.service.speaking_enabled)
        speak.toggled.connect(self.service.set_speaking)
        menu.addAction(speak)

        menu.addSeparator()
        menu.addAction("Voltar para o canto", self.reset_position)
        menu.addSeparator()
        menu.addAction("Sair", QApplication.quit)
        menu.exec(global_pos)
