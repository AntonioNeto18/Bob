import re
import unicodedata

# Sem cancelamento de eco de verdade, o microfone também capta a voz do próprio Bob
# (principalmente com caixas de som). Para ele não se interromper sozinho, comparamos
# o que foi ouvido com o que ele está falando: se for parecido, é eco.

# Frases que só mandam ele calar (não viram pergunta)
STOP_COMMANDS: set[str] = {
    "para", "pare", "parar", "para de falar", "chega", "silencio", "fica quieto",
    "cala a boca", "cala boca", "espera", "stop", "ok obrigado", "obrigado",
}

# Fração das palavras ouvidas que também estão na fala do Bob.
# Medido com transcrições reais: o eco fica entre 0,8 e 1,0; perguntas que reaproveitam
# algumas palavras da resposta ("quantos dias faltam pro natal?") ficam perto de 0,6.
ECHO_THRESHOLD: float = 0.75


def normalize(text: str) -> str:
    """Deixa o texto em minúsculas, sem acentos e só com letras, números e espaços."""
    text = unicodedata.normalize("NFD", text.lower())
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")  # tira acentos
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", text).split())


def looks_like_echo(heard: str, spoken: str, threshold: float = ECHO_THRESHOLD) -> bool:
    """Diz se o que o microfone ouviu parece ser a própria fala do Bob."""
    # Limite: repetir quase palavra por palavra o que o Bob disse também parece eco.
    heard_words: list[str] = _words(heard)
    spoken_words: set[str] = set(_words(spoken))
    if not heard_words or not spoken_words:
        return False
    matches: int = sum(word in spoken_words for word in heard_words)
    return matches / len(heard_words) >= threshold


def _words(text: str) -> list[str]:
    """Separa as palavras do texto, ignorando números (o reconhecedor os reescreve)."""
    return [w for w in normalize(text).split() if not w.isdigit()]


def strip_wake_word(heard: str, wake_words: list[str]) -> str | None:
    """Tira a palavra de ativação do começo da frase, ou devolve None se a frase não começa com uma."""
    # Devolve o resto já normalizado: "Ei, Bob! Abre o Spotify" -> "abre o spotify"; só "Bob" -> ""
    words: list[str] = normalize(heard).split()
    wakes: list[list[str]] = sorted((normalize(wake).split() for wake in wake_words), key=len, reverse=True)
    for wake in wakes:  # a mais longa primeiro: "ei bob" ganha de "bob"
        if wake and words[:len(wake)] == wake:
            return " ".join(words[len(wake):])
    return None


def is_stop_command(heard: str, assistant_name: str = "Bob") -> bool:
    """Diz se a frase só manda o Bob calar, como "Bob, para!" ou "chega"."""
    words: list[str] = normalize(heard).split()
    name: str = normalize(assistant_name)
    while words and words[0] == name:  # aceita "Bob, para" e "para"
        words.pop(0)
    return " ".join(words) in STOP_COMMANDS
