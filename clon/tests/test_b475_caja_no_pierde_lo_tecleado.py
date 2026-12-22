# -*- coding: utf-8 -*-
"""B-475: lo tecleado en la caja de valor del visor (la que toma el teclado sola) no se pierde: ni al salir de la caja
o hacer clic en Aceptar sin Enter, ni el primer dígito al escribir rápido con el teclado en la vista. Sobre un cilindro:
un cuerpo curvo ya modificado por un empalme, así la previa va en el proceso aparte («Calculando…»). Eventos simulados."""
import time

import pytest
from PySide6.QtCore import QCoreApplication, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.nucleo import referencias as refs
from omnicad.ui import comando
from omnicad.ui.comando import hit_desde_ref
from omnicad.ui.comandos import CATALOGO
from omnicad.ui.comandos.modificar import Chaflan, Empalme
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


@pytest.fixture
def ventana(tmp_path, monkeypatch):
    monkeypatch.setattr(comando, "PREVIA_APARTE", True)
    s = api.Sesion()
    for nombre, args in (("create_cylinder", dict(diameter=80, height=40, name="C")),
                         ("fillet", dict(body="C", edges="<Z", radius="3 mm"))):
        assert api.llamar(s, nombre, args)["ok"]
    app = QApplication.instance() or QApplication([])
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    v.activateWindow()
    assert QTest.qWaitForWindowActive(v)
    yield v
    if v.panel is not None:
        v.panel.cancelar()
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()


def _abrir(v, clase):
    """El comando con la arista de arriba elegida, la previa pedida y la caja de valor con el teclado."""
    cid, cuerpo = next(iter(v.doc.estado_final.cuerpos.items()))
    arriba = max(refs.subformas(cuerpo.forma, "arista"), key=lambda s: refs.firma(s)["medio"][2])
    p = v.ejecutar_comando(clase())
    p.set_valor("aristas", [{"ref": refs.referencia(cid, arriba, cuerpo.forma)}])
    p._t_previa.stop()
    p._calcular_previa()
    caja = p.manipuladores.cajas["radio" if clase is Empalme else "distancia"]
    QTest.qWait(20)
    assert caja.hasFocus() and p._hijo_previa is not None     # «Calculando…»
    return p, caja


def _ultimo(v):
    fin = time.monotonic() + 30                  # Aceptar puede calcular aparte
    while v.panel is not None and time.monotonic() < fin:
        QTest.qWait(20)
    assert v.panel is None
    op = v.doc.operaciones[-1]
    return op.TIPO, op.p.get("radio" if op.TIPO == "empalme" else "distancia")


@pytest.mark.parametrize("clase,tipo", [(Empalme, "empalme"), (Chaflan, "chaflan")])
def test_teclear_en_la_caja_y_clic_en_aceptar_usa_lo_tecleado(ventana, clase, tipo):
    p, caja = _abrir(ventana, clase)
    QTest.keyClicks(caja, "5")
    QTest.mouseClick(p.boton_ok, Qt.LeftButton)
    assert _ultimo(ventana) == (tipo, "5 mm")


def test_aceptar_sin_cambio_de_foco_usa_lo_tecleado(ventana):
    """macOS: el botón no toma el foco al hacer clic, así que la caja no avisa que salió."""
    p, caja = _abrir(ventana, Empalme)
    QTest.keyClicks(caja, "5")
    p.aceptar()
    assert _ultimo(ventana) == ("empalme", "5 mm")


def test_salir_de_la_caja_deja_lo_tecleado_en_el_campo(ventana):
    p, caja = _abrir(ventana, Empalme)
    QTest.keyClicks(caja, "4")
    ventana.visor.setFocus()
    assert p.valores["radio"] == "4 mm" and caja.text() == "4 mm"


def test_salir_con_un_valor_que_no_se_entiende_lo_dice_y_no_acepta_el_de_antes(ventana):
    p, caja = _abrir(ventana, Empalme)
    QTest.keyClicks(caja, "5x(")
    ventana.visor.setFocus()
    p.aceptar()
    assert p.valores["radio"] == "5x(" and not p.boton_ok.isEnabled() and ventana.panel is p
    assert ventana.doc.operaciones[-1].p.get("radio") == "3 mm"     # no se agregó otro paso


def test_teclear_rapido_con_el_teclado_en_la_vista_no_pierde_el_primer_digito(ventana):
    p, caja = _abrir(ventana, Empalme)
    ventana.visor.setFocus()
    QCoreApplication.processEvents()
    for digito in "15":                                   # va a la caja; entre tecla y tecla corre el bucle
        QTest.keyClick(QApplication.focusWidget(), digito)
        QTest.qWait(20)
    assert caja.text() == "15"


def test_alt_tab_o_el_menu_no_pisan_lo_tecleado(ventana):
    """El foco se va y vuelve a la misma caja: ni se aplica ni se pisa."""
    p, caja = _abrir(ventana, Empalme)
    QTest.keyClicks(caja, "7")
    for razon in (Qt.ActiveWindowFocusReason, Qt.PopupFocusReason):
        ventana.visor.setFocus(razon)
        assert caja.text() == "7" and p.valores["radio"] == "1 mm"
        caja.setFocus(razon)
        QTest.qWait(20)
        assert caja.text() == "7" and not caja.hasSelectedText()


def test_sincronizar_con_la_ventana_inactiva_no_pisa_lo_tecleado(ventana):
    """Alt+Tab mientras calcula: la previa que llega sincroniza las cajas y la tecleada no tiene el foco."""
    p, caja = _abrir(ventana, Empalme)
    QTest.keyClicks(caja, "7")
    ventana.visor.setFocus(Qt.ActiveWindowFocusReason)
    p.manipuladores.sincronizar_cajas()
    assert caja.text() == "7"
    p.aceptar()                                                 # y Aceptar lo usa
    assert _ultimo(ventana) == ("empalme", "7 mm")


def test_los_digitos_vuelven_a_ser_atajos_sin_caja_a_la_vista(ventana):
    p, caja = _abrir(ventana, Empalme)
    ventana.visor.setFocus()
    p.manipuladores.ocultar(True)
    usados = []
    ventana.acciones["sel_ventana"].triggered.connect(lambda *_: usados.append(1))
    QTest.keyClick(ventana.visor, "1")
    assert usados


@pytest.mark.parametrize("texto,cantidad", [("2*3", 6), ("2.6", 3)])
def test_una_cantidad_entera_tecleada_en_la_caja_no_lanza(ventana, texto, cantidad):
    cid = next(iter(ventana.doc.estado_final.cuerpos))
    p = ventana.ejecutar_comando(CATALOGO["patron_rectangular_3d"]())
    p.set_valor("cuerpos", [{"ref": {"tipo": "cuerpo", "cuerpo": cid}}])
    p.set_valor("dir1", [hit_desde_ref({"tipo": "eje", "id": "X"}, ventana.doc.estado_final)])
    QCoreApplication.processEvents()
    caja = p.manipuladores.cajas["n1"]
    caja.setFocus()
    caja.selectAll()
    QTest.keyClicks(caja, texto)
    ventana.visor.setFocus()
    assert p.valores["n1"] == cantidad
