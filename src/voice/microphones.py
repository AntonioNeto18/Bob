from typing import Any

import pyaudio


def list_microphones() -> list[str]:
    """Lista os nomes dos microfones do Windows, sem repetir, na ordem do sistema."""
    return [name for _, name in _input_devices()]


def find_microphone(name: str) -> int | None:
    """Devolve o índice do PyAudio do microfone com esse nome, ou None (vazio ou sumiu = o padrão)."""
    # O config guarda o nome, porque o índice muda quando um dispositivo é plugado ou tirado
    if not name:
        return None
    for index, device_name in _input_devices():
        if device_name == name:
            return index
    return None


def _input_devices() -> list[tuple[int, str]]:
    """Índice e nome das entradas da API de áudio padrão (cada aparelho aparece uma vez por API)."""
    audio: pyaudio.PyAudio = pyaudio.PyAudio()
    try:
        host_api: int = int(audio.get_default_host_api_info()["index"])
        devices: list[tuple[int, str]] = []
        seen: set[str] = set()
        for index in range(audio.get_device_count()):
            info: dict[str, Any] = dict(audio.get_device_info_by_index(index))
            name: str = str(info["name"]).strip()
            if info["hostApi"] != host_api or int(info["maxInputChannels"]) <= 0 or name in seen:
                continue
            if name.lower().startswith(("microsoft sound mapper", "mapeador de som da microsoft")):
                continue  # não é um aparelho: é o "padrão do Windows", que já é a opção vazia
            seen.add(name)
            devices.append((index, name))
        return devices
    finally:
        audio.terminate()
