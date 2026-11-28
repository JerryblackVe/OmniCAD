# -*- coding: utf-8 -*-
"""B-880: Terminar boceto en un documento que calcula en el proceso aparte no congela la ventana: el cálculo y su
rearmado (`calculo_aislado._leer_calculo`) van en otro hilo, como Aceptar de un comando (FL-3b). Antes iban en el
hilo de la ventana: 2,35 s trabada con un boceto de 1350 splines."""
import threading
import time

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.nucleo import aislado
from omnicad.timeline import documento
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


@pytest.fixture
def ventana(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(aislado, "UMBRAL_PREVUELO_PARAMETROS", 1)      # documento «grande»: todo cambio va aparte
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 40, "width": 40, "height": 10})["ok"]
    assert api.llamar(s, "create_sketch", {"plane": "XY"})["ok"]
    assert api.llamar(s, "draw_rectangle", {"x1": 0, "y1": 0, "x2": 10, "y2": 10})["ok"]
    assert api.llamar(s, "extrude", {"sketch": "Boceto1", "distance": 5, "operation": "cut"})["ok"]
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    yield v
    if v.modo_boceto.activo:
        v.modo_boceto.cancelar()
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()
    aislado.cerrar_trabajador()


def test_terminar_boceto_calcula_aparte_fuera_del_hilo_de_la_ventana(ventana, monkeypatch):
    hilos, original = [], documento.Documento.calcular_aparte
    monkeypatch.setattr(documento.Documento, "calcular_aparte",
                        lambda self, *a, **k: (hilos.append(threading.current_thread()), original(self, *a, **k))[1])
    boceto = next(o for o in ventana.doc.operaciones if o.TIPO == "boceto")
    ventana.editar_operacion(boceto.id)
    assert ventana.modo_boceto.activo
    ventana.modo_boceto.lienzo.b.agregar_linea((0, 20), (30, 20))
    assert ventana.modo_boceto.terminar()
    limite = time.monotonic() + 60
    while len(ventana.doc.operacion(boceto.id).boceto.curvas) < 5 and time.monotonic() < limite:
        QTest.qWait(20)
    assert len(ventana.doc.operacion(boceto.id).boceto.curvas) == 5          # el rectángulo y la línea nueva
    assert hilos and threading.main_thread() not in hilos
    assert all(r.estado == "ok" for r in ventana.doc.resultados)
