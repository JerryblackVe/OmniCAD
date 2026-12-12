"""P-437: ejes principales y planos de simetría de una pieza como sugerencia para mover (Smart Gizmo)."""
import numpy as np
import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo.analisis import ejes_de_pieza


def llamar(sesion, nombre, **args):
    resultado = api.llamar(sesion, nombre, args)
    assert resultado["ok"], resultado
    return resultado["result"]


def _normales(r):
    return [np.array(q["normal"]) for q in r["simetrias"]]


def test_caja_tiene_tres_simetrias_y_ejes_del_diseno():
    r = ejes_de_pieza(geo.caja(40, 20, 10))
    assert r["centro"] == pytest.approx((20, 10, 5), abs=1e-6)
    assert len(r["simetrias"]) == 3
    E = np.array(r["ejes"])
    assert np.abs(E).max(axis=1) == pytest.approx([1, 1, 1], abs=1e-6)       # cada eje es uno del diseño
    assert np.linalg.det(E) == pytest.approx(1.0)      # terna derecha


def test_pieza_en_l_solo_es_simetrica_en_su_altura():
    L = geo.booleano(geo.caja(40, 10, 10), geo.caja(10, 30, 10, (0, 0, 0)), "unir")
    r = ejes_de_pieza(L)
    assert len(r["simetrias"]) == 1
    assert abs(_normales(r)[0][2]) == pytest.approx(1.0, abs=1e-6)       # el plano z = 5


def test_sin_simetrias_no_las_calcula():
    assert ejes_de_pieza(geo.caja(40, 20, 10), con_simetrias=False)["simetrias"] == []


def test_mover_con_frame_body_sigue_el_eje_principal_de_la_pieza():
    s = api.Sesion()
    cid = llamar(s, "create_box", length=40, width=20, height=10, anchor="corner")["bodies_created"][0]["id"]
    llamar(s, "move_body", body=cid, rotate=[0, 0, 30])                    # la pieza queda girada 30° sobre Z
    ej = llamar(s, "suggest_move_axes", body=cid)
    assert len(ej["symmetry_planes"]) == 3
    antes = np.array(llamar(s, "get_physical_properties", bodies=[cid])["total"]["center_of_mass"])
    llamar(s, "move_body", body=cid, translate=[10, 20, 30], frame_body=cid)
    despues = np.array(llamar(s, "get_physical_properties", bodies=[cid])["total"]["center_of_mass"])
    esperado = np.array([10, 20, 30]) @ np.array(ej["axes"])         # translate medido sobre los ejes de la pieza
    assert despues - antes == pytest.approx(esperado, abs=1e-3)
    assert not np.allclose(esperado, [10, 20, 30], atol=1.0)                   # y no es el desplazamiento del diseño


def test_frame_body_no_se_combina_con_frame_ni_con_position():
    s = api.Sesion()
    cid = llamar(s, "create_box", length=10, width=10, height=10)["bodies_created"][0]["id"]
    r = api.llamar(s, "move_body", {"body": cid, "position": [1, 2, 3], "frame_body": cid})
    assert not r["ok"] and r["error_kind"] == "INVALID_ARGUMENTS"
    assert not api.llamar(s, "suggest_move_axes", {"body": "no_existe"})["ok"]


def test_frame_body_con_una_superficie_falla_claro():
    s = api.Sesion()
    sup = llamar(s, "create_surface_box", length=10, width=10, height=10)["bodies_created"][0]["id"]
    caja = llamar(s, "create_box", length=10, width=10, height=10)["bodies_created"][0]["id"]
    r = api.llamar(s, "move_body", {"body": caja, "translate": [1, 0, 0], "frame_body": sup})
    assert not r["ok"] and "sólido" in r["mensaje"]
    assert not api.llamar(s, "suggest_move_axes", {"body": sup})["ok"]
