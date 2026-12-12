# -*- coding: utf-8 -*-
"""P-477: «inspección limpia» (set_clean_inspection): sin rejilla ni paneles, y al salir todo vuelve como estaba."""
import numpy as np
import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.timeline.documento import Documento
from omnicad.ui.comandos import CATALOGO
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.puente import conectar_sesion
from omnicad.ui.ventana import VentanaPrincipal


def llamar(sesion, nombre, esperado=None, **args):
    r = api.llamar(sesion, nombre, args)
    if esperado:
        assert not r["ok"] and r["error_kind"] == esperado, r
    else:
        assert r["ok"], r
    return r.get("result")


@pytest.fixture
def ventana(tmp_path):
    app = QApplication.instance() or QApplication([])
    v = VentanaPrincipal(Documento(), prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1100, 750)
    v.show()
    app.processEvents()
    yield v
    v.doc.modificado = False
    v.close()


def estado(v):
    return {"rejilla": v.visor.config.rejilla, "camara": v.visor.config.camara, "seleccion": v.leer_seleccion(),
            "paneles": [not getattr(v, n).isHidden() for n in v._PANELES_LIMPIA],
            "R": v.visor.R.tolist(), "objetivo": v.visor.objetivo.tolist(), "distancia": v.visor.distancia}


def test_sin_ventana_no_hay_nada_que_limpiar():
    llamar(api.Sesion(), "set_clean_inspection", esperado="APP_NOT_RUNNING")


def test_oculta_todo_y_al_salir_vuelve_exacto(ventana):
    s = api.Sesion(ventana.doc)
    conectar_sesion(s, ventana)
    llamar(s, "create_box", length=40, width=20, height=10)
    ventana._actualizar()
    llamar(s, "select_entities", kind="face", selector=">Z")
    ventana.timeline.hide()                                    # un panel que la persona ya había cerrado
    ventana.visor.config.rejilla = True
    ventana.visor.orbitar(60, 20)
    antes = estado(ventana)
    assert antes["seleccion"] and any(antes["paneles"]) and not antes["paneles"][3]      # algo elegido, algo a la vista, timeline cerrado
    deshacer, ventana.doc.modificado = len(ventana.doc._deshacer), False

    assert llamar(s, "set_clean_inspection") == {"active": True}
    ahora = estado(ventana)
    assert ahora["rejilla"] is False and ahora["seleccion"] == [] and not any(ahora["paneles"])
    assert ventana.acciones["inspeccion_limpia"].isChecked() and not ventana.tira.isVisible()
    ventana.visor.orbitar(80, 30)                              # mirar la pieza desde otro lado no se pierde la salida
    ventana.visor.acercar(5)

    assert llamar(s, "set_clean_inspection", active=False) == {"active": False}
    despues = estado(ventana)
    assert despues["paneles"] == antes["paneles"] and despues["rejilla"] is True
    assert despues["camara"] == antes["camara"] and despues["seleccion"] == antes["seleccion"]
    assert np.allclose(despues["R"], antes["R"]) and np.allclose(despues["objetivo"], antes["objetivo"])
    assert despues["distancia"] == pytest.approx(antes["distancia"])
    assert not ventana.acciones["inspeccion_limpia"].isChecked()
    assert len(ventana.doc._deshacer) == deshacer and not ventana.doc.modificado       # no ensucia el diseño


def test_repetir_no_pisa_lo_guardado(ventana):
    """Entrar dos veces seguidas no guarda el estado ya limpio: la salida vuelve al de antes de la primera."""
    s = api.Sesion(ventana.doc)
    conectar_sesion(s, ventana)
    ventana.visor.config.rejilla = True
    llamar(s, "set_clean_inspection")
    llamar(s, "set_clean_inspection")
    llamar(s, "set_clean_inspection", active=False)
    llamar(s, "set_clean_inspection", active=False)
    assert ventana.visor.config.rejilla and not ventana.navegador.isHidden()


def test_esc_sale_y_con_un_comando_abierto_no_entra(ventana):
    s = api.Sesion(ventana.doc)
    conectar_sesion(s, ventana)
    panel = ventana.ejecutar_comando(CATALOGO["caja"]())
    QApplication.processEvents()
    llamar(s, "set_clean_inspection", esperado="APP_BUSY")
    ventana._alternar_limpia(True)                             # el botón del menú tampoco: avisa y se desmarca
    ventana.acciones["inspeccion_limpia"].setChecked(False)
    panel.cancelar()
    QApplication.processEvents()

    llamar(s, "set_clean_inspection")
    QTest.keyClick(ventana, Qt.Key_Escape)
    assert ventana._limpia is None and not ventana.timeline.isHidden() and not ventana.navegador.isHidden()
