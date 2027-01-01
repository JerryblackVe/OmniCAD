# -*- coding: utf-8 -*-
"""Auditoría de Mover, chicas: «Componentes» pide un componente, la instrucción no sale cortada y aceptar sin mover
nada no crea un paso."""
import pytest
from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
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


def test_al_pasar_a_componentes_el_boton_pide_un_componente(ventana):
    p = ventana.ejecutar_comando(CATALOGO["mover_copiar"]())
    combo = p.widgets["objeto"]
    combo.setCurrentIndex(combo.findData("componentes"))
    QTest.qWait(30)
    assert p.filas_sel["cuerpos"].boton.text() == "Elegir componente"


def test_una_instruccion_larga_no_se_corta(ventana):
    p = ventana.ejecutar_comando(CATALOGO["mover_copiar"]())
    texto = "Indicá una distancia o un ángulo, no cero. " * 3
    p._mostrar(texto, tipo="instruccion")
    assert p.mensaje.text() == texto
    p._mostrar(texto, tipo="error")
    assert p.mensaje.text() != texto          # el error sigue en un renglón (B-1195)


@pytest.mark.parametrize("tipo", ["punto_a_punto", "punto_a_posicion"])
def test_sin_desplazamiento_no_se_acepta(ventana, tipo):
    estado = ventana.doc.estado_en(ventana.doc.marcador)
    cid, cuerpo = next(iter(estado.cuerpos.items()))
    vertice = referencias.subformas(cuerpo.forma, "vertice")[0]
    hit = hit_desde_ref(referencias.referencia(cid, vertice, cuerpo.forma), estado)
    p = ventana.ejecutar_comando(CATALOGO["mover_copiar"]())
    p.set_valor("cuerpos", [{"ref": {"tipo": "cuerpo", "cuerpo": cid}}])
    p.set_valor("tipo", tipo)
    p.set_valor("origen", [hit])
    if tipo == "punto_a_punto":
        p.set_valor("destino", [hit])
    else:
        p.comando.al_elegir(p, "origen")      # P-709: la posición nace en el punto elegido
    p._t_previa.stop()
    p._calcular_previa(en_ventana=True)
    assert not p.boton_ok.isEnabled()
    assert "no hay nada que mover" in p.mensaje.text()


def test_en_trasladar_el_clic_siguiente_es_la_direccion(ventana):
    cid = next(iter(ventana.doc.estado_final.cuerpos))
    p = ventana.ejecutar_comando(CATALOGO["mover_copiar"]())
    p.set_valor("cuerpos", [{"ref": {"tipo": "cuerpo", "cuerpo": cid}}])
    p.set_valor("tipo", "traslacion")
    assert p.activa.clave == "direccion"
