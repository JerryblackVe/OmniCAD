# -*- coding: utf-8 -*-
"""FL-25: al abrir con la caché de otra versión, la vista previa y la verificación corren a la vez (en fila, la verificación
esperaba lo que tarda la previa: ~7 s con motor_impreso), y Cancelar mata el proceso aparte de la previa."""
import subprocess
import sys
import threading

import pytest
from test_ren16_abrir_sin_verificar import _cerrar, _esperar, _guardado, ventana  # noqa: F401 — fixtures de REN-16

from omnicad.io_archivos import proyecto
from omnicad.nucleo import aislado


def test_la_verificacion_empieza_mientras_la_previa_sigue_armandose(tmp_path, monkeypatch, ventana):  # noqa: F811
    ruta, _ = _guardado(tmp_path, monkeypatch)
    verificando, abrir, en_paralelo = threading.Event(), proyecto.abrir, []

    def previa_lenta(origen, esperar=None):
        en_paralelo.append(verificando.wait(10))     # la previa no termina hasta que la verificación arrancó
        return None

    def verificar(origen, *a, **k):
        verificando.set()
        return abrir(origen, *a, **k)

    monkeypatch.setattr(proyecto, "abrir_sin_verificar", previa_lenta)
    monkeypatch.setattr(proyecto, "abrir", verificar)
    ventana.abrir_ruta(str(ruta), aparte=True)
    _esperar(lambda: ventana.doc.ruta == str(ruta), 30)
    assert en_paralelo == [True]


def test_cancelar_mata_el_proceso_de_la_previa(monkeypatch):
    hijos = []
    popen = subprocess.Popen

    def anotar(*a, **k):
        hijos.append(popen(*a, **k))
        return hijos[-1]

    monkeypatch.setattr(aislado.subprocess, "Popen", anotar)

    def cortar(_segundos):
        if hijos:                                   # ya arrancó: recién ahora se cancela
            raise aislado.Cancelado("lo cancelaste")

    with pytest.raises(aislado.Cancelado):
        aislado._ejecutar([sys.executable, "-c", "import time; time.sleep(60)"], 60, cortar)
    assert len(hijos) == 1
    hijos[0].wait(10)
    assert hijos[0].poll() is not None              # murió: no sigue gastando CPU hasta el tope
