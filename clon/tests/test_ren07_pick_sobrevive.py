# -*- coding: utf-8 -*-
"""REN-07: un `set_modelo` sin cambios no tira la caja, el mapa de subformas ni el BVH de los cuerpos que siguen vivos."""
import pytest

from omnicad.timeline.documento import Documento
from omnicad.timeline.operaciones import OpPrimitiva


@pytest.fixture
def visor():
    from PySide6.QtWidgets import QApplication

    from omnicad.ui import visor3d as vis
    QApplication.instance() or QApplication([])
    v = vis.Visor3D()
    v.resize(800, 600)
    yield v
    v.deleteLater()


def _estado():
    doc = Documento()
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="cilindro", radio="5", alto="10"))
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="4", largo="4", alto="20"))
    return doc.estado_final


def _claves(visor, cid):
    ident = id(visor._formas[cid])
    return {k for k in visor._pick if isinstance(k, tuple) and k[1] == ident}


def test_ren07_set_modelo_sin_cambios_conserva_los_datos_de_seleccion(visor):
    estado = _estado()
    visor.set_modelo(estado)
    a, b = list(estado.cuerpos)
    for cid in (a, b):
        visor._caja(cid)
        visor._rayo_cuerpo(cid, (0.0, 0.0, 100.0), (0.0, 0.0, -1.0))
    antes = {cid: _claves(visor, cid) for cid in (a, b)}
    assert all(antes.values())
    visor.set_modelo(estado)
    assert {cid: _claves(visor, cid) for cid in (a, b)} == antes


def test_ren07_un_cuerpo_borrado_pierde_sus_datos_y_el_otro_no(visor):
    estado = _estado()
    visor.set_modelo(estado)
    a, b = list(estado.cuerpos)
    for cid in (a, b):
        visor._caja(cid)
    ident_b = id(visor._formas[b])
    guardada_a = _claves(visor, a)
    estado.cuerpos.pop(b)
    visor.set_modelo(estado)
    assert _claves(visor, a) == guardada_a
    assert not [k for k in visor._pick if isinstance(k, tuple) and k[1] == ident_b]
