from enum import Enum, auto


class TailDirection(Enum):
    """Para onde aponta a setinha do balão de fala."""

    DOWN = auto()   # balão acima do personagem, seta para baixo
    UP = auto()     # balão abaixo do personagem, seta para cima
    NONE = auto()   # sem seta (balões mais antigos de uma pilha)
