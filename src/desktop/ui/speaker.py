from enum import Enum, auto


class Speaker(Enum):
    """Quem está falando num balão: muda o visual e se ele tem setinha."""

    PINGO = auto()  # balão branco, com seta apontando para o Pingo
    USER = auto()   # balão azul, sem seta (a mensagem é do usuário)
