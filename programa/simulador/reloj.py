"""La hora. Se corrige con la de Bitvavo por si el reloj del ordenador va mal."""
import statistics
import time
from collections import deque


class Reloj:
    def __init__(self):
        self._muestras = deque(maxlen=9)
        self.desfase = 0.0

    def local(self) -> float:
        return time.time()

    def ahora(self) -> float:
        return self.local() + self.desfase

    def ajustar(self, hora_servidor: float, hora_local: float) -> None:
        """hora_servidor viene de la cabecera Date, con precisión de un segundo."""
        self._muestras.append(hora_servidor + 0.5 - hora_local)
        d = statistics.median(self._muestras)
        self.desfase = d if abs(d) > 1.5 else 0.0
