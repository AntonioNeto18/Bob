from PySide6.QtCore import QObject, Signal

from src.assistant.service import AssistantListener


class ServiceBridge(QObject, AssistantListener):
    """Recebe os avisos do AssistantService (nas threads dele) e os repassa como sinais.

    Os sinais chegam na thread da interface, onde é seguro mexer na tela.
    Nenhuma decisão aqui: só transporte.
    """

    user_message = Signal(str)
    state_changed = Signal(object)    # AssistantState
    answer = Signal(str)
    notice = Signal(str)
    mouth = Signal(float)
    listening_changed = Signal(bool)

    def on_user_message(self, text):
        self.user_message.emit(text)

    def on_state_changed(self, state):
        self.state_changed.emit(state)

    def on_answer(self, text):
        self.answer.emit(text)

    def on_notice(self, text):
        self.notice.emit(text)

    def on_mouth(self, openness):
        self.mouth.emit(openness)

    def on_listening_changed(self, enabled):
        self.listening_changed.emit(enabled)
