"""B-495: con la ventana grande la cinta no entra en modo compacto ni corta rótulos."""

import pytest
from PySide6.QtCore import Qt, QSettings, QSize
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QToolButton

from omnicad.ejemplo import crear_documento_ejemplo
from omnicad.ui.cinta import CORTOS
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


@pytest.fixture
def ventana(tmp_path):
    app = QApplication.instance() or QApplication([])
    v = VentanaPrincipal(crear_documento_ejemplo(), prefs=Preferencias(
        QSettings(str(tmp_path / "preferencias.ini"), QSettings.IniFormat)))
    v.show()
    QTest.qWaitForWindowExposed(v)
    app.processEvents()
    yield v
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()


def _botones(v, pestana):
    cinta = v.cinta
    if pestana == "BOCETO":
        cinta.mostrar_contextual("BOCETO")
    else:
        next(b for b in cinta.pestanas if b.toolTip() == pestana).click()
    QApplication.processEvents()
    return cinta.pila.currentWidget().findChildren(QToolButton, "boton_cinta")


@pytest.mark.parametrize("ancho", [1920, 1783])
@pytest.mark.parametrize("pestana", ["BOCETO", "SÓLIDO"])
def test_crear_conserva_todos_sus_iconos_y_ningun_rotulo_se_corta(ventana, ancho, pestana):
    v = ventana
    v.resize(ancho, 900)
    QTest.qWait(30)
    botones = _botones(v, pestana)
    crear = next(b.parentWidget() for b in botones if b.parentWidget().parentWidget().findChild(QToolButton, "titulo_grupo")
                 .text().startswith("CREAR"))      # el botón cuelga de la zona de botones del grupo (P-187); el título, del grupo
    hijos = crear.findChildren(QToolButton, "boton_cinta")
    if pestana == "BOCETO":     # B-2316: con nombres no entran los 33; lo que sobra va al menú de su grupo
        assert sum(b.isVisible() for b in hijos) >= 2, ancho
        assert all(b.toolButtonStyle() == Qt.ToolButtonTextUnderIcon for b in botones if b.isVisible()), ancho
    else:
        assert hijos and all(b.isVisible() for b in hijos), (ancho, pestana)
    for b in botones:
        if b.isVisible():
            assert "…" not in b.text()
    for t in v.cinta.pila.currentWidget().findChildren(QToolButton, "titulo_grupo"):
        if t.isVisible():
            ancho_texto = t.fontMetrics().horizontalAdvance(t.text())
            assert t.width() >= ancho_texto, (t.text(), t.width(), ancho_texto)


def test_la_pestana_boceto_no_compacta_con_sitio_de_sobra(ventana):
    v = ventana
    v.resize(3400, 900)     # B-2316: con nombres, los 33 botones piden ~2800 px
    QTest.qWait(30)
    botones = _botones(v, "BOCETO")
    assert all(b.isVisible() for b in botones)


def test_a_1600_crear_no_cae_entero_por_la_compactacion(ventana):
    """Pedido del usuario: los botones que deben estar en la cinta no desaparecen de golpe. A 1600 px
    el modo solo-ícono no entra completo y la compactación es de a un botón por vez (antes RESTRICCIONES
    caía de 13 a 1 porque se ocultaba el grupo entero menos el primero). B-2340: RESTRICCIONES se fue a la barra
    de abajo; el grupo grande es CREAR."""
    v = ventana
    v.resize(1600, 900)
    QTest.qWait(30)
    botones = _botones(v, "BOCETO")
    zona = next(b.parentWidget() for b in botones
                if b.parentWidget().parentWidget().findChild(QToolButton, "titulo_grupo")
                .text().startswith("CREAR"))
    hijos = zona.findChildren(QToolButton, "boton_cinta")
    visibles = [b for b in hijos if b.isVisible()]
    assert len(hijos) == 10 and 1 < len(visibles) < len(hijos)


def test_en_800x520_sigue_el_compacto(ventana):
    v = ventana
    v.resize(QSize(800, 520))
    QTest.qWait(30)
    botones = _botones(v, "BOCETO")
    assert sum(b.isVisible() for b in botones) < len(botones)


@pytest.mark.parametrize("ancho", [1100, 1400])
@pytest.mark.parametrize("pestana", ["BOCETO", "SÓLIDO"])
def test_en_anchos_intermedios_cada_boton_queda_dentro_de_su_grupo(ventana, ancho, pestana):
    """Con compactación parcial (algunos grupos sí, otros no) ningún botón visible se sale ni se superpone."""
    v = ventana
    v.resize(ancho, 900)
    QTest.qWait(30)
    botones = _botones(v, pestana)
    visibles = [b for b in botones if b.isVisible()]
    assert visibles
    for b in visibles:
        assert b.parentWidget().rect().contains(b.geometry()), (ancho, pestana, b.defaultAction().text())
        for otro in visibles:
            if otro is not b and otro.parentWidget() is b.parentWidget():
                assert not b.geometry().intersects(otro.geometry()), (ancho, pestana, b.text(), otro.text())


def test_b556_cinta_a_1024x700_sin_rotulos_partidos(ventana):
    v = ventana
    v.resize(1024, 700)
    QTest.qWait(30)
    botones = _botones(v, "SÓLIDO")
    assert any(b.isVisible() for b in botones)
    for t in v.cinta.pila.currentWidget().findChildren(QToolButton, "titulo_grupo"):
        completo = t.property("titulo_completo")
        if completo and t.isVisible():
            assert t.text() in (completo, CORTOS.get(completo), "▾")      # B-1200b: o su palabra corta
            assert t.menu() is not None and t.menu().actions()
            assert t.width() >= t.fontMetrics().horizontalAdvance(t.text())
    from omnicad.ui.comandos.crear import Agujero
    panel = v.ejecutar_comando(Agujero())
    QTest.qWait(30)
    assert panel.boton_ok.isVisible() and panel.boton_cancelar.isVisible()
    panel.cancelar()
