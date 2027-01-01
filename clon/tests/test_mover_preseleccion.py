# -*- coding: utf-8 -*-
"""Auditoría de Mover M2: elegir una cara o una arista y después abrir Mover/copiar mueve esa pieza."""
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
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    yield v
    v.doc.modificado = False
    v.close()
    app.processEvents()


@pytest.mark.parametrize("tipo, cuales", [("cara", "cara"), ("arista", "arista")])
def test_la_cara_o_arista_ya_elegida_mueve_su_pieza(ventana, tipo, cuales):
    estado = ventana.doc.estado_en(ventana.doc.marcador)
    cid, cuerpo = next(iter(estado.cuerpos.items()))
    hit = hit_desde_ref(referencias.referencia(cid, referencias.subformas(cuerpo.forma, cuales)[0], cuerpo.forma), estado)
    ventana._seleccionar([hit])
    p = ventana.ejecutar_comando(CATALOGO["mover_copiar"]())
    assert [h["ref"] for h in p.valores["cuerpos"]] == [{"tipo": "cuerpo", "cuerpo": cid}]
    assert not p.valores.get("pivote") and not p.valores.get("marco")
