# -*- coding: utf-8 -*-
"""CAZA-UI2: al reabrir Ensamblar › Unión después de cancelar con un valor malo, el ícono fx del campo nuevo sigue
vivo (antes `addAction(ícono, posición)` traía un envoltorio viejo y `setText` fallaba con «QAction already deleted»)."""
import pytest
import shiboken6
from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.nucleo import referencias as refs
from omnicad.ui.comando import hit_desde_ref
from omnicad.ui.comandos import CATALOGO
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


@pytest.fixture
def ventana(tmp_path):
    app = QApplication.instance() or QApplication([])
    s = api.Sesion()
    base = api.llamar(s, "create_box", {"length": 100, "width": 60, "height": 10})["result"]["bodies_created"][0]["id"]
    eje = api.llamar(s, "create_cylinder", {"radius": 5, "height": 40, "x": 200})["result"]["bodies_created"][0]["id"]
    api.llamar(s, "create_component", {"bodies": [base], "grounded": True})
    api.llamar(s, "create_component", {"bodies": [eje]})
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    app.processEvents()
    yield v, base, eje
    if v.panel is not None:
        v.panel.cancelar()
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()


def _arriba(v, cid):
    forma = v.doc.estado_final.cuerpos[cid].forma
    cara = max(refs.subformas(forma, "cara"), key=lambda c: refs.firma(c)["centro"][2])
    return hit_desde_ref(refs.referencia(cid, cara, forma), v.doc.estado_final)


def test_reabrir_union_tras_cancelar_un_valor_malo(ventana):
    ventana, base, eje = ventana
    for malo in ("abc", "xyz mm", "1e12 mm"):
        p = ventana.ejecutar_comando(CATALOGO["union"]())
        QTest.qWait(150)                            # el panel anterior se borra acá
        for clave, cid in (("origen1", eje), ("origen2", base)):
            p._activar(next(c for c in p.campos if c.clave == clave))
            p._elegida(_arriba(ventana, cid))
        p.set_valor("tipo", "revolucion")
        campo = p.widgets["dx"]
        assert shiboken6.isValid(campo.accion_fx)
        p.set_valor("dx", malo)                     # antes: RuntimeError en el 2.º
        assert campo.text() == malo
        p._t_previa.stop()
        p._calcular_previa()
        p.cancelar()
