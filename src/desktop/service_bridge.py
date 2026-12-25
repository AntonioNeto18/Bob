from PySide6.QtCore import QObject, Signal

from src.assistant.service import AssistantListener
from src.assistant.state import AssistantState


class ServiceBridge(QObject, AssistantListener):
    """Recebe os avisos do AssistantService (nas threads dele) e os repassa como sinais.

    Os sinais chegam na thread da interface, onde é seguro mexer na tela. Nenhuma decisão aqui.
    """

    user_message: Signal = Signal(str)
    state_changed: Signal = Signal(object)    # AssistantState
    answer: Signal = Signal(str)
    notice: Signal = Signal(str)
    mouth: Signal = Signal(float)
    listening_changed: Signal = Signal(bool)
    sleeping_changed: Signal = Signal(bool)
    partial_text: Signal = Signal(str)        # "" = apagar

    def on_user_message(self, text: str) -> None:
        """Repassa a mensagem do usuário para a interface."""
        self.user_message.emit(text)

    def on_state_changed(self, state: AssistantState) -> None:
        """Repassa o novo estado para a interface."""
        self.state_changed.emit(state)

    def on_answer(self, text: str) -> None:
        """Repassa a resposta do Bob para a interface."""
        self.answer.emit(text)

    def on_notice(self, text: str) -> None:
        """Repassa um recado do Bob para a interface."""
        self.notice.emit(text)

    def on_mouth(self, openness: float) -> None:
        """Repassa a abertura da boca para a interface."""
        self.mouth.emit(openness)

    def on_listening_changed(self, enabled: bool) -> None:
        """Repassa a mudança da escuta para a interface."""
        self.listening_changed.emit(enabled)

    def on_sleeping_changed(self, sleeping: bool) -> None:
        """Repassa que o assistente dormiu ou acordou."""
        self.sleeping_changed.emit(sleeping)

    def on_partial_text(self, text: str) -> None:
        """Repassa o que o usuário está falando, antes de terminar a frase."""
        self.partial_text.emit(text)
