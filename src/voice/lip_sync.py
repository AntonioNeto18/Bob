class MouthFollower:
    """Transforma o volume da voz (0 a 1) em abertura da boca (0 a 1).

    A escala se adapta à voz (cada voz e cada frase têm um volume), a boca fecha nas
    pausas entre palavras, abre na hora em cada sílaba e fecha aos poucos para não tremer.
    Use um por fala.
    """

    SILENCE = 0.008      # volume abaixo disso = boca fechada
    FALL = 0.45          # quanto da abertura anterior sobra a cada trecho (~43 ms) ao fechar
    PEAK_DECAY = 0.995   # o pico de referência baixa devagar se a voz ficar mais baixa
    FULL_OPEN = 0.6      # fração do pico que já abre a boca toda

    def __init__(self, typical_peak=0.12):
        self._peak = typical_peak
        self.openness = 0.0

    def update(self, level):
        self._peak = max(level, self._peak * self.PEAK_DECAY)
        target = 0.0
        if level > self.SILENCE:
            target = min(1.0, level / (self._peak * self.FULL_OPEN))
        if target > self.openness:
            self.openness = target
        else:
            self.openness = self.openness * self.FALL + target * (1 - self.FALL)
        return self.openness
