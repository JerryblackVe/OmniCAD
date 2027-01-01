# -*- coding: utf-8 -*-
"""B-2583: «Apoyar en el plano» sin elegir nada no deja un paso que no mueve nada: pide elegir la pieza."""
import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication
from omnicad import api
from omnicad.ui.comandos import CATALOGO
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


@pytest.fixture
def abrir(tmp_path):
    app, hechas = QApplication.instance() or QApplication([]), []

    def _abrir(*alturas):
        s = api.Sesion()
        for i, z in enumerate(alturas):
            assert api.llamar(s, "create_box", {"length": 10, "width": 10, "height": 10, "x": 30 * i})["ok"]
            if z:
                r = api.llamar(s, "move_body", {"body": list(s.doc.estado_final.cuerpos)[-1], "translate": [0, 0, z]})
                assert r["ok"], r
        v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
        v.show()
        hechas.append(v)
        p = v.ejecutar_comando(CATALOGO["apoyar"]())
        p._t_previa.stop()
        p._calcular_previa(en_ventana=True)
        return p
    yield _abrir
    for v in hechas:
        v.doc.modificado = False
        v.close()
    app.processEvents()


@pytest.mark.parametrize("alturas, mensaje", [((0, 20), "Elegí la pieza que querés bajar al piso."),
                                              ((0, 0), "Las piezas ya están apoyadas en el piso.")])
def test_sin_elegir_y_sin_nada_que_mover_aceptar_queda_gris(abrir, alturas, mensaje):
    p = abrir(*alturas)
    assert p.mensaje.text() == mensaje
    assert not p.boton_ok.isEnabled()


def test_conjunto_que_flota_entero_si_baja(abrir):
    assert abrir(20, 30).boton_ok.isEnabled()
