# -*- coding: utf-8 -*-
"""B-1156: Mover › Girar acepta lo mismo como eje en la API y en la tarjeta: eje, arista recta, arista circular y cara
cilíndrica (una cara plana no)."""
import pytest

from omnicad import api


def ok(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], r
    return r["result"]


def centro_x_y(s, nombre):
    caja = next(c for c in ok(s, "get_scene_info")["bodies"] if c["name"] == nombre)["bounding_box"]
    return [(a + b) / 2 for a, b in zip(caja["min"][:2], caja["max"][:2], strict=True)]


def _escena():
    s = api.Sesion()
    ok(s, "create_cylinder", radius=5, height=20, name="Eje")
    ok(s, "create_box", length=10, width=10, height=10, x=100, name="B")
    return s


@pytest.mark.parametrize("que", ["cara", "arista"])
def test_el_giro_acepta_cara_cilindrica_y_arista_circular_como_eje(que):
    s = _escena()
    if que == "cara":
        ref = ok(s, "find_faces", body="Eje", selector="%CYLINDER")["faces"][0]["id"]
    else:
        ref = ok(s, "find_edges", body="Eje", selector="%CIRCLE")["edges"][0]["id"]
    ok(s, "move_body", body="B", type="rotate", axis=ref, angle=90)
    x, y = centro_x_y(s, "B")
    assert x == pytest.approx(0, abs=1e-6) and y == pytest.approx(100, abs=1e-6)


def test_el_giro_rechaza_una_cara_plana_como_eje():
    s = _escena()
    tapa = ok(s, "find_faces", body="Eje", selector=">Z")["faces"][0]["id"]
    r = api.llamar(s, "move_body", {"body": "B", "type": "rotate", "axis": tapa, "angle": 90})
    assert not r["ok"] and r["error_kind"] == "INVALID_ARGUMENTS", r


def test_la_tarjeta_de_mover_acepta_la_arista_circular_y_la_cara_cilindrica_como_eje():
    from omnicad.ui.comando import ContextoComando, acepta
    from omnicad.ui.comandos.modificar import MoverCopiar
    campo = next(c for c in MoverCopiar().campos(ContextoComando(api.Sesion().doc)) if c.clave == "eje")
    circulo = {"tipo": "arista", "ref": {"firma": {"geom": "circulo"}}}
    assert acepta(campo.filtros, circulo)
    assert acepta(campo.filtros, {"tipo": "cara", "ref": {"firma": {"geom": "cilindro"}}})
    assert not acepta(campo.filtros, {"tipo": "cara", "ref": {"firma": {"geom": "plano"}}, "plano": object()})
