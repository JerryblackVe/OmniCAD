# -*- coding: utf-8 -*-
"""Reparación de Boceto, carril API (H4 y H132): las herramientas trabajan sobre la geometría que se ve.

El boceto de base es el del reporte: un rectángulo de 40×20 con una cota de 80 en el lado de abajo, o sea que la
geometría guardada (40 de ancho) ya no es la resuelta (80). Cada familia de herramientas tiene un caso acá."""
import pytest

from omnicad import api


def _rectangulo():
    """(llamar, id de la cota, ids de los lados abajo, derecha, arriba, izquierda)."""
    s = api.Sesion()

    def ok(nombre, **a):
        r = api.llamar(s, nombre, a)
        assert r["ok"], r
        return r["result"]
    ok("create_sketch", name="S", plane="XY")
    lados = [e["id"] for e in ok("draw_rectangle", sketch="S", x1=0, y1=0, x2=40, y2=20)["entities"]]
    ok("add_dimension", sketch="S", type="distance", entities=[lados[0]], value=80)
    return ok, _boceto(ok)["dimensions"][0]["id"], lados


def _boceto(ok):
    return ok("get_sketch", sketch="S")


def _curva(ok, cid):
    return next(e for e in _boceto(ok)["entities"] if e["id"] == cid)


def _punta(ok, cid, cual="end"):
    return pytest.approx(_curva(ok, cid)[cual], abs=1e-6)


def _largos(ok, lados):
    return [_curva(ok, c)["length"] for c in lados]


def test_la_geometria_de_base_es_la_resuelta():
    ok, _cota, lados = _rectangulo()
    assert _largos(ok, lados) == pytest.approx([80, 20, 80, 20], abs=1e-6)


# ---------------------------------------------------------------- dibujar
def test_h4_dibujar_desde_una_esquina_arranca_donde_se_pide():
    ok, _cota, lados = _rectangulo()
    (linea,) = ok("draw_line", sketch="S", start_x=40, start_y=0, end_x=40, end_y=-10)["entities"]
    assert _curva(ok, linea["id"])["start"] == pytest.approx([40, 0], abs=1e-6)
    assert _curva(ok, linea["id"])["length"] == pytest.approx(10, abs=1e-6)
    assert _largos(ok, lados) == pytest.approx([80, 20, 80, 20], abs=1e-6)


# ---------------------------------------------------------------- transformar
def test_h4_girar_conserva_la_forma_y_la_cota():
    ok, _cota, lados = _rectangulo()
    ok("transform_sketch", sketch="S", entities=lados, angle=90, center_x=0, center_y=0)
    assert _largos(ok, lados) == pytest.approx([80, 20, 80, 20], abs=1e-6)
    assert _curva(ok, lados[0])["end"] == pytest.approx([0, 80], abs=1e-6)
    assert [c["value"] for c in _boceto(ok)["dimensions"]] == pytest.approx([80], abs=1e-6)


def test_mover_un_punto_parte_de_lo_que_se_ve():
    ok, _cota, lados = _rectangulo()
    esquina = _curva(ok, lados[2])["points"][0]                    # (80, 20)
    ok("move_sketch_point", sketch="S", point=esquina, x=80, y=35)
    assert _largos(ok, lados) == pytest.approx([80, 35, 80, 35], abs=1e-6)


# ---------------------------------------------------------------- borrar
def test_h4_borrar_la_cota_deja_la_medida_que_se_veia():
    ok, cota, lados = _rectangulo()
    ok("delete_sketch_entities", sketch="S", entities=[cota])
    assert not _boceto(ok)["dimensions"]
    assert _largos(ok, lados) == pytest.approx([80, 20, 80, 20], abs=1e-6)


# ---------------------------------------------------------------- modificar
def test_empalmar_la_esquina_que_movio_la_cota():
    ok, _cota, lados = _rectangulo()
    ok("sketch_fillet", sketch="S", radius=5, entity1=lados[0], entity2=lados[1])
    assert _largos(ok, lados[:2]) == pytest.approx([75, 15], abs=1e-6)


# ---------------------------------------------------------------- patrones
def test_patron_copia_el_lado_con_su_largo_resuelto():
    ok, _cota, lados = _rectangulo()
    r = ok("sketch_rectangular_pattern", sketch="S", entities=[lados[0]], count1=2, distance1=30, angle=90)
    (copia,) = [e["id"] for e in r["entities"] if e["type"] == "line"]
    assert _curva(ok, copia)["length"] == pytest.approx(80, abs=1e-6)


