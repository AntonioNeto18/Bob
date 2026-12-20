from PySide6.QtWidgets import QWidget, QVBoxLayout, QMenu, QApplication
from PySide6.QtCore import Qt, QPoint, QRect

from src.config import Config
from src.core.character_state import CharacterState
from src.ui.character import Character
from src.ui.dialog_stack import DialogStack


class Main(QWidget):
    def __init__(self):
        super().__init__()
        self.config = Config()  # uma única instância, compartilhada com os filhos
        self.character = Character(self.config)
        self.dialogs = DialogStack(self.config, self)

        self._drag_target = None

        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool  # não aparece na barra de tarefas
        )

        self.load_gui()
        self.load_connections()
        self.move_to_corner()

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
        self.character.shake()
        self.say(f"Olá! Eu sou o {self.config.get('assistant_name')}!\nClique com o botão direito para opções.")

    def on_character_dragged(self, delta):
        if self._drag_target is None:  # primeiro movimento do arraste
            self._drag_target = self.pos()
        self._drag_target += delta
        self.move(self.clamp_to_screen(self._drag_target))
        if self.dialogs:
            self.position_dialogs()

    # --- Balão de fala ---------------------------------------------------

    def say(self, message):
        """Mostra um balão novo; os anteriores sobem na pilha."""
        self.dialogs.push(message, *self._dialog_anchor())
        self.character.set_state(CharacterState.TALKING)

    def on_dialogs_emptied(self):
        # Só volta a ficar parado quando o último balão some
        self.character.set_state(CharacterState.IDLE)

    def position_dialogs(self):
        self.dialogs.layout(*self._dialog_anchor())

    def _dialog_anchor(self):
        """Retângulo do personagem e área útil da tela, ambos em coordenadas da TELA."""
        char = QRect(self.mapToGlobal(self.character.geometry().topLeft()), self.character.size())
        screen = (self.screen() or QApplication.primaryScreen()).availableGeometry()
        return char, screen

    def show_menu(self, global_pos):
        menu = QMenu(self)
        menu.addAction("Voltar para o canto", self.reset_position)
        menu.addSeparator()
        menu.addAction("Sair", QApplication.quit)
        menu.exec(global_pos)
