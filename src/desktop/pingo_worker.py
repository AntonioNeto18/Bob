import asyncio

from PySide6.QtCore import QObject, Signal, Slot

from src.agent.pingo import Pingo


class PingoWorker(QObject):
    """Roda o agente numa QThread, para a interface não congelar enquanto o modelo pensa.

    Uso: mova para uma QThread (moveToThread) e chame `ask` SEMPRE por um sinal.
    Uma chamada direta rodaria na thread da interface e congelaria a janela.
    """

    answered = Signal(str)  # resposta do Pingo
    failed = Signal(str)    # mensagem de erro (para log)

    def __init__(self, config):
        super().__init__()
        self._config = config
        # Criados na primeira pergunta, já dentro da thread do worker
        # (este __init__ roda na thread da interface, antes do moveToThread)
        self._pingo = None
        self._loop = None

    @Slot(str)
    def ask(self, message):
        # Um loop permanente: o cliente HTTP do agente fica preso ao loop em que foi usado
        if self._loop is None:
            self._loop = asyncio.new_event_loop()
        try:
            if self._pingo is None:
                self._pingo = Pingo(self._config)  # pode falhar (ex.: falta GROQ_API_KEY)
            answer = self._loop.run_until_complete(self._pingo.chat(message))
        except Exception as e:
            self.failed.emit(f"{type(e).__name__}: {e}")
        else:
            self.answered.emit(answer)

    @Slot()
    def shutdown(self):
        if self._loop is not None:
            self._loop.close()
            self._loop = None
