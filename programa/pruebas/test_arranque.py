"""Al abrir el programa: que no haya dos simuladores tocando las mismas carteras, y que se pueda cerrar y volver a abrir enseguida."""
import json
import tempfile
import threading
import unittest
from pathlib import Path

import comun  # noqa: F401  (pone el programa al alcance de las pruebas)
from arrancar import UnaSolaVez


class Turnos(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.carpeta = Path(t.name)
        self.primero, self.segundo = UnaSolaVez(self.carpeta), UnaSolaVez(self.carpeta)
        self.assertIsNone(self.primero.esperar())
        self.addCleanup(lambda: [x.archivo.close() for x in (self.primero, self.segundo) if x.archivo])

    def test_si_ya_esta_abierto_lleva_al_que_esta_en_marcha(self):
        self.primero.puerto.write_text(json.dumps({"url": "http://127.0.0.1:8790/"}))
        self.assertEqual(self.segundo.esperar(), "http://127.0.0.1:8790/")

    def test_si_el_otro_se_esta_cerrando_le_espera_y_arranca(self):
        self.primero.puerto.write_text(json.dumps({"url": "http://127.0.0.1:8790/"}))
        self.primero.soltar()                                              # se ha pulsado «Apagar», pero aún está guardando
        self.assertFalse(self.segundo.tomar())
        threading.Timer(0.5, self.primero.archivo.close).start()           # y ahora termina
        self.assertIsNone(self.segundo.esperar(limite=20))

    def test_no_espera_para_siempre(self):
        self.assertEqual(self.segundo.esperar(limite=0.5), "la otra ventana")


if __name__ == "__main__":
    unittest.main()
