# -*- coding: utf-8 -*-
"""B-602 / P-572: SUPERFICIE › CREAR ofrece Simetría; el Patrón lo reemplaza Patrones PRO."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QAction  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QToolButton  # noqa: E402

from omnicad.ui.cinta import Cinta  # noqa: E402

SUPERFICIE = 1


class _Acciones(dict):
    def __missing__(self, clave):
        accion = QAction(clave.replace("_", " ").capitalize())
        self[clave] = accion
        return accion


@pytest.fixture
def cinta():
    app = QApplication.instance() or QApplication([])
    c = Cinta(_Acciones())
    c.resize(1200, 160)
    c.show()
    QTest.qWaitForWindowExposed(c)
    yield c
    c.close()
    c.deleteLater()
    app.processEvents()


def _grupo_crear(c):
    pagina = c.pila.currentWidget()
    return next(b for b in pagina.findChildren(QToolButton, "titulo_grupo") if b.toolTip() == "CREAR")


def _panel(c):
    from omnicad.ui.cinta import _PanelMenuGrupo
    return next((w for w in QApplication.topLevelWidgets()
                 if isinstance(w, _PanelMenuGrupo) and w.isVisible()), None)


def _abrir(c):
    grupo = _grupo_crear(c)
    QTest.mouseClick(grupo, Qt.LeftButton)
    panel = _panel(c)
    assert panel is not None
    return panel


def _clic(panel_o_menu, accion):
    if hasattr(panel_o_menu, "actionGeometry"):      # un QMenu (el submenú de Patrón)
        QTest.mouseClick(panel_o_menu, Qt.LeftButton, Qt.NoModifier, panel_o_menu.actionGeometry(accion).center())
        return
    boton = next(b for b in panel_o_menu.findChildren(QToolButton, "boton_fila_menu")
                 if b.defaultAction() is accion)
    QTest.mouseClick(boton, Qt.LeftButton)


def test_superficie_crear_no_ofrece_patron_y_simetria_se_abre(cinta):
    """P-572: «Patrón › Patrón circular» ya no está en Superficie › Crear (lo reemplaza Patrones PRO); Simetría sigue."""
    QTest.mouseClick(cinta.pestanas[SUPERFICIE], Qt.LeftButton)
    panel = _abrir(cinta)
    assert not [b for b in panel.findChildren(QToolButton, "boton_fila_menu") if b.text() == "Patrón"]
    abiertos = []
    panel = _abrir(cinta)
    simetria = cinta.acciones["simetria_3d"]
    assert any(b.defaultAction() is simetria for b in panel.findChildren(QToolButton, "boton_fila_menu"))
    simetria.triggered.connect(lambda _=False: abiertos.append("simetría"))
    _clic(panel, simetria)
    assert abiertos == ["simetría"]
