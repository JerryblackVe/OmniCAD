# -*- coding: utf-8 -*-
"""B-2513: según el procesador, un corte entre formas tangentes volvía sin cortar nada y se daba por bueno."""
import math

import pytest
from OCP.BRepBuilderAPI import BRepBuilderAPI_NurbsConvert

from omnicad.nucleo import geometria as geo


def _bspline(forma):
    return BRepBuilderAPI_NurbsConvert(forma, True).Shape()


@pytest.mark.parametrize("libre", [False, True], ids=["analitica", "bspline"])
@pytest.mark.parametrize("siempre", [False, True], ids=["se_reintenta", "sin_arreglo"])
def test_b2513_un_corte_que_vuelve_entero_no_se_da_por_bueno(monkeypatch, libre, siempre):
    """La falla (pieza sin cortar y común vacío en la pasada normal) depende del procesador: acá se simula."""
    caja, agujero = geo.caja(20, 20, 20, (-10, -10, 0)), geo.cilindro(3, 20, (-7, 0, 0), (0, 0, 1))   # toca la pared
    if libre:
        agujero = _bspline(agujero)
    real = geo._booleana

    def falla(a, b, op, **k):
        if k.get("fuzzy") and not siempre or op == "unir":
            return real(a, b, op, **k)
        forma = a if op == "cortar" else geo.compuesto([])
        return (forma, ()) if k.get("con_historial") else forma
    monkeypatch.setattr(geo, "_booleana", falla)
    if siempre:
        with pytest.raises(geo.ErrorGeometria, match="cortar da un imposible"):
            geo.booleano(caja, agujero, "cortar")
    else:
        r = geo.booleano(caja, agujero, "cortar")
        assert geo.es_valida(r) and geo.volumen_exacto(r) == pytest.approx(8000 - math.pi * 9 * 20, rel=2e-3)


@pytest.mark.parametrize("libre", [False, True], ids=["analitica", "bspline"])
def test_b2513_un_corte_que_no_toca_nada_sigue_valiendo(libre):
    caja = geo.caja(20, 20, 20, (-10, -10, 0))
    hueca = geo.booleano(caja, geo.cilindro(3, 20, (0, 0, 0), (0, 0, 1)), "cortar")
    for objetivo, herramienta in ((caja, geo.cilindro(3, 20, (30, 0, 0), (0, 0, 1))),       # lejos
                                  (caja, geo.cilindro(3, 20, (13, 0, 0), (0, 0, 1))),       # tangente por afuera
                                  (caja, geo.caja(5, 5, 5, (10, 0, 0))),                    # apoyada en una cara
                                  (hueca, geo.cilindro(3, 20, (0, 0, 0), (0, 0, 1)))):      # justo en el agujero
        if libre:
            herramienta = _bspline(herramienta)
        r = geo.booleano(objetivo, herramienta, "cortar")
        assert geo.volumen_exacto(r) == pytest.approx(geo.volumen_exacto(objetivo), rel=1e-6)
