"""P-438: repartir cuerpos a lo largo de un eje con separación pareja."""
import pytest

from omnicad import api


def llamar(sesion, nombre, **args):
    resultado = api.llamar(sesion, nombre, args)
    assert resultado["ok"], resultado
    return resultado["result"]


def _cajas(s, largos, xs):
    """Cajas de `largo` en X (10 de ancho y alto) con la esquina en x; devuelve sus ids."""
    return [llamar(s, "create_box", length=l, width=10, height=10, x=x, anchor="corner")["bodies_created"][0]["id"]
            for l, x in zip(largos, xs, strict=True)]


def _x(s, cid):
    c = llamar(s, "get_physical_properties", bodies=[cid])["bodies"][0]["bounding_box"]
    return tuple(c["min"][:1] + c["max"][:1])


def test_huecos_iguales_dejan_primero_y_ultimo():
    s = api.Sesion()
    ids = _cajas(s, [10, 20, 30], [0, 15, 100])        # anchos 10 + 20 + 30; de 0 a 130 quedan 70 libres: 35 y 35
    r = llamar(s, "distribute_bodies", bodies=ids, axis="x")
    assert r["order"] == ids
    assert _x(s, ids[0]) == pytest.approx((0, 10)) and _x(s, ids[2]) == pytest.approx((100, 130))
    assert _x(s, ids[1]) == pytest.approx((45, 65))
    assert r["gaps_mm"] == pytest.approx([35, 35])


def test_centros_parejos_y_orden_por_posicion():
    s = api.Sesion()
    ids = _cajas(s, [10, 40, 10], [200, 5, 0])          # por posición: ids[2] (0), ids[1] (5), ids[0] (200)
    r = llamar(s, "distribute_bodies", bodies=ids, axis="x", mode="centers")
    assert r["order"] == [ids[2], ids[1], ids[0]]
    centros = [sum(_x(s, i)) / 2 for i in r["order"]]
    assert centros == pytest.approx([5, 105, 205])      # de 5 a 205, el del medio justo en la mitad


def test_separacion_fija_deja_solo_el_primero():
    s = api.Sesion()
    ids = _cajas(s, [10, 10, 10], [0, 50, 70])
    r = llamar(s, "distribute_bodies", bodies=ids, axis="x", mode="spacing", spacing=5)
    assert _x(s, ids[0]) == pytest.approx((0, 10)) and _x(s, ids[1]) == pytest.approx((15, 25))
    assert _x(s, ids[2]) == pytest.approx((30, 40))
    assert r["gaps_mm"] == pytest.approx([5, 5])


def test_solo_se_mueve_sobre_el_eje_y_se_deshace():
    s = api.Sesion()
    ids = _cajas(s, [10, 10, 10], [0, 20, 90])
    antes = llamar(s, "get_physical_properties", bodies=[ids[1]])["bodies"][0]["bounding_box"]
    llamar(s, "distribute_bodies", bodies=ids, axis="x")
    despues = llamar(s, "get_physical_properties", bodies=[ids[1]])["bodies"][0]["bounding_box"]
    assert despues["min"][1:] == antes["min"][1:] and despues["min"][0] == pytest.approx(45)
    llamar(s, "undo")
    assert _x(s, ids[1]) == pytest.approx((20, 30))


def test_con_una_arista_como_eje():
    s = api.Sesion()
    ids = _cajas(s, [10, 10, 10], [0, 20, 90])
    r = llamar(s, "distribute_bodies", bodies=ids, axis="edges:|X and <Y and <Z", ref_body=ids[0])
    assert r["gaps_mm"] == pytest.approx([35, 35])


def test_errores_claros():
    s = api.Sesion()
    ids = _cajas(s, [10, 10], [0, 20])
    for args in ({"bodies": ids[:1]}, {"bodies": ids, "axis": "w"}, {"bodies": ids, "spacing": 3}):
        r = api.llamar(s, "distribute_bodies", args)
        assert not r["ok"], args
    # sin lugar entre el primero y el último: avisa que quedan encimados
    solapados = _cajas(s, [30, 30, 30], [0, 10, 20])
    r = api.llamar(s, "distribute_bodies", {"bodies": solapados, "axis": "x"})
    assert r["ok"] and any("encimados" in a for a in r["avisos"])


def test_orden_reportado_es_por_centro_con_cuerpos_de_distinto_largo():
    s = api.Sesion()
    ids = _cajas(s, [100, 10, 10], [0, 10, 200])        # el grande empieza antes, pero su centro (50) pasa al chico (15)
    r = llamar(s, "distribute_bodies", bodies=ids, axis="x", mode="spacing", spacing=5)
    assert r["order"] == [ids[1], ids[0], ids[2]]       # igual que usa la operación
    assert r["gaps_mm"] == pytest.approx([5, 5])
