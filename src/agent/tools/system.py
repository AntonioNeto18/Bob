import psutil

from src.agent.tools import pingo_tool


@pingo_tool
def check_battery_status() -> str:
    """Verifica o status da bateria do computador do usuário: carga, se está na tomada e quanto tempo resta."""
    battery = psutil.sensors_battery()
    if battery is None:
        return "Este computador não tem bateria (provavelmente é um desktop ligado direto na tomada)."

    percent = round(battery.percent)
    if battery.power_plugged:
        status = "carregada" if percent >= 100 else "carregando"
        return f"A bateria está em {percent}% e {status} (conectada na tomada)."

    text = f"A bateria está em {percent}%, sem estar na tomada."
    if battery.secsleft not in (psutil.POWER_TIME_UNKNOWN, psutil.POWER_TIME_UNLIMITED):
        text += f" Restam cerca de {_format_duration(battery.secsleft)}."
    return text


@pingo_tool
def check_disk_space(drive: str = "") -> str:
    """Verifica o espaço em disco do computador do usuário.

    Args:
        drive: Unidade a verificar, como "C:" ou "D:". Vazio = todas as unidades.
    """
    drives = _list_drives()
    if drive:
        wanted = _normalize_drive(drive)
        if wanted not in drives:
            available = ", ".join(d.rstrip("\\") for d in drives)
            raise ValueError(f"Unidade {drive!r} não encontrada. Unidades disponíveis: {available}.")
        drives = [wanted]

    return " ".join(_describe_drive(d) for d in drives)

def _list_drives():
    """Pontos de montagem das unidades com sistema de arquivos (ignora leitor de CD vazio etc.)."""
    return [p.mountpoint for p in psutil.disk_partitions(all=False) if p.fstype]


def _normalize_drive(drive):
    """'c', 'C:', 'c:\\' ou 'C:/' -> 'C:\\' (formato dos pontos de montagem no Windows)."""
    letter = drive.strip().rstrip(":\\/").upper()
    return f"{letter}:\\" if len(letter) == 1 else drive


def _describe_drive(mountpoint):
    usage = psutil.disk_usage(mountpoint)
    name = mountpoint.rstrip("\\")
    return (f"{name} tem {_format_size(usage.free)} livres de {_format_size(usage.total)} "
            f"({usage.percent:.0f}% usado).")


def _format_size(size_bytes):
    gb = size_bytes / 1024 ** 3
    if gb >= 1024:
        return f"{gb / 1024:.1f} TB"
    return f"{gb:.1f} GB"


def _format_duration(seconds):
    hours, minutes = divmod(seconds // 60, 60)
    if hours:
        return f"{hours}h{minutes:02d}min"
    return f"{minutes} min"
