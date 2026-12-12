# -*- coding: utf-8 -*-
"""SOL-39: Mover/copiar › Mover objeto «Componentes» (Fusion [SLD-USE-MOVE-COPY]): el panel mueve y COPIA componentes
enteros con sus subcomponentes, se edita con doble clic (`desde_op`) y todo sobrevive a guardar y abrir.
El modo equivalente del MCP (`move_body components=`) lo cubre `test_b1157_mover_posicion_componentes.py`."""
import os

import numpy as np
import pytest

from omnicad.nucleo import geometria as g
from omnicad.timeline.documento import Documento
from omnicad.timeline.ops_ensamblar import OpComponente
from omnicad.timeline.operaciones import OpPrimitiva


@pytest.fixture(scope="module", autouse=True)
def app_qt():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _doc_con_subcomponente():
    """Padre «Madre» (caja 10, en 0..10) con un hijo «Hija» (caja 10 al lado, en 20..30)."""
    doc = Documento()
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="10", largo="10", alto="10"))
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="10", largo="10", alto="10", x="20"))
    madre = OpComponente(doc.nuevo_id(), "Madre", cuerpos=["op1.c1"])
    doc.agregar(madre)
    hija = OpComponente(doc.nuevo_id(), "Hija", cuerpos=["op2.c1"], padre=madre.id)
    doc.agregar(hija)
    return doc, madre, hija


def _hit(doc, cuerpo):
    from omnicad.ui.comando import hit_desde_ref
    return hit_desde_ref({"tipo": "cuerpo", "cuerpo": cuerpo}, doc.estado_final)


def _aplicar(doc, **valores):
    from omnicad.ui.comando import ContextoComando
    from omnicad.ui.comandos.modificar import MoverCopiar
    cmd, ctx = MoverCopiar(), ContextoComando(doc)
    v = {c.clave: (list(c.defecto) if isinstance(c.defecto, list) else c.defecto) for c in cmd.campos(ctx)}
    v.update(valores)
    op = cmd.construir(v, ctx)
    doc.agregar(op)
    return op


def _x_min(doc, cid):
    return g.caja_envolvente(doc.estado_final.cuerpos[cid].forma)[0][0]


def test_sol39_mover_componente_arrastra_sus_subcomponentes_y_su_pose():
    doc, madre, hija = _doc_con_subcomponente()
    op = _aplicar(doc, objeto="componentes", tipo="traslacion", dx="50 mm", cuerpos=[_hit(doc, "op1.c1")])
    assert op.p["componentes"] == [madre.id] and op.p["cuerpos"] == []
    e = doc.estado_final
    assert _x_min(doc, "op1.c1") == pytest.approx(50) and _x_min(doc, "op2.c1") == pytest.approx(70)
    assert np.asarray(e.componentes[madre.id]["matriz"])[0][3] == pytest.approx(50)
    assert np.asarray(e.componentes[hija.id]["matriz"])[0][3] == pytest.approx(50)


def test_sol39_copiar_componente_deja_el_original_y_copia_la_familia_movida():
    doc, madre, hija = _doc_con_subcomponente()
    op = _aplicar(doc, objeto="componentes", tipo="traslacion", dx="100 mm", copiar=True, cuerpos=[_hit(doc, "op1.c1")])
    e = doc.estado_final
    assert _x_min(doc, "op1.c1") == pytest.approx(0) and _x_min(doc, "op2.c1") == pytest.approx(20)
    nuevos = [c for c in e.cuerpos.values() if c.op_id == op.id]
    assert len(nuevos) == 2 and all(g.es_valida(c.forma) and g.volumen(c.forma) == pytest.approx(1000) for c in nuevos)
    assert sorted(float(g.caja_envolvente(c.forma)[0][0]) for c in nuevos) == pytest.approx([100, 120])
    copia = next(k for k, c in e.componentes.items() if k.startswith(op.id) and not c["padre"])
    assert any(c["padre"] == copia for c in e.componentes.values())     # el hijo cuelga de la copia, no del original
    assert e.componentes[madre.id]["padre"] == "" and e.componentes[hija.id]["padre"] == madre.id


def test_sol39_editar_y_guardar_y_abrir_conservan_el_componente():
    from omnicad import api
    from omnicad.ui.comando import ContextoComando
    from omnicad.ui.comandos.modificar import MoverCopiar
    doc, madre, _ = _doc_con_subcomponente()
    op = _aplicar(doc, objeto="componentes", tipo="traslacion", dx="30 mm", cuerpos=[_hit(doc, "op1.c1")])
    sesion = api.Sesion()
    r = api.llamar(sesion, "apply_recipe", {"recipe": doc.a_dict(), "mode": "replace"})
    assert r["ok"], r
    guardada = sesion.doc.operaciones[-1]
    cmd, ctx = MoverCopiar(), ContextoComando(sesion.doc, op=guardada)
    v = cmd.desde_op(guardada, ctx)
    assert v["objeto"] == "componentes" and v["dx"] == "30 mm" and len(v["cuerpos"]) == 1
    v["dx"] = "45 mm"                                  # doble clic en el timeline, cambia el valor y acepta
    guardada.p.update(cmd.construir(v, ctx).p)
    sesion.doc.recalcular()
    assert _x_min(sesion.doc, "op1.c1") == pytest.approx(45) and _x_min(sesion.doc, "op2.c1") == pytest.approx(65)
    assert op.id == guardada.id


def test_sol39_girar_componente_gira_todos_sus_cuerpos():
    doc, madre, _ = _doc_con_subcomponente()
    _aplicar(doc, objeto="componentes", tipo="libre", rz="90 deg", cuerpos=[_hit(doc, "op1.c1")])
    caja = g.caja_envolvente(doc.estado_final.cuerpos["op1.c1"].forma)
    assert np.asarray(caja[1]) - np.asarray(caja[0]) == pytest.approx([10, 10, 10])
    assert all(g.es_valida(c.forma) for c in doc.estado_final.cuerpos.values())
    # el conjunto (centro 15,5) gira 90° sobre su propio centro: la hija (antes a la derecha) queda arriba de la madre
    madre_y = g.caja_envolvente(doc.estado_final.cuerpos["op1.c1"].forma)[0][1]
    hija_y = g.caja_envolvente(doc.estado_final.cuerpos["op2.c1"].forma)[0][1]
    assert hija_y - madre_y == pytest.approx(20)


def test_sol39_el_fantasma_cubre_todo_el_componente():
    """P-454 con «Componentes»: la caja del fantasma es la de toda la familia (madre + hija), no la de un cuerpo."""
    from omnicad.ui import manipuladores as mp
    from omnicad.ui.comando import ContextoComando
    from omnicad.ui.comandos.modificar import MoverCopiar
    doc, _, _ = _doc_con_subcomponente()
    v = {"objeto": "componentes", "tipo": "traslacion", "dx": "5 mm", "dy": "0 mm", "dz": "0 mm", "distancia": "10 mm",
         "cuerpos": [_hit(doc, "op1.c1")]}
    fantasmas = [m for m in MoverCopiar().manipuladores(ContextoComando(doc), v) if isinstance(m, mp.FantasmaMover)]
    assert len(fantasmas) == 1
    inicio, fin = (np.asarray(x, float) for x in fantasmas[0].caja)
    assert inicio == pytest.approx([0, 0, 0]) and fin == pytest.approx([30, 10, 10])
