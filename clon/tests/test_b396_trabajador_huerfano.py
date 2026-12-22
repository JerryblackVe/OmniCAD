# -*- coding: utf-8 -*-
"""B-396 y B-1880: si muere el padre, el proceso aparte termina aunque esté en medio de un cálculo, también de una
llamada del kernel que no suelta el GIL (ahí ningún hilo de Python del hijo llega a enterarse)."""
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

CLON = Path(__file__).resolve().parents[1]

# Cálculos de prueba que duran dos minutos, sin depender de cuánto tarde la geometría. El `sitecustomize` los pone en
# el padre y en el hijo (lo hereda por PYTHONPATH). Cada uno anota el pid del hijo cuando ya está adentro.
# «girar» es Python puro al 100 % de CPU (suelta el GIL de a ratos). «trancar» cambia la lectura de STEP por una llamada
# C por `PyDLL`, que no lo suelta nunca: así se comporta OCC leyendo `b160_step_roto.step` (B-1880).
TAREAS = """
import ctypes
import os
import sys
import time
from pathlib import Path

from omnicad.nucleo import aislado, intercambio
from omnicad.timeline import calculo_aislado

def _anotar(marca):
    Path(marca + ".tmp").write_text(str(os.getpid()))
    os.replace(marca + ".tmp", marca)

def _girar(marca):
    _anotar(marca)
    fin = time.monotonic() + 120
    while time.monotonic() < fin:
        pass
    return {}

def _trancar(marca):
    _anotar(marca)
    if sys.platform == "win32":
        ctypes.PyDLL("kernel32").Sleep(120000)
    else:
        ctypes.PyDLL(None).sleep(120)
    return {}

aislado._TAREAS_JSON["girar"] = _girar
intercambio.leer_step = _trancar        # lo llama la tarea real «ensayar_lectura», con la marca de ruta
def _ayudante(carpeta):
    next(aislado.pedidos_del_padre())       # solo el que recibe la señal se tranca
    _trancar(os.environ["PRUEBA_MARCA"])

if os.environ.get("PRUEBA_MARCA"):      # el ayudante de mallado no recibe argumentos de la prueba
    calculo_aislado.ayudante_mallas = _ayudante
"""
# El padre la pide, avisa su pid y espera: el test lo mata a mitad, como turno.py al cortar un pytest. Los caminos son
# los que abren un proceso: el trabajador, el hijo de una previa, el de una tarea que se espera y el ayudante de mallado.
PADRE = """
import os
import sys
import time

from omnicad.nucleo import aislado
from omnicad.timeline import calculo_aislado

camino, modo, marca = sys.argv[1:]
print(os.getpid(), flush=True)
pedido = ("girar", {"marca": marca}) if modo == "girar" else ("ensayar_lectura", {"ruta": marca, "formato": "STEP"})
if camino == "trabajador":
    calculo = aislado.CalculoPendiente(*pedido)
    assert calculo.trabajador is not None
elif camino == "previa":
    aislado.TRABAJADOR = False
    calculo = aislado.CalculoPendiente(*pedido)
elif camino == "tarea":
    aislado.TRABAJADOR = False
    aislado.correr_json(*pedido, 600)
else:
    calculo_aislado.AYUDANTES = 2
    calculo_aislado.preparar_ayudantes((None, 0.5))
    for hijo, _ in calculo_aislado._ayudantes[:1]:
        hijo.stdin.write(b"\\n")
        hijo.stdin.flush()
time.sleep(600)
"""


def _vivo(pid):
    if sys.platform == "win32":
        import _winapi
        try:
            manija = _winapi.OpenProcess(0x00100000, False, pid)        # SYNCHRONIZE
        except OSError:
            return False
        try:
            return _winapi.WaitForSingleObject(manija, 0) != _winapi.WAIT_OBJECT_0
        finally:
            _winapi.CloseHandle(manija)
    try:
        with open(f"/proc/{pid}/stat") as f:
            return f.read().split(")")[-1].split()[0] != "Z"      # un zombi ya terminó: solo falta que lo recojan
    except OSError:
        return False


def _matar(pid):
    try:
        os.kill(pid, getattr(signal, "SIGKILL", signal.SIGTERM))     # en Windows SIGTERM es TerminateProcess
    except OSError:
        pass


@pytest.mark.skipif(sys.platform != "win32" and not Path("/proc").is_dir(), reason="Linux y Windows")
@pytest.mark.parametrize("camino,tarea", [("trabajador", "girar"), ("trabajador", "trancar"), ("previa", "trancar"),
                                          ("tarea", "trancar"), ("ayudante", "trancar")])
def test_muerto_el_padre_el_hijo_termina_en_plena_tarea(tmp_path, camino, tarea):
    (tmp_path / "sitecustomize.py").write_text(TAREAS, encoding="utf-8")
    marca = tmp_path / "hijo.pid"
    entorno = dict(os.environ, PYTHONPATH=os.pathsep.join((str(tmp_path), str(CLON))), TMPDIR=str(tmp_path),
                   TEMP=str(tmp_path), TMP=str(tmp_path))     # lo que el padre muerto no borra queda acá
    entorno.pop("OMNICAD_PREVIA_EN_VENTANA", None)     # conftest la pone en Windows y apaga el trabajador
    if camino == "ayudante":
        entorno["PRUEBA_MARCA"] = str(marca)
    real = hijo = None
    with subprocess.Popen([sys.executable, "-c", PADRE, camino, tarea, str(marca)], cwd=CLON,
                          stdout=subprocess.PIPE, text=True, env=entorno) as padre:
        try:
            real = int(padre.stdout.readline())     # en Windows el python del venv es un lanzador: este es el de verdad
            limite = time.monotonic() + 60
            while not marca.exists() and time.monotonic() < limite:
                assert padre.poll() is None, "el padre de la prueba se cayó"
                time.sleep(0.05)
            hijo = int(marca.read_text())
            time.sleep(0.3)                     # ya está adentro
            assert _vivo(hijo)
            _matar(real)
            limite = time.monotonic() + 5
            while _vivo(hijo) and time.monotonic() < limite:
                time.sleep(0.05)
            assert not _vivo(hijo), "el proceso aparte quedó huérfano calculando"
        finally:
            for pid in (hijo, real):
                if pid is not None:
                    _matar(pid)
            padre.kill()
