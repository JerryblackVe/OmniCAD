# -*- coding: utf-8 -*-
"""B-2445: «Caras» de Rosca dejaba elegir una cara plana y recién después daba error."""
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from omnicad.api.herramientas_modificar import _refs
from omnicad.ui.comando import hits
from omnicad.ui.comandos import CATALOGO

from test_b2438_rosca_tamano_visible import _cara, ventana  # noqa: F401 — la misma ventana


def test_la_plana_no_se_elige_ni_con_clic_ni_preseleccionada(ventana):  # noqa: F811
    v = ventana
    plana = hits(_refs(v.sesion_de_prueba, "%PLANE and >Z", "cara", "eje")[0], v.doc.estado_final)[0]
    q = v.ejecutar_comando(CATALOGO["rosca"]())
    assert q.filas_sel["caras"] is not None
    q.elegir_varias([plana, _cara(v, "eje", 10)])
    assert [h["ref"]["firma"]["geom"] for h in q.valores["caras"]] == ["cilindro"]

    visor = v.visor
    visor.ajustar_vista() if hasattr(visor, "ajustar_vista") else None
    tapa = visor.puntos_pantalla([(3.0, 2.0, 30.0)])[0][0]
    pos = QPoint(int(tapa[0]), int(tapa[1]))
    assert visor.elegir_entidad(pos, {"cara"}) is not None                  # ahí hay una cara plana…
    assert visor.elegir_entidad(pos, {"cara", "solo_cilindros"}) is None    # …y con Rosca no se toma
    QTest.mouseClick(visor, Qt.LeftButton, Qt.NoModifier, pos)
    assert len(q.valores["caras"]) == 1
