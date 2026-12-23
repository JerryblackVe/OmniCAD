# -*- coding: utf-8 -*-
"""B-892: los gemelos de B-880 (crear operación base, limpiar boceto, insertar diseño, fijar componente e insertar malla)
calculan en el proceso aparte desde otro hilo (`_cambio_aparte`, FL-3b), no en el de la ventana, que se trababa."""
import threading
import time

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog

from omnicad import api
from omnicad.nucleo import aislado
from omnicad.timeline import documento
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal

STL = """solid t
facet normal 0 0 -1
outer loop
vertex 0 0 0
vertex 0 10 0
vertex 10 0 0
endloop
endfacet
facet normal 0 -1 0
outer loop
vertex 0 0 0
vertex 10 0 0
vertex 0 0 10
endloop
endfacet
facet normal -1 0 0
outer loop
vertex 0 0 0
vertex 0 0 10
vertex 0 10 0
endloop
endfacet
facet normal 1 1 1
outer loop
vertex 10 0 0
vertex 0 10 0
vertex 0 0 10
endloop
endfacet
endsolid t
"""


@pytest.fixture
def ventana(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(aislado, "UMBRAL_PREVUELO_PARAMETROS", 1)      # documento «grande»: todo cambio va aparte
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 40, "width": 40, "height": 10})["ok"]
    assert api.llamar(s, "create_sketch", {"plane": "XY"})["ok"]
    for _ in range(2):                                  # una línea repetida: «Limpiar boceto» tiene qué hacer
        assert api.llamar(s, "draw_line", {"start_x": 0, "start_y": 50, "end_x": 30, "end_y": 50})["ok"]
    assert api.llamar(s, "create_component", {"name": "Pieza"})["ok"]
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    yield v
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()
    aislado.cerrar_trabajador()


def _hacer(v, camino, tmp_path, monkeypatch):
    doc = v.doc
    if camino == "operacion_base":
        cuerpo = next(iter(doc.estado_final.cuerpos))
        v.seleccion = [{"ref": {"tipo": "cuerpo", "cuerpo": cuerpo}}]
        v.operacion_base()
    elif camino == "limpiar_boceto":
        v.editar_operacion(next(o.id for o in doc.operaciones if o.TIPO == "boceto"))
        v.modo_boceto.acciones["sk_limpiar"].trigger()
        assert v.modo_boceto.terminar()
    elif camino == "fijar_componente":
        v._accion_navegador("fijar_componente", next(o.id for o in doc.operaciones if o.TIPO == "componente"))
    elif camino == "insertar_diseno":
        otro = api.Sesion()
        assert api.llamar(otro, "create_box", {"length": 5, "width": 5, "height": 5})["ok"]
        assert api.llamar(otro, "save_document", {"path": str(tmp_path / "otro.omnicad")})["ok"]
        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (str(tmp_path / "otro.omnicad"), ""))
        v.insertar_diseno()
    else:
        (tmp_path / "t.stl").write_text(STL, encoding="utf-8")
        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (str(tmp_path / "t.stl"), ""))
        monkeypatch.setattr(QInputDialog, "getItem", lambda *a, **k: ("mm", True))
        v.insertar_malla()


@pytest.mark.parametrize("camino", ["operacion_base", "limpiar_boceto", "insertar_diseno", "insertar_malla"])
def test_cambio_calcula_aparte_fuera_del_hilo_de_la_ventana(ventana, camino, tmp_path, monkeypatch):
    hilos, original = [], documento.Documento.calcular_aparte
    monkeypatch.setattr(documento.Documento, "calcular_aparte",
                        lambda self, *a, **k: (hilos.append(threading.current_thread()), original(self, *a, **k))[1])
    antes = ventana.doc.a_dict()["operaciones"]
    _hacer(ventana, camino, tmp_path, monkeypatch)
    limite = time.monotonic() + 60
    while ventana.doc.a_dict()["operaciones"] == antes and time.monotonic() < limite:
        QTest.qWait(20)
    assert ventana.doc.a_dict()["operaciones"] != antes      # el cambio quedó en el documento
    assert hilos and threading.main_thread() not in hilos
    assert all(r.estado == "ok" for r in ventana.doc.resultados)


def test_fijar_componente_entre_pasos_baratos_se_calcula_sin_ir_aparte(ventana, tmp_path, monkeypatch):
    """P-444: Fijar componente con solo pasos baratos (cuerpos y componentes) no espera al proceso aparte; el cambio queda."""
    pedidos = []
    original = documento.Documento.calcular_aparte
    monkeypatch.setattr(documento.Documento, "calcular_aparte",
                        lambda self, *a, **k: (pedidos.append(a[0]), original(self, *a, **k))[1])
    antes = ventana.doc.a_dict()["operaciones"]
    _hacer(ventana, "fijar_componente", tmp_path, monkeypatch)
    limite = time.monotonic() + 60
    while ventana.doc.a_dict()["operaciones"] == antes and time.monotonic() < limite:
        QTest.qWait(20)
    assert ventana.doc.a_dict()["operaciones"] != antes and not pedidos
    assert all(r.estado == "ok" for r in ventana.doc.resultados)

