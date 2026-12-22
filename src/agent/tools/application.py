import asyncio
import difflib
import json
import os
import re
import shutil
import subprocess
import threading
import time
import unicodedata
from dataclasses import dataclass
from pathlib import PureWindowsPath
from typing import Any

import psutil

from src.agent.tools import bob_tool
from src.config import Config

# Os aplicativos vêm do Menu Iniciar (Get-StartApps), o mesmo lugar onde o usuário os procuraria.
# Get-StartApps não diz o executável dos programas comuns: os atalhos .lnk do Menu Iniciar dizem.
START_APPS_SCRIPT: str = r"""
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$shell = New-Object -ComObject WScript.Shell
$links = @{}
$dirs = "$env:ProgramData\Microsoft\Windows\Start Menu\Programs", "$env:APPDATA\Microsoft\Windows\Start Menu\Programs"
Get-ChildItem $dirs -Recurse -Filter *.lnk -ErrorAction SilentlyContinue | ForEach-Object {
    $target = $shell.CreateShortcut($_.FullName).TargetPath
    if ($target) { $links[$_.BaseName] = $target }
}
[pscustomobject]@{ apps = @(Get-StartApps | Select-Object Name, AppID); links = $links } | ConvertTo-Json -Depth 3 -Compress
"""
REFRESH_AFTER_S: float = 60.0   # app não encontrado e lista mais velha que isso: relê (pode ter sido instalado agora)
CLOSE_TIMEOUT_S: float = 5.0    # quanto esperar o aplicativo fechar
EXPLORER_APP_ID: str = "Microsoft.Windows.Explorer"

# Fechar estes derruba o Windows (ou a barra de tarefas): o Bob se recusa
PROTECTED: set[str] = {
    "explorer.exe", "csrss.exe", "winlogon.exe", "wininit.exe", "lsass.exe",
    "services.exe", "smss.exe", "svchost.exe", "dwm.exe", "system", "registry",
}


@dataclass(frozen=True)
class _App:
    """Um aplicativo que dá para abrir: o nome, o que o Windows executa e como achar o processo dele."""

    name: str          # nome como aparece no Menu Iniciar
    launch: str        # o que o Windows abre (shell:AppsFolder\..., caminho ou comando)
    exe: str = ""      # nome do executável, quando se sabe (ex.: chrome.exe)
    package: str = ""  # família do pacote da Microsoft Store (ex.: Microsoft.WindowsCalculator_8wekyb3d8bbwe)


class _StartMenu:
    """Guarda a lista do Menu Iniciar, que leva alguns segundos para ler."""

    def __init__(self) -> None:
        """Começa sem lista; ela é lida no primeiro uso."""
        self.apps: list[_App] = []
        self.loaded_at: float = 0.0
        self._lock: threading.Lock = threading.Lock()

    def get(self, refresh: bool = False) -> list[_App]:
        """Devolve os aplicativos, lendo do Windows só na primeira vez ou quando pedir refresh."""
        with self._lock:
            if refresh or not self.apps:
                self.apps = _load_start_apps()
                self.loaded_at = time.monotonic()
            return self.apps


_start_menu: _StartMenu = _StartMenu()


@bob_tool
async def open_application(name: str) -> str:
    """Abre um aplicativo instalado no computador do usuário.

    Args:
        name: Nome do aplicativo como aparece no Menu Iniciar, como "Spotify" ou "Google Chrome". Os nomes seguem o idioma do Windows: se não encontrar, tente o nome em inglês (por exemplo "Calculator" ou "Notepad").
    """
    return await asyncio.to_thread(_open, name)


@bob_tool
async def close_application(name: str, force: bool) -> str:
    """Fecha um aplicativo que está aberto no computador do usuário.

    Args:
        name: Nome do aplicativo como aparece no Menu Iniciar, como "Spotify" ou "Google Chrome". Os nomes seguem o idioma do Windows: se não encontrar, tente o nome em inglês.
        force: false pede para o aplicativo fechar normalmente (ele pode perguntar se o usuário quer salvar). true fecha à força e perde o que não foi salvo: use só se o usuário pedir para forçar.
    """
    return await asyncio.to_thread(_close, name, force)


