"""El motor: mira los precios cada pocos segundos y hace trabajar a todas las carteras."""
from __future__ import annotations
import json
import threading
import time
import traceback
from dataclasses import replace
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from . import carteras as ct
from . import configuracion, historico
from . import libro as cruce
from .base_datos import aligerar, copia_diaria, guardar_ajuste, leer_ajuste, transaccion
from .bitvavo import EDAD_MAXIMA, MERCADOS, Libro, SinDatos, Vela
from .carteras import ErrorUsuario
from .dinero import CERO, D, UNO, al_paso, cent_abajo, euros, numero_es, porcentaje, precio_es, tasa_es, texto
from .estrategia import H1, H4, Regla, cruces, importe_de_compra, medias

BTC = "BTC-EUR"
INTERVALO = 10                  # segundos entre miradas al precio
HUECO = 120                     # si pasa más tiempo sin mirar, el ordenador estuvo apagado o dormido
HUECO_POR_RATOS = 45 * 60       # en GitHub se da una vuelta cada pocos minutos; más de esto ya es un retraso que hay que contar
CADA_VALORACION = 600           # guarda el valor de cada cartera cada 10 minutos
CADA_REGLAS = 60                # repasa mínimos, decimales y estado del mercado cada minuto
SEMANA = 7 * 24 * 3600
SEMANAS_PERIODICA = 12
IMPORTE_PERIODICA = D("25")
VELA = {"bot": H4, "rapido": H1}     # los dos bots siguen la misma regla; solo cambia cada cuánto deciden
HORAS_GUARDADAS = 250          # velas de 1 h que mira el bot rápido: unos diez días
MARGEN_VELA = 20                # segundos que esperamos tras cerrarse una vela


def fecha(momento: float, con_hora: bool = True) -> str:
    return datetime.fromtimestamp(momento).strftime("%d/%m/%Y %H:%M" if con_hora else "%d/%m/%Y")


