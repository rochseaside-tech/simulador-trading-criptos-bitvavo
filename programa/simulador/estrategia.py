"""La regla del bot. La misma función decide en directo y en la prueba histórica.

Es una regla de EJEMPLO, sin demostrar. No hay ninguna garantía de que gane dinero.
"""
from __future__ import annotations
import json
from dataclasses import asdict, dataclass
from decimal import Decimal

from .dinero import CERO, D, UNO, cent_abajo, texto

H1 = 3600 * 1000              # una vela de 1 hora, en milisegundos
H4 = 4 * H1                   # una vela de 4 horas


@dataclass(frozen=True)
class Regla:
    corta: int = 20                    # media rápida, en velas
    larga: int = 50                    # media lenta, en velas
    caida: Decimal = D("0.05")         # vende si baja esto desde la compra
    riesgo: Decimal = D("0.02")        # lo máximo que acepta perder por operación
    pausa: Decimal = D("0.15")         # el freno: si la cartera cae esto desde su máximo, vende todo
    vuelve: bool = True                # tras el freno espera él solo la siguiente señal; si no, se queda parado hasta que lo reanudes

    def __post_init__(self):
        if not (2 <= self.corta < self.larga <= 200):
            raise ValueError("La media rápida debe tener menos velas que la lenta, y las dos entre 2 y 200.")
        if not (D("0.005") <= self.caida <= D("0.5")):
            raise ValueError("La caída que hace vender debe estar entre el 0,5 % y el 50 %.")
        if not (D("0.001") <= self.riesgo <= D("0.02")):
            raise ValueError("El riesgo por operación no puede pasar del 2 %.")
        if not (D("0.01") <= self.pausa <= D("0.5")):
            raise ValueError("La caída que hace saltar el freno debe estar entre el 1 % y el 50 %.")

    def a_json(self) -> str:
        return json.dumps({k: (texto(v) if isinstance(v, Decimal) else v) for k, v in asdict(self).items()})

    @staticmethod
    def de_json(s: str) -> "Regla":
        d = json.loads(s)
        # las reglas de antes no decían si volvía: aquellas se quedaban paradas
        return Regla(int(d["corta"]), int(d["larga"]), D(d["caida"]), D(d["riesgo"]), D(d["pausa"]), bool(d.get("vuelve", False)))


def medias(cierres: list, n: int) -> list:
    """Media de los últimos n cierres en cada punto (None mientras no haya suficientes)."""
    salida, suma = [], CERO
    for i, c in enumerate(cierres):
        suma += c
        if i >= n:
            suma -= cierres[i - n]
        salida.append(suma / n if i >= n - 1 else None)
    return salida


def cruces(cierres: list, regla: Regla) -> dict:
    """Devuelve {posición: 'arriba' | 'abajo'} con cada cruce de la media corta sobre la larga."""
    corta, larga = medias(cierres, regla.corta), medias(cierres, regla.larga)
    salida, lado = {}, 0
    for i, (c, l) in enumerate(zip(corta, larga)):
        if l is None or c == l:
            continue
        ahora = 1 if c > l else -1
        if lado and ahora != lado:
            salida[i] = "arriba" if ahora > 0 else "abajo"
        lado = ahora
    return salida


def perdida_si_salta(regla: Regla, tasa: Decimal) -> Decimal:
    """Parte de lo invertido que se pierde si salta la venta de emergencia, comisiones incluidas."""
    return UNO - (UNO - regla.caida) * (UNO - tasa) / (UNO + tasa)


def importe_de_compra(valor_cartera: Decimal, euros_libres: Decimal, regla: Regla, tasa: Decimal) -> Decimal:
    """Cuánto comprar para que, si salta la salida de emergencia, se pierda como mucho el riesgo permitido."""
    maximo = regla.riesgo * valor_cartera / perdida_si_salta(regla, tasa)
    return cent_abajo(max(CERO, min(maximo, euros_libres)))
