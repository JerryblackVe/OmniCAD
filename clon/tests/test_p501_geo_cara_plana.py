"""P-501: `sdk.geo.cara_plana`, `chaflan` y `empalme` (SDK 1.53), directo y desde un plugin empaquetado."""
import math

import pytest
from OCP.BRepGProp import BRepGProp_Face
from OCP.gp import gp_Pnt, gp_Vec

from omnicad import api, sdk
from omnicad.nucleo import geometria as nucleo
from test_sdk_ejemplos import activar  # noqa: F401  (fixture)

# Ranura de 20 × 10 con dos extremos redondos de radio 5: la curvatura 1 es un semicírculo.
RANURA = [(0, 0), (20, 0, 1), (20, 10), (0, 10, 1)]
AREA_RANURA = 200 + math.pi * 25


def _normal_z(cara):
    bf = BRepGProp_Face(cara)
    u0, u1, v0, v1 = bf.Bounds()
    p, v = gp_Pnt(), gp_Vec()
    bf.Normal((u0 + u1) / 2, (v0 + v1) / 2, p, v)
    return v.Z()


def _caja(lado=10, alto=10):
    return sdk.geo.extruir([sdk.geo.cara_plana([(0, 0), (lado, 0), (lado, lado), (0, lado)])], (0, 0, 1), alto)


def test_la_cara_con_arcos_tiene_el_area_y_la_normal_del_plano():
    cara = sdk.geo.cara_plana(RANURA)
    assert sdk.geo.es_valida(cara) and nucleo.area(cara) == pytest.approx(AREA_RANURA)
    assert _normal_z(cara) == pytest.approx(1)
    horario = sdk.geo.cara_plana([(0, 0, -1), (0, 10), (20, 10, -1), (20, 0)])   # la misma ranura al revés
    assert nucleo.area(horario) == pytest.approx(AREA_RANURA) and _normal_z(horario) == pytest.approx(1)
    solido = sdk.geo.extruir([cara], (0, 0, 1), 4)
    assert sdk.geo.es_valida(solido) and sdk.geo.volumen(solido) == pytest.approx(AREA_RANURA * 4)


def test_plano_y_desplazamiento():
    cara = sdk.geo.cara_plana([(0, 0), (4, 0), (4, 6)], "XZ", 5)
    assert nucleo.area(cara) == pytest.approx(12)
    assert [x for p in nucleo.caja_envolvente(cara) for x in p] == pytest.approx([0, -5, 0, 4, -5, 6])   # la normal de XZ es -Y: el desplazamiento va hacia ahí
    assert nucleo.plano_de_cara(cara).normal == pytest.approx(nucleo.Plano("XZ", 5).normal)


def test_chaflan_y_empalme_con_volumen_exacto():
    caja = _caja()
    assert sdk.geo.volumen(caja) == pytest.approx(1000)
    arriba = sdk.geo.chaflan(caja, 1, ">Z")        # 4 aristas: ½·d²·40 menos 4 esquinas de d³/3
    assert sdk.geo.es_valida(arriba) and sdk.geo.volumen(arriba) == pytest.approx(1000 - (20 - 4 / 3))
    verticales = sdk.geo.empalme(caja, 2, "|Z")    # 4 aristas sueltas: (1 − π/4)·r²·alto cada una
    assert sdk.geo.es_valida(verticales) and sdk.geo.volumen(verticales) == pytest.approx(1000 - 4 * (1 - math.pi / 4) * 4 * 10)
    todas = sdk.geo.empalme(caja, 1)               # sin selector: todas las aristas
    assert sdk.geo.es_valida(todas) and sdk.geo.volumen(todas) < sdk.geo.volumen(sdk.geo.empalme(caja, 1, "<Z"))


@pytest.mark.parametrize("contorno, mensaje", [
    ([(0, 0), (1, 1)], "al menos 3 vértices"),
    ([(0, 0), (1, 1), (1, 1)], "Vértice 2"),
    ([(0, 0), (10, 10), (10, 0), (0, 10)], "se cruza"),
    ([(0, 0), (1,), (2, 2)], "tiene que ser"),
])
def test_contornos_malos_dan_un_error_claro(contorno, mensaje):
    with pytest.raises(nucleo.ErrorGeometria, match=mensaje):
        sdk.geo.cara_plana(contorno)


def test_selectores_y_distancias_malos_dan_un_error_claro():
    caja = _caja()
    with pytest.raises(nucleo.ErrorGeometria, match="Selector inválido"):
        sdk.geo.chaflan(caja, 1, "%XX")
    with pytest.raises(nucleo.ErrorGeometria, match="texto"):
        sdk.geo.empalme(caja, 1, 5)
    with pytest.raises(nucleo.ErrorGeometria, match="distancia muy grande"):
        sdk.geo.chaflan(caja, 100)


def test_se_anuncia_como_capacidad():
    assert sdk._version(sdk.VERSION_SDK) >= sdk._version("1.53") and sdk.ofrece("geo_cara_chaflan_empalme")


def test_ejemplo_empaquetado(activar):  # noqa: F811
    activar("geo_ampliada")
    sesion = api.Sesion()
    r = api.llamar(sesion, "plugin_geoamp__ranura", {"largo": 20, "ancho": 10, "espesor": 4})
    assert r["ok"], r
    assert r["result"]["volume_mm3"] == pytest.approx((200 + math.pi * 25) * 4)
    r = api.llamar(sesion, "plugin_geoamp__ranura", {"chaflan": 1})
    assert r["ok"] and r["result"]["volume_mm3"] < (200 + math.pi * 25) * 4
    assert not api.llamar(sesion, "plugin_geoamp__ranura", {"largo": 20, "chaflan": 50})["ok"]
