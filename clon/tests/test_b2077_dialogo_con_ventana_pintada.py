# -*- coding: utf-8 -*-
"""B-2077: «Documentos recuperados» se abría antes de que la ventana procesara su maximizado; en Windows quedaba pintada
solo en el tamaño de antes (~1600×975) y el resto en blanco hasta cerrar el diálogo. Corre el `main()` de verdad y mira,
en el momento en que se abriría el diálogo, si la ventana ya está expuesta y pintada a su tamaño maximizado."""
import os
import subprocess
import sys
from pathlib import Path

CLON = Path(__file__).resolve().parents[1]

_ARRANQUE = """
import os
import OmniCAD
from omnicad.nucleo import aislado
from omnicad.ui import arranque, ventana
arranque.mostrar_portada = lambda app: None
aislado.precalentar = lambda: None
class Ventana(ventana.VentanaPrincipal):
    pintada = None
    def paintEvent(self, ev):
        self.pintada = self.size()
        super().paintEvent(ev)
    def verificar_autoguardado_huerfano(self, solo_avisar=False):     # aquí se abriría el diálogo modal
        print("EXPUESTA", self.windowHandle().isExposed(), flush=True)
        print("PINTADA", self.pintada == self.size(), flush=True)
        print("MAXIMIZADA", self.width() != 1600, self.width(), self.height(), flush=True)     # 1600 = sin maximizar
        os._exit(0)
ventana.VentanaPrincipal = Ventana
OmniCAD.main([])
"""


def test_b2077_el_dialogo_de_recuperados_abre_con_la_ventana_ya_pintada(tmp_path):
    entorno = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "LOCALAPPDATA": str(tmp_path), "HOME": str(tmp_path),
               "XDG_CONFIG_HOME": str(tmp_path), "XDG_DATA_HOME": str(tmp_path)}
    salida = subprocess.run([sys.executable, "-c", _ARRANQUE], cwd=CLON, env=entorno, capture_output=True, text=True,
                            timeout=180)
    lineas = salida.stdout.splitlines()
    detalle = salida.stdout + salida.stderr[-2000:]
    assert "EXPUESTA True" in lineas and "PINTADA True" in lineas, detalle
    assert any(x.startswith("MAXIMIZADA True") for x in lineas), detalle
