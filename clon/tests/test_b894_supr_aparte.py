# -*- coding: utf-8 -*-
"""B-894: Supr con cuerpos elegidos calcula en el proceso aparte desde otro hilo (`_cambio_aparte`, FL-3b); antes
borraba en el hilo de la ventana y la trababa."""
import threading
import time

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from omnicad import api
from omnicad.nucleo import aislado
from omnicad.timeline import documento
from omnicad.ui.comando import hit_desde_ref
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


@pytest.fixture
def ventana(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(aislado, "UMBRAL_PREVUELO_PARAMETROS", 1)      # documento «grande»: todo cambio va aparte
    s = api.Sesion()
    for x in (0, 20, 40):
        assert api.llamar(s, "create_box", {"length": 5, "width": 5, "height": 5, "x": x})["ok"]
    assert api.llamar(s, "move_body", {"body": "op3.c1", "translate": [0, 0, 1]})["ok"]   # op3 queda con un dependiente
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    yield v
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()
    aislado.cerrar_trabajador()


@pytest.mark.parametrize("a_medias", [False, True])
def test_supr_calcula_aparte_y_no_repite_un_borrado_ya_hecho(ventana, a_medias, monkeypatch):
    """Sin `a_medias`: borrar dos cajas es UN cambio y se calcula en otro hilo. Con `a_medias`, además la tercera caja
    (tiene un dependiente) va con un paso «Quitar»: el borrado va en la ventana y el «Quitar» aparte; sin la transacción,
    al repetir las cajas ya no estaban y el «Quitar» nombraba cuerpos que no existen."""
    hilos, calcular = [], documento.Documento.calcular_aparte
    monkeypatch.setattr(documento.Documento, "calcular_aparte",
                        lambda self, *a, **k: (hilos.append(threading.current_thread()), calcular(self, *a, **k))[1])
    if a_medias:
        llamadas, prevuelo = [], documento.Documento._prevuelo_corresponde
        monkeypatch.setattr(documento.Documento, "_prevuelo_corresponde",
                            lambda self, *a, **k: bool(llamadas.append(1) or len(llamadas) > 1) and prevuelo(self, *a, **k))
    carteles = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: carteles.append(a[2]))    # sin bloquear la prueba
    estado = ventana.doc.estado_final
    ids = ["op1", "op2"] + (["op3"] if a_medias else [])
    ventana.seleccion = [hit_desde_ref({"tipo": "cuerpo", "cuerpo": f"{i}.c1"}, estado) for i in ids]
    antes = len(ventana.doc.operaciones)
    ventana.suprimir_seleccion()
    limite = time.monotonic() + 60
    while len(ventana.doc.operaciones) != antes - 2 + a_medias and time.monotonic() < limite:
        QTest.qWait(20)
    ops = ventana.doc.operaciones
    assert len(ops) == antes - 2 + a_medias and not {o.id for o in ops} & {"op1", "op2"} and not carteles
    assert all(r.estado == "ok" for r in ventana.doc.resultados)
    if a_medias:
        assert ops[-1].TIPO == "quitar" and ops[-1].p["cuerpos"] == ["op3.c1"]
    else:
        assert hilos and threading.main_thread() not in hilos


def test_b897_el_segundo_cambio_tambien_va_aparte(ventana, monkeypatch):
    """B-897: Supr de dos cajas sueltas y una con dependiente hace dos cambios (borrar y «Quitar»). Antes solo el primero
    iba a otro hilo; al repetir, el «Quitar» calculaba en el hilo de la ventana."""
    hilos, calcular = [], documento.Documento.calcular_aparte
    monkeypatch.setattr(documento.Documento, "calcular_aparte",
                        lambda self, *a, **k: (hilos.append(threading.current_thread()), calcular(self, *a, **k))[1])
    estado, deshacer = ventana.doc.estado_final, len(ventana.doc._deshacer)
    ventana.seleccion = [hit_desde_ref({"tipo": "cuerpo", "cuerpo": f"{i}.c1"}, estado) for i in ("op1", "op2", "op3")]
    ventana.suprimir_seleccion()
    limite = time.monotonic() + 60
    while (ventana.timeline.espera.isVisible() or len(ventana.doc._deshacer) == deshacer) and time.monotonic() < limite:
        QTest.qWait(20)
    ops = ventana.doc.operaciones
    assert not {o.id for o in ops} & {"op1", "op2"} and ops[-1].TIPO == "quitar" and ops[-1].p["cuerpos"] == ["op3.c1"]
    assert all(r.estado == "ok" for r in ventana.doc.resultados) and len(ventana.doc._deshacer) == deshacer + 1
    assert len(hilos) >= 2 and threading.main_thread() not in hilos


def test_b899_al_repetir_redibuja_una_sola_vez(ventana, monkeypatch):
    """B-899: al repetir Supr (borrar y «Quitar»), la ventana se redibuja una vez al final. Antes redibujaba el borrado ya
    hecho, otra vez al volver atrás porque el «Quitar» iba aparte, y una vez por cambio al adoptar los dos (4 veces)."""
    dibujos, set_modelo = [], ventana.visor.set_modelo
    monkeypatch.setattr(ventana.visor, "set_modelo", lambda e, *a, **k: (dibujos.append(e), set_modelo(e, *a, **k))[1])
    estado, deshacer = ventana.doc.estado_final, len(ventana.doc._deshacer)
    ventana.seleccion = [hit_desde_ref({"tipo": "cuerpo", "cuerpo": f"{i}.c1"}, estado) for i in ("op1", "op2", "op3")]
    ventana.suprimir_seleccion()
    dibujos.clear()                     # el que borra la selección al apretar Supr no cuenta
    limite = time.monotonic() + 60
    while (ventana.timeline.espera.isVisible() or len(ventana.doc._deshacer) == deshacer) and time.monotonic() < limite:
        QTest.qWait(20)
    ops = ventana.doc.operaciones
    assert not {o.id for o in ops} & {"op1", "op2"} and ops[-1].TIPO == "quitar"
    assert dibujos == [ventana.doc.estado_final]
