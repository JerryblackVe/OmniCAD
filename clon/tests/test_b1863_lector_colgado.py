# -*- coding: utf-8 -*-
"""B-1863: un STEP o IGES que deja al lector de OpenCascade sin volver (y sin soltar el GIL) se corta en un plazo según
su tamaño, con un aviso de un renglón; un archivo bueno no se corta."""
import os
import time
from pathlib import Path

import pytest

from omnicad.io_archivos import abrir_externo
from omnicad.nucleo import aislado
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import intercambio

CLON = Path(__file__).resolve().parents[1]
CORTO = "from omnicad.nucleo import intercambio\nintercambio.PLAZO_LECTURA = 3\n"
# El lector cambiado por uno que hace lo del archivo alterado: una llamada C que no suelta el GIL y no vuelve
COLGADO = CORTO + """
import ctypes
import sys

class Colgado:
    def SetNameMode(self, x): pass
    def SetColorMode(self, x): pass
    def ReadFile(self, ruta):
        if sys.platform == "win32":
            ctypes.PyDLL("kernel32").Sleep(120000)
        else:
            ctypes.PyDLL(None).sleep(120)

intercambio.STEPControl_Reader = intercambio.STEPCAFControl_Reader = intercambio.IGESControl_Reader = Colgado
"""


@pytest.fixture
def hijos(tmp_path, monkeypatch):
    """Los procesos aparte que abra la prueba cargan `codigo` al arrancar (el de la prueba, no)."""
    def preparar(codigo):
        (tmp_path / "sitecustomize.py").write_text(codigo, encoding="utf-8")
        monkeypatch.setenv("PYTHONPATH", os.pathsep.join((str(tmp_path), str(CLON))))
    aislado.cerrar_trabajador()
    yield preparar
    aislado.cerrar_trabajador()


def _archivos(tmp_path):
    step, iges = tmp_path / "pieza.step", tmp_path / "pieza.igs"
    intercambio.escribir_step(geo.caja(1, 2, 3), step)
    intercambio.escribir_iges(geo.caja(1, 2, 3), iges)
    return step, iges


@pytest.mark.parametrize("lector,archivo", [(intercambio.leer_step, 0), (intercambio.leer_step_estructura, 0),
                                            (intercambio.leer_iges, 1)])
def test_b1863_el_ensayo_corta_al_lector_que_no_vuelve(tmp_path, hijos, lector, archivo):
    ruta = _archivos(tmp_path)[archivo]
    hijos(COLGADO)
    inicio = time.monotonic()
    with pytest.raises(geo.ErrorGeometria, match="no terminó de leerlo y se cortó") as fallo:
        lector(ruta)
    assert time.monotonic() - inicio < 30
    assert "\n" not in str(fallo.value)


def test_b1863_abrir_como_la_ventana_avisa_en_un_renglon_y_el_siguiente_anda(tmp_path, hijos):
    """Con `esperar` (la ventana) el STEP se lee directo en el proceso aparte, sin ensayo: tope de 900 s antes."""
    step, _ = _archivos(tmp_path)
    hijos(COLGADO)
    inicio = time.monotonic()
    with pytest.raises(abrir_externo.ErrorAbrir) as fallo:
        abrir_externo.documento_desde_archivo(step, esperar=lambda s: None)
    assert time.monotonic() - inicio < 30
    assert str(fallo.value) == "No se pudo leer pieza.step: El lector no terminó de leerlo y se cortó."
    hijos(CORTO)
    aislado.cerrar_trabajador()
    doc, _ = abrir_externo.documento_desde_archivo(step, esperar=lambda s: None)
    assert sum(geo.volumen(c.forma) for c in doc.estado_final.cuerpos.values()) == pytest.approx(6)


def test_b1863_la_lectura_que_termina_apaga_el_reloj(tmp_path, hijos, monkeypatch):
    monkeypatch.setattr(aislado, "TRABAJADOR", True)       # el conftest lo apaga en Windows (B-418)
    step, _ = _archivos(tmp_path)
    hijos(CORTO)
    intercambio.leer_step(step)
    proceso = aislado._trabajador.proceso
    time.sleep(4.5)                                         # pasado el plazo de 3 s
    assert proceso.poll() is None


def test_b1863_el_plazo_crece_con_el_archivo(tmp_path):
    chico, grande = tmp_path / "chico.step", tmp_path / "grande.step"
    chico.write_bytes(b"x" * 15_000)
    with grande.open("wb") as f:
        f.truncate(175_000_000)
    assert intercambio.plazo_lectura(chico) == pytest.approx(60, abs=1)
    assert intercambio.plazo_lectura(grande) == pytest.approx(585, abs=1)      # medido: 61 s con 175 MB válidos
