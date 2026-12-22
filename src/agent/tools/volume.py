from collections.abc import Callable
from typing import Any

import comtypes
from pycaw.pycaw import AudioUtilities

from src.agent.tools import pingo_tool

@pingo_tool
def get_volume_level() -> str:
    """Verifica o nível de volume do sistema operacional e se o som está mudo."""
    return _describe(*_with_speakers(_read))


@pingo_tool
def set_volume_level(level: int) -> str:
    """Define o nível de volume do sistema operacional.

    Args:
        level: Novo volume, de 0 a 100 (porcentagem).
    """
    if not 0 <= level <= 100:
        raise ValueError(f"Volume inválido: {level}. Use um valor de 0 a 100.")

    def apply(speakers: Any) -> tuple[int, bool]:
        """Ajusta o volume e lê o resultado."""
        speakers.SetMasterVolumeLevelScalar(level / 100, None)
        return _read(speakers)

    return _describe(*_with_speakers(apply))


def _with_speakers[T](action: Callable[[Any], T]) -> T:
    """Executa a ação com o controle de volume dos alto-falantes, iniciando o COM nesta thread."""
    # O SDK roda ferramentas síncronas numa thread separada, e o COM precisa ser iniciado em cada uma
    comtypes.CoInitialize()
    try:
        return _call(action)
    finally:
        comtypes.CoUninitialize()


def _call[T](action: Callable[[Any], T]) -> T:
    """Pega o controle de volume dos alto-falantes padrão e executa a ação."""
    speakers: Any = AudioUtilities.GetSpeakers().EndpointVolume
    return action(speakers)


def _read(speakers: Any) -> tuple[int, bool]:
    """Lê o volume em % e se está mudo, como valores Python comuns (sem objetos COM)."""
    return round(speakers.GetMasterVolumeLevelScalar() * 100), bool(speakers.GetMute())


def _describe(level: int, muted: bool) -> str:
    """Monta a frase com o volume para o modelo."""
    text: str = f"O volume está em {level}%."
    if muted:
        text += " O som está no mudo."
    return text
