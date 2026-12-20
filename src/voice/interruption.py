"""Decide o que fazer com o que o microfone ouviu enquanto o Pingo fala.

Sem cancelamento de eco de verdade, o microfone também capta a voz do próprio
Pingo (principalmente com caixas de som). Para não se interromper sozinho,
comparamos o que foi ouvido com o que ele está falando: se for parecido, é eco.
"""
import re
import unicodedata

# Frases que só mandam ele calar (não viram pergunta)
STOP_COMMANDS = {
    "para", "pare", "parar", "para de falar", "chega", "silencio", "fica quieto",
    "cala a boca", "cala boca", "espera", "stop", "ok obrigado", "obrigado",
}

# Fração das palavras ouvidas que também estão na fala do Pingo.
# Medido com transcrições reais: o eco fica entre 0,8 e 1,0; perguntas que reaproveitam
# algumas palavras da resposta ("quantos dias faltam pro natal?") ficam perto de 0,6.
ECHO_THRESHOLD = 0.75


def normalize(text):
    """'Pingo, Que HORAS são?' -> 'pingo que horas sao'"""
    text = unicodedata.normalize("NFD", text.lower())
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")  # tira acentos
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", text).split())


def looks_like_echo(heard, spoken, threshold=ECHO_THRESHOLD):
    """True se `heard` parece ser o microfone captando a própria fala `spoken`.

    Números são ignorados: o reconhecedor os reescreve ("14:05" vira "2:05 da tarde").
    Limite: se você repetir quase palavra por palavra o que o Pingo disse, também
    parece eco. Com fones de ouvido não há eco, e o filtro pode ser desligado.
    """
    heard_words = _words(heard)
    spoken_words = set(_words(spoken))
    if not heard_words or not spoken_words:
        return False
    matches = sum(word in spoken_words for word in heard_words)
    return matches / len(heard_words) >= threshold


def _words(text):
    return [w for w in normalize(text).split() if not w.isdigit()]


def is_stop_command(heard, assistant_name="Pingo"):
    """'Pingo, para!' / 'chega' / 'silêncio' -> True"""
    words = normalize(heard).split()
    name = normalize(assistant_name)
    while words and words[0] == name:  # aceita "Pingo, para" e "para"
        words.pop(0)
    return " ".join(words) in STOP_COMMANDS
