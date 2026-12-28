import copy
import json
import sys
from pathlib import Path
from typing import Any

if getattr(sys, "frozen", False):
    BASE_DIR: Path = Path(sys.executable).resolve().parent
else:
    BASE_DIR = Path(__file__).resolve().parent.parent

CONFIG_FILE: Path = BASE_DIR / "settings.json"
ASSETS_DIR: Path = BASE_DIR / "assets"

# Só tipos serializáveis em JSON (str, int, bool...). Caminhos ficam como texto relativo.
DEFAULTS: dict[str, Any] = {
    "assistant_name": "Bob",                       # nome do assistente
    "assistant_image": "assets/assistant.png",       # imagem estática (fallback)
    "character_folder": "assets/character",          # animações: <estado>.webp
    "size": 200,
    "margin": 20,
    "dialog_duration": 3000,
    "max_dialogs": 4,
    "sleep_after": 40,                                # segundos sem interação até ele dormir (0 = nunca)
    "model": "openai/gpt-oss-20b",                    # modelo do agente
    "groq_base_url": "https://api.groq.com/openai/v1",  # URL base da API do Groq (compatível com OpenAI)
    "instruction_file": "src/agent/instructions.md",  # instrução do agente
    "memory_file": "bob_memory.db",                 # histórico da conversa (SQLite)
    "memory_limit": 20,                               # quantas mensagens do histórico vão para o modelo
    "speech_language": "pt-BR",                       # idioma do reconhecimento de voz
    "stt_engine": "realtime",                         # escuta: "realtime" (Whisper no PC) ou "google" (manda o áudio)
    "stt_model": "small",                             # modelo do Whisper: tiny, base, small, medium, large-v3-turbo
    "microphone": "",                                 # nome do microfone ("" = o padrão do Windows)
    "stt_partial": True,                              # mostra no chat o que você está falando, antes de terminar
    "tts_engine": "kokoro",                           # fala: "kokoro" (voz no PC) ou "edge" (pela internet)
    "kokoro_voice": "pm_alex",                        # voz do Kokoro: pm_alex, pm_santa ou pf_dora
    "tts_voice": "pt-BR-AntonioNeural",               # voz do Edge (edge-tts --list-voices)
    "tts_rate": "+20%",                               # velocidade: "+20%" mais rápido, "-10%" mais devagar
    "tts_pitch": "+15Hz",                             # tom (só no Edge): "+10Hz" mais agudo, "-10Hz" mais grave
    "listen_enabled": False,                          # menu "Ouvir"
    "speak_enabled": False,                           # menu "Falar respostas"
    "echo_filter": True,                              # ignora a própria voz captada pelo microfone (desligue se usar fones)
    # palavras de ativação
    "wake_words": [
        "Bob", 
        "Ei Bob", 
        "Oi Bob", 
        "Ok Bob", 
        "Olá Bob", 
        "Fala Bob", 
        "E aí Bob"
    ],
    "weather_location": "",                          # cidade padrão do clima ("Recife"); vazio = descobre pelo IP
    # Apelidos de aplicativos: nome falado -> nome no Menu Iniciar (ou caminho de um .exe fora dele)
    "apps": {
        "calculadora": "Calculator",
        "bloco de notas": "Notepad",
        "explorador de arquivos": "File Explorer",
        "configurações": "Settings",
    },
}

# Posições das janelas, salvas sozinhas ao arrastar: não são preferências, então "Restaurar padrão" as mantém
WINDOW_STATE_KEYS: set[str] = {"position", "chat_position"}


class Config:
    """Configurações do app: os padrões de DEFAULTS sobrepostos pelo que está salvo no settings.json."""

    def __init__(self, config_file: Path | str = CONFIG_FILE) -> None:
        """Carrega a configuração do arquivo indicado."""
        self.config_file: Path = Path(config_file)
        self.config_data: dict[str, Any] = self.load_config()

    def load_config(self) -> dict[str, Any]:
        """Lê o settings.json por cima dos padrões, sem quebrar se o arquivo estiver corrompido."""
        data: dict[str, Any] = copy.deepcopy(DEFAULTS)  # cópia, para não alterar o DEFAULTS original
        if self.config_file.exists():
            try:
                with open(self.config_file, "r", encoding="utf-8") as f:
                    data.update(json.load(f))
            except (json.JSONDecodeError, OSError) as e:
                print(f"[config] Erro lendo {self.config_file}: {e}. Usando padrões.")
        return data

    def save_config(self) -> None:
        """Grava todas as configurações no settings.json."""
        with open(self.config_file, "w", encoding="utf-8") as f:
            json.dump(self.config_data, f, indent=4, ensure_ascii=False)

    def get(self, key: str, default: Any = None) -> Any:
        """Devolve o valor de uma configuração."""
        return self.config_data.get(key, default)

    def set(self, key: str, value: Any) -> None:
        """Muda uma configuração e já salva no disco."""
        self.config_data[key] = value
        self.save_config()

    def update(self, values: dict[str, Any]) -> None:
        """Muda várias configurações de uma vez e salva uma vez só."""
        self.config_data.update(copy.deepcopy(values))
        self.save_config()

    def restore_defaults(self) -> None:
        """Volta todas as preferências aos padrões, mantendo a posição das janelas."""
        kept: dict[str, Any] = {key: value for key, value in self.config_data.items() if key in WINDOW_STATE_KEYS}
        self.config_data = copy.deepcopy(DEFAULTS)
        self.config_data.update(kept)
        self.save_config()

    def unset(self, key: str) -> None:
        """Apaga a chave salva, voltando ao padrão se houver."""
        self.config_data.pop(key, None)
        if key in DEFAULTS:
            self.config_data[key] = copy.deepcopy(DEFAULTS[key])
        self.save_config()

    def path(self, key: str) -> Path | None:
        """Resolve um caminho salvo na config a partir da raiz do projeto."""
        value: str | None = self.get(key)
        if not value:
            return None
        p: Path = Path(value)
        return p if p.is_absolute() else BASE_DIR / p
