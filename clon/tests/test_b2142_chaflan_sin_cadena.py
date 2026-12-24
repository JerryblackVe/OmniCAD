# -*- coding: utf-8 -*-
"""B-2142: con «Cadena tangente» apagada se achaflana solo lo elegido, no el lazo tangente entero."""
import math

import pytest
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
from OCP.gp import gp_Pnt
from test_b2070_empalme_sin_cadena import _aristas, _arriba, _prisma_redondeado, _volumen

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import referencias as refs
from omnicad.nucleo import solidos_modificar as sm
from omnicad.timeline import operaciones as ops
from omnicad.timeline.documento import _migrar
from omnicad.timeline.ops_modificar import OpChaflan


def _chaflanar(doc, aristas, distancia="1 mm", **mas):
    doc.agregar(OpChaflan(doc.nuevo_id(), aristas=aristas, distancia=distancia, **mas))
    return doc.resultados[-1]


@pytest.mark.parametrize("d", [1, 5])       # 5 > radio 4 de la esquina: la cadena entera no entraría
def test_recta_sola(d):
    doc = _prisma_redondeado()
    antes = _volumen(doc)
    arista = max(_aristas(doc, _arriba("linea")), key=lambda r: r["firma"]["largo"])
    r = _chaflanar(doc, [arista], f"{d} mm", cadena_tangente=False)
    assert r.estado == "ok", r.mensaje
    assert antes - _volumen(doc) == pytest.approx(d * d / 2 * arista["firma"]["largo"], abs=1e-3)


def test_arco_solo():
    doc = _prisma_redondeado()
    antes = _volumen(doc)
    r = _chaflanar(doc, _aristas(doc, _arriba("circulo"))[:1], cadena_tangente=False)
    assert r.estado == "ok", r.mensaje
    assert antes - _volumen(doc) == pytest.approx(0.5 * (4 - 1 / 3) * math.pi / 2, abs=1e-3)


@pytest.mark.parametrize("voltear", [False, True])
@pytest.mark.parametrize("tipo", ["dos_distancias", "distancia_angulo"])
def test_el_tramo_solo_es_el_chaflan_del_kernel(tipo, voltear):
    """En una esquina que no es de 90°: mismo lado para cada distancia y mismo ángulo que el kernel."""
    alambre = BRepBuilderAPI_MakePolygon()
    for p in ((0, 0, 0), (20, 0, 0), (26, 10, 0), (0, 10, 0)):
        alambre.Add(gp_Pnt(*p))
    alambre.Close()
    forma = geo.extruir([BRepBuilderAPI_MakeFace(alambre.Wire()).Face()], (0, 0, 1), 8)
    arista = next(a for a in refs.subformas(forma, "arista")     # la vertical de x=20: 121°, no 90°
                  if {tuple(round(x) for x in p) for p in refs.firma(a)["extremos"]} == {(20, 0, 0), (20, 0, 8)})
    grupo = {"tipo": tipo, "distancia": 1.0, "distancia2": 2.0, "angulo": 25.0, "voltear": voltear, "aristas": [arista]}
    kernel = sm.chaflan(forma, [grupo])
    tramo = sm._chaflanar_tramos(forma, [(grupo, arista)], [], "chaflan", None)
    assert geo.es_valida(tramo)
    for a, b in ((kernel, tramo), (tramo, kernel)):
        assert geo.volumen(geo.booleano(a, b, "cortar")) < 1e-6


def test_con_cadena_sigue_tomando_el_lazo():
    doc = _prisma_redondeado()
    antes = _volumen(doc)
    _chaflanar(doc, _aristas(doc, _arriba("linea"))[:1])
    assert antes - _volumen(doc) > 0.5 * 100


def test_receta_vieja_se_sigue_llevando_el_lazo():
    doc = _prisma_redondeado()
    antes = _volumen(doc)
    d = OpChaflan("op9", aristas=_aristas(doc, _arriba("linea"))[:1], cadena_tangente=False).a_dict()
    del d["params"]["version_cadena"]
    doc.agregar(ops.operacion_desde_dict(_migrar(d)))
    assert antes - _volumen(doc) > 0.5 * 100


def test_distancia_que_no_entra_lo_dice():
    doc = _prisma_redondeado()
    r = _chaflanar(doc, _aristas(doc, _arriba("linea"))[:1], "30 mm", cadena_tangente=False)
    assert r.estado == "error" and "distancia" in r.mensaje
