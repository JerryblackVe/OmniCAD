"""UX-6: en todo diálogo con QDialogButtonBox, Cancelar queda a la izquierda de Aceptar (igual que Windows, KDE y Mac)."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QDialogButtonBox, QPushButton  # noqa: E402

from omnicad.ui import temas  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    temas.aplicar_a_app(app)
    return app


def _x(caja, rol):
    return caja.button(rol).mapTo(caja, caja.button(rol).rect().topLeft()).x()


def test_cancelar_a_la_izquierda_de_aceptar(qapp):
    caja = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel | QDialogButtonBox.Apply | QDialogButtonBox.Help)
    caja.resize(500, 40)
    caja.show()
    assert _x(caja, QDialogButtonBox.Cancel) < _x(caja, QDialogButtonBox.Ok)
    assert _x(caja, QDialogButtonBox.Apply) < _x(caja, QDialogButtonBox.Cancel)     # Aplicar no se confunde con Aceptar
    assert _x(caja, QDialogButtonBox.Help) < _x(caja, QDialogButtonBox.Apply)


def test_el_estilo_no_se_repone_en_cada_llamada(qapp):
    estilo = qapp._estilo_omni
    temas.aplicar_a_app(qapp)
    assert qapp._estilo_omni is estilo                  # cambiar de estilo repinta toda la app: solo la 1.ª vez
    assert estilo.baseStyle().objectName().lower() == "fusion"


def test_un_dialogo_real_con_caja_de_botones(qapp):
    from omnicad.timeline.parametros import TablaParametros
    from omnicad.ui.dialogo_parametros import DialogoNuevoParametro


    d = DialogoNuevoParametro(TablaParametros())
    d.show()
    caja = d.botones
    assert _x(caja, QDialogButtonBox.Cancel) < _x(caja, QDialogButtonBox.Ok)
    assert isinstance(caja.button(QDialogButtonBox.Ok), QPushButton)
