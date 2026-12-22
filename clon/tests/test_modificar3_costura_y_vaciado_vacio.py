# -*- coding: utf-8 -*-
"""B-1106: el empalme de la costura de un cilindro dice que no tiene esquina (no «no pertenecen al cuerpo»).
B-1450: el espesor del Vaciado vacío es válido: sin rojo, Aceptar habilitado y el valor de la regla como ayuda."""
import os

import pytest

from omnicad.nucleo import geometria as g
from omnicad.nucleo import solidos_modificar as sm
from omnicad.timeline.documento import Documento
from omnicad.timeline.operaciones import OpPrimitiva


@pytest.fixture(scope="module", autouse=True)
def app_qt():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_b1106_costura_del_cilindro_no_tiene_esquina():
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    forma = BRepPrimAPI_MakeCylinder(5.0, 10.0).Shape()
    costuras = [e for e in sm._aristas(forma) if len(sm._padres(sm._ancestros(forma, sm.TopAbs_EDGE, sm.TopAbs_FACE), e)) == 1]
    assert len(costuras) == 1
    with pytest.raises(g.ErrorGeometria, match="costura sin esquina"):
        raise sm._sin_contorno(forma, costuras, "redondear")


def test_b1450_espesor_vacio_sin_rojo_y_con_ayuda():
    from omnicad.ui.comando import ContextoComando, PanelComando
    from omnicad.ui.comandos import CATALOGO
    from omnicad.ui.visor3d import Visor3D
    doc = Documento()
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="10", largo="20", alto="30"))
    visor = Visor3D()
    visor.set_modelo(doc.estado_final)
    panel = PanelComando(CATALOGO["vaciado"](), ContextoComando(doc), visor)
    panel.show()
    w = panel.widgets["espesor_interior"]
    w.setText("abc +")
    panel._validar_expresiones()
    assert w.styleSheet()                              # un valor malo sigue en rojo
    w.clear()
    panel._validar_expresiones()
    assert w.styleSheet() == "" and "espesor_interior" not in panel.invalidos
    assert w.placeholderText() == "1 mm"
    panel.cancelar()


def test_b1450_la_caja_flotante_vacia_muestra_el_valor_en_gris():
    """La caja junto a la flecha no queda blanca y vacía (visto en la captura de Windows de la integración)."""
    from omnicad.ui.comandos import CATALOGO
    from test_manipuladores import _cara_de_arriba, _panel
    doc = Documento()
    doc.agregar(OpPrimitiva("op1", forma="caja", ancho="20", largo="20", alto="20"))
    panel, _visor, _ = _panel(CATALOGO["vaciado"](), doc, {"caras": [_cara_de_arriba(doc)]})
    assert panel.manipuladores.cajas["espesor_interior"].placeholderText() == "1 mm"
    panel.cancelar()
