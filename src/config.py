from pathlib import Path
import sys
import json

if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys.executable).resolve().parent
else:
    BASE_DIR = Path(__file__).resolve().parent.parent

CONFIG_FILE = BASE_DIR / "config.json"
ASSETS_DIR = BASE_DIR / "assets"

# Só tipos serializáveis em JSON (str, int, bool...). Caminhos ficam como texto relativo.
DEFAULTS = {
    "assistant_name": "Pingo",                       # nome do assistente
    "assistant_image": "assets/assistant.png",       # imagem estática (fallback)
    "character_folder": "assets/character",          # animações: <estado>.webp
    "size": 200,
    "margin": 20,
    "dialog_duration": 3000,
    "max_dialogs": 4,
}


class Config:
    def __init__(self, config_file=CONFIG_FILE):
        self.config_file = Path(config_file)
        self.config_data = self.load_config()

    def load_config(self):
        data = dict(DEFAULTS)  # cópia, para não alterar o DEFAULTS original
        if self.config_file.exists():
            try:
                with open(self.config_file, "r", encoding="utf-8") as f:
                    data.update(json.load(f))
            except (json.JSONDecodeError, OSError) as e:
                print(f"[config] Erro lendo {self.config_file}: {e}. Usando padrões.")
        return data

    def save_config(self):
        with open(self.config_file, "w", encoding="utf-8") as f:
            json.dump(self.config_data, f, indent=4, ensure_ascii=False)

    def get(self, key, default=None):
        return self.config_data.get(key, default)

    def set(self, key, value):
        self.config_data[key] = value
        self.save_config()

    def path(self, key):
        """Resolve um caminho salvo na config relativo à raiz do projeto."""
        value = self.get(key)
        if not value:
            return None
        p = Path(value)
        return p if p.is_absolute() else BASE_DIR / p
