"""P-437 y P-438 en la ventana: ejes principales de la pieza en Mover/copiar y el comando Repartir."""
import os

import numpy as np
import pytest

from omnicad import api
from omnicad.nucleo import geometria as g
from omnicad.timeline.documento import Documento
from omnicad.timeline.operaciones import OpPrimitiva
from omnicad.ui.comando import ContextoComando, ErrorComando, hit_desde_ref


@pytest.fixture(scope="module", autouse=True)
def app_qt():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _hit(doc, cid):
    return hit_desde_ref({"tipo": "cuerpo", "cuerpo": cid}, doc.estado_final)


def _aplicar(doc, clase, **valores):
    cmd = clase()
    ctx = ContextoComando(doc)
    v = {c.clave: (list(c.defecto) if isinstance(c.defecto, list) else c.defecto) for c in cmd.campos(ctx)}
    v.update(valores)
    op = cmd.construir(v, ctx)
    res = doc.agregar(op)
    assert res.estado in ("ok", "aviso"), res.mensaje
    return op, v


def _caja_larga():
    """Caja 10 × 40 × 20: su lado largo (el primer eje principal) no es el X del diseño."""
    doc = Documento()
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="10 mm", largo="40 mm", alto="20 mm"))
    return doc


def test_p437_ejes_principales_guia_triada_y_movimiento():
    from omnicad.ui.comandos.modificar import MoverCopiar
    doc = _caja_larga()
    assert "ejes_principales" in [c.clave for c in MoverCopiar().campos(ContextoComando(doc))]
    v = {"tipo": "libre", "objeto": "cuerpos", "dx": "0 mm", "dy": "5 mm", "dz": "0 mm", "rx": "0 deg", "ry": "0 deg",
         "rz": "0 deg", "cuerpos": [_hit(doc, "op1.c1")], "ejes_principales": True}
    ctx = ContextoComando(doc)
    E = next(m for m in MoverCopiar().manipuladores(ctx, v) if hasattr(m, "ejes")).ejes
    assert abs(E[1][2]) == pytest.approx(1, abs=1e-6)        # el segundo eje principal de esta caja es su alto (Z), no el Y del diseño
    antes = np.array(g.caja_envolvente(doc.estado_final.cuerpos["op1.c1"].forma)[0])
    op, _ = _aplicar(doc, MoverCopiar, **v)
    assert op.p["marco_pieza"] == "op1.c1"
    d = np.array(g.caja_envolvente(doc.estado_final.cuerpos["op1.c1"].forma)[0]) - antes
    assert d == pytest.approx(5 * np.array(E[1]), abs=1e-3) and abs(d[1]) < 1e-6      # «Distancia Y» corre sobre su eje, no sobre el Y del diseño
    assert MoverCopiar().desde_op(op, ContextoComando(doc))["ejes_principales"] is True


def test_p437_sin_casilla_o_con_direccion_no_guarda_ejes():
    from omnicad.ui.comandos.modificar import MoverCopiar
    doc = _caja_larga()
    base = {"tipo": "libre", "objeto": "cuerpos", "dx": "5 mm", "cuerpos": [_hit(doc, "op1.c1")]}
    op, _ = _aplicar(doc, MoverCopiar, **base)
    assert op.p["marco_pieza"] is None
    doc2 = _caja_larga()
    visible = next(c for c in MoverCopiar().campos(ContextoComando(doc2)) if c.clave == "ejes_principales").visible_si
    assert not visible({"objeto": "caras", "tipo": "libre"}) and not visible({"objeto": "cuerpos", "tipo": "rotacion"})
    assert visible({"objeto": "cuerpos", "tipo": "traslacion"}) and not visible({"objeto": "cuerpos", "tipo": "traslacion",
                                                                                 "direccion": [1]})


def _tres_cajas():
    s = api.Sesion()
    ids = [api.llamar(s, "create_box", {"length": l, "width": 10, "height": 10, "x": x, "anchor": "corner"})
           ["result"]["bodies_created"][0]["id"] for l, x in ((10, 0), (20, 15), (30, 100))]
    return s.doc, ids


def _x(doc, cid):
    c = g.caja_envolvente(doc.estado_final.cuerpos[cid].forma)
    return c[0][0], c[1][0]


def test_p438_repartir_huecos_y_separacion_fija():
    from omnicad.ui.comandos.modificar import Repartir
    doc, ids = _tres_cajas()
    op, _ = _aplicar(doc, Repartir, cuerpos=[_hit(doc, i) for i in ids], eje="x", modo="huecos")
    assert op.p["eje"] == "x" and op.p["modo"] == "huecos"
    assert _x(doc, ids[0]) == pytest.approx((0, 10)) and _x(doc, ids[1]) == pytest.approx((45, 65))   # huecos de 35
    assert _x(doc, ids[2]) == pytest.approx((100, 130))
    doc2, ids2 = _tres_cajas()
    _aplicar(doc2, Repartir, cuerpos=[_hit(doc2, i) for i in ids2], eje="x", modo="separacion", separacion="5 mm")
    assert _x(doc2, ids2[1]) == pytest.approx((15, 35)) and _x(doc2, ids2[2]) == pytest.approx((40, 70))
    assert Repartir().desde_op(op, ContextoComando(doc))["modo"] == "huecos"


def test_p438_repartir_pide_dos_cuerpos():
    from omnicad.ui.comandos.modificar import Repartir
    doc, ids = _tres_cajas()
    with pytest.raises(ErrorComando, match="al menos dos"):
        Repartir().construir({"cuerpos": [_hit(doc, ids[0])], "eje": "x", "modo": "huecos"}, ContextoComando(doc))
    vacio = Documento()
    assert Repartir.verificar(ContextoComando(vacio)) is not None and Repartir.verificar(ContextoComando(doc)) is None


def test_p438_repartir_esta_en_catalogo_cinta_y_api():
    from omnicad.ui.comandos import CATALOGO
    assert CATALOGO["repartir"].CLASE_OP.TIPO == "distribuir"


def test_p438_repartir_con_otro_eje_se_guarda_y_se_vuelve_a_abrir():
    from omnicad.ui.comandos.modificar import Repartir
    doc, ids = _tres_cajas()
    eje = hit_desde_ref({"tipo": "eje", "id": "X"}, doc.estado_final)
    op, _ = _aplicar(doc, Repartir, cuerpos=[_hit(doc, i) for i in ids], eje_ref=[eje], modo="huecos")
    assert op.p["eje"] == {"tipo": "eje", "id": "X"} and _x(doc, ids[1]) == pytest.approx((45, 65))
    v = Repartir().desde_op(op, ContextoComando(doc))
    assert v["eje"] == "x" and v["eje_ref"]
