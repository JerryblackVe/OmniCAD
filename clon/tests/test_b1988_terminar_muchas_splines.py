# -*- coding: utf-8 -*-
"""B-1988: terminar un boceto de 1350 splines trababa ~1 s: cada redibujo volvía a interpolarlas todas, aunque fueran las
mismas que el editor ya había dibujado. La interpolación se recuerda por sus datos exactos."""
import time

import numpy as np
import pytest
from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.nucleo import aislado
from omnicad.restricciones import boceto_primitivas as BP
from omnicad.restricciones.boceto import Boceto
from omnicad.restricciones.solver import resolver
from omnicad.ui import visor3d
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


def _puntos(i):
    return [(6.0 * i, 0.0), (6.0 * i + 1.5, 2.0), (6.0 * i + 3, -1.0), (6.0 * i + 4, 1.5)]


def _contar(monkeypatch):
    llamadas, original = [], BP.interpolar_spline
    monkeypatch.setattr(BP, "interpolar_spline", lambda *a: llamadas.append(a) or original(*a))
    return llamadas


def _sin_recordar(b):
    BP._AJUSTES.clear()
    return b.geometria()


def _boceto():
    b = Boceto()
    abierta = b.agregar_spline(_puntos(0))
    b.agregar_spline(_puntos(1) + [(9.0, -4.0)], cerrada=True)
    con_manija = b.agregar_spline(_puntos(2))
    b.activar_manija(con_manija, b.curvas[con_manija].pts[1], angulo=60.0, largo=2.0)
    return b, abierta, con_manija


def test_la_geometria_recordada_es_la_misma_sobre_un_boceto_ya_modificado(monkeypatch):
    BP._AJUSTES.clear()
    b, abierta, con_manija = _boceto()
    antes = b.geometria()
    llamadas = _contar(monkeypatch)
    assert b.geometria() == antes and not llamadas
    # un paso anterior lo modifica: una cota mueve la abierta y se gira la manija de la otra
    cota = b.agregar_cota("distancia", [b.curvas[abierta].pts[0], b.curvas[abierta].pts[3]], "7")
    assert resolver(b, {cota: 7.0}).ok
    punta = b.curvas[con_manija].manijas[0][1]
    b.puntos[punta].y += 1.0
    recordada = b.geometria()
    assert recordada != antes
    assert recordada == _sin_recordar(b)                     # igual a la de interpolar todo de nuevo, bit a bit
    assert Boceto.desde_dict(b.a_dict()).geometria() == recordada


def test_dos_splines_con_los_mismos_puntos_no_se_confunden():
    BP._AJUSTES.clear()
    b = Boceto()
    for cerrada, grado in ((False, 5), (True, 5), (False, 3), (True, 3)):
        b.curvas[b.agregar_spline(_puntos(0), cerrada=cerrada)].grado = grado      # cúbica: la de un archivo viejo
    recordada = b.geometria()
    for i, c in enumerate(b.curvas.values()):
        BP._AJUSTES.clear()
        assert b.primitivas(c.id) == [recordada[i]]
    assert len({p[2] for p in recordada}) == 4


def test_si_los_datos_no_sirven_de_clave_se_interpola_igual(monkeypatch):
    b, *_ = _boceto()
    esperada = _sin_recordar(b)
    coords = Boceto.coords
    monkeypatch.setattr(Boceto, "coords", lambda self, p: list(coords(self, p)))
    BP._AJUSTES.clear()
    assert b.geometria() == esperada and not BP._AJUSTES


def test_lo_recordado_tiene_tope_y_el_solver_no_lo_llena(monkeypatch):
    BP._AJUSTES.clear()
    monkeypatch.setattr(BP, "_puntos_guardados", 0)
    monkeypatch.setattr(BP, "TOPE_PUNTOS_AJUSTE", 10)
    b = Boceto()
    ids = [b.agregar_spline(_puntos(i)) for i in range(5)]
    BP.primitivas_entidad(b.curvas[ids[0]], b.coords)        # como el solver: sin recordar
    assert not BP._AJUSTES
    b.geometria()
    assert len(BP._AJUSTES) <= 2 and BP._puntos_guardados <= 10


@pytest.fixture
def ventana(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(aislado, "UMBRAL_PREVUELO_PARAMETROS", 1)      # documento «grande»: el cálculo va aparte
    s = api.Sesion()
    assert api.llamar(s, "create_sketch", {"plane": "XY"})["ok"]
    for i in range(20):
        s.doc.operaciones[-1].boceto.agregar_spline(_puntos(i))
    s.doc.recalcular()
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


def test_terminar_no_vuelve_a_interpolar_las_splines(ventana, monkeypatch):
    boceto = ventana.doc.operaciones[-1]
    ventana.editar_operacion(boceto.id)
    lz = ventana.modo_boceto.lienzo
    lz.aplicar_cambio(lambda: lz.b.agregar_linea((0, 20), (30, 20)))
    llamadas = _contar(monkeypatch)
    deshacer = len(ventana.doc._deshacer)
    ventana.modo_boceto.terminar()
    limite = time.monotonic() + 60
    while (ventana.modo_boceto.activo or len(ventana.doc._deshacer) == deshacer) and time.monotonic() < limite:
        QTest.qWait(20)
    QTest.qWait(100)
    br = ventana.doc.estado_final.bocetos[boceto.id]
    assert len(br.boceto.curvas) == 21 and not llamadas
    dibujado = visor3d.polilineas_boceto(br)
    BP._AJUSTES.clear()
    visor3d._MUESTRAS.clear()
    br._polilineas = None
    de_nuevo = visor3d.polilineas_boceto(br)                   # la imagen es la misma que interpolando todo otra vez
    assert len(dibujado) == 21 and all(np.array_equal(a, z) for a, z in zip(dibujado, de_nuevo, strict=True))
