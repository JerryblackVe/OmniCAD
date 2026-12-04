"""B-1027: Sólido › Mover/Copiar de una curva del boceto anclada al origen. Como Fusion (B-538), la mueve, suelta el
anclaje y avisa en un renglón; la prueba de ventana esperaba un rechazo («geometría fija»)."""
import os

import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.timeline import entidades as ent


def test_mover_la_curva_anclada_al_origen_la_mueve_y_avisa():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from omnicad.ui.comando import ContextoComando, hit_desde_ref
    from omnicad.ui.comandos.modificar import MoverCopiar
    QApplication.instance() or QApplication([])
    s = api.Sesion()
    api.llamar(s, "create_sketch", {"plane": "XY", "name": "Rect"})
    api.llamar(s, "draw_rectangle", {"x1": 0, "y1": 0, "x2": 20, "y2": 10, "sketch": "Rect"})
    entidades = api.llamar(s, "get_sketch", {"sketch": "Rect"})["result"]["entities"]
    doc = s.doc
    hits = [hit_desde_ref({"tipo": "curva_boceto", "boceto": "op1", "curva": e["id"]}, doc.estado_final) for e in entidades]
    hit = next(h for h in hits if geo.caja_envolvente(ent.resolver(h["ref"], doc.estado_final).forma)[0][:2] == pytest.approx((0, 0)))
    mover, ctx = MoverCopiar(), ContextoComando(doc)
    v = {c.clave: (list(c.defecto) if isinstance(c.defecto, list) else c.defecto) for c in mover.campos(ctx)}
    v.update(objeto="bocetos", tipo="traslacion", dx="10 mm", bocetos=[hit])
    antes = geo.caja_envolvente(ent.resolver(hit["ref"], doc.estado_final).forma)
    doc.agregar(mover.construir(v, ctx))
    resultado = doc.resultados[-1]
    assert resultado.estado == "aviso" and "se han eliminado durante la operación (1 restricción" in resultado.mensaje
    despues = geo.caja_envolvente(ent.resolver(hit["ref"], doc.estado_final).forma)
    assert despues[0][0] - antes[0][0] == pytest.approx(10)
