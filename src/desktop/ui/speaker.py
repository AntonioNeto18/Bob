from enum import Enum, auto


class Speaker(Enum):
    """Quem mandou uma mensagem no chat: muda a cor e o lado da conversa."""

    PINGO = auto()  # à esquerda, balão clarinho
    USER = auto()   # à direita, balão azul
