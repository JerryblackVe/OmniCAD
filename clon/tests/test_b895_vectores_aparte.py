# -*- coding: utf-8 -*-
"""B-895: editar un dibujo vectorial en la vista calcula en el proceso aparte desde otro hilo (`_cambio_aparte`, FL-3b);
antes `aplicar_cambio` confirmaba con `doc.reemplazar` en el hilo de la ventana y la trababa. Cancelar la espera deja el
documento y el dibujo como estaban."""
import threading
import time

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.nucleo import aislado
from omnicad.nucleo import geometria as geo
from omnicad.restricciones import Boceto
from omnicad.restricciones import objetos as ob
from omnicad.timeline import documento
from omnicad.timeline.documento import Documento
from omnicad.timeline.operaciones import OpBoceto
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal

from test_manipulacion_vectorial_ui import teclear


@pytest.fixture
def ventana(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(aislado, "UMBRAL_PREVUELO_PARAMETROS", 1)      # documento «grande»: todo cambio va aparte
    b = Boceto()
    oid = ob.crear(b, b.agregar_rectangulo((10, 10), (50, 30)), "Logo")
    doc = Documento()
    doc.agregar(OpBoceto("logo", "Logo", boceto=b, plano="XY"))
    assert api.llamar(api.Sesion(doc), "extrude", {"sketch": "logo", "profile": f"object:{oid}", "distance": 3})["ok"]
    v = VentanaPrincipal(doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1200, 800)
    v.show()
    app.processEvents()
    v.vectores.seleccionar("logo", [oid])
    yield v, oid
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()
    aislado.cerrar_trabajador()


def _esperar(v):
    limite = time.monotonic() + 60
    while v.timeline.espera.isVisible() and time.monotonic() < limite:
        QTest.qWait(20)
    assert not v.timeline.espera.isVisible()


@pytest.mark.parametrize("cancelar", [False, True])
def test_editar_el_dibujo_en_la_vista_calcula_aparte(ventana, cancelar, monkeypatch):
    v, oid = ventana
    hilos, calcular = [], documento.Documento.calcular_aparte
    monkeypatch.setattr(documento.Documento, "calcular_aparte",
                        lambda self, *a, **k: (hilos.append(threading.current_thread()), calcular(self, *a, **k))[1])
    lz, antes, deshacer = v.vectores.activo, v.doc.a_dict(), len(v.doc._deshacer)
    teclear(lz.objetos.panel.campos["ancho"], "80 mm")       # como una persona: escribe el ancho y Enter
    assert v.timeline.espera.isVisible()                    # calcula aparte: la ventana sigue viva
    if cancelar:
        v._espera.cancelado = True                          # Esc o «Cancelar» de la barra
    _esperar(v)
    assert hilos and threading.main_thread() not in hilos
    if cancelar:
        assert v.doc.a_dict() == antes and len(v.doc._deshacer) == deshacer
        assert ob.caja(lz.b, [oid]) == pytest.approx((10, 10, 50, 30))      # el dibujo volvió como estaba
    else:
        cuerpo = next(iter(v.doc.estado_final.cuerpos.values()))
        assert geo.volumen(cuerpo.forma) == pytest.approx(9600) and len(v.doc._deshacer) == deshacer + 1
        x0, _y0, x1, _y1 = ob.caja(v.doc.estado_final.bocetos["logo"].boceto, [oid])
        assert x1 - x0 == pytest.approx(80)
        assert all(r.estado == "ok" for r in v.doc.resultados)
