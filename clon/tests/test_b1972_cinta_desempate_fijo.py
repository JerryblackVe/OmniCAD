# -*- coding: utf-8 -*-
"""B-1972: entre grupos igual de anchos, el botón que se escondía cambiaba de una corrida a otra: los grupos iban en un
`set`, cuyo orden depende de la dirección de memoria de cada uno. Varias cintas iguales tienen que esconder lo mismo."""
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QToolButton, QWidget

from omnicad.ejemplo import crear_documento_ejemplo
from omnicad.ui.cinta import Cinta
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


def _ocultos(c, app):
    salida = []
    for ancho in range(500, 1500, 40):
        c.resize(ancho, 160)
        app.processEvents()
        c.ajustar_textos()
        salida.append(tuple(i for i, b in enumerate(c.pila.currentWidget().findChildren(QToolButton, "boton_cinta"))
                            if b.isHidden()))
    return salida


def test_cintas_iguales_esconden_los_mismos_botones(tmp_path):
    app = QApplication.instance() or QApplication([])
    v = VentanaPrincipal(crear_documento_ejemplo(), prefs=Preferencias(
        QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    vivas, vistos = [], []
    try:
        for n in range(8):
            vivas.append([QWidget() for _ in range(n * 37)])      # corre las direcciones de memoria de la próxima cinta
            c = Cinta(v.cinta.acciones)
            vivas.append(c)
            c.show()
            app.processEvents()
            vistos.append(_ocultos(c, app))
            c.hide()
        distintos = {str(x) for x in vistos}
        assert any(vistos[0]), "a estos anchos la cinta tiene que esconder botones"
        assert len(distintos) == 1, f"{len(distintos)} resultados distintos en 8 cintas iguales"
    finally:
        v.doc.modificado = False
        v.close()
