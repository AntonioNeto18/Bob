from enum import Enum, auto


class AssistantState(Enum):
    """O que o assistente está fazendo (não como isso aparece na tela)."""

    IDLE = auto()       # esperando
    THINKING = auto()   # recebeu uma pergunta; a resposta ainda não saiu (agente ou voz sendo gerada)
    SPEAKING = auto()   # a resposta está saindo no alto-falante
