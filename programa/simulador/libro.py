"""Ejecución contra el libro de órdenes, nivel a nivel, igual que una orden real.

Libro de órdenes: la lista de gente que quiere vender (asks, del más barato al más caro)
y de gente que quiere comprar (bids, del que más paga al que menos).
"""
from __future__ import annotations
from dataclasses import dataclass, field
from decimal import Decimal

from .dinero import CERO, UNO, cent_abajo, cent_arriba, recortar


@dataclass
class Ejecucion:
    """Resultado de cruzar una orden con el libro."""
    cantidad: Decimal = CERO          # criptomoneda comprada o vendida
    bruto: Decimal = CERO             # suma de precio x cantidad, antes de comisión
    comision: Decimal = CERO          # en euros
    total: Decimal = CERO             # euros que salen (compra) o entran (venta), en céntimos
    niveles: list = field(default_factory=list)   # [(precio, cantidad), ...]
    completa: bool = False            # ¿se ha podido ejecutar todo lo pedido?

    @property
    def precio_medio(self) -> Decimal:
        return self.bruto / self.cantidad if self.cantidad else CERO

    @property
    def mejor_precio(self) -> Decimal:
        return self.niveles[0][0] if self.niveles else CERO


def comprar(asks, presupuesto: Decimal, tasa: Decimal, decimales: int, limite: Decimal | None = None) -> Ejecucion:
    """Gasta como mucho `presupuesto` euros, comisión incluida, empezando por el vendedor más barato."""
    e = Ejecucion()
    if presupuesto <= 0:
        return e
    minimo = Decimal(1).scaleb(-decimales)
    queda = presupuesto / (UNO + tasa)      # lo que queda para moneda, ya descontada la comisión
    for precio, disponible in asks:
        if limite is not None and precio > limite:
            break
        cabe = recortar(queda / precio, decimales)
        if cabe < minimo:
            e.completa = True
            break
        toma = min(cabe, disponible)
        e.niveles.append((precio, toma))
        e.cantidad += toma
        e.bruto += precio * toma
        queda -= precio * toma
        if toma == cabe:
            e.completa = True
            break
    if e.cantidad:
        e.total = min(presupuesto, cent_arriba(e.bruto * (UNO + tasa)))
        e.comision = e.total - e.bruto
    return e


def vender(bids, cantidad: Decimal, tasa: Decimal, limite: Decimal | None = None) -> Ejecucion:
    """Vende `cantidad` empezando por quien más paga."""
    e = Ejecucion()
    queda = cantidad
    for precio, disponible in bids:
        if queda <= 0:
            break
        if limite is not None and precio < limite:
            break
        toma = min(queda, disponible)
        e.niveles.append((precio, toma))
        e.cantidad += toma
        e.bruto += precio * toma
        queda -= toma
    e.completa = cantidad > 0 and queda <= 0
    if e.cantidad:
        e.total = cent_abajo(e.bruto * (UNO - tasa))
        e.comision = e.bruto - e.total
    return e


def compra_limitada(cantidad: Decimal, precio: Decimal, tasa: Decimal, reservado: Decimal) -> Ejecucion:
    """Una orden que estaba esperando se ejecuta entera a su propio precio."""
    e = Ejecucion(cantidad=cantidad, bruto=cantidad * precio, niveles=[(precio, cantidad)], completa=True)
    e.total = min(reservado, cent_arriba(e.bruto * (UNO + tasa)))
    e.comision = e.total - e.bruto
    return e


def venta_limitada(cantidad: Decimal, precio: Decimal, tasa: Decimal) -> Ejecucion:
    e = Ejecucion(cantidad=cantidad, bruto=cantidad * precio, niveles=[(precio, cantidad)], completa=True)
    e.total = cent_abajo(e.bruto * (UNO - tasa))
    e.comision = e.bruto - e.total
    return e
