# -*- coding: utf-8 -*-
"""H-124: en las tarjetas de comando todo control con foco tiene nombre para Qt (lector de pantalla) y «?» se alcanza con
Tab sin quitarle el primer foco al dato. Eventos simulados, nunca el cursor real."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QAccessible  # noqa: E402
from PySide6.QtCore import QCoreApplication, QEvent, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402

from omnicad.timeline.documento import Documento  # noqa: E402
from omnicad.ui.comando import ContextoComando, PanelComando, _hojas_foco  # noqa: E402
from omnicad.ui.comandos import CATALOGO  # noqa: E402
from omnicad.ui.visor3d import Visor3D  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _sin_nombre(panel):
    return [(k, type(h).__name__) for k, w in panel.widgets.items() if panel._por_clave[k].etiqueta
            for h in _hojas_foco(w) if not isinstance(h, QLabel) and not QAccessible.queryAccessibleInterface(h).text(QAccessible.Name)]


def test_h124_ninguna_tarjeta_deja_un_control_sin_nombre(qapp):
    ctx = ContextoComando(Documento())
    visor = Visor3D()
    visor.set_modelo(ctx.estado)
    malas = {}
    for clave, clase in CATALOGO.items():
        try:
            panel = PanelComando(clase(), ctx, visor)
        except Exception:  # noqa: BLE001 — las que piden una selección previa no abren con un documento vacío
            continue
        panel._t_previa.stop()
        if falta := _sin_nombre(panel):
            malas[clave] = falta[:3]
        panel.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)     # una tarjeta por comando: no dejarlas vivas
    visor.close()
    visor.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    assert not malas, malas


@pytest.mark.parametrize("clave", ["caja", "cilindro", "esfera", "extruir", "revolucion", "empalme_3d", "vaciado"])
def test_h124_todo_control_con_foco_tiene_nombre_y_la_ayuda_se_alcanza_con_tab(qapp, clave):
    ctx = ContextoComando(Documento())
    visor = Visor3D()
    visor.set_modelo(ctx.estado)
    panel = PanelComando(CATALOGO[clave](), ctx, visor)
    panel._t_previa.stop()
    assert not _sin_nombre(panel)
    assert panel.boton_ayuda.focusPolicy() == Qt.TabFocus                  # por Tab, no por clic ni de primero
    assert panel.boton_ayuda.accessibleName().startswith("Ayuda de")
    cadena, x = [], panel.boton_cancelar.nextInFocusChain()
    while x is not panel.boton_cancelar and len(cadena) < 500:
        cadena.append(x)
        x = x.nextInFocusChain()
    assert cadena[:2] == [panel.boton_ok, panel.boton_ayuda]               # P-703: Cancelar, Aceptar y después «?»
    panel.deleteLater()
    visor.close()
