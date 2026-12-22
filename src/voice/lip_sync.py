class MouthFollower:
    """Transforma o volume da voz (0 a 1) em abertura da boca (0 a 1). Use um por fala.

    A escala se adapta à voz, a boca fecha nas pausas entre palavras, abre na hora
    em cada sílaba e fecha aos poucos para não tremer.
    """

    SILENCE: float = 0.008      # volume abaixo disso = boca fechada
    FALL: float = 0.45          # quanto da abertura anterior sobra a cada trecho (~43 ms) ao fechar
    PEAK_DECAY: float = 0.995   # o pico de referência baixa devagar se a voz ficar mais baixa
    FULL_OPEN: float = 0.6      # fração do pico que já abre a boca toda

    def __init__(self, typical_peak: float = 0.12) -> None:
        """Começa com a boca fechada e um pico de volume típico de referência."""
        self._peak: float = typical_peak
        self.openness: float = 0.0

    def update(self, level: float) -> float:
        """Recebe o volume do trecho atual e devolve a nova abertura da boca."""
        self._peak = max(level, self._peak * self.PEAK_DECAY)
        target: float = 0.0
        if level > self.SILENCE:
            target = min(1.0, level / (self._peak * self.FULL_OPEN))
        if target > self.openness:
            self.openness = target
        else:
            self.openness = self.openness * self.FALL + target * (1 - self.FALL)
        return self.openness
