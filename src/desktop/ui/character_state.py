from enum import Enum, auto


class CharacterState(Enum):
    """Qual animação o personagem toca.

    O nome vira o arquivo: assets/character/<nome_em_minúsculas>.webp, com fallback para idle.
    """
    IDLE = auto()
    TALKING = auto()
    LISTENING = auto()
    SLEEPING = auto()
