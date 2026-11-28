# -*- coding: utf-8 -*-
"""B-896: borrar pasos desde el timeline («Eliminar» y «Eliminar N pasos») o con «Borrar paso» del navegador calcula en
el proceso aparte desde otro hilo (`_cambio_aparte`, FL-3b); antes calculaba en el hilo de la ventana y la trababa."""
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
    for x in (0, 20, 40):
        assert api.llamar(s, "create_box", {"length": 5, "width": 5, "height": 5, "x": x})["ok"]
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    yield v
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()
    aislado.cerrar_trabajador()


@pytest.mark.parametrize("como", ["timeline", "varios", "navegador"])
def test_borrar_pasos_calcula_aparte(ventana, como, monkeypatch):
    hilos, calcular = [], documento.Documento.calcular_aparte
    monkeypatch.setattr(documento.Documento, "calcular_aparte",
                        lambda self, *a, **k: (hilos.append(threading.current_thread()), calcular(self, *a, **k))[1])
    borrar = ["op1", "op2"] if como == "varios" else ["op1"]
    deshacer = len(ventana.doc._deshacer)
    if como == "timeline":
        ventana.timeline.eliminar.emit("op1")                  # menú del paso › «Eliminar»
    elif como == "varios":
        ventana.timeline.eliminar_varios.emit(borrar)          # «Eliminar 2 pasos» (y Supr en el timeline)
    else:
        ventana._accion_navegador("borrar_paso", "op1")        # navegador › «Borrar paso»
    assert ventana.timeline.espera.isVisible()                # calcula aparte: la ventana sigue viva
    limite = time.monotonic() + 60
    while ventana.timeline.espera.isVisible() and time.monotonic() < limite:
        QTest.qWait(20)
    ids = {o.id for o in ventana.doc.operaciones}
    assert not ids & set(borrar) and "op3" in ids and len(ventana.doc._deshacer) == deshacer + 1
    assert all(r.estado == "ok" for r in ventana.doc.resultados)
    assert hilos and threading.main_thread() not in hilos
