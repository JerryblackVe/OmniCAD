# -*- coding: utf-8 -*-
"""REN-10: Terminar un boceto que no cambió no recalcula el timeline (GRANDE: 1256 ms en frío, todo en el proceso
aparte para devolver lo mismo) ni deja un paso de deshacer vacío. Con un cambio, recalcula como siempre."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omnicad import api  # noqa: E402

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


@pytest.fixture(scope="module")
def ventana(tmp_path_factory):
    QApplication.instance() or QApplication([])
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    ruta = tmp_path_factory.mktemp("ren10") / "preferencias.ini"
    v = VentanaPrincipal(prefs=Preferencias(QSettings(str(ruta), QSettings.IniFormat)))
    v.resize(1400, 900)
    v.show()
    QTest.qWait(1)
    yield v
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    QTest.qWait(1)


@pytest.fixture
def v(ventana, monkeypatch):
    s = api.Sesion()
    assert api.llamar(s, "create_sketch", {"plane": "XY"})["ok"]
    assert api.llamar(s, "draw_rectangle", {"x1": 0, "y1": 0, "x2": 30, "y2": 20})["ok"]
    assert api.llamar(s, "draw_circle", {"center_x": 50, "center_y": 10, "radius": 5})["ok"]
    ventana.set_documento(s.doc)
    QTest.qWait(20)
    ventana.doc.modificado = False
    ventana.reemplazos = []
    original = ventana.doc.reemplazar
    monkeypatch.setattr(ventana.doc, "reemplazar", lambda *a, **k: (ventana.reemplazos.append(a[0]), original(*a, **k))[1])
    yield ventana
    if ventana.modo_boceto.activo:
        ventana.modo_boceto.cancelar()
    ventana.doc.modificado = False


def _editar(v):
    v.editar_operacion(v.doc.operaciones[-1].id)
    assert v.modo_boceto.activo


def test_terminar_sin_cambios_no_recalcula(v):
    pasos = len(v.doc.operaciones)
    _editar(v)
    assert v.modo_boceto.terminar()
    QTest.qWait(20)
    assert not v.modo_boceto.activo
    assert v.reemplazos == [] and not v.doc.modificado
    assert len(v.doc.operaciones) == pasos
    assert len(v.doc.estado_final.bocetos[v.doc.operaciones[-1].id].perfiles) == 2


def test_ruido_del_solver_no_es_un_cambio():
    from omnicad.ui.ventana import _casi_igual
    a = {"puntos": [{"x": 6.987239738705415, "y": -0.0005121160581069246}], "radio": 2.25, "ok": True}
    assert _casi_igual(a, {"puntos": [{"x": 6.987239738705416, "y": -0.0005121160581057762}], "radio": 2.25, "ok": True})
    assert not _casi_igual(a, {"puntos": [{"x": 6.987239738705416, "y": -0.0005121160581057762}], "radio": 2.2501, "ok": True})
    assert not _casi_igual(a, {"puntos": [], "radio": 2.25, "ok": True})
    assert not _casi_igual({"x": 1.0}, {"x": "1.0"})


def test_terminar_con_cambios_recalcula(v):
    curvas = len(v.doc.operaciones[-1].boceto.curvas)
    _editar(v)
    v.modo_boceto.lienzo.b.agregar_linea((0, 40), (30, 40))
    assert v.modo_boceto.terminar()
    QTest.qWait(20)
    assert v.reemplazos == [v.doc.operaciones[-1].id] and v.doc.modificado
    assert len(v.doc.operaciones[-1].boceto.curvas) == curvas + 1