@bob_tool
async def is_application_running(name: str) -> str:
    """Verifica se um aplicativo está aberto no computador do usuário.

    Args:
        name: Nome do aplicativo como aparece no Menu Iniciar, como "Spotify" ou "Google Chrome". Os nomes seguem o idioma do Windows: se não encontrar, tente o nome em inglês.
    """
    return await asyncio.to_thread(_running, name)


def _open(name: str) -> str:
    """Abre o aplicativo pelo Windows, como se o usuário clicasse nele no Menu Iniciar."""
    app: _App = _find_app(name)
    try:
        os.startfile(app.launch)
    except OSError as e:
        raise ValueError(f"O Windows não conseguiu abrir o {app.name}.") from e
    return f"Abri o {app.name}."


def _close(name: str, force: bool) -> str:
    """Pede para o aplicativo fechar (ou fecha à força) e espera ele sair."""
    app: _App = _find_app(name)
    procs: list[psutil.Process] = _processes(app)
    if not procs:
        return f"O {app.name} não está aberto."
    if any(proc.info["name"].lower() in PROTECTED for proc in procs):
        raise ValueError(f"Não posso fechar o {app.name}: ele faz parte do Windows.")

    # Sem /F o taskkill manda a janela fechar, como clicar no X; com /F mata o processo
    args: list[str] = ["taskkill", *(["/F"] if force else [])]
    for proc in procs:
        args += ["/PID", str(proc.pid)]
    subprocess.run(args, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)

    alive: list[psutil.Process] = psutil.wait_procs(procs, timeout=CLOSE_TIMEOUT_S)[1]
    if not alive:
        return f"Fechei o {app.name}."
    if force:
        return f"Não consegui fechar o {app.name}."
    return (f"Pedi para o {app.name} fechar, mas ele continua aberto, talvez esperando o usuário salvar algo. "
            "Só force o fechamento se o usuário pedir, porque o que não foi salvo se perde.")


def _running(name: str) -> str:
    """Diz em uma frase se o aplicativo está aberto."""
    app: _App = _find_app(name)
    if _processes(app):
        return f"O {app.name} está aberto."
    return f"O {app.name} não está aberto."


def _find_app(name: str) -> _App:
    """Acha o aplicativo pelo nome, passando antes pelos apelidos do config ("apps")."""
    wanted: str = _normalize(name)
    if not wanted:
        raise ValueError("Diga o nome do aplicativo.")
    aliases: dict[str, str] = {_normalize(key): value for key, value in Config().get("apps", {}).items()}
    alias: str | None = aliases.get(wanted)

    for query in ([alias] if alias else []) + [name]:
        app: _App | None = _search(query)
        if app is not None:
            return app

    # Apelido que aponta para um executável ou caminho fora do Menu Iniciar
    if alias and (os.path.exists(alias) or shutil.which(alias)):
        exe: str = PureWindowsPath(alias).name if alias.lower().endswith(".exe") else ""
        return _App(name=name, launch=alias, exe=exe)

    names: dict[str, str] = {_normalize(app.name): app.name for app in _start_menu.get()}
    similar: list[str] = [names[key] for key in difflib.get_close_matches(wanted, list(names), n=3, cutoff=0.5)]
    hint: str = f" Parecidos: {', '.join(similar)}." if similar else ""
    raise ValueError(f"Não encontrei nenhum aplicativo chamado {name!r} no Menu Iniciar.{hint}")


def _search(query: str) -> _App | None:
    """Procura o aplicativo na lista do Menu Iniciar, relendo a lista se ela estiver velha."""
    app: _App | None = _match(query, _start_menu.get())
    if app is None and time.monotonic() - _start_menu.loaded_at > REFRESH_AFTER_S:
        app = _match(query, _start_menu.get(refresh=True))
    return app


def _match(query: str, apps: list[_App]) -> _App | None:
    """Escolhe o app cujo nome contém todas as palavras pedidas e menos palavras sobrando."""
    wanted: list[str] = _normalize(query).split()
    best: list[_App] = []
    best_extra: int = 0
    for app in apps:
        words: list[str] = _normalize(app.name).split()
        if not all(word in words for word in wanted):
            continue
        extra: int = len(words) - len(wanted)  # "chrome" prefere "Google Chrome" a "Chrome Remote Desktop"
        if not best or extra < best_extra:
            best = [app]
            best_extra = extra
        elif extra == best_extra:
            best.append(app)
    if len(best) > 1:
        options: str = ", ".join(app.name for app in best[:5])
        raise ValueError(f"Há mais de um aplicativo com esse nome: {options}. Pergunte ao usuário qual deles.")
    return best[0] if best else None


