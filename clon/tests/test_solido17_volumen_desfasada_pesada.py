"""SOLIDO-17: medir el volumen de un vaciado de solevación ondulada (cara desfasada de una B-spline de miles de polos) se
quedaba en la malla fina (más de 750 s) y se repetía en cada consulta. Ahora vale la malla de control y se recuerda."""
import math

import pytest
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
from OCP.Geom import Geom_BSplineSurface, Geom_OffsetSurface
from OCP.gp import gp_Pnt, gp_Vec

from omnicad.nucleo import geometria as geo
from omnicad.nucleo.editar_cara import Array1_double, Array1_int, Array2_gp_Pnt
from omnicad.ui.medidas import texto_medidas


def _solido_desfasado(nu):
    """Prisma de 10 mm sobre la cara desfasada 1 mm de una B-spline ondulada de `nu` × 4 polos."""
    nv = 4
    polos = Array2_gp_Pnt(1, nu, 1, nv)
    for i in range(nu):
        for j in range(nv):
            polos.SetValue(i + 1, j + 1, gp_Pnt(100 * i / (nu - 1), 10 * j, math.sin(12 * i / (nu - 1))))

    def nudos(n, grado):
        tramos = n - grado
        k, m = Array1_double(1, tramos + 1), Array1_int(1, tramos + 1)
        for i in range(tramos + 1):
            k.SetValue(i + 1, i / tramos)
            m.SetValue(i + 1, grado + 1 if i in (0, tramos) else 1)
        return k, m

    (ku, mu), (kv, mv) = nudos(nu, 3), nudos(nv, 3)
    base = Geom_BSplineSurface(polos, ku, kv, mu, mv, 3, 3)
    cara = BRepBuilderAPI_MakeFace(Geom_OffsetSurface(base, 1.0), 1e-6).Face()
    return BRepPrimAPI_MakePrism(cara, gp_Vec(0, 0, 10)).Shape()


def _espiar(monkeypatch):
    llamadas = []
    original = geo._integrar_malla
    monkeypatch.setattr(geo, "_integrar_malla", lambda *a, **k: llamadas.append(a[2:4]) or original(*a, **k))
    return llamadas, original


def test_la_desfasada_pesada_mide_una_sola_vez_con_una_malla_en_mm(monkeypatch):
    forma = _solido_desfasado(600)
    assert geo.es_valida(forma) and geo.medida_lenta(forma)
    llamadas, original = _espiar(monkeypatch)
    v = geo.volumen(forma)
    assert geo.volumen(forma) == v
    assert llamadas == [(geo._DEFLEXION_PESADA, False)]
    fina = original(geo.BRepBuilderAPI_Copy(forma).Shape(), geo.BRepGProp.VolumeProperties_s, 0.01, False).Mass()
    assert v == pytest.approx(fina, rel=3e-3)


def test_la_desfasada_liviana_conserva_la_malla_de_control_y_la_fina(monkeypatch):
    forma = _solido_desfasado(40)
    assert not geo.medida_lenta(forma)
    llamadas, _ = _espiar(monkeypatch)
    geo.volumen(forma)
    assert llamadas[0] == (geo._CONTROL_RELATIVO, True) and llamadas[-1][1] is False


def test_la_barra_de_estado_no_mide_la_desfasada_pesada(monkeypatch):
    monkeypatch.setattr(geo, "volumen", lambda f: pytest.fail("la barra de estado midió un cuerpo pesado"))
    hit = {"tipo": "cuerpo", "forma": _solido_desfasado(600), "ref": {}}
    assert texto_medidas([hit]) == "1 Cuerpo | Volumen: en Propiedades"
