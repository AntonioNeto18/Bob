from enum import Enum, auto

class CharacterState(Enum):
    """O que o personagem está fazendo.

    Só o estado: a animação de cada um é encontrada pela UI por convenção de nome
    (assets/character/<nome_em_minúsculas>.webp), com fallback para idle.
    """

    IDLE = auto()
    TALKING = auto()
    LISTENING = auto()