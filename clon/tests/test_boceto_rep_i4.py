# -*- coding: utf-8 -*-
"""Reparación de Boceto, paso I4: H79 (aviso), H101, H103, H107 y H117."""
import math

import numpy as np
import pytest

import test_boceto_reparacion as base
from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo.perfiles import (proyectar_giro_forma)
from omnicad.restricciones import boceto_primitivas
from omnicad.restricciones.boceto import Boceto, ErrorBoceto

app_qt, ventana_del_modulo, ventana = base.app_qt, base.ventana_del_modulo, base.ventana      # las mismas fixtures


def _sesion():
    s = api.Sesion()

    def ok(nombre, **a):
        r = api.llamar(s, nombre, a)
        assert r["ok"], r
        return r
    return s, ok


# ---------------------------------------------------------------- H101
def _punto(ok, pid):
    return next([p["x"], p["y"]] for p in ok("get_sketch", sketch="S")["result"]["points"] if p["id"] == pid)


def test_h101_escalar_un_boceto_entero_escala_los_puntos_sueltos():
    _s, ok = _sesion()
    ok("create_sketch", name="S", plane="XY")
    ok("draw_rectangle", sketch="S", x1=0, y1=0, x2=40, y2=20)
    suelto = ok("draw_point", sketch="S", x=10, y=5)["result"]["points"][0]
    ok("scale_body", sketches=["S"], factor=2)
    assert _punto(ok, suelto) == pytest.approx([20, 10], abs=1e-6)


def test_h101_un_punto_suelto_fijo_se_queda_y_no_traba_la_escala():
    _s, ok = _sesion()
    ok("create_sketch", name="S", plane="XY")
    ok("draw_rectangle", sketch="S", x1=0, y1=0, x2=40, y2=20)
    suelto = ok("draw_point", sketch="S", x=10, y=5)["result"]["points"][0]
    ok("add_constraint", sketch="S", type="fix", entities=[suelto])
    ok("scale_body", sketches=["S"], factor=2)
    assert _punto(ok, suelto) == pytest.approx([10, 5], abs=1e-6)


# ---------------------------------------------------------------- H103
def test_h103_revincular_que_falla_deja_la_proyeccion_como_estaba():
    b = Boceto()
    linea = [("linea", None, (0.0, 0.0), (10.0, 0.0))]
    b.agregar_proyeccion(linea, [], origen={"modo": "project", "refs": [{"tipo": "eje", "id": "X"}],
                                            "infinitas": {"0": 30.0}})
    registro = b.proyecciones[0]
    antes = dict(registro)
    with pytest.raises(ErrorBoceto):
        b.revincular(registro["id"], [{"tipo": "eje", "id": "Y"}], linea + [("linea", None, (0.0, 5.0), (10.0, 5.0))],
                     [], {"0": 99.0, "1": 99.0})
    assert registro == antes


# ---------------------------------------------------------------- H107
def _perfil_de(curva, tolerancia):
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
    plano = geo.Plano.desde_marco((0, 0, 0), (0, -1, 0), (1, 0, 0), "XZ")
    prims, _ = proyectar_giro_forma(BRepBuilderAPI_MakeEdge(curva).Edge(), plano, ((0, 0, 0), (0, 0, 1)), tolerancia)
    return [(np.array(p[2]), np.array(p[3])) for p in prims]


def _lejos(q, tramos):
    a, b = (np.array([t[i] for t in tramos]) for i in (0, 1))
    ab = b - a
    t = np.clip(np.einsum("ij,ij->i", q - a, ab) / np.einsum("ij,ij->i", ab, ab), 0.0, 1.0)
    return float(np.linalg.norm(q - a - t[:, None] * ab, axis=1).min())


@pytest.mark.parametrize("radio,tolerancia", [(5000.0, 0.1), (20000.0, 0.01)])
def test_h107_un_arco_grande_cumple_la_tolerancia(radio, tolerancia):
    from OCP.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt
    # círculo en el plano meridiano XZ, centro a 2·radio del eje: su perfil es el mismo círculo
    curva = gp_Circ(gp_Ax2(gp_Pnt(2 * radio, 0, 0), gp_Dir(0, 1, 0)), radio)
    tramos = _perfil_de(curva, tolerancia)
    puntos = np.array([p for t in tramos for p in t])
    centro = np.array([(puntos[:, 0].min() + puntos[:, 0].max()) / 2, (puntos[:, 1].min() + puntos[:, 1].max()) / 2])
    assert abs(centro[0]) == pytest.approx(2 * radio, abs=2 * tolerancia)
    peor = max(_lejos(centro + radio * np.array([math.cos(a), math.sin(a)]), tramos)
               for a in np.linspace(0, 2 * math.pi, 3001))
    assert peor <= tolerancia * 1.001


def test_h107_un_arco_chico_da_los_mismos_tramos_que_antes():
    """Un proyecto guardado no pierde el vínculo de su proyección: si ya cumplía, los tramos son los de siempre."""
    from OCP.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt
    curva = gp_Circ(gp_Ax2(gp_Pnt(20, 0, 0), gp_Dir(0, 1, 0)), 10.0)
    assert len(_perfil_de(curva, 0.1)) == 31          # medido con el código de antes


def test_h107_un_perfil_que_va_y_vuelve_no_pierde_su_extremo():
    from OCP.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt
    # círculo perpendicular al eje y descentrado: su perfil es un segmento de r = 100 a r = 500, y el empalme cae en
    # el medio (el punto inicial de la curva no es un extremo)
    curva = gp_Circ(gp_Ax2(gp_Pnt(300, 0, 0), gp_Dir(0, 0, 1), gp_Dir(0, 1, 0)), 200.0)
    radios = [abs(p[0]) for t in _perfil_de(curva, 0.1) for p in t]
    assert min(radios) == pytest.approx(100, abs=0.1)
    assert max(radios) == pytest.approx(500, abs=0.1)


# ---------------------------------------------------------------- H117
@pytest.mark.parametrize("cache,modulo,funcion,args", [
    ("_contornos_texto", "perfiles", "contornos_texto", ("hola-h117", "F", 5.0, False, False)),
    ("_contornos_camino", "fuentes", "contornos_en_camino",
     ("hola-h117", "F", 5.0, False, False, 0.0, "izq", 0.0, "izq", 0.0, False, ((0.0, 0.0), (10.0, 0.0)))),
    ("_mapa_texto", "fuentes", "mapa_texto",
     ("hola-h117", "F", 5.0, False, False, (0.0, 1.0, "izq", "base", 0.0, False, False))),
    ("_paradas_camino", "fuentes", "paradas_en_camino",
     ("hola-h117", "F", 5.0, False, False, 0.0, "izq", 0.0, "izq", 0.0, False, ((0.0, 0.0), (10.0, 0.0)))),
])
def test_h117_una_letra_que_fallo_no_queda_vacia_en_memoria(monkeypatch, cache, modulo, funcion, args):
    import importlib
    veces = []

    def falla_una_vez(*a, **k):
        veces.append(1)
        if len(veces) == 1:
            raise OSError("la letra no se pudo leer")
        return ["contorno"]
    monkeypatch.setattr(importlib.import_module(f"omnicad.nucleo.{modulo}"), funcion, falla_una_vez)
    guardada = getattr(boceto_primitivas, cache)
    assert not guardada(*args)
    assert guardada(*args), "el fallo quedó guardado"
    assert guardada(*args) and len(veces) == 2, "lo que salió bien se sigue guardando"
