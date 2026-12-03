# -*- coding: utf-8 -*-
"""B-461 / P-78: editar una rosca modelada desde la ventana, como una persona (doble clic en el timeline, cambiar la mano,
Aceptar). La ventana no se traba más de 1 s: si el cálculo sigue, se ve la barra «Calculando…» con Cancelar abajo."""
import time

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import aislado
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


def _volumen(v):
    return sum(geo.volumen(c.forma) for c in v.doc.estado_final.cuerpos.values())


def _mano(v, op_id):
    return next(o.p.get("mano") for o in v.doc.operaciones if o.id == op_id)


@pytest.fixture
def ventana(tmp_path):
    app = QApplication.instance() or QApplication([])
    s = api.Sesion()
    assert api.llamar(s, "create_cylinder", {"radius": 5, "height": 30})["ok"]
    assert api.llamar(s, "create_thread", {"faces": "%CYLINDER", "thread": "M10", "modeled": True})["ok"]
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    yield v
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()
    aislado.cerrar_trabajador()


def test_editar_rosca_no_traba_la_ventana_y_muestra_el_progreso(ventana):
    v = ventana
    rosca = next(o for o in v.doc.operaciones if o.TIPO == "rosca")
    volumen = _volumen(v)
    v.editar_operacion(rosca.id)
    q = v.panel
    q.set_valor("mano", "izquierda")
    vistos = []
    t0 = time.monotonic()
    QTest.mouseClick(q.boton_ok, Qt.LeftButton)
    trabada = time.monotonic() - t0
    limite = time.monotonic() + 60
    while _mano(v, rosca.id) != "izquierda" and time.monotonic() < limite:
        vistos.append(v.timeline.espera.isVisible())
        QTest.qWait(20)
    total = time.monotonic() - t0
    print(f"trabada {trabada:.2f} s, total {total:.2f} s, barra vista {any(vistos)}")
    assert _mano(v, rosca.id) == "izquierda"      # editar reemplaza el paso: se busca por id
    assert trabada <= 1.0, f"la ventana quedó trabada {trabada:.2f} s al aceptar"
    if total > 1.0:          # tardó más de 1 s: la barra de progreso estuvo a la vista
        assert any(vistos)
    assert all(r.estado == "ok" for r in v.doc.resultados)
    assert _volumen(v) == pytest.approx(volumen, rel=1e-3)
