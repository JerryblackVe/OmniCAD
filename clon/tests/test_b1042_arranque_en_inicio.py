# -*- coding: utf-8 -*-
"""B-1042: al abrir el programa sin archivo no aparecía la pantalla de Inicio (solo con el botón de la casa).
Corre el `main()` de verdad y mira qué página quedó a la vista al llegar al bucle de eventos."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

from omnicad.io_archivos import proyecto
from omnicad.timeline.documento import Documento

CLON = Path(__file__).resolve().parents[1]

_ARRANQUE = """
import os, sys
import OmniCAD
from PySide6.QtWidgets import QApplication
from omnicad.nucleo import aislado
from omnicad.ui import arranque, ventana
arranque.mostrar_portada = lambda app: None
aislado.precalentar = lambda: None
creadas = []
class Ventana(ventana.VentanaPrincipal):
    def __init__(self):
        super().__init__()
        creadas.append(self)
    def verificar_autoguardado_huerfano(self, solo_avisar=False): pass     # su diálogo es modal
    def encender_puente(self): return True                                  # sin servidor
    def _recordar(self, ruta): pass                                         # no tocar los recientes de la persona
ventana.VentanaPrincipal = Ventana
def mirar(*a):
    v = creadas[0]
    print("PAGINA", "inicio" if v.paginas.currentWidget() is v.pagina_inicio else "trabajo", flush=True)
    os._exit(0)
QApplication.exec = mirar
OmniCAD.main(sys.argv[1:])
"""


@pytest.mark.parametrize(("argumentos", "pagina"), [([], "inicio"), (["--ejemplo"], "trabajo"),
                                                    (["pieza.omnicad"], "trabajo"), (["--puente"], "trabajo")],
                         ids=["sin_archivo", "ejemplo", "con_archivo", "puente"])
def test_b1042_al_arrancar_sin_archivo_se_ve_inicio(argumentos, pagina, tmp_path):
    proyecto.guardar(Documento(), tmp_path / "pieza.omnicad")
    argumentos = [str(tmp_path / a) if a.endswith(".omnicad") else a for a in argumentos]
    entorno = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "LOCALAPPDATA": str(tmp_path), "HOME": str(tmp_path),
               "XDG_CONFIG_HOME": str(tmp_path)}
    salida = subprocess.run([sys.executable, "-c", _ARRANQUE, *argumentos], cwd=CLON, env=entorno, capture_output=True,
                            text=True, timeout=180)
    # sin mirar el código de salida: en Windows os._exit con hilos vivos da a veces 0xC0000005 después de contestar
    assert f"PAGINA {pagina}" in salida.stdout.splitlines(), salida.stdout + salida.stderr[-2000:]
