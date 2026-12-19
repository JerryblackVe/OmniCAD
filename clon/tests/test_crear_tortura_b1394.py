"""B-1394 / B-1395: Revolución con un «eje» que no es «u», «v» ni un número, y Nervio o Red con profundidad 0, dan un
error claro en español en vez de «invalid literal for int()» o de un resultado enorme."""
import pytest

from omnicad import api

R = {"sketch": "Boceto1", "profile": "largest"}


def _l(s, nombre, **a):
    return api.llamar(s, nombre, a)


def test_eje_con_texto_dice_que_espera_y_no_el_error_de_python():
    s = api.Sesion()
    _l(s, "create_sketch", plane="XY")
    _l(s, "draw_rectangle", x1=5, y1=0, x2=15, y2=10)
    r = _l(s, "run_operation", type="revolucion", params={"perfiles": [R], "eje": "Y", "angulo": "90 deg"})
    assert not r["ok"] and "eje_ref" in r["mensaje"] and "invalid literal" not in r["mensaje"]
    assert _l(s, "run_operation", type="revolucion",
              params={"perfiles": [R], "eje_ref": "Y", "angulo": "90 deg"})["ok"]


@pytest.mark.parametrize("tipo", ["nervio", "red"])
def test_profundidad_cero_es_error(tipo):
    s = api.Sesion()
    _l(s, "create_sketch", plane="XY")
    _l(s, "draw_rectangle", x1=0, y1=0, x2=20, y2=10)
    _l(s, "run_operation", type="extrusion", params={"perfiles": [R], "distancia": "10 mm"})
    _l(s, "create_sketch", plane="XY")
    curva = _l(s, "draw_line", start_x=0, start_y=5, end_x=20, end_y=5)["result"]["entities"][0]["id"]
    r = _l(s, "run_operation", type=tipo, params={"curvas": [{"sketch": "Boceto2", "curve": curva}], "espesor": "2 mm",
                                                   "extension": "profundidad", "profundidad": "0"})
    assert not r["ok"] and "no puede ser 0" in r["mensaje"]
