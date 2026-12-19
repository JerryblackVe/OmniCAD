# -*- coding: utf-8 -*-
"""B-1375: con la letra al 150 % el botón «DISEÑO ▾» de la cinta mostraba «DIS…»: el ancho fijo (108 px) era de la letra al 100 %."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QAction  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from omnicad.ui import temas  # noqa: E402
from omnicad.ui.cinta import Cinta  # noqa: E402


class _Acciones(dict):
    def __missing__(self, clave):
        a = self[clave] = QAction(clave)
        return a


@pytest.mark.parametrize("pct", [100, 150])
def test_el_texto_del_espacio_de_trabajo_entra_entero(pct):
    app = QApplication.instance() or QApplication([])
    antes = app.styleSheet(), app.palette()
    temas.activar_tipografia({"tamano_pct": pct})
    temas.aplicar_a_app(app)
    c = Cinta(_Acciones())
    try:
        c.resize(1200, 160)
        c.show()
        b = c.espacio
        # sizeHint ya incluye el relleno del estilo (14 px a cada lado); el botón no puede quedar más angosto
        assert b.width() >= b.sizeHint().width(), (b.width(), b.sizeHint().width())
        assert b.width() >= 108                                   # a 100 % sigue en 108
    finally:
        c.close()
        c.deleteLater()
        temas.activar_tipografia({"tamano_pct": 100})
        app.setStyleSheet(antes[0])
        app.setPalette(antes[1])
