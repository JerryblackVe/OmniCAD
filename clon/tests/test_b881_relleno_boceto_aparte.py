# -*- coding: utf-8 -*-
"""B-881: el relleno en vivo de un boceto pesado (detectar perfiles y mallarlos) trababa la ventana 0,3–2 s en cada
cambio, desde el temporizador del modo boceto. Ahora lo calcula el proceso aparte y la ventana solo recibe los
triángulos; si el proceso aparte falla, el camino de siempre."""
import time

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.nucleo import aislado
from omnicad.ui import modo_boceto
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


@pytest.fixture
def ventana(tmp_path):
    app = QApplication.instance() or QApplication([])
    s = api.Sesion()
    assert api.llamar(s, "create_sketch", {"plane": "XY"})["ok"]
    assert api.llamar(s, "draw_rectangle", {"x1": 0, "y1": 0, "x2": 1, "y2": 1})["ok"]
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    v.editar_operacion(next(o for o in s.doc.operaciones if o.TIPO == "boceto").id)
    b = v.modo_boceto.lienzo.b
    for k in range(modo_boceto.RELLENO_APARTE_CURVAS // 4):       # cuadrados sueltos: un boceto «pesado»
        x = 3.0 * (k + 1)
        for a, c in (((x, 0), (x + 2, 0)), ((x + 2, 0), (x + 2, 2)), ((x + 2, 2), (x, 2)), ((x, 2), (x, 0))):
            b.agregar_linea(a, c)
    yield v
    if v.modo_boceto.activo:
        v.modo_boceto.cancelar()
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()
    aislado.cerrar_trabajador()


def _esperar_relleno(v):
    limite = time.monotonic() + 90
    while v.modo_boceto._relleno is not None and time.monotonic() < limite:
        QTest.qWait(30)
    assert v.modo_boceto._relleno is None


def test_b881_el_relleno_de_un_boceto_pesado_no_se_calcula_en_la_ventana(ventana, monkeypatch):
    en_ventana = []
    monkeypatch.setattr(modo_boceto, "detectar_boceto", lambda *a: en_ventana.append(a) or [])
    ventana.modo_boceto._actualizar_perfiles()
    assert not en_ventana                                   # la detección no corre en el hilo de la ventana
    _esperar_relleno(ventana)
    assert len(ventana.visor._perfiles) == 6 * (modo_boceto.RELLENO_APARTE_CURVAS // 4 + 1)   # 2 triángulos por cuadrado


def test_b881_un_cambio_durante_el_calculo_vuelve_a_pedir_el_relleno(ventana):
    modo = ventana.modo_boceto
    modo._actualizar_perfiles()
    assert modo._relleno is not None
    modo.lienzo.b.agregar_linea((0, 5), (1, 5))
    modo.lienzo.b.agregar_linea((1, 5), (1, 6))
    modo.lienzo.b.agregar_linea((1, 6), (0, 5))
    modo._cambio()
    _esperar_relleno(ventana)                               # llega el viejo, se descarta y se pide el nuevo
    _esperar_relleno(ventana)
    assert len(ventana.visor._perfiles) == 6 * (modo_boceto.RELLENO_APARTE_CURVAS // 4 + 1) + 3


def test_b881_si_el_proceso_aparte_falla_el_relleno_se_hace_en_la_ventana(ventana, monkeypatch):
    class Falla:
        def __init__(self, *a, **k):
            pass

        def sondear(self):
            raise aislado.FalloInterno("se cayó")

        def cancelar(self):
            pass

    monkeypatch.setattr(aislado, "CalculoPendiente", Falla)
    ventana.modo_boceto._actualizar_perfiles()
    _esperar_relleno(ventana)
    assert len(ventana.visor._perfiles) == 6 * (modo_boceto.RELLENO_APARTE_CURVAS // 4 + 1)
