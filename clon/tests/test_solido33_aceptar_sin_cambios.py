"""SOLIDO-33: abrir un diseño viejo (con rieles o cerrado) y Aceptar sin tocar nada no cambia la pieza."""
import time

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication
from test_solido31_rieles_viejos import _como_antes, _con_rieles, _cuerpo
from test_b1965_solevacion_rieles import Pieza

from omnicad.api import llamar
from omnicad.nucleo import geometria as geo
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


def _anillo():
    d = Pieza()
    d.L("loft", closed=True, sketches=[d.boceto([{"type": "circle", "center": [x, 0], "radius": 5}], plano=plano)
                                       for plano, x in (("XZ", 30), ("YZ", 30), ("XZ", -30), ("YZ", -30))])
    return d


CASOS = {"rieles": (lambda: _con_rieles((0, 180), (16, 10)), 14603.57), "cerrada": (_anillo, 15957.3)}


@pytest.fixture
def ventana(tmp_path):
    app = QApplication.instance() or QApplication([])
    v = []

    def abrir(doc):
        v.append(VentanaPrincipal(doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat))))
        v[-1].show()
        return v[-1]
    yield abrir
    for w in v:
        if w.panel is not None:
            w.panel.cancelar()
        w.doc.modificado = False
        w.close()
        w.deleteLater()
    app.processEvents()


def _aceptar(v):
    """Aceptar puede calcular aparte y volver a llamarse solo: se espera a que la tarjeta se cierre."""
    v.panel.aceptar()
    fin = time.monotonic() + 60
    while v.panel is not None and time.monotonic() < fin:
        QApplication.processEvents()
        time.sleep(0.01)
    assert v.panel is None, v.panel.mensaje.text()


def _solevacion(doc):
    return next(o for o in doc.operaciones if o.TIPO == "solevacion")


@pytest.mark.parametrize("caso", CASOS)
def test_aceptar_sin_tocar_nada_conserva_la_pieza(ventana, caso):
    armar, volumen = CASOS[caso]
    v = ventana(_como_antes(armar().s.doc))
    v.editar_operacion(_solevacion(v.doc).id)
    _aceptar(v)
    assert _solevacion(v.doc).p["version_solevacion"] == 1
    assert geo.volumen(_cuerpo(v.doc)) == pytest.approx(volumen, rel=1e-4)


def test_aceptar_despues_de_cambiar_algo_usa_las_reglas_de_hoy(ventana):
    armar, volumen = CASOS["rieles"]
    v = ventana(_como_antes(armar().s.doc))
    v.editar_operacion(_solevacion(v.doc).id)
    v.panel.set_valor("cadena", True)                 # estaba en False
    _aceptar(v)
    assert _solevacion(v.doc).p["version_solevacion"] == 4
    assert geo.volumen(_cuerpo(v.doc)) != pytest.approx(volumen, rel=1e-3)


def test_edit_feature_sin_cambios_no_renueva_la_version():
    d = _con_rieles((0, 180), (16, 10))
    d.s.doc = _como_antes(d.s.doc)
    paso = _solevacion(d.s.doc)
    r = llamar(d.s, "edit_feature", {"feature": paso.id, "params": {"cadena": paso.p["cadena"]}})
    assert r["ok"], r
    assert _solevacion(d.s.doc).p["version_solevacion"] == 1
    assert geo.volumen(_cuerpo(d.s.doc)) == pytest.approx(14603.57, rel=1e-4)
