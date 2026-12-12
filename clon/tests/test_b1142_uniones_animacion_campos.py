# -*- coding: utf-8 -*-
"""B-1142: «Uniones de animación» muestra solo los movimientos de la unión elegida y mueve los 3 giros / 2 deslizamientos."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omnicad.timeline.ops_ensamblar import OpUnion
from omnicad.ui.comando import ContextoComando
from omnicad.ui.comandos.ensamblar import AccionarUniones

from test_ensamblar import _doc_dos_cajas, _cara


def _doc_con(tipo, **kw):
    doc = _doc_dos_cajas()
    op = OpUnion(doc.nuevo_id(), "U", tipo=tipo, origen1=_cara(doc, "op2.c1", (105, 55, 0)),
                 origen2=_cara(doc, "op1.c1", (20, 20, 10)), **kw)
    doc.agregar(op)
    return doc, op


def _visibles(doc, op):
    ctx = ContextoComando(doc)
    v = {"union": op.id}
    return [c.clave for c in AccionarUniones().campos(ctx) if c.visible_si is None or c.visible_si(v)]


@pytest.mark.parametrize("tipo,esperado", [
    ("revolucion", ["union", "giro"]),
    ("deslizante", ["union", "desliz"]),
    ("planar", ["union", "giro", "desliz", "desliz2"]),
    ("bola", ["union", "giro", "giro2", "giro3"]),
])
def test_campos_solo_de_la_union(tipo, esperado):
    doc, op = _doc_con(tipo)
    assert _visibles(doc, op) == esperado


def test_bola_acepta_giro2_y_planar_desliz2():
    doc, op = _doc_con("bola")
    AccionarUniones().aplicar({"union": op.id, "giro": "0 deg", "giro2": "30 deg", "giro3": "0 deg"}, ContextoComando(doc))
    assert doc.estado_final.uniones[op.id]["valores"]["giro2"] == pytest.approx(30)
    doc, op = _doc_con("planar")
    AccionarUniones().aplicar({"union": op.id, "giro": "0 deg", "desliz": "0 mm", "desliz2": "5 mm"}, ContextoComando(doc))
    assert doc.estado_final.uniones[op.id]["valores"]["desliz2"] == pytest.approx(5)
