# -*- coding: utf-8 -*-
"""B8: Mover/copiar con los ejes de la pieza («Component XYZ» de Fusion): piece_axes mide translate y rotate sobre
los ejes del componente (su pose) en vez de los del diseño; sin la opción, todo sigue como antes."""
import numpy as np
import pytest

from omnicad import api
from omnicad.timeline.ops_modificar import ejes_de_componente


def ok(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], r
    return r["result"]


def minimo(s, nombre):
    return ok(s, "get_scene_info")["bodies"][[c["name"] for c in ok(s, "get_scene_info")["bodies"]].index(nombre)]["bounding_box"]["min"]


def _escena():
    """Componente «Pieza» (caja 10) girado 90° alrededor de Z por un Mover anterior: su X apunta al +Y del mundo."""
    from omnicad.timeline.ops_ensamblar import OpComponente
    s = api.Sesion()
    ok(s, "create_box", length=10, width=10, height=10, name="Caja")
    s.doc.agregar(OpComponente(s.doc.nuevo_id(), "Pieza", cuerpos=["op1.c1"]))
    ok(s, "move_body", components=["Pieza"], rotate=[0, 0, 90], pivot="origin")
    return s


def test_piece_axes_traslada_sobre_el_x_del_componente():
    s = _escena()
    antes = minimo(s, "Caja")
    ok(s, "move_body", body="Caja", translate=[7, 0, 0], piece_axes=True)
    d = [a - b for a, b in zip(minimo(s, "Caja"), antes, strict=True)]
    assert d == pytest.approx([0, 7, 0], abs=1e-6)          # el X de la pieza es el +Y del mundo


def test_sin_piece_axes_sigue_en_los_ejes_del_diseno():
    s = _escena()
    antes = minimo(s, "Caja")
    ok(s, "move_body", body="Caja", translate=[7, 0, 0])
    d = [a - b for a, b in zip(minimo(s, "Caja"), antes, strict=True)]
    assert d == pytest.approx([7, 0, 0], abs=1e-6)


def test_ejes_de_componente_sin_pose_son_los_del_diseno():
    class Estado:
        componentes = {"c": {}}
    assert np.allclose(ejes_de_componente(Estado, "c"), np.identity(3))
    assert np.allclose(ejes_de_componente(Estado, None), np.identity(3))


def test_ejes_de_componente_leen_la_rotacion_de_la_pose():
    giro = np.identity(4)
    giro[:3, :3] = [[0, -1, 0], [1, 0, 0], [0, 0, 1]]      # 90° alrededor de Z: X del componente = +Y del mundo

    class Estado:
        componentes = {"c": {"matriz": giro.tolist()}}
    assert np.allclose(ejes_de_componente(Estado, "c"), [[0, 1, 0], [-1, 0, 0], [0, 0, 1]])


def test_piece_axes_con_cuerpo_suelto_es_igual_que_sin_la_opcion():
    s = api.Sesion()
    ok(s, "create_box", length=10, width=10, height=10, name="Caja")
    ok(s, "move_body", body="Caja", translate=[5, 0, 0], piece_axes=True)
    assert minimo(s, "Caja")[0] == pytest.approx(0)      # la caja nace centrada: -5 + 5


@pytest.mark.parametrize("extra", [dict(type="rotate", axis="X"), dict(position=[0, 0, 0]), dict(frame="x")])
def test_piece_axes_con_otro_modo_se_rechaza(extra):
    s = api.Sesion()
    ok(s, "create_box", length=10, width=10, height=10, name="Caja")
    r = api.llamar(s, "move_body", {"body": "Caja", "piece_axes": True, **extra})
    assert not r["ok"] and r["error_kind"] == "INVALID_ARGUMENTS", r


def test_tarjeta_con_ejes_del_componente_mueve_y_la_triada_los_lleva():
    """La tarjeta (lo que ve la persona): «Ejes del componente» guarda la opción, la tríada lleva los ejes del componente
    y la distancia X se mide sobre ellos."""
    from omnicad.ui.comando import ContextoComando, hit_desde_ref
    from omnicad.ui.comandos.modificar import MoverCopiar
    s = _escena()
    doc = s.doc
    cmd, ctx = MoverCopiar(), ContextoComando(doc)
    v = {c.clave: (list(c.defecto) if isinstance(c.defecto, list) else c.defecto) for c in cmd.campos(ctx)}
    v.update(objeto="componentes", tipo="libre", ejes_pieza=True, dx="7 mm",
             cuerpos=[hit_desde_ref({"tipo": "cuerpo", "cuerpo": "op1.c1"}, doc.estado_final)])
    triada = next(a for a in cmd.manipuladores(ctx, v) if hasattr(a, "ejes"))
    assert np.allclose(triada.ejes, [[0, 1, 0], [-1, 0, 0], [0, 0, 1]])
    op = cmd.construir(v, ctx)
    assert op.p["ejes_pieza"] is True
    antes = minimo(s, "Caja")
    doc.agregar(op)
    d = [a - b for a, b in zip(minimo(s, "Caja"), antes, strict=True)]
    assert d == pytest.approx([0, 7, 0], abs=1e-6)