# ---------------------------------------------------------------- cotas
def _texto_de_cota(ok):
    """(distancia del texto a la línea, corrimiento desde el medio) de la única cota."""
    (c,) = _boceto(ok)["dimensions"]
    return abs(c["offset"]), c["text_offset"]


def test_h132_la_posicion_del_texto_de_la_cota_queda_donde_se_pide():
    ok, cota, _lados = _rectangulo()
    ok("edit_dimension", sketch="S", dimension=cota, position=[60, -15])
    assert _texto_de_cota(ok) == pytest.approx((15, 20), abs=1e-6)         # x = 60 en un lado de 80: 20 desde el medio


def test_cambiar_el_valor_y_la_posicion_a_la_vez():
    ok, cota, lados = _rectangulo()
    ok("edit_dimension", sketch="S", dimension=cota, value=100, position=[60, -15])
    assert _largos(ok, lados) == pytest.approx([100, 20, 100, 20], abs=1e-6)
    assert _texto_de_cota(ok) == pytest.approx((15, 10), abs=1e-6)         # x = 60 en un lado de 100


def test_un_desfase_negativo_no_se_da_vuelta_con_cada_edicion():
    ok, _cota, lados = _rectangulo()
    (linea,) = ok("draw_line", sketch="S", start_x=0, start_y=50, end_x=30, end_y=50)["entities"]
    r = ok("offset_sketch_curves", sketch="S", entity=linea["id"], distance=10, side_x=5, side_y=55)
    copia = r["entities"][0]["id"]
    ok("edit_dimension", sketch="S", dimension=r["dimensions"][0]["id"], value=-5)
    for i in range(3):
        ok("draw_line", sketch="S", start_x=100, start_y=10 * i, end_x=110, end_y=10 * i)
        assert _curva(ok, copia)["start"][1] == pytest.approx(45, abs=1e-6)


# ---------------------------------------------------------------- vectores e importar
def test_una_operacion_vectorial_que_borra_la_cota_no_devuelve_atras_lo_demas():
    ok, _cota, lados = _rectangulo()
    (suelta,) = ok("draw_line", sketch="S", start_x=100, start_y=30, end_x=120, end_y=30)["entities"]
    ok("add_dimension", sketch="S", type="distance", entities=[lados[0], suelta["id"]], value=60)
    antes = _curva(ok, suelta["id"])
    ok("offset_profiles", sketch="S", profiles=[0], distance=2, keep_original=False)       # borra el rectángulo y la cota
    ahora = _curva(ok, suelta["id"])
    assert (ahora["start"], ahora["end"]) == (pytest.approx(antes["start"], abs=1e-6), pytest.approx(antes["end"], abs=1e-6))


# ---------------------------------------------------------------- un boceto en conflicto no empeora
def test_en_conflicto_se_trabaja_como_antes_sin_perder_geometria():
    ok, _cota, _lados = _rectangulo()
    ok("create_parameter", name="c", expression="30 mm")
    tri = [ok("draw_line", sketch="S", start_x=a, start_y=b, end_x=d, end_y=e)["entities"][0]["id"]
           for a, b, d, e in ((0, 100, 30, 100), (30, 100, 15, 126), (15, 126, 0, 100))]
    for lado, valor in zip(tri, (30, 30, "c"), strict=True):
        ok("add_dimension", sketch="S", type="distance", entities=[lado], value=valor)
    antes = [(e["id"], e["start"], e["end"]) for e in _boceto(ok)["entities"]]
    ok("set_parameter", name="c", expression="100 mm")             # 30, 30 y 100 no cierran un triángulo
    assert _boceto(ok)["status"] == "over_constrained"
    ok("draw_line", sketch="S", start_x=0, start_y=50, end_x=10, end_y=50)
    ahora = {e["id"]: (e["start"], e["end"]) for e in _boceto(ok)["entities"]}
    assert all(ahora[i][0] == pytest.approx(a, abs=1e-6) and ahora[i][1] == pytest.approx(b, abs=1e-6) for i, a, b in antes[:4])
    assert {i for i, _a, _b in antes} <= set(ahora)
