"""Resumen semanal para copiar y archivos CSV para abrir con Excel."""
import csv
import io
from datetime import datetime

from . import VERSION
from . import carteras as ct
from .base_datos import guardar_ajuste
from .carteras import ErrorUsuario
from .dinero import D, cantidad_es, euros, porcentaje, precio_es
from .estrategia import Regla
from .motor import duracion, fecha
from .vista import DIA, cartera


def _precio(x) -> str:
    return precio_es(D(x).quantize(D("0.01")))


def _punto(t: str) -> str:
    """Termina la frase con punto, para que el resumen se lea bien."""
    return t if t[-1:] in ".!?…»" else t + "."


def semanal(motor, leido: bool = True) -> str:
    """El texto para copiar. `leido` apunta que lo has abierto, que es uno de los pasos para aprender."""
    with motor.cerrojo:
        bd, ahora = motor.bd, motor.reloj.ahora()
        vivas = ct.vivas(bd)
        if not vivas:
            raise ErrorUsuario("Primero tienes que empezar la simulación.")
        manual = vivas[0]
        desde = max(ahora - 7 * DIA, manual["creada"])
        dias = int((ahora - manual["creada"]) // DIA)
        cs = [cartera(motor, c) for c in vivas]
        l = [f"RESUMEN SEMANAL, simulador de criptos v{VERSION} (dinero ficticio, precios reales de Bitvavo)",
             f"{fecha(ahora, False)}, mi primer día simulando." if dias < 1 else
             f"Del {fecha(desde, False)} al {fecha(ahora, False)}. Llevo {dias} {'día' if dias == 1 else 'días'} simulando.", "",
             "CÓMO VAN LAS CARTERAS (todas empezaron con 300 €)"]
        for c in cs:
            f = bd.execute("SELECT valor FROM valoraciones WHERE cartera = ? AND momento <= ? ORDER BY momento DESC LIMIT 1",
                           (c["id"], int(desde))).fetchone()
            antes = D(f["valor"]) if f and c["creada"] < desde else c["inicial"]    # nacida esta semana: se compara con sus 300 €
            l.append(f"- {c['nombre']}: {euros(c['valor'])}. En total {euros(c['resultado'], True)}; esta semana {euros(c['valor'] - antes, True)}. "
                     f"Comisiones: {euros(c['comisiones'])}. Peor caída: {porcentaje(c['peor_caida'])}. Operaciones: {c['operaciones']}."
                     + (" ESTÁ PAUSADO." if c["estado"] == "pausada" else ""))
        l += ["", "MIS OPERACIONES DE LA SEMANA"]
        ops = bd.execute("SELECT x.*, o.salida, o.salida_abajo, o.salida_arriba, o.sigue_plan FROM operaciones x LEFT JOIN ordenes o "
                         "ON o.id = x.orden WHERE x.cartera = ? AND x.momento >= ? ORDER BY x.id", (manual["id"], int(desde))).fetchall()
        if not ops:
            l.append("- Ninguna.")
        for o in ops:
            m = ct.NOMBRE[o["mercado"]]
            linea = f"- {fecha(o['momento'])}: {'compré' if o['lado'] == 'compra' else 'vendí'} {m} por {euros(D(o['total']))} a {_precio(o['precio'])} " \
                    f"(comisión {euros(D(o['comision']))}). Por qué: {_punto(o['motivo'])}"
            if o["lado"] == "compra":
                if o["salida_abajo"]:
                    linea += f" Saldría si baja a {_precio(o['salida_abajo'])}"
                    linea += f" o si sube a {_precio(o['salida_arriba'])}." if o["salida_arriba"] else "."
                if o["salida"]:
                    linea += f" También saldría por esto: {_punto(o['salida'])}"
            else:
                linea += f" Resultado: {euros(D(o['resultado']), True)}."
                if o["sigue_plan"] is not None:
                    linea += " Seguí mi plan." if o["sigue_plan"] else " No seguí mi plan."
            if o["aprendido"]:
                linea += f" Lo que aprendí: {_punto(o['aprendido'])}"
            l.append(linea)
        dentro = ct.saldos(bd, manual["id"])
        if dentro:
            l.append("- Ahora mismo tengo: " + ", ".join(cantidad_es(q, m) for m, (q, _) in dentro.items()) + ".")
        for tipo, titulo, cada in (("bot", "EL BOT", "4 h"), ("rapido", "EL BOT RÁPIDO", "1 h")):
            bot = ct.viva(bd, tipo)
            regla = Regla.de_json(bot["regla"])
            l += ["", f"{titulo} (regla de ejemplo, sin demostrar: medias de {regla.corta} y {regla.larga} velas de {cada})"]
            ops = bd.execute("SELECT * FROM operaciones WHERE cartera = ? AND momento >= ? ORDER BY id", (bot["id"], int(desde))).fetchall()
            if not ops:
                l.append("- No ha operado esta semana.")
            for o in ops:
                l.append(f"- {fecha(o['momento'])}: {o['lado']} por {euros(D(o['total']))} a {_precio(o['precio'])}. {o['motivo']}")
        parado = motor.segundos_parado(desde)
        l += ["", f"HORAS SIN FUNCIONAR: {duracion(parado['apagado'])} con el simulador parado y {duracion(parado['sin_datos'])} sin precios fiables."
              if parado["apagado"] + parado["sin_datos"] >= 60 else "HORAS SIN FUNCIONAR: ninguna.", "",
              "PREGUNTAS PARA REPASAR", "- ¿Compré por un motivo o por miedo a quedarme fuera?", "- ¿Cumplí lo que escribí antes de entrar?",
              "- ¿Me habría ido mejor sin hacer nada?"]
        if leido and dias >= 7:
            guardar_ajuste(bd, f"resumen_ronda_{manual['ronda']}", "1")
        return "\n".join(l)


def _es(x, vacio: str = "") -> str:
    """Decimal con coma, que es como lo entiende Excel en español."""
    return vacio if x is None or x == "" else format(D(x), "f").replace(".", ",")


def _texto(x) -> str:
    """Evita que Excel tome un texto por una fórmula."""
    t = str(x or "")
    return "'" + t if t[:1] in ("=", "+", "-", "@", "\t", "\r") else t


def _csv(cabecera: list, filas) -> bytes:
    s = io.StringIO()
    e = csv.writer(s, delimiter=";", lineterminator="\r\n")
    e.writerow(cabecera)
    e.writerows(filas)
    return s.getvalue().encode("utf-8-sig")


def csv_operaciones(motor) -> bytes:
    with motor.cerrojo:
        f = motor.bd.execute(
            "SELECT x.*, c.nombre, c.estado, c.ronda, o.salida, o.salida_abajo, o.salida_arriba, o.sigue_plan FROM operaciones x "
            "JOIN carteras c ON c.id = x.cartera LEFT JOIN ordenes o ON o.id = x.orden ORDER BY x.momento, x.id").fetchall()
        return _csv(
            ["Fecha", "Cartera", "Guardada", "Moneda", "Operación", "Tipo de orden", "Cantidad", "Precio medio (€)", "Importe sin comisión (€)",
             "Comisión (%)", "Comisión (€)", "Total (€)", "Resultado (€)", "Por qué", "Saldría si baja a (€)", "Saldría si sube a (€)",
             "Más sobre la salida", "Seguí mi plan", "Lo que aprendí"],
            ([datetime.fromtimestamp(o["momento"]).strftime("%d/%m/%Y %H:%M:%S"), o["nombre"], "sí" if o["estado"] == "archivada" else "no",
              ct.MONEDA[o["mercado"]], o["lado"], "al momento" if o["tipo"] == "mercado" else "a mi precio", _es(o["cantidad"]),
              _es(D(o["precio"]).quantize(D("0.01"))), _es(o["bruto"]), _es((D(o["tasa"]) * 100).normalize()), _es(o["comision"]), _es(o["total"]),
              _es(o["resultado"]), _texto(o["motivo"]), _es(o["salida_abajo"]), _es(o["salida_arriba"]), _texto(o["salida"]),
              "" if o["sigue_plan"] is None else ("sí" if o["sigue_plan"] else "no"), _texto(o["aprendido"])] for o in f))


def csv_evolucion(motor) -> bytes:
    """Una fila por día y cartera, con el último valor de ese día."""
    with motor.cerrojo:
        f = motor.bd.execute("SELECT v.*, c.nombre, c.estado, c.inicial FROM valoraciones v JOIN carteras c ON c.id = v.cartera "
                             "ORDER BY v.cartera, v.momento").fetchall()
    dias = {}
    for v in f:
        dias[(v["cartera"], datetime.fromtimestamp(v["momento"]).date())] = v
    return _csv(["Día", "Cartera", "Guardada", "Valor si vendiera todo (€)", "Resultado (€)"],
                ([d.strftime("%d/%m/%Y"), v["nombre"], "sí" if v["estado"] == "archivada" else "no", _es(v["valor"]),
                  _es(D(v["valor"]) - D(v["inicial"]))] for (_, d), v in sorted(dias.items(), key=lambda x: (x[0][1], x[0][0]))))

