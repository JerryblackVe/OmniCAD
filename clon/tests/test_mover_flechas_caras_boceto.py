# -*- coding: utf-8 -*-
"""Auditoría de Mover M3: «Caras» y «Objetos del boceto» también tienen flechas para arrastrar."""
import numpy as np
import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication
from omnicad import api
from omnicad.nucleo import referencias
from omnicad.ui.comando import hit_desde_ref
from omnicad.ui.comandos import CATALOGO
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


@pytest.fixture
def ventana(tmp_path):
    app = QApplication.instance() or QApplication([])
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 10, "width": 10, "height": 10})["ok"]
    assert api.llamar(s, "create_sketch", {"plane": "XY", "name": "Suelto"})["ok"]
    assert api.llamar(s, "draw_line", {"start_x": 30, "start_y": 0, "end_x": 40, "end_y": 0})["ok"]
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    yield v
    v.doc.modificado = False
    v.close()
    app.processEvents()


def _abrir(ventana, objeto, hit):
    p = ventana.ejecutar_comando(CATALOGO["mover_copiar"]())
    p.set_valor("objeto", objeto)
    p.set_valor("caras" if objeto == "caras" else "bocetos", [hit])
    p.manipuladores.actualizar()
    return p, {m.ident: m for m in p.manipuladores.manips}


def test_las_caras_tienen_triada_en_su_centro(ventana):
    estado = ventana.doc.estado_en(ventana.doc.marcador)
    cid, cuerpo = next(iter(estado.cuerpos.items()))
    cara = max(referencias.subformas(cuerpo.forma, "cara"), key=lambda c: referencias.firma_cara(c)["centro"][2])
    hit = hit_desde_ref(referencias.referencia(cid, cara, cuerpo.forma), estado)
    _p, asas = _abrir(ventana, "caras", hit)
    assert np.allclose(asas["triada"].centro, referencias.firma_cara(cara)["centro"], atol=1e-4)
    assert asas["triada"].freno is None                  # no se frena contra su propio cuerpo


def test_las_curvas_del_boceto_tienen_triada(ventana):
    estado = ventana.doc.estado_en(ventana.doc.marcador)
    bid, br = next(iter(estado.bocetos.items()))
    curva = next(i for i, c in br.boceto.curvas.items())
    hit = hit_desde_ref({"tipo": "curva_boceto", "boceto": bid, "curva": curva}, estado)
    p, asas = _abrir(ventana, "bocetos", hit)
    assert np.allclose(asas["triada"].centro, (35, 0, 0), atol=1e-4)
    p.manipuladores.escribir({"dx": 5.0})
    p._t_previa.stop()
    p._calcular_previa(en_ventana=True)
    assert p.boton_ok.isEnabled()