def _load_start_apps() -> list[_App]:
    """Pergunta ao Windows (PowerShell) quais aplicativos estão no Menu Iniciar."""
    try:
        result: subprocess.CompletedProcess[bytes] = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", START_APPS_SCRIPT],
            capture_output=True, timeout=30, creationflags=subprocess.CREATE_NO_WINDOW)
        data: dict[str, Any] = json.loads(result.stdout.decode("utf-8-sig"))
    except (OSError, subprocess.TimeoutExpired, ValueError) as e:
        raise ValueError("Não consegui ver os aplicativos instalados no Windows.") from e

    links: dict[str, str] = data.get("links") or {}
    apps: dict[str, _App] = {}
    for entry in data.get("apps") or []:
        display: str = entry["Name"]
        if display not in apps:  # o mesmo nome duas vezes: fica o primeiro
            apps[display] = _make_app(display, entry["AppID"], links.get(display, ""))
    return list(apps.values())


def _make_app(display: str, app_id: str, link_target: str) -> _App:
    """Monta o _App a partir do AppID do Menu Iniciar e do alvo do atalho, se houver."""
    launch: str = "shell:AppsFolder\\" + app_id
    if "!" in app_id:  # app da Microsoft Store: "Família_do_pacote!App"
        return _App(name=display, launch=launch, package=app_id.split("!")[0])
    exe: str = ""
    if app_id == EXPLORER_APP_ID:
        exe = "explorer.exe"
    elif link_target.lower().endswith(".exe"):
        exe = PureWindowsPath(link_target).name
    elif app_id.lower().endswith(".exe"):
        exe = PureWindowsPath(app_id).name
    return _App(name=display, launch=launch, exe=exe)


def _processes(app: _App) -> list[psutil.Process]:
    """Lista os processos do aplicativo, sem contar o próprio Bob."""
    # O Python do venv é um lançador que abre o Python de verdade como filho: os dois são o Bob
    me: psutil.Process = psutil.Process()
    mine: set[int] = {me.pid, *(proc.pid for proc in me.parents() if proc.name().lower().startswith("python"))}
    found: list[psutil.Process] = []
    for proc in psutil.process_iter(["name", "exe"]):
        if proc.pid not in mine and _belongs(app, proc.info["name"] or "", proc.info["exe"] or ""):
            found.append(proc)
    return found


def _belongs(app: _App, process_name: str, process_exe: str) -> bool:
    """Diz se um processo (nome e caminho do executável) é do aplicativo."""
    if app.exe:
        return process_name.lower() == app.exe.lower()
    if app.package:
        # Apps da Store rodam de WindowsApps\<nome>_<versão>_<arquitetura>__<publicador>\...
        parts: list[str] = process_exe.lower().split("\\windowsapps\\", 1)
        if len(parts) < 2:
            return False
        folder: str = parts[1].split("\\", 1)[0]
        package_name: str = app.package.lower().split("_")[0]
        publisher: str = app.package.lower().rsplit("_", 1)[-1]
        return folder.startswith(package_name + "_") and folder.endswith("__" + publisher)
    # Sem executável conhecido: compara o nome do processo com o do app ("Spotify" e Spotify.exe)
    return _normalize(PureWindowsPath(process_name).stem).replace(" ", "") == _normalize(app.name).replace(" ", "")


def _preload() -> None:
    """Lê a lista do Menu Iniciar sem deixar um erro derrubar a thread."""
    try:
        _start_menu.get()
    except ValueError as e:
        print(f"[application] {e}")


def _normalize(text: str) -> str:
    """Deixa o nome em minúsculas, sem acentos e só com letras, números e espaços simples."""
    plain: str = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", plain.lower()).split())


# Lê o Menu Iniciar já na abertura, em segundo plano, para a primeira pergunta não esperar
threading.Thread(target=_preload, daemon=True).start()
