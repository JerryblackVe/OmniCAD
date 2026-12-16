# -*- coding: utf-8 -*-
"""Texto bajo los íconos de la cinta (ui/cinta.py): la etiqueta de cada botón y el paso a «solo ícono» cuando la
pestaña no entra a lo ancho."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QPointF, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QAction, QShowEvent, QWheelEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QMenu, QToolButton  # noqa: E402

from omnicad.ui import temas  # noqa: E402
from omnicad.ui.cinta import ANCHO_SOLO_ICONO, Cinta, _MenuGrupo, etiqueta_boton  # noqa: E402


def test_etiqueta_sin_atajo_ni_puntos_y_siempre_en_dos_renglones():
    assert etiqueta_boton("Extruir\tE") == "Extruir\n "
    assert etiqueta_boton("Insertar STEP…") == "Insertar\nSTEP"
    assert etiqueta_boton("Crear boceto") == "Crear\nboceto"
    assert etiqueta_boton("Plano de desfase") == "Plano de\ndesfase"     # corta en el espacio más cercano al medio
    assert etiqueta_boton("Interferencia") == "Interferencia\n "         # largo pero sin espacios: un renglón


class _Acciones(dict):
    """Las acciones que la cinta pida, creadas al vuelo (la ventana real tiene una por clave)."""

    def __missing__(self, clave):
        a = QAction(clave.replace("_", " ").capitalize())
        self[clave] = a
        return a


@pytest.fixture
def cinta():
    QApplication.instance() or QApplication([])
    c = Cinta(_Acciones())
    c.resize(4000, 160)
    c.show()
    QTest.qWaitForWindowExposed(c)
    yield c
    c.close()
    c.deleteLater()


def _botones(c):
    return c.pila.currentWidget().findChildren(QToolButton, "boton_cinta")


@pytest.mark.parametrize("espacio", [300, 2000, 60])    # no entra debajo / entra entero / sin sitio
def test_b1104_el_menu_de_un_grupo_abre_hacia_abajo_y_llega_al_ultimo(cinta, espacio):
    cinta.setStyleSheet(temas.generar_qss(temas.INCLUIDOS[temas.DEFECTO]["colores"]))
    boton = next(b for b in cinta.pila.currentWidget().findChildren(QToolButton, "titulo_grupo")
                 if b.property("seccion_cinta") == "SÓLIDO/CREAR")
    area = boton.screen().availableGeometry()
    abajo = boton.mapTo(cinta, QPoint(0, boton.height())).y()
    cinta.move(0, max(0, area.bottom() + 1 - espacio - abajo))
    abajo = boton.mapToGlobal(QPoint(0, boton.height())).y()
    menu, visto = boton.menu(), {}

    def mirar():
        ultima = [a for a in menu.actions() if a.isEnabled() and not a.isSeparator()][-1]
        visto["geo"] = menu.geometry()
        visto["natural"] = QMenu.sizeHint(menu).height()
        for _ in menu.actions():
            QTest.keyClick(menu, Qt.Key_Down)
            if menu.activeAction() is ultima:
                break
        for paso in (120, -120):                            # la rueda, arriba y abajo
            for _ in menu.actions():
                punto = QPointF(20, 40)
                QApplication.sendEvent(menu, QWheelEvent(punto, menu.mapToGlobal(punto), QPoint(), QPoint(0, paso),
                                                         Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False))
        visto["quieto"] = menu.geometry() == visto["geo"]
        r = menu.actionGeometry(ultima)
        visto["ultima"] = menu.activeAction() is ultima and r.top() >= 0 and r.bottom() < menu.height()
        menu.close()

    QTimer.singleShot(100, mirar)
    boton.showMenu()
    assert visto["quieto"]                                  # recorrerlo no lo estira sobre la cinta
    if area.bottom() + 1 - abajo < _MenuGrupo.MINIMO:      # ventana al fondo de la pantalla: abre hacia arriba
        assert visto["geo"].bottom() < boton.mapToGlobal(QPoint(0, 0)).y() and visto["ultima"]
        return
    assert visto["geo"].top() == abajo                      # nunca sube a tapar la cinta
    assert visto["geo"].bottom() <= area.bottom()
    assert visto["geo"].height() == min(visto["natural"], area.bottom() + 1 - abajo)
    assert visto["ultima"]                                  # con scroll se llega hasta el final


def test_b1104b_el_menu_no_queda_mas_alto_que_su_contenido(cinta):
    """El alto declarado (pantalla entera) no debe sobrevivir al showEvent: el excedente se reparte
    entre las filas y deja huecos enormes entre herramientas (visto en Windows)."""
    boton = QToolButton(cinta)
    boton.setText("Prueba")
    boton.move(10, 10)
    boton.show()
    menu = _MenuGrupo(boton)
    for i in range(3):
        menu.addAction(f"Acción {i}")
    boton.setMenu(menu)
    visto = {}

    def mirar():
        visto["natural"] = QMenu.sizeHint(menu).height()
        menu.resize(menu.width(), visto["natural"] + 400)   # alto declarado de más, como el truco de sizeHint
        menu.showEvent(QShowEvent())
        visto["alto"] = menu.height()
        menu.close()

    QTimer.singleShot(100, mirar)
    boton.showMenu()
    assert visto["alto"] == visto["natural"]            # se recorta al contenido, no al sitio libre


def test_con_lugar_hay_texto_y_sin_lugar_solo_icono(cinta):
    assert all(b.toolButtonStyle() == Qt.ToolButtonTextUnderIcon for b in _botones(cinta))
    cinta.resize(500, 160)
    QTest.qWait(10)
    assert all(b.toolButtonStyle() == Qt.ToolButtonIconOnly and b.width() == ANCHO_SOLO_ICONO for b in _botones(cinta))
    cinta.resize(4000, 160)
    QTest.qWait(10)
    assert all(b.toolButtonStyle() == Qt.ToolButtonTextUnderIcon for b in _botones(cinta))


def test_cambiar_de_pestana_ajusta_la_nueva(cinta):
    cinta.resize(500, 160)
    QTest.qWait(10)
    cinta.pestanas[3].click()                   # CHAPA
    assert cinta.pestana_actual() == "CHAPA"
    assert _botones(cinta) and all(b.toolButtonStyle() == Qt.ToolButtonIconOnly for b in _botones(cinta))


def test_los_menus_siguen_con_el_nombre_completo(cinta):
    a = cinta.acciones["extruir"]
    assert a.text() == "Extruir" and a.iconText() == "Extruir\n "


def test_derivar_del_solido_es_la_accion_real(cinta):
    a = cinta.acciones["insertar_derivacion"]
    assert a.isEnabled()
    grupo = next(b for b in cinta.pila.currentWidget().findChildren(QToolButton, "titulo_grupo")
                 if b.text().startswith("CREAR"))
    menu = grupo.menu()
    assert a in menu.actions(), "Derivar de SÓLIDO no está conectado a insertar_derivacion"
    abiertos = []
    a.triggered.connect(lambda _=False: abiertos.append(True))
    QTest.mouseClick(grupo, Qt.LeftButton)
    assert menu.isVisible()
    QTest.mouseClick(menu, Qt.LeftButton, Qt.NoModifier, menu.actionGeometry(a).center())
    assert abiertos == [True]


def test_b773_menu_crear_alineado_al_boton(cinta):
    from PySide6.QtCore import QPoint
    grupo = next(b for b in cinta.pila.currentWidget().findChildren(QToolButton, "titulo_grupo")
                 if b.text().startswith("CREAR"))
    menu = grupo.menu()
    QTest.mouseClick(grupo, Qt.LeftButton)
    assert menu.isVisible()
    area = grupo.screen().availableGeometry()
    x = grupo.mapToGlobal(QPoint(0, 0)).x()
    esperado = max(area.left(), min(x, area.right() - menu.width() + 1))
    assert menu.pos().x() == esperado
    menu.close()
