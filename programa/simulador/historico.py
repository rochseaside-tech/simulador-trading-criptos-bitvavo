"""Prueba de la regla del bot con precios reales del pasado.

Cómo se hace, para que no salga más bonita de la cuenta:
  - Decide con la vela ya cerrada y compra o vende al precio de apertura de la SIGUIENTE.
  - Paga la comisión de Bitvavo en cada compra y en cada venta.
  - No existe un libro de órdenes histórico, así que añade un pequeño coste fijo (DESLIZAMIENTO).
  - Si dentro de una vela el precio baja hasta la salida de emergencia, se da por hecho que vendió,
    y si la vela ya abrió por debajo, vende a ese precio peor.
  - El 30 % más reciente se prueba aparte, como una cuenta nueva. La regla no se ajusta para mejorar.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from decimal import Decimal

from .dinero import CERO, D, UNO, cent, cent_abajo, cent_arriba, recortar, texto
from .estrategia import H4, Regla, cruces, importe_de_compra

DESLIZAMIENTO = D("0.0005")            # 0,05 % en contra en cada compra y venta
PARTE_RECIENTE = D("0.30")
DECIMALES = 8


@dataclass
class Tramo:
    desde: int
    hasta: int
    final: Decimal = CERO
    comisiones: Decimal = CERO
    operaciones: int = 0
    ganadas: int = 0
    perdidas: int = 0
    emergencias: int = 0
    peor_caida: Decimal = CERO
    pausado: int | None = None         # cuándo se paró por primera vez
    pausas: int = 0
    curva: list = field(default_factory=list)          # [(momento, valor)]
    quieto_final: Decimal = CERO
    quieto_peor_caida: Decimal = CERO
    quieto_comision: Decimal = CERO
    quieto_curva: list = field(default_factory=list)


def _comprar(euros, precio, tasa):
    cantidad = recortar(euros / (UNO + tasa) / precio, DECIMALES)
    bruto = cantidad * precio
    total = min(euros, cent_arriba(bruto * (UNO + tasa)))
    return cantidad, total, total - bruto


def _vender(cantidad, precio, tasa):
    bruto = cantidad * precio
    total = cent_abajo(bruto * (UNO - tasa))
    return total, bruto - total


def probar(velas: list, inicio: int, fin: int, regla: Regla, tasa: Decimal, inicial: Decimal,
           reanudar: bool = False) -> Tramo:
    """Simula de la vela `inicio` a la `fin` (sin incluir). Las medias usan también las velas anteriores.

    Cuando la cartera cae lo bastante para el freno, el bot vende. Con `reanudar`, el máximo vuelve a contar desde ahí
    y sigue con la próxima señal; si no, se queda parado para siempre.
    """
    t = Tramo(velas[inicio].inicio, velas[fin - 1].inicio + H4)
    senales = cruces([v.cierre for v in velas[:fin]], regla)
    euros, moneda, coste, salida = inicial, CERO, CERO, CERO
    maximo = inicial
    maximo_total = inicial                              # para la peor caída; no se reinicia nunca
    parado = False
    orden = None                                        # lo decidido al cierre de la vela anterior

    # Comprar y no tocar, con las mismas comisiones
    q_moneda, q_pagado, t.quieto_comision = _comprar(inicial, velas[inicio].apertura * (UNO + DESLIZAMIENTO), tasa)
    q_euros, q_maximo = inicial - q_pagado, inicial

    def cerrar(precio, emergencia=False):
        nonlocal euros, moneda, coste
        entra, comision = _vender(moneda, precio * (UNO - DESLIZAMIENTO), tasa)
        euros += entra
        t.comisiones += comision
        t.operaciones += 1
        t.emergencias += emergencia
        if entra > coste:
            t.ganadas += 1
        else:
            t.perdidas += 1
        moneda, coste = CERO, CERO

    paso = max(1, (fin - inicio) // 240)
    for i in range(inicio, fin):
        v = velas[i]
        if orden == "arriba" and not moneda and not parado:
            importe = importe_de_compra(euros, euros, regla, tasa)
            precio = v.apertura * (UNO + DESLIZAMIENTO)
            moneda, coste, comision = _comprar(importe, precio, tasa)
            euros -= coste
            t.comisiones += comision
            t.operaciones += 1
            salida = precio * (UNO - regla.caida)
        elif orden == "abajo" and moneda:
            cerrar(v.apertura)
        orden = None
        if moneda and v.minimo <= salida:
            cerrar(min(v.apertura, salida), emergencia=True)

        valor = euros + (_vender(moneda, v.cierre, tasa)[0] if moneda else CERO)
        maximo = max(maximo, valor)
        maximo_total = max(maximo_total, valor)
        t.peor_caida = max(t.peor_caida, (maximo_total - valor) / maximo_total)
        if not parado and (maximo - valor) / maximo >= regla.pausa:
            t.pausas += 1
            t.pausado = t.pausado or v.inicio + H4
            if moneda:
                cerrar(v.cierre)
                valor = euros
            if reanudar:
                maximo = valor
            else:
                parado = True
        orden = senales.get(i)

        quieto = q_euros + _vender(q_moneda, v.cierre, tasa)[0]
        q_maximo = max(q_maximo, quieto)
        t.quieto_peor_caida = max(t.quieto_peor_caida, (q_maximo - quieto) / q_maximo)
        if (i - inicio) % paso == 0 or i == fin - 1:
            t.curva.append((v.inicio + H4, valor))
            t.quieto_curva.append((v.inicio + H4, quieto))
        t.final, t.quieto_final = valor, quieto
    return t


def prueba_completa(velas: list, regla: Regla, tasa: Decimal, inicial: Decimal = D("300")) -> dict:
    """Prueba el 70 % antiguo y, por separado, el 30 % más reciente. De cada uno, también qué habría pasado con el otro tipo de freno."""
    minimo = regla.larga + 200
    if len(velas) < minimo:
        raise ValueError(f"Hacen falta al menos {minimo} velas para una prueba con sentido.")
    corte = regla.larga + int((len(velas) - regla.larga) * (UNO - PARTE_RECIENTE))
    tramos = {"antiguo": (regla.larga, corte), "reciente": (corte, len(velas))}
    r = {"inicial": inicial, "regla": regla, "tasa": tasa, "deslizamiento": DESLIZAMIENTO, "velas": len(velas)}
    for nombre, (a, b) in tramos.items():
        r[nombre] = probar(velas, a, b, regla, tasa, inicial, reanudar=regla.vuelve)
        r[nombre + "_otro_freno"] = probar(velas, a, b, regla, tasa, inicial, reanudar=not regla.vuelve)
    return r