def duracion(segundos: float) -> str:
    m = int(segundos // 60)
    d, h, m = m // 1440, m // 60 % 24, m % 60
    partes = [f"{d} d" if d else "", f"{h} h" if h else "", f"{m} min" if m and not d else ""]
    return " ".join(p for p in partes if p) or "menos de 1 min"


class Motor:
    """`por_ratos` es la forma de trabajar en GitHub: en vez de estar siempre encendido, da una vuelta cada pocos minutos."""

    def __init__(self, bd, fuente, ruta_config: Path, carpeta: Path, por_ratos: bool = False):
        self.bd = bd
        self.por_ratos = por_ratos
        self.hueco = HUECO_POR_RATOS if por_ratos else HUECO
        self.margen_visto = D("0.01") if por_ratos else D("0.005")     # lo que puede moverse el precio entre verlo y comprar
        self._entre: dict[str, list[Vela]] = {}
        self.fuente = fuente
        self.reloj = fuente.reloj
        self.ruta_config = ruta_config
        self.carpeta = carpeta
        self.cerrojo = threading.RLock()
        self.libros: dict[str, Libro] = {}
        self.mercados: dict = {}
        self.fallos: dict[str, str] = {}
        self.error_config: str | None = None
        self.config = configuracion.Configuracion()
        self._firma_config = None
        self._reglas_en: dict[str, float] = {}
        self._ultima_valoracion = 0.0
        self._intento_velas = 0.0
        self._horas: list[Vela] = []       # las del bot rápido no se guardan: se piden unas pocas cada hora
        self._intento_horas = 0.0
        self._valido_en: float | None = None
        self._cache_historico: tuple | None = None
        self._cache_grafico: dict = {}
        self._parar = threading.Event()
        self._hilo: threading.Thread | None = None
        lat = leer_ajuste(bd, "latido")
        self._latido = float(lat) if lat else None
        self._recargar_config()
        self._estrenar_freno()
        self._estrenar_bot_rapido()

    # ================= marcha y paro =================

    def arrancar(self):
        self._hilo = threading.Thread(target=self._bucle, name="motor", daemon=True)
        self._hilo.start()

    def parar(self):
        self._parar.set()
        if self._hilo and self._hilo is not threading.current_thread():
            self._hilo.join(timeout=25)
        with self.cerrojo:
            self._guardar_latido()

    def _bucle(self):
        while not self._parar.is_set():
            inicio = time.monotonic()
            try:
                self.paso()
            except Exception:                      # un fallo no puede dejar el simulador muerto en silencio
                self._registrar_error()
            self._parar.wait(max(1.0, INTERVALO - (time.monotonic() - inicio)))

    def _registrar_error(self):
        try:
            with open(self.carpeta / "errores.txt", "a", encoding="utf-8") as f:
                f.write(f"--- {datetime.now():%Y-%m-%d %H:%M:%S}\n{traceback.format_exc()}\n")
        except OSError:
            pass

    def paso(self):
        """Una vuelta completa. Primero se consulta internet; luego se opera, con todo bloqueado."""
        self._recargar_config()
        self._leer_precios()
        self._mirar_hueco()
        self._poner_velas_al_dia()
        self._poner_horas_al_dia()
        corte = self._corte_por_repasar()
        repaso = self._velas_del_corte(corte) if corte else None
        self._entre = self._velas_entre_vueltas() if self.por_ratos else {}
        with self.cerrojo:
            ahora = self.reloj.ahora()
            if self.empezado:
                self._anotar_corte_de_datos(ahora)
                if corte:
                    self._repasar_corte(corte, repaso)
                self._trabajar(ahora)
            self._guardar_latido()
        self._copia_de_seguridad()

    def _trabajar(self, ahora: float, forzar_valor: bool = False):
        hubo = self.bd.execute("SELECT COUNT(*) n FROM operaciones").fetchone()["n"]
        for m in MERCADOS:
            if self.motivo_sin_datos(m) is None:
                self._ordenes_en_espera(m, ahora)
        if self.motivo_sin_datos(BTC) is None:
            self._comprar_y_no_tocar(ahora)
            self._compra_periodica(ahora)
            for tipo in ct.BOTS:
                self._bot(tipo, ahora)
        self._avisar_planes(ahora)
        ahora_hay = self.bd.execute("SELECT COUNT(*) n FROM operaciones").fetchone()["n"]
        self._valorar(ahora, forzar_valor or ahora_hay != hubo)

    def _guardar_latido(self):
        self._latido = self.reloj.ahora()
        guardar_ajuste(self.bd, "latido", f"{self._latido:.0f}")

    def _copia_de_seguridad(self):
        with self.cerrojo:
            if not self.empezado:
                return
        dia = datetime.fromtimestamp(self.reloj.ahora()).strftime("%Y-%m-%d")
        if getattr(self, "_dia_copia", None) == dia:
            return
        with self.cerrojo:
            try:
                if not self.por_ratos:                 # en GitHub la hace en_github.py, sin los precios antiguos
                    copia_diaria(self.bd, self.carpeta / "copias", dia)
                aligerar(self.bd, self.reloj.ahora() - (3 if self.por_ratos else 30) * 86400)
            except OSError:
                self._registrar_error()
        self._dia_copia = dia

    # ================= configuración =================

    def _recargar_config(self):
        with self.cerrojo:
            self._recargar_config_ya()

    def _recargar_config_ya(self):
        try:
            firma = self.ruta_config.stat().st_mtime_ns if self.ruta_config.exists() else None
            if firma is not None and firma == self._firma_config:
                return
            nueva = configuracion.cargar(self.ruta_config)
            self._firma_config = self.ruta_config.stat().st_mtime_ns
        except configuracion.ErrorConfiguracion as e:
            self.error_config = str(e) + " Mientras tanto sigo con los valores de antes."
            self._firma_config = self.ruta_config.stat().st_mtime_ns
            return
        except OSError:
            self.error_config = "No puedo leer configuracion.txt. Sigo con los valores de antes."
            return
        self.config, self.error_config = nueva, None
        antes, son = leer_ajuste(self.bd, "comisiones"), f"{texto(nueva.comision_mercado)} {texto(nueva.comision_limitada)}"
        if antes == son:
            return
        guardar_ajuste(self.bd, "comisiones", son)
        if antes and self.empezado:
            self.avisar("info", "Comisiones cambiadas: "
                        f"{tasa_es(nueva.comision_mercado)} al momento y "
                        f"{tasa_es(nueva.comision_limitada)} a tu precio. "
                        "Lo que ya habías hecho conserva su comisión.")

    # ================= precios =================

    def _leer_precios(self):
        for m in MERCADOS:
            ahora = self.reloj.local()
            if m not in self.mercados or ahora - self._reglas_en.get(m, 0) > CADA_REGLAS:
                try:
                    self.mercados[m] = self.fuente.mercado(m)
                    self._reglas_en[m] = ahora
                except SinDatos as e:
                    self.fallos[m] = self._explicado(e)
            try:
                self.libros[m] = self.fuente.libro(m)
                self.fallos.pop(m, None)
            except SinDatos as e:
                self.fallos[m] = self._explicado(e)

    def _explicado(self, e: SinDatos) -> str:
        """En GitHub, la conexión que falla no es la de quien lo lee."""
        return str(e).replace(" Revisa tu conexión a internet.", "") if self.por_ratos else str(e)

    def edad(self, mercado: str) -> float | None:
        l = self.libros.get(mercado)
        return max(0.0, self.reloj.ahora() - l.momento) if l else None

    def motivo_sin_datos(self, mercado: str) -> str | None:
        """None si se puede operar. Si no, el motivo en lenguaje normal."""
        reglas, libro = self.mercados.get(mercado), self.libros.get(mercado)
        if reglas is None or libro is None:
            return self.fallos.get(mercado) or "Todavía estoy pidiendo los precios a Bitvavo."
        if reglas.estado != "trading":
            return f"Bitvavo tiene cerrado el mercado {mercado} ahora mismo."
        if self.reloj.ahora() - libro.momento < -EDAD_MAXIMA:
            return f"La hora de los precios no cuadra con la de {'GitHub' if self.por_ratos else 'tu ordenador'}."
        edad = self.edad(mercado)
        if edad > EDAD_MAXIMA:
            return f"El último precio tiene {duracion(edad)}. Con más de 60 segundos no opero. " + self.fallos.get(mercado, "")
        return None

    def libros_buenos(self) -> dict:
        return {m: self.libros[m] for m in MERCADOS if self.motivo_sin_datos(m) is None}

    def refrescar(self, mercado: str) -> Libro:
        """Pide un precio recién hecho, para una orden manual."""
        try:
            self.libros[mercado] = self.fuente.libro(mercado)
            self.fallos.pop(mercado, None)
        except SinDatos as e:
            self.fallos[mercado] = self._explicado(e)
            raise ErrorUsuario(f"{self.fallos[mercado]} No se ha hecho ninguna operación.") from e
        motivo = self.motivo_sin_datos(mercado)
        if motivo:
            raise ErrorUsuario(f"{motivo} No se ha hecho ninguna operación.")
        return self.libros[mercado]

    # ================= cortes: ordenador apagado o sin datos =================

    def _mirar_hueco(self):
        """Si ha pasado mucho desde la última vuelta, apunta cuánto tiempo no funcionó."""
        ahora = self.reloj.ahora()
        with self.cerrojo:
            if not self.empezado or self._latido is None or ahora - self._latido <= self.hueco:
                return
            desde = self._latido
            que = "GitHub ha estado sin revisar los precios" if self.por_ratos else "El simulador ha estado parado"
            with transaccion(self.bd):
                self.bd.execute("UPDATE cortes SET fin = MAX(inicio, ?) WHERE fin IS NULL", (int(desde),))
                self.bd.execute("INSERT INTO cortes (tipo, inicio, fin) VALUES ('apagado', ?, ?)", (int(desde), int(ahora)))
                self.bd.execute("UPDATE avisos SET visto = 1 WHERE texto LIKE ?", (que + " %",))   # basta con el último
                self.avisar("info", f"{que} {duracion(ahora - desde)}, desde el {fecha(desde)}. "
                                    "No he inventado ninguna operación de ese rato.")
            self._valido_en = None

    def _corte_por_repasar(self):
        """El corte terminado más antiguo que aún no se ha repasado, si ya hay conexión para hacerlo."""
        with self.cerrojo:
            if not self.empezado or any(self.motivo_sin_datos(m) for m in MERCADOS):
                return None
            return self.bd.execute("SELECT * FROM cortes WHERE repasado = 0 AND fin IS NOT NULL ORDER BY id LIMIT 1").fetchone()

    def _anotar_corte_de_datos(self, ahora: float):
        motivos = [m for m in (self.motivo_sin_datos(x) for x in MERCADOS) if m]
        abierto = self.bd.execute("SELECT * FROM cortes WHERE fin IS NULL").fetchone()
        if motivos and not abierto:
            desde = self._valido_en or ahora
            self.bd.execute("INSERT INTO cortes (tipo, inicio, detalle) VALUES ('sin_datos', ?, ?)", (int(desde), motivos[0]))
            self.avisar("alerta", f"Me he quedado sin precios fiables. {motivos[0].strip()} No se opera hasta que vuelvan.")
        elif not motivos:
            if abierto:
                self.bd.execute("UPDATE cortes SET fin = ? WHERE id = ?", (int(ahora), abierto["id"]))
                self.avisar("info", f"Vuelven los precios. Hemos estado {duracion(ahora - abierto['inicio'])} sin operar.")
            self._valido_en = ahora

    def _velas_del_corte(self, corte) -> dict | None:
        """Velas reales del rato apagado, para saber cuánto valía lo que ya tenías. No crea operaciones."""
        largo = corte["fin"] - corte["inicio"]
        if largo < 1800:
            return {}
        nombre, seg = ("15m", 900) if largo <= 86400 else ("1h", 3600) if largo <= 7 * 86400 else \
                      ("4h", 14400) if largo <= 60 * 86400 else ("1d", 86400)
        desde, hasta = -(-corte["inicio"] // seg) * seg, corte["fin"] // seg * seg
        if hasta <= desde:
            return {}
        try:
            return {"segundos": seg, **{m: self.fuente.velas(m, nombre, 1440, desde * 1000, hasta * 1000) for m in MERCADOS}}
        except SinDatos:
            return None

    def _repasar_corte(self, corte, repaso: dict | None):
        if repaso is None:                             # ha fallado la consulta: tres intentos y se deja
            self._intentos_repaso = getattr(self, "_intentos_repaso", 0) + 1
            if self._intentos_repaso < 3:
                return
        self._intentos_repaso = 0
        self.bd.execute("UPDATE cortes SET repasado = 1 WHERE id = ?", (corte["id"],))
        if not repaso:
            return
        seg, tasa = repaso["segundos"], self.config.comision_mercado
        with transaccion(self.bd):
            for c in ct.vivas(self.bd):
                if c["creada"] > corte["inicio"]:
                    continue
                eur, monedas = ct.saldos_en(self.bd, c["id"], corte["inicio"])
                cierres = {m: {v.inicio // 1000 + seg: v.cierre for v in repaso[m]} for m in MERCADOS}
                ultimo = {}
                for t in sorted(set().union(*cierres.values())):
                    for m in MERCADOS:
                        ultimo[m] = cierres[m].get(t, ultimo.get(m))
                    if any(ultimo.get(m) is None for m in monedas):
                        continue
                    v = eur + sum((cent_abajo(q * ultimo[m] * (UNO - tasa)) for m, q in monedas.items()), CERO)
                    ct.anotar_valor(self.bd, ct.una(self.bd, c["id"]), v, t, guardar=True, reconstruida=True)
            for o in self.bd.execute("SELECT * FROM ordenes WHERE estado = 'abierta' AND creada <= ?", (corte["inicio"],)).fetchall():
                self._avisar_orden_perdida(o, repaso[o["mercado"]], corte["tipo"])

    def _avisar_orden_perdida(self, o, velas: list, tipo: str):
        precio, libro = D(o["precio"]), self.libros.get(o["mercado"])
        if not velas or not libro:
            return
        if o["lado"] == "compra":
            llego, extremo, ahora_si = min(v.minimo for v in velas) < precio, min(v.minimo for v in velas), libro.venta <= precio
        else:
            llego, extremo, ahora_si = max(v.maximo for v in velas) > precio, max(v.maximo for v in velas), libro.compra >= precio
        if llego and not ahora_si:
            cuando = "el simulador estaba parado" if tipo == "apagado" else "no tenía precios"
            self.avisar("aviso", f"Mientras {cuando}, el precio llegó a {precio_es(extremo)}. En Bitvavo tu orden "
                                 f"de {o['lado']} a {precio_es(precio)} se habría hecho; aquí no, porque no invento operaciones pasadas. "
                                 "Sigue esperando.", o["cartera"])

    # ================= lo que pasó entre dos vueltas (solo por ratos) =================

    def _velas_entre_vueltas(self) -> dict:
        """Velas reales de 1 minuto desde la vuelta anterior, si hay algo que vigilar: una orden que espera, un plan o el bot dentro.

        No es inventar el pasado: dicen si el precio llegó de verdad a donde había que actuar. Si el hueco es más largo de lo
        normal, cuenta como tiempo parado y no se miran.
        """
        with self.cerrojo:
            if not self.empezado or self._latido is None or self.reloj.ahora() - self._latido > self.hueco:
                return {}
            desde = int(self._latido) // 60 * 60000
            vigilar = {o["mercado"] for o in self.planes_abiertos()}
            vigilar |= {o["mercado"] for o in self.bd.execute("SELECT mercado FROM ordenes WHERE estado = 'abierta'")}
            if any(c and ct.saldo(self.bd, c["id"], "BTC")[0] > 0 for c in (ct.viva(self.bd, t) for t in ct.BOTS)):
                vigilar.add(BTC)
        r = {}
        for m in sorted(vigilar):
            if self.motivo_sin_datos(m) is None:
                try:
                    r[m] = self.fuente.velas(m, "1m", 60, desde)
                except SinDatos:
                    pass                              # sin ellas se decide con el precio de ahora, como siempre
        return r

    def _desde(self, mercado: str, momento: float) -> list[Vela]:
        """De esas velas, las que empezaron después de `momento`: antes, la orden o la compra aún no existían."""
        primera = -(-int(momento) // 60) * 60000
        return [v for v in self._entre.get(mercado, []) if v.inicio >= primera]

    # ================= velas de 4 h para el bot =================

    def _poner_velas_al_dia(self):
        """Guarda solo velas CERRADAS. La primera vez descarga todo el histórico (unas 12 consultas); si se apaga, sigue otro día."""
        ahora = self.reloj.ahora()
        limite = int(ahora - MARGEN_VELA) * 1000 // H4 * H4         # aquí empieza la vela que aún está abierta
        with self.cerrojo:
            f = self.bd.execute("SELECT MIN(inicio) a, MAX(inicio) b FROM velas WHERE mercado = ?", (BTC,)).fetchone()
            completo = leer_ajuste(self.bd, "historico_completo") == "1"
        falta_nueva = f["b"] is None or f["b"] < limite - H4
        if (not falta_nueva and completo) or ahora - self._intento_velas < 45:
            return
        try:
            desde = f["b"] + H4 if f["b"] is not None else limite - 1440 * H4
            while falta_nueva and desde < limite and not self._parar.is_set():
                hasta = min(limite, desde + 1440 * H4)
                self._guardar_velas(self.fuente.velas(BTC, "4h", 1440, desde, hasta), limite)
                desde = hasta
            antigua = f["a"] if f["a"] is not None else limite - 1440 * H4
            while not completo and not self._parar.is_set():
                velas = self.fuente.velas(BTC, "4h", 1440, antigua - 1440 * H4, antigua)
                self._guardar_velas(velas, limite)
                antigua -= 1440 * H4
                if not velas:
                    completo = True
                    with self.cerrojo:
                        guardar_ajuste(self.bd, "historico_completo", "1")
        except SinDatos:
            pass
        self._intento_velas = ahora

    def _poner_horas_al_dia(self):
        """Las últimas velas de 1 h ya cerradas, para el bot rápido. Una consulta por hora."""
        ahora = self.reloj.ahora()
        limite = int(ahora - MARGEN_VELA) * 1000 // H1 * H1
        with self.cerrojo:
            hace_falta = ct.viva(self.bd, "rapido") is not None
        if not hace_falta or (self._horas and self._horas[-1].inicio >= limite - H1) or ahora - self._intento_horas < 45:
            return
        self._intento_horas = ahora
        try:
            velas = self.fuente.velas(BTC, "1h", HORAS_GUARDADAS, limite - HORAS_GUARDADAS * H1, limite)
        except SinDatos:
            return                                    # se queda con las que tenía y lo intenta otra vez enseguida
        with self.cerrojo:
            self._horas = [v for v in velas if v.inicio < limite]

    def _ultima_vela(self, tipo: str) -> int | None:
        if tipo == "rapido":
            return self._horas[-1].inicio if self._horas else None
        return self.bd.execute("SELECT MAX(inicio) u FROM velas WHERE mercado = ?", (BTC,)).fetchone()["u"]

    def _velas_desde(self, tipo: str, desde: int) -> list[Vela]:
        return [v for v in self._horas if v.inicio >= desde] if tipo == "rapido" else self.velas_guardadas(desde)

    def _guardar_velas(self, velas: list, limite: int):
        with self.cerrojo, transaccion(self.bd):
            self.bd.executemany(
                "INSERT OR IGNORE INTO velas (mercado, inicio, apertura, maximo, minimo, cierre, volumen) VALUES (?,?,?,?,?,?,?)",
                [(BTC, v.inicio, v.apertura, v.maximo, v.minimo, v.cierre, v.volumen) for v in velas if v.inicio < limite])

    def velas_guardadas(self, desde: int = 0) -> list[Vela]:
        return [Vela(f["inicio"], D(f["apertura"]), D(f["maximo"]), D(f["minimo"]), D(f["cierre"]), D(f["volumen"]))
                for f in self.bd.execute("SELECT * FROM velas WHERE mercado = ? AND inicio >= ? ORDER BY inicio", (BTC, desde))]

    # ================= empezar, y empezar de nuevo =================

    @property
    def empezado(self) -> bool:
        return self.bd.execute("SELECT 1 FROM carteras WHERE estado <> 'archivada' LIMIT 1").fetchone() is not None

    def empezar(self):
        with self.cerrojo:
            if self.empezado:
                raise ErrorUsuario("El simulador ya está en marcha.")
            self._crear_ronda()

    def empezar_de_nuevo(self):
        """Guarda las carteras actuales tal como están y crea otras nuevas con 300 €."""
        with self.cerrojo, transaccion(self.bd):
            for c in ct.vivas(self.bd):
                self._archivar(c)
            self._crear_ronda()

    def _crear_ronda(self):
        ahora = self.reloj.ahora()
        with transaccion(self.bd):
            ronda = (self.bd.execute("SELECT MAX(ronda) r FROM carteras").fetchone()["r"] or 0) + 1
            ct.crear(self.bd, ronda, "manual", ahora)
            ct.crear(self.bd, ronda, "mantener", ahora, {"hecha": False})
            ct.crear(self.bd, ronda, "periodica", ahora, {"hechas": 0, "proxima": int(ahora)})
            for tipo in ct.BOTS:
                self._crear_bot(ronda, Regla(), ahora, tipo)
            self._valido_en = ahora
            self.avisar("info", "Empiezas con cinco carteras de 300 € ficticios. Ninguna usa dinero real.")
            self._trabajar(ahora, forzar_valor=True)

    def _crear_bot(self, ronda: int, regla: Regla, ahora: float, tipo: str = "bot") -> int:
        return ct.crear(self.bd, ronda, tipo, ahora, {"ultima_vela": self._ultima_vela(tipo), "maximo_pausa": texto(ct.INICIAL)}, regla)

    def _archivar(self, c):
        for o in self.bd.execute("SELECT id FROM ordenes WHERE cartera = ? AND estado = 'abierta'", (c["id"],)).fetchall():
            self._cerrar_orden(o["id"], "cancelada", "Cancelada al guardar la cartera")
        try:
            v = ct.valor(self.bd, c["id"], self.libros, self.config.comision_mercado)
        except SinDatos:
            v = self._ultimo_valor(c)
        self.bd.execute("UPDATE carteras SET estado = 'archivada', archivada = ?, valor_final = ? WHERE id = ?",
                        (int(self.reloj.ahora()), v, c["id"]))

    def _ultimo_valor(self, c) -> Decimal:
        f = self.bd.execute("SELECT valor FROM valoraciones WHERE cartera = ? ORDER BY momento DESC LIMIT 1", (c["id"],)).fetchone()
        return D(f["valor"]) if f else D(c["inicial"])

    # ================= carteras automáticas =================

    def _reglas(self, mercado: str):
        return self.mercados[mercado]

    def _cumple_minimos(self, mercado: str, cantidad: Decimal, bruto: Decimal) -> bool:
        r = self._reglas(mercado)
        return cantidad >= r.min_moneda and bruto >= r.min_euros

    def _comprar_auto(self, c, importe: Decimal, motivo: str, ahora: float):
        r, libro, tasa = self._reglas(BTC), self.libros[BTC], self.config.comision_mercado
        ej = cruce.comprar(libro.asks, importe, tasa, r.decimales)
        if not ej.completa or not self._cumple_minimos(BTC, ej.cantidad, ej.bruto):
            return None
        ct.apuntar_compra(self.bd, c["id"], BTC, ej, tasa, "mercado", ahora, motivo=motivo)
        self.avisar("info", f"{c['nombre']}: compra de {euros(ej.total)} de Bitcoin a {precio_es(ej.precio_medio.quantize(D('1')))}, "
                            f"con {euros(ej.comision)} de comisión.", c["id"])
        return ej

    def _comprar_y_no_tocar(self, ahora: float):
        c = ct.viva(self.bd, "mantener")
        if not c or ct.datos(c).get("hecha"):
            return
        with transaccion(self.bd):
            if self._comprar_auto(c, D(c["euros"]), "Todo en Bitcoin el primer día. No se vuelve a tocar.", ahora):
                ct.guardar_datos(self.bd, c["id"], {"hecha": True})

    def _compra_periodica(self, ahora: float):
        c = ct.viva(self.bd, "periodica")
        if not c:
            return
        d = ct.datos(c)
        if d["hechas"] >= SEMANAS_PERIODICA or ahora < d["proxima"]:
            return
        n = d["hechas"] + 1
        motivo = f"Compra semanal {n} de {SEMANAS_PERIODICA}."
        if ahora - d["proxima"] > 3600:
            motivo += f" Tocaba el {fecha(d['proxima'])}, pero no se pudo; se compra ahora, una sola vez, al precio de ahora."
        with transaccion(self.bd):
            if not self._comprar_auto(c, min(IMPORTE_PERIODICA, D(c["euros"])), motivo, ahora):
                return
            siguiente = d["proxima"] + SEMANA
            while siguiente <= ahora:
                siguiente += SEMANA
            ct.guardar_datos(self.bd, c["id"], {"hechas": n, "proxima": siguiente})

    # ================= bot =================

    def _bot(self, tipo: str, ahora: float):
        c = ct.viva(self.bd, tipo)
        if not c or c["estado"] != "activa":
            return
        regla, d, libro = Regla.de_json(c["regla"]), ct.datos(c), self.libros[BTC]
        tiene = ct.saldo(self.bd, c["id"], "BTC")[0] > 0

        if tiene:
            salida = D(d["salida"])
            compro = self.bd.execute("SELECT MAX(momento) m FROM operaciones WHERE cartera = ?", (c["id"],)).fetchone()["m"]
            toco = min((v.minimo for v in self._desde(BTC, compro)), default=libro.compra)
            if min(toco, libro.compra) <= salida:
                tarde = "" if libro.compra <= salida else f" Llegó a {precio_es(toco)} hace unos minutos; vendo al precio de ahora."
                self._bot_vende(c, d, f"Salida de emergencia: el precio bajó un {tasa_es(regla.caida)} o más desde la "
                                      f"compra ({precio_es(D(d['entrada']).quantize(D('1')))}).{tarde}", ahora)
                tiene = False
                d = ct.datos(ct.una(self.bd, c["id"]))

        self._bot_mira_velas(c, d, regla, tiene, ahora)

        v = ct.valor(self.bd, c["id"], self.libros, self.config.comision_mercado)
        d = ct.datos(ct.una(self.bd, c["id"]))
        maximo = max(D(d["maximo_pausa"]), v)
        if (maximo - v) / maximo >= regla.pausa:
            self._salta_el_freno(c, d, regla, maximo, v, ahora)
        elif maximo != D(d["maximo_pausa"]):
            d["maximo_pausa"] = texto(maximo)
            ct.guardar_datos(self.bd, c["id"], d)

    def _bot_mira_velas(self, c, d: dict, regla: Regla, tiene: bool, ahora: float):
        tipo = c["tipo"]
        vela, ultima = VELA[tipo], self._ultima_vela(tipo)
        if ultima is None:
            return
        if d["ultima_vela"] is None:                 # primera vez: solo cuentan los cruces que vengan a partir de ahora
            d["ultima_vela"] = ultima
            ct.guardar_datos(self.bd, c["id"], d)
            return
        if ultima <= d["ultima_vela"] or ultima < int(ahora * 1000) - 3 * vela:
            return
        velas = self._velas_desde(tipo, d["ultima_vela"] - (regla.larga + 10) * vela)
        nuevos = [(velas[i].inicio, lado) for i, lado in cruces([v.cierre for v in velas], regla).items()
                  if velas[i].inicio > d["ultima_vela"]]
        with transaccion(self.bd):
            d["ultima_vela"] = ultima
            ct.guardar_datos(self.bd, c["id"], d)
            if not nuevos:
                return
            inicio, lado = nuevos[-1]                # solo importa el último cruce: es el que sigue vigente
            cierre, velas_de = (inicio + vela) / 1000, "velas de 1 hora" if tipo == "rapido" else "velas"
            tarde = f" El cruce fue el {fecha(cierre)}, con el simulador parado; actúo al precio de ahora." if ahora - cierre > max(900, self.hueco) else ""
            if lado == "arriba" and not tiene:
                self._bot_compra(c, d, regla, f"La media de {regla.corta} {velas_de} cruzó por encima de la de {regla.larga}.{tarde}", ahora)
            elif lado == "abajo" and tiene:
                self._bot_vende(c, d, f"La media de {regla.corta} {velas_de} cruzó por debajo de la de {regla.larga}.{tarde}", ahora)

    def _bot_compra(self, c, d: dict, regla: Regla, motivo: str, ahora: float):
        tasa = self.config.comision_mercado
        libres = ct.euros_libres(self.bd, c["id"])
        v = ct.valor(self.bd, c["id"], self.libros, tasa)
        importe = importe_de_compra(v, libres, regla, tasa)
        tope = (regla.riesgo * v)
        with transaccion(self.bd):
            ej = self._comprar_auto(c, importe, f"{motivo} Compra {euros(importe)}: si baja un {tasa_es(regla.caida)}, "
                                                f"vende y pierde unos {euros(tope)}.", ahora)
            if not ej:
                self.avisar("aviso", f"{c['nombre']}: quería comprar {euros(importe)}, pero no llega al mínimo de Bitvavo.", c["id"])
                return
            d["entrada"] = texto(ej.precio_medio.quantize(D("0.01")))
            d["salida"] = texto((ej.precio_medio * (UNO - regla.caida)).quantize(D("0.01")))
            ct.guardar_datos(self.bd, c["id"], d)

    def _bot_vende(self, c, d: dict, motivo: str, ahora: float):
        tasa = self.config.comision_mercado
        cantidad = ct.saldo(self.bd, c["id"], "BTC")[0]
        ej = cruce.vender(self.libros[BTC].bids, cantidad, tasa)
        if not ej.completa:
            return
        with transaccion(self.bd):
            op = ct.apuntar_venta(self.bd, c["id"], BTC, ej, tasa, "mercado", ahora, motivo=motivo)
            r = D(self.bd.execute("SELECT resultado FROM operaciones WHERE id = ?", (op,)).fetchone()["resultado"])
            d.pop("entrada", None)
            d.pop("salida", None)
            ct.guardar_datos(self.bd, c["id"], d)
            self.avisar("info", f"{c['nombre']}: venta de Bitcoin por {euros(ej.total)}. Resultado: {euros(r, True)}. {motivo}", c["id"])

    def _salta_el_freno(self, c, d: dict, regla: Regla, maximo: Decimal, v: Decimal, ahora: float):
        """Vende todo. Después, según la regla, espera él solo la siguiente señal o se queda parado hasta que alguien lo reanude."""
        with transaccion(self.bd):
            if ct.saldo(self.bd, c["id"], "BTC")[0] > 0:
                self._bot_vende(c, d, "Salta el freno: vende todo.", ahora)
                d = ct.datos(ct.una(self.bd, c["id"]))
            cayo = f"su cartera cayó de {euros(maximo)} a {euros(v)}, un {porcentaje((maximo - v) / maximo)}"
            if regla.vuelve:
                d["frenos"], d["frenado_en"] = d.get("frenos", 0) + 1, int(ahora)
                d["maximo_pausa"] = texto(ct.euros(self.bd, c["id"]))              # la caída vuelve a contar desde aquí
                self.avisar("aviso", f"Ha saltado el freno del {ct.NOMBRES[c['tipo']].lower() if c['tipo'] == 'rapido' else 'bot'}: {cayo}. Ha vendido todo y volverá a comprar él solo en la próxima señal.", c["id"])
            else:
                d["pausado_en"] = int(ahora)
                self.bd.execute("UPDATE carteras SET estado = 'pausada' WHERE id = ?", (c["id"],))
                self.avisar("alerta", f"El bot se ha pausado: {cayo}. No volverá a operar hasta que lo reanudes.", c["id"])
            ct.guardar_datos(self.bd, c["id"], d)

    def _estrenar_freno(self):
        """Un bot que todavía no ha operado pasa a volver solo tras el freno. Si ya ha operado, conserva la regla con la que empezó."""
        c = ct.viva(self.bd, "bot")
        if c and "vuelve" not in json.loads(c["regla"]) and not ct.totales(self.bd, c["id"])["operaciones"]:
            with transaccion(self.bd):
                self.bd.execute("UPDATE carteras SET regla = ? WHERE id = ?", (replace(Regla.de_json(c["regla"]), vuelve=True).a_json(), c["id"]))

    def _estrenar_bot_rapido(self):
        """A quien ya tenía las carteras en marcha se le añade el bot rápido, con sus propios 300 €, sin tocar las demás."""
        bot = ct.viva(self.bd, "bot")
        if bot and not ct.viva(self.bd, "rapido"):
            with transaccion(self.bd):
                nuevo = self._crear_bot(bot["ronda"], Regla(), self.reloj.ahora(), "rapido")
                self.avisar("info", "Se estrena el bot rápido, con otros 300 € ficticios. Sigue la misma regla, pero decide cada hora.", nuevo)

    def reanudar_bot(self):
        with self.cerrojo, transaccion(self.bd):
            c = ct.viva(self.bd, "bot")
            if not c or c["estado"] != "pausada":
                raise ErrorUsuario("El bot no está pausado.")
            d = ct.datos(c)
            d.pop("pausado_en", None)
            d["maximo_pausa"] = texto(ct.euros(self.bd, c["id"]))
            d["ultima_vela"] = self._ultima_vela("bot")
            ct.guardar_datos(self.bd, c["id"], d)
            self.bd.execute("UPDATE carteras SET estado = 'activa' WHERE id = ?", (c["id"],))
            self.avisar("info", "Has reanudado el bot. La caída que lo pausa empieza a contar de nuevo desde ahora.", c["id"])

    def cambiar_regla(self, regla: Regla):
        """Una regla nueva es una cartera nueva: la anterior se guarda y no se borra."""
        with self.cerrojo, transaccion(self.bd):
            c = ct.viva(self.bd, "bot")
            if not c:
                raise ErrorUsuario("Primero tienes que empezar la simulación.")
            if Regla.de_json(c["regla"]) == regla:
                raise ErrorUsuario("Esa regla es la misma que ya tienes.")
            self._archivar(c)
            nuevo = self._crear_bot(c["ronda"], regla, self.reloj.ahora())
            self.avisar("info", "Regla cambiada. El bot empieza de cero con 300 € y la cartera anterior queda guardada en la Comparativa.", nuevo)
            self._valorar(self.reloj.ahora(), True)

    def situacion_bot(self, tipo: str = "bot") -> dict | None:
        """Cómo están las medias ahora mismo, para explicarlo en pantalla."""
        c = ct.viva(self.bd, tipo)
        if not c:
            return None
        regla, d = Regla.de_json(c["regla"]), ct.datos(c)
        vela, ultima = VELA[tipo], self._ultima_vela(tipo)
        corta = larga = None
        serie = []
        if ultima is not None:
            velas = self._velas_desde(tipo, ultima - (regla.larga + 130) * vela)
            cierres = [v.cierre for v in velas]
            mc, ml = medias(cierres, regla.corta), medias(cierres, regla.larga)
            if ml and ml[-1] is not None:
                corta, larga = mc[-1], ml[-1]
            serie = [{"t": v.inicio + vela, "p": v.cierre, "c": a and a.quantize(D("0.01")), "l": b and b.quantize(D("0.01"))}
                     for v, a, b in zip(velas, mc, ml) if b is not None][-120:]
        n = self.bd.execute("SELECT COUNT(*) n FROM carteras WHERE tipo = ? AND ronda = ?", (tipo, c["ronda"])).fetchone()["n"]
        return {"tipo": tipo, "estado": c["estado"], "regla": regla, "corta": corta, "larga": larga, "serie": serie, "reglas_probadas": n,
                "entrada": d.get("entrada"), "salida": d.get("salida"), "pausado_en": d.get("pausado_en"), "frenos": d.get("frenos", 0), "frenado_en": d.get("frenado_en"),
                "ultima_vela": ultima + vela if ultima is not None else None,
                "proxima_vela": ultima + 2 * vela if ultima is not None else None,
                "compraria": importe_de_compra(ct.euros(self.bd, c["id"]), ct.euros(self.bd, c["id"]), regla, self.config.comision_mercado)}

    # ================= órdenes manuales =================

    def _preparar(self, p: dict, libro: Libro) -> dict:
        """Calcula qué pasaría con la orden. No cambia nada."""
        c = ct.viva(self.bd, "manual")
        if not c:
            raise ErrorUsuario("Primero pulsa «Empezar» para crear las carteras.")
        mercado, lado, tipo = p["mercado"], p["lado"], p["tipo"]
        r, tm, tl = self._reglas(mercado), self.config.comision_mercado, self.config.comision_limitada
        moneda = ct.NOMBRE[mercado]
        precio = self._revisar_precio(p.get("precio"), lado, libro, r.paso) if tipo == "limitada" else None

        minimo = self.minimo(mercado, precio)
        ahora, espera = cruce.Ejecucion(), None

        if lado == "compra":
            libres = ct.euros_libres(self.bd, c["id"])
            importe = libres if p.get("todo") else p["importe"]
            if importe is None or importe <= 0:
                raise ErrorUsuario("Escribe cuántos euros quieres gastar.")
            importe = cent_abajo(importe)
            if importe > libres:
                raise ErrorUsuario(f"Solo tienes {euros(libres)} libres en tu cartera.")
            if importe < minimo:
                raise ErrorUsuario(f"El mínimo de Bitvavo para comprar {moneda} es ahora de {euros(minimo)}.")
            if tipo == "mercado" or precio >= libro.venta:
                ahora = cruce.comprar(libro.asks, importe, tm, r.decimales, precio if tipo == "limitada" else None)
                if tipo == "mercado" and not ahora.completa:
                    raise ErrorUsuario("Ahora mismo no hay suficiente gente vendiendo para esa cantidad.")
            resto = importe - ahora.total
            if tipo == "limitada" and not ahora.completa:
                q = (resto / (UNO + tl) / precio).quantize(D(1).scaleb(-r.decimales), rounding="ROUND_DOWN")
                if self._cumple_minimos(mercado, q, q * precio):
                    espera = cruce.compra_limitada(q, precio, tl, resto)
        else:
            libre = ct.moneda_libre(self.bd, c["id"], mercado)
            if libre <= 0:
                raise ErrorUsuario(f"No tienes {moneda} libre para vender en tu cartera.")
            if p.get("todo"):
                q = libre
            else:
                if p["importe"] is None or p["importe"] <= 0:
                    raise ErrorUsuario("Escribe por cuántos euros quieres vender.")
                q = (p["importe"] / (precio or libro.compra)).quantize(D(1).scaleb(-r.decimales), rounding="ROUND_DOWN")
            if q > libre:
                raise ErrorUsuario(f"Solo tienes {euros(libre * libro.compra)} en {moneda} para vender.")
            if not self._cumple_minimos(mercado, q, q * (precio or libro.compra)):
                raise ErrorUsuario(f"El mínimo de Bitvavo para vender {moneda} es ahora de {euros(minimo)}.")
            if tipo == "mercado" or precio <= libro.compra:
                ahora = cruce.vender(libro.bids, q, tm, precio if tipo == "limitada" else None)
                if tipo == "mercado" and not ahora.completa:
                    raise ErrorUsuario("Ahora mismo no hay suficiente gente comprando para esa cantidad.")
            if tipo == "limitada" and not ahora.completa:
                espera = cruce.venta_limitada(q - ahora.cantidad, precio, tl)
        if not ahora.cantidad and not espera:
            raise ErrorUsuario("Con esos datos no se puede hacer la orden.")
        return {"cartera": c, "mercado": mercado, "lado": lado, "tipo": tipo, "precio": precio, "ahora": ahora, "espera": espera,
                "tasa_ahora": tm, "tasa_espera": tl, "libro": libro}

    def _revisar_precio(self, precio, lado: str, libro: Libro, paso: Decimal) -> Decimal:
        if precio is None or precio <= 0:
            raise ErrorUsuario("Escribe el precio al que quieres comprar o vender.")
        precio = al_paso(precio, paso)
        medio = libro.medio
        # Bitvavo anula las órdenes con precios disparatados; estos son los márgenes que pone como ejemplo
        lejos = (precio < medio / 5 or precio > medio * D("1.8")) if lado == "compra" else (precio > medio * 5 or precio < medio * D("0.2"))
        if lejos:
            raise ErrorUsuario(f"Ese precio queda lejísimos del actual ({precio_es(libro.venta)}). ¿Te falta o te sobra algún cero?")
        return precio

    def minimo(self, mercado: str, precio: Decimal | None = None) -> Decimal:
        """Lo mínimo que hay que gastar, contando los dos mínimos de Bitvavo y la comisión."""
        r, libro = self._reglas(mercado), self.libros[mercado]
        bruto = max(r.min_euros, r.min_moneda * (precio or libro.venta))
        return (bruto * (UNO + self.config.comision_mercado)).quantize(D("0.01"), rounding="ROUND_UP") + D("0.01")

    def _explicar(self, plan: dict, p: dict) -> dict:
        """Los números de la orden en claro: qué pagas, cuánto puedes perder y desde dónde ganas."""
        a, e, libro, tm = plan["ahora"], plan["espera"], plan["libro"], self.config.comision_mercado
        cantidad = a.cantidad + (e.cantidad if e else CERO)
        total = a.total + (e.total if e else CERO)
        bruto = a.bruto + (e.bruto if e else CERO)
        comision = a.comision + (e.comision if e else CERO)
        medio = bruto / cantidad
        try:
            valor = ct.valor(self.bd, plan["cartera"]["id"], self.libros, tm)
        except SinDatos:
            valor = self._ultimo_valor(plan["cartera"])
        r = {"lado": plan["lado"], "tipo": plan["tipo"], "mercado": plan["mercado"], "cantidad": cantidad, "bruto": bruto,
             "comision": comision, "total": total, "precio_medio": medio, "precio": plan["precio"],
             "al_momento": bool(a.cantidad), "en_espera": bool(e), "parte_al_momento": a.total, "niveles": len(a.niveles),
             "comprador": libro.compra, "vendedor": libro.venta, "tasa_ahora": plan["tasa_ahora"], "tasa_espera": plan["tasa_espera"],
             "valor_cartera": valor, "avisos": []}
        if plan["tipo"] == "limitada" and a.cantidad:
            r["avisos"].append(f"Con ese precio se {'compra' if plan['lado'] == 'compra' else 'vende'} al momento, así que cuenta como orden "
                               f"al momento: comisión del {tasa_es(tm)}, no del {tasa_es(plan['tasa_espera'])}.")
        if plan["lado"] == "compra":
            peso = total / valor if valor else CERO
            r["peso"] = peso
            igual = total / (cantidad * (UNO - tm))
            r["precio_empate"] = igual
            r["subida_empate"] = igual / medio - UNO
            abajo, arriba = p.get("salida_abajo"), p.get("salida_arriba")
            if abajo:
                if abajo >= medio:
                    raise ErrorUsuario("El precio de «si va mal» tiene que ser más bajo que el de compra.")
                r["perdida"] = total - cent_abajo(cantidad * abajo * (UNO - tm))
                r["riesgo"] = r["perdida"] / valor if valor else CERO
                if r["riesgo"] > D("0.0205"):
                    r["avisos"].append("Una costumbre prudente es no arriesgar más del 2 % de la cartera en cada compra. Puedes comprar menos o poner la salida más cerca.")
            if arriba:
                if arriba <= medio:
                    raise ErrorUsuario("El precio de «si va bien» tiene que ser más alto que el de compra.")
                r["ganancia"] = cent_abajo(cantidad * arriba * (UNO - tm)) - total
                if r["ganancia"] <= 0:
                    r["avisos"].append("Aunque llegue a tu precio de «si va bien», las comisiones se comerían la ganancia.")
            if peso > D("0.5"):
                r["avisos"].append(f"Vas a meter el {porcentaje(peso, decimales=0)} de tu cartera en una sola compra.")
        else:
            tenia, coste = ct.saldo(self.bd, plan["cartera"]["id"], ct.MONEDA[plan["mercado"]])
            r["resultado"] = total - (coste * cantidad / tenia)
            quedan = tenia - cantidad
            if quedan > 0 and not self._cumple_minimos(plan["mercado"], quedan, quedan * libro.compra):
                r["avisos"].append("Lo que te quede será tan poco que Bitvavo no te dejará venderlo. Quizá te convenga vender todo.")
        return r

    def previa(self, p: dict) -> dict:
        mercado = p["mercado"]
        edad = self.edad(mercado)
        if edad is None or edad > 5:
            self.refrescar(mercado)
        with self.cerrojo:
            motivo = self.motivo_sin_datos(mercado)
            if motivo:
                raise ErrorUsuario(f"{motivo} No se puede operar.")
            return self._explicar(self._preparar(p, self.libros[mercado]), p)

    def ordenar(self, p: dict) -> dict:
        """Hace la orden simulada con un precio recién pedido."""
        mercado, lado = p["mercado"], p["lado"]
        motivo = (p.get("motivo") or "").strip()
        if len(motivo) < 3:
            raise ErrorUsuario("Escribe por qué " + ("compras." if lado == "compra" else "vendes.") + " Es lo que más enseña al repasarlo.")
        if lado == "compra" and not p.get("salida_abajo"):
            raise ErrorUsuario("Decide antes a qué precio venderías si va mal.")
        libro = self.refrescar(mercado)
        with self.cerrojo:
            ahora = self.reloj.ahora()
            plan = self._preparar(p, libro)
            r = self._explicar(plan, p)
            visto = p.get("precio_visto")
            if visto and plan["ahora"].cantidad:
                peor = plan["ahora"].precio_medio / visto - UNO if lado == "compra" else UNO - plan["ahora"].precio_medio / visto
                if peor > self.margen_visto:
                    precio = precio_es(plan["ahora"].precio_medio.quantize(D("0.01")))
                    raise ErrorUsuario(f"El precio se movió más de un {tasa_es(self.margen_visto)} antes de que llegara tu orden: ahora es {precio}. "
                                       "No se ha hecho nada. Si sigues queriendo, envíala otra vez." if self.por_ratos else
                                       f"El precio se ha movido mientras lo pensabas: ahora es {precio}. Revisa los números y confirma otra vez.")
            con_plan = self.bd.execute("SELECT 1 FROM ordenes WHERE cartera = ? AND mercado = ? AND lado = 'compra' AND estado <> 'cancelada' "
                                       "AND plan_cerrado = 0", (plan["cartera"]["id"], mercado)).fetchone()
            if lado == "venta" and con_plan and p.get("sigue_plan") is None and not p.get("practica"):
                raise ErrorUsuario("Di si esta venta sigue el plan que escribiste al comprar.")
            cid, a, e = plan["cartera"]["id"], plan["ahora"], plan["espera"]
            with transaccion(self.bd):
                oid = self.bd.execute(
                    "INSERT INTO ordenes (cartera, mercado, lado, tipo, estado, creada, cerrada, precio, cantidad, reservado, tasa, motivo, "
                    "salida, salida_abajo, salida_arriba, riesgo, sigue_plan) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (cid, mercado, lado, p["tipo"], "abierta" if e else "ejecutada", int(ahora), None if e else int(ahora), plan["precio"],
                     e.cantidad if e else a.cantidad, ((e.total if lado == "compra" else e.cantidad) if e else CERO), plan["tasa_espera"], motivo,
                     (p.get("salida") or "").strip(), p.get("salida_abajo"), p.get("salida_arriba"), r.get("riesgo"),
                     None if p.get("sigue_plan") is None else int(p["sigue_plan"]))).lastrowid
                if a.cantidad:
                    apuntar = ct.apuntar_compra if lado == "compra" else ct.apuntar_venta
                    apuntar(self.bd, cid, mercado, a, plan["tasa_ahora"], "mercado", ahora, oid, motivo)
                self._valorar(ahora, True)
            r["orden"] = oid
            return r

    def _ordenes_en_espera(self, mercado: str, ahora: float):
        """Una orden que espera se hace solo si el precio real la alcanza: alguien vende a tu precio o más barato."""
        libro = self.libros[mercado]
        for o in self.bd.execute("SELECT o.* FROM ordenes o JOIN carteras c ON c.id = o.cartera WHERE o.estado = 'abierta' "
                                 "AND o.mercado = ? AND c.estado = 'activa' ORDER BY o.id", (mercado,)).fetchall():
            precio, cantidad, tasa, compra = D(o["precio"]), D(o["cantidad"]), D(o["tasa"]), o["lado"] == "compra"
            # por ratos, también vale que el precio la pasara de verdad en algún minuto desde la vuelta anterior
            paso = next((v for v in self._desde(mercado, o["creada"]) if (v.minimo < precio if compra else v.maximo > precio)), None)
            if not paso and not (libro.venta <= precio if compra else libro.compra >= precio):
                continue
            cuando = min(ahora, paso.inicio / 1000 + 60) if paso else ahora
            if compra:
                ej, apuntar, verbo = cruce.compra_limitada(cantidad, precio, tasa, D(o["reservado"])), ct.apuntar_compra, "comprado"
            else:
                ej, apuntar, verbo = cruce.venta_limitada(cantidad, precio, tasa), ct.apuntar_venta, "vendido"
            with transaccion(self.bd):
                self._cerrar_orden(o["id"], "ejecutada")
                apuntar(self.bd, o["cartera"], mercado, ej, tasa, "limitada", cuando, o["id"], o["motivo"])
                self.avisar("info", f"Tu orden se ha hecho: has {verbo} {ct.NOMBRE[mercado]} por {euros(ej.total)} a {precio_es(precio)}, "
                                    f"con {euros(ej.comision)} de comisión.", o["cartera"])

    def _cerrar_orden(self, oid: int, estado: str, nota: str = ""):
        self.bd.execute("UPDATE ordenes SET estado = ?, cerrada = ?, reservado = '0', nota = ? WHERE id = ?",
                        (estado, int(self.reloj.ahora()), nota, oid))

    def cancelar(self, oid: int):
        with self.cerrojo:
            o = self.bd.execute("SELECT * FROM ordenes WHERE id = ?", (oid,)).fetchone()
            if not o or o["estado"] != "abierta":
                raise ErrorUsuario("Esa orden ya no está esperando.")
            # si una parte ya se compró al momento, la orden cuenta como hecha y conserva su plan
            hecha = self.bd.execute("SELECT 1 FROM operaciones WHERE orden = ?", (oid,)).fetchone()
            self._cerrar_orden(oid, "ejecutada" if hecha else "cancelada", "Cancelaste lo que faltaba" if hecha else "La cancelaste tú")

    # ================= avisos y valor =================

    def planes_abiertos(self) -> list:
        c = ct.viva(self.bd, "manual")
        if not c:
            return []
        return self.bd.execute(
            "SELECT o.* FROM ordenes o WHERE o.cartera = ? AND o.lado = 'compra' AND o.plan_cerrado = 0 "
            "AND EXISTS (SELECT 1 FROM operaciones x WHERE x.orden = o.id) ORDER BY o.id", (c["id"],)).fetchall()

    def _avisar_planes(self, ahora: float):
        for o in self.planes_abiertos():
            if self.motivo_sin_datos(o["mercado"]):
                continue
            precio, m = self.libros[o["mercado"]].compra, ct.NOMBRE[o["mercado"]]
            compro = self.bd.execute("SELECT MAX(momento) m FROM operaciones WHERE orden = ?", (o["id"],)).fetchone()["m"]
            entre = self._desde(o["mercado"], compro)
            for clave, campo in (("abajo", "salida_abajo"), ("arriba", "salida_arriba")):
                if not o[campo] or clave in o["plan_avisado"]:
                    continue
                nivel, abajo = D(o[campo]), clave == "abajo"
                toco = min([precio, *(v.minimo for v in entre)]) if abajo else max([precio, *(v.maximo for v in entre)])
                if (toco <= nivel) if abajo else (toco >= nivel):
                    ya = (precio <= nivel) if abajo else (precio >= nivel)
                    self.avisar("alerta" if abajo else "aviso",
                                (f"{m} está a {precio_es(precio)}" if ya else f"{m} llegó a {precio_es(toco)} hace unos minutos, aunque ahora está a "
                                                                              f"{precio_es(precio)},")
                                + f" y tu plan decía vender {'si bajaba' if abajo else 'si subía'} a {precio_es(nivel)}. "
                                  "Tú decides, pero decide a propósito.", o["cartera"])
                    self.bd.execute("UPDATE ordenes SET plan_avisado = plan_avisado || ? WHERE id = ?", (clave + " ", o["id"]))

    def _valorar(self, ahora: float, forzar: bool = False):
        guardar = forzar or ahora - self._ultima_valoracion >= CADA_VALORACION
        libros = self.libros_buenos()
        for c in ct.vivas(self.bd):
            try:
                v = ct.valor(self.bd, c["id"], libros, self.config.comision_mercado)
            except SinDatos:
                continue
            ct.anotar_valor(self.bd, c, v, ahora, guardar)
        if guardar:
            self._ultima_valoracion = ahora

    def avisar(self, nivel: str, mensaje: str, cartera: int | None = None):
        self.bd.execute("INSERT INTO avisos (momento, nivel, cartera, texto) VALUES (?,?,?,?)",
                        (int(self.reloj.ahora()), nivel, cartera, mensaje))

    def segundos_parado(self, desde: float = 0) -> dict:
        ahora, r = self.reloj.ahora(), {"apagado": 0.0, "sin_datos": 0.0}
        for f in self.bd.execute("SELECT * FROM cortes"):
            r[f["tipo"]] += max(0.0, (f["fin"] or ahora) - max(f["inicio"], desde))
        return r

    # ================= prueba histórica =================

    def historico(self) -> dict:
        with self.cerrojo:
            c = ct.viva(self.bd, "bot")
            regla = Regla.de_json(c["regla"]) if c else Regla()
            if leer_ajuste(self.bd, "historico_completo") != "1":
                n = self.bd.execute("SELECT COUNT(*) n FROM velas").fetchone()["n"]
                raise ErrorUsuario(f"Todavía estoy descargando los precios antiguos de Bitvavo ({numero_es(D(n), 0)} de unas 17.000 velas). "
                                   "Tarda menos de un minuto.")
            clave = (regla, self.config.comision_mercado,
                     self.bd.execute("SELECT MAX(inicio) u FROM velas WHERE mercado = ?", (BTC,)).fetchone()["u"])
            if self._cache_historico and self._cache_historico[0] == clave:
                return self._cache_historico[1]
            velas = self.velas_guardadas()
        r = historico.prueba_completa(velas, regla, self.config.comision_mercado)
        self._cache_historico = (clave, r)
        return r

    # ================= gráfico de precios =================

    RANGOS = {"dia": ("15m", 96, 60), "semana": ("1h", 168, 120), "mes": ("4h", 180, 300), "anio": ("1d", 365, 900)}

    def grafico(self, mercado: str, rango: str) -> list:
        nombre, cuantas, vigencia = self.RANGOS[rango]
        clave, ahora = (mercado, rango), self.reloj.local()
        guardado = self._cache_grafico.get(clave)
        if not guardado or ahora - guardado[0] > vigencia:
            try:
                guardado = (ahora, self.fuente.velas(mercado, nombre, cuantas))
                self._cache_grafico[clave] = guardado
            except SinDatos as e:
                if not guardado:
                    raise ErrorUsuario(str(e)) from e
        return guardado[1]
