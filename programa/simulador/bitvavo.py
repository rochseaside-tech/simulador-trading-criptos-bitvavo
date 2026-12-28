"""Lectura de datos públicos de Bitvavo.

LÍMITES, A PROPÓSITO:
  - Solo existe la función `_leer`, que hace consultas GET.
  - Solo a https://api.bitvavo.com/v2 y solo a las cuatro direcciones de PERMITIDAS.
  - No hay claves, ni inicio de sesión, ni forma de enviar órdenes.
"""
from __future__ import annotations
import json
import re
import ssl
import threading
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
from dataclasses import dataclass
from decimal import Decimal
from email.utils import parsedate_to_datetime
from pathlib import Path

from .dinero import D
from .reloj import Reloj

SERVIDOR = "https://api.bitvavo.com"
MERCADOS = ("BTC-EUR", "ETH-EUR")
PERMITIDAS = tuple(re.compile(p) for p in (
    r"/v2/markets",
    r"/v2/ticker/book",
    r"/v2/(BTC-EUR|ETH-EUR)/book",
    r"/v2/(BTC-EUR|ETH-EUR)/candles",
))

PUNTOS_POR_MINUTO = 300          # Bitvavo permite 1000; nos quedamos muy por debajo
RESERVA_MINIMA = 100             # si Bitvavo dice que quedan menos, esperamos al minuto siguiente
CASTIGO = 15 * 60                # al pasarse sin clave, Bitvavo bloquea la conexión 15 minutos
EDAD_MAXIMA = 60                 # segundos
ESPERA_RED = 10
TAMANO_MAXIMO = 5_000_000


class SinDatos(Exception):
    """No hay datos fiables. El texto se enseña tal cual en pantalla."""


class ConsultaProhibida(Exception):
    """Alguien ha intentado consultar algo fuera de la lista permitida."""


@dataclass(frozen=True)
class Libro:
    mercado: str
    bids: tuple          # ((precio, cantidad), ...) del que más paga al que menos
    asks: tuple          # ((precio, cantidad), ...) del más barato al más caro
    momento: float       # hora de la foto según Bitvavo, en segundos

    @property
    def compra(self) -> Decimal:
        """Precio al que podrías VENDER ahora."""
        return self.bids[0][0]

    @property
    def venta(self) -> Decimal:
        """Precio al que podrías COMPRAR ahora."""
        return self.asks[0][0]

    @property
    def medio(self) -> Decimal:
        return (self.compra + self.venta) / 2


@dataclass(frozen=True)
class Mercado:
    nombre: str
    estado: str
    min_moneda: Decimal
    min_euros: Decimal
    decimales: int
    paso: Decimal
    categoria: str


@dataclass(frozen=True)
class Vela:
    inicio: int          # milisegundos
    apertura: Decimal
    maximo: Decimal
    minimo: Decimal
    cierre: Decimal
    volumen: Decimal


