"""La página que GitHub publica con un enlace: la misma web, con los datos de la última revisión en archivos.

Detrás de esa página no hay ningún programa. Los precios en directo los lee el propio móvil, y para comprar o vender se abre
GitHub con la orden ya escrita: es GitHub quien comprueba quién la envía.
"""
from __future__ import annotations
import hashlib
import json
import shutil
from pathlib import Path

from . import VERSION, resumen, vista
from .bitvavo import MERCADOS
from .carteras import viva

POLITICA = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; "
            "manifest-src 'self'; connect-src 'self' https://api.bitvavo.com; base-uri 'none'; form-action 'none'")
FICHA = '<meta name="ficha" content="{{FICHA}}">'
APAGAR = '    <button type="button" data-accion="apagar">Apagar</button>\n'          # aquí no hay nada que apagar


def _cabecera(repo: str) -> str:
    """Lo que cambia en index.html: qué puede cargar la página, de qué repositorio sale y cómo se instala en el móvil."""
    return "\n".join((
        f'<meta http-equiv="Content-Security-Policy" content="{POLITICA}">',
        f'<meta name="repositorio" content="{repo}">',
        '<meta name="referrer" content="no-referrer">',
        '<meta name="robots" content="noindex">',
        '<meta name="apple-mobile-web-app-title" content="Simulador">',
        '<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">',
        '<link rel="manifest" href="manifest.webmanifest">',
        '<link rel="apple-touch-icon" href="icono-180.png">'))


def _copiar_web(programa: Path, destino: Path, repo: str) -> str:
    """Copia la web y pone encima las piezas del móvil. Devuelve una marca que solo cambia si cambia el programa."""
    if destino.exists():
        shutil.rmtree(destino)
    for origen in (programa / "web", programa / "movil"):
        shutil.copytree(origen, destino, dirs_exist_ok=True)
    indice = destino / "index.html"
    html = indice.read_text(encoding="utf-8")
    if FICHA not in html or APAGAR not in html:
        raise ValueError("index.html ha cambiado y ya no se sabe adaptar para el móvil")
    indice.write_text(html.replace(FICHA, _cabecera(repo)).replace(APAGAR, "").replace("{{VERSION}}", VERSION), encoding="utf-8")
    marca = hashlib.sha256()
    for f in sorted(destino.rglob("*")):
        if f.is_file():
            marca.update(f.relative_to(destino).as_posix().encode() + f.read_bytes())
    return marca.hexdigest()[:10]


def estado(motor) -> dict:
    """Lo mismo que enseña la versión de ordenador, más lo que el móvil necesita para hacer las cuentas él solo."""
    e, bd = vista.estado(motor), motor.bd
    for m in MERCADOS:
        r = motor.mercados.get(m)
        e["mercados"][m]["reglas"] = r and {"min_moneda": r.min_moneda, "min_euros": r.min_euros, "decimales": r.decimales, "paso": r.paso,
                                            "abierto": r.estado == "trading"}
    e["hueco"] = motor.hueco
    if e["empezado"]:
        # cada móvil recuerda qué avisos ha leído ya, así que van todos los recientes
        e["avisos"] = [dict(a) for a in bd.execute("SELECT id, momento, nivel, texto FROM avisos ORDER BY id DESC LIMIT 40")]
        e["pedidos"] = [{**dict(p), "resultado": p["resultado"] and json.loads(p["resultado"])}
                        for p in bd.execute("SELECT * FROM pedidos ORDER BY numero DESC LIMIT 20")]
    return e


def _prueba_historica(motor, programa: Path, guardada: Path) -> bytes | None:
    """Solo se repite cuando hay una vela nueva o cambia la regla, la comisión o el programa: es lo que más tarda."""
    ultima = motor.bd.execute("SELECT MAX(inicio) u, COUNT(*) n FROM velas").fetchone()
    codigo = hashlib.sha256(b"".join(f.read_bytes() for f in sorted((programa / "simulador").glob("*.py")))).hexdigest()
    clave = f"{viva(motor.bd, 'bot')['regla']} {motor.config.comision_mercado} {ultima['u']} {ultima['n']} {codigo}"
    if guardada.exists():
        antes, _, cuerpo = guardada.read_bytes().partition(b"\n")
        if antes.decode() == clave:
            return cuerpo
    cuerpo = vista.en_json(vista.prueba_historica(motor))
    guardada.write_bytes(clave.encode() + b"\n" + cuerpo)
    return cuerpo


def preparar(motor, programa: Path, destino: Path, repo: str) -> None:
    marca = _copiar_web(programa, destino, repo)
    api = destino / "api"
    api.mkdir()
    (api / "estado.json").write_bytes(vista.en_json({**estado(motor), "marcha": marca}))
    if not motor.empezado:
        return
    (api / "comparativa.json").write_bytes(vista.en_json(vista.comparativa(motor)))
    (api / "diario.json").write_bytes(vista.en_json(vista.diario(motor)))
    (api / "resumen.json").write_bytes(vista.en_json({"texto": resumen.semanal(motor, leido=False)}))
    (api / "operaciones.csv").write_bytes(resumen.csv_operaciones(motor))
    (api / "evolucion.csv").write_bytes(resumen.csv_evolucion(motor))
    (api / "historico.json").write_bytes(_prueba_historica(motor, programa, motor.carpeta / "historico.json"))