class _SinRedirecciones(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def _abridor():
    ctx = ssl.create_default_context()
    propios = Path(__file__).resolve().parent.parent / "certificados" / "cacert.pem"
    if propios.exists():
        # Windows a veces no tiene todavía el certificado que hace falta
        ctx.load_verify_locations(cafile=str(propios))
    o = urllib.request.OpenerDirector()
    for h in (urllib.request.ProxyHandler(), urllib.request.HTTPSHandler(context=ctx), _SinRedirecciones(),
              urllib.request.HTTPDefaultErrorHandler(), urllib.request.HTTPErrorProcessor()):
        o.add_handler(h)
    return o


class Bitvavo:
    def __init__(self, reloj: Reloj | None = None):
        self.reloj = reloj or Reloj()
        self._abrir = _abridor()
        self._cerrojo = threading.Lock()
        self._gastos = deque()
        self.bloqueado_hasta = 0.0
        self.motivo_bloqueo = ""
        self.puntos_restantes = None

    # ---------- límite de puntos ----------

    def puntos_ultimo_minuto(self) -> int:
        ahora = self.reloj.local()
        while self._gastos and self._gastos[0] <= ahora - 60:
            self._gastos.popleft()
        return len(self._gastos)

    def _apuntar_consulta(self):
        with self._cerrojo:
            ahora = self.reloj.local()
            if ahora < self.bloqueado_hasta:
                raise SinDatos(self.motivo_bloqueo)
            if self.puntos_ultimo_minuto() >= PUNTOS_POR_MINUTO:
                raise SinDatos("Demasiadas consultas seguidas. Espero un poco para no molestar a Bitvavo.")
            self._gastos.append(ahora)       # las cuatro consultas permitidas cuestan 1 punto

    def _bloquear(self, segundos: float, motivo: str):
        self.bloqueado_hasta = max(self.bloqueado_hasta, self.reloj.local() + segundos)
        self.motivo_bloqueo = motivo

    # ---------- única salida a internet ----------

    def _leer(self, ruta: str, **parametros):
        if not any(p.fullmatch(ruta) for p in PERMITIDAS):
            raise ConsultaProhibida(ruta)
        self._apuntar_consulta()
        url = SERVIDOR + ruta + ("?" + urllib.parse.urlencode(parametros) if parametros else "")
        peticion = urllib.request.Request(url, method="GET", headers={
            "User-Agent": "simulador-local", "Accept": "application/json"})
        antes = self.reloj.local()
        try:
            with self._abrir.open(peticion, timeout=ESPERA_RED) as r:
                cuerpo = r.read(TAMANO_MAXIMO + 1)
                cabeceras = r.headers
        except urllib.error.HTTPError as e:
            if e.code == 429:
                self._bloquear(CASTIGO, "Bitvavo ha pedido que paremos de consultar un rato. Espero 15 minutos.")
                raise SinDatos(self.motivo_bloqueo) from e
            if e.code == 409:
                raise SinDatos("Bitvavo tiene este mercado cerrado ahora mismo.") from e
            raise SinDatos(f"Bitvavo ha respondido con un error ({e.code}).") from e
        except ssl.SSLError as e:
            raise SinDatos("No puedo comprobar que la conexión con Bitvavo sea segura.") from e
        except (urllib.error.URLError, OSError, TimeoutError) as e:
            if isinstance(getattr(e, "reason", None), ssl.SSLError):
                raise SinDatos("No puedo comprobar que la conexión con Bitvavo sea segura.") from e
            raise SinDatos("No consigo conectar con Bitvavo. Revisa tu conexión a internet.") from e
        despues = self.reloj.local()
        self._mirar_cabeceras(cabeceras, (antes + despues) / 2)
        if len(cuerpo) > TAMANO_MAXIMO:
            raise SinDatos("Bitvavo ha enviado una respuesta demasiado grande.")
        try:
            return json.loads(cuerpo, parse_float=Decimal)
        except ValueError as e:
            raise SinDatos("Bitvavo ha enviado una respuesta que no se entiende.") from e

    def _mirar_cabeceras(self, cabeceras, hora_local: float):
        try:
            self.reloj.ajustar(parsedate_to_datetime(cabeceras["Date"]).timestamp(), hora_local)
        except (TypeError, ValueError, KeyError):
            pass
        try:
            self.puntos_restantes = int(cabeceras["bitvavo-ratelimit-remaining"])
            if self.puntos_restantes < RESERVA_MINIMA:
                vuelve = int(cabeceras["bitvavo-ratelimit-resetat"]) / 1000 - self.reloj.ahora()
                self._bloquear(min(max(vuelve, 1), 60) + 1, "Casi agotamos las consultas de este minuto. Espero al siguiente.")
        except (TypeError, ValueError, KeyError):
            pass

    # ---------- las consultas ----------

    def mercado(self, mercado: str) -> Mercado:
        d = self._leer("/v2/markets", market=mercado)
        if isinstance(d, list):
            d = next((x for x in d if x.get("market") == mercado), None)
        try:
            return Mercado(d["market"], d["status"], D(d["minOrderInBaseAsset"]), D(d["minOrderInQuoteAsset"]),
                           int(d["quantityDecimals"]), D(d["tickSize"]), str(d.get("feeCategory", "")))
        except (TypeError, KeyError, ValueError) as e:
            raise SinDatos("Bitvavo ha enviado las reglas del mercado incompletas.") from e

    def libro(self, mercado: str, niveles: int = 100) -> Libro:
        d = self._leer(f"/v2/{mercado}/book", depth=niveles)
        try:
            bids = tuple((D(p), D(c)) for p, c in d["bids"])
            asks = tuple((D(p), D(c)) for p, c in d["asks"])
            momento = int(d["timestamp"]) / 1e9
        except (TypeError, KeyError, ValueError) as e:
            raise SinDatos("Bitvavo ha enviado un libro de órdenes incompleto.") from e
        comprobar_libro(bids, asks)
        return Libro(mercado, bids, asks, momento)

    def velas(self, mercado: str, intervalo: str, limite: int = 200, desde: int | None = None,
              hasta: int | None = None) -> list[Vela]:
        """Velas de la más antigua a la más reciente. La última puede estar sin cerrar."""
        p = {"interval": intervalo, "limit": limite}
        if desde is not None:
            p["start"] = desde
        if hasta is not None:
            p["end"] = hasta
        d = self._leer(f"/v2/{mercado}/candles", **p)
        try:
            velas = [Vela(int(v[0]), D(v[1]), D(v[2]), D(v[3]), D(v[4]), D(v[5])) for v in d]
        except (TypeError, IndexError, ValueError) as e:
            raise SinDatos("Bitvavo ha enviado un histórico incompleto.") from e
        if any(min(v.apertura, v.maximo, v.minimo, v.cierre) <= 0 for v in velas):
            raise SinDatos("Bitvavo ha enviado un histórico con precios imposibles.")
        return sorted(velas, key=lambda v: v.inicio)


def comprobar_libro(bids, asks):
    """Un libro vacío, desordenado o cruzado no es fiable."""
    if not bids or not asks:
        raise SinDatos("El libro de órdenes está vacío.")
    if any(p <= 0 or c <= 0 for p, c in bids) or any(p <= 0 or c <= 0 for p, c in asks):
        raise SinDatos("El libro de órdenes trae precios imposibles.")
    if any(a[0] < b[0] for a, b in zip(bids, bids[1:])) or any(a[0] > b[0] for a, b in zip(asks, asks[1:])):
        raise SinDatos("El libro de órdenes ha llegado desordenado.")
    if bids[0][0] >= asks[0][0]:
        raise SinDatos("El libro de órdenes ha llegado con los precios cruzados.")
