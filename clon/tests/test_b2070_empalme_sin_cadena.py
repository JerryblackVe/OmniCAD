# -*- coding: utf-8 -*-
"""B-2070: con «Cadena tangente» apagada se empalma solo lo elegido, no el lazo tangente entero."""
import math

import pytest

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import referencias as refs
from omnicad.timeline import operaciones as ops
from omnicad.timeline.documento import Documento, _migrar
from omnicad.timeline.ops_modificar import OpEmpalme


def _esquina(r, largo):
    """Volumen que quita un redondeo de radio `r` en una arista recta de 90°."""
    return (1 - math.pi / 4) * r * r * largo


def _aristas(doc, filtro):
    (cid, c), = doc.estado_final.cuerpos.items()
    return [refs.referencia(cid, a, c.forma) for a in refs.subformas(c.forma, "arista") if filtro(refs.firma(a))]


def _prisma_redondeado():
    """Caja 40 × 20 × 10 con las 4 aristas verticales en radio 4: arriba queda un lazo de 4 rectas y 4 arcos."""
    doc = Documento()
    doc.agregar(ops.OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="40", largo="20", alto="10"))
    doc.agregar(OpEmpalme(doc.nuevo_id(), radio="4 mm", aristas=_aristas(
        doc, lambda f: abs(f["extremos"][0][2] - f["extremos"][1][2]) > 1)))
    return doc


def _volumen(doc):
    (c,) = doc.estado_final.cuerpos.values()
    assert geo.es_valida(c.forma) and len(geo.solidos(c.forma)) == 1
    return geo.volumen_exacto(c.forma)


def _arriba(geom):
    return lambda f: f["geom"] == geom and abs(f["medio"][2] - 10) < 1e-6


def _empalmar(doc, aristas, radio="1 mm", **mas):
    doc.agregar(OpEmpalme(doc.nuevo_id(), aristas=aristas, radio=radio, **mas))
    return doc.resultados[-1]


@pytest.mark.parametrize("radio", [1, 5])       # 5 > radio 4 de la esquina: la cadena entera no entraría
def test_recta_sola(radio):
    doc = _prisma_redondeado()
    antes = _volumen(doc)
    arista = max(_aristas(doc, _arriba("linea")), key=lambda r: r["firma"]["largo"])
    r = _empalmar(doc, [arista], f"{radio} mm", cadena_tangente=False)
    assert r.estado == "ok", r.mensaje
    assert antes - _volumen(doc) == pytest.approx(_esquina(radio, arista["firma"]["largo"]), abs=1e-3)


def test_arco_solo():
    doc = _prisma_redondeado()
    antes = _volumen(doc)
    r = _empalmar(doc, _aristas(doc, _arriba("circulo"))[:1], cadena_tangente=False)
    assert r.estado == "ok", r.mensaje
    centroide = (10 - 3 * math.pi) / (12 - 3 * math.pi)     # Pappus: a esta distancia de la esquina, para radio 1
    assert antes - _volumen(doc) == pytest.approx((1 - math.pi / 4) * (4 - centroide) * math.pi / 2, abs=1e-3)


def test_lazo_menos_una_es_el_lazo_menos_esa():
    doc = _prisma_redondeado()
    lazo = _aristas(doc, lambda f: abs(f["medio"][2] - 10) < 1e-6)
    recta = next(r for r in lazo if r["firma"]["geom"] == "linea")
    antes = _volumen(doc)
    _empalmar(doc, lazo, cadena_tangente=False)
    entero = antes - _volumen(doc)
    doc2 = _prisma_redondeado()
    r = _empalmar(doc2, [a for a in _aristas(doc2, lambda f: abs(f["medio"][2] - 10) < 1e-6) if a != recta],
                  cadena_tangente=False)
    assert r.estado == "ok", r.mensaje
    assert antes - _volumen(doc2) == pytest.approx(entero - _esquina(1, recta["firma"]["largo"]), abs=1e-3)


def test_con_cadena_sigue_tomando_el_lazo():
    doc = _prisma_redondeado()
    antes = _volumen(doc)
    _empalmar(doc, _aristas(doc, _arriba("linea"))[:1])
    assert antes - _volumen(doc) > _esquina(1, 100)


def test_receta_vieja_se_sigue_llevando_el_lazo():
    doc = _prisma_redondeado()
    antes = _volumen(doc)
    d = OpEmpalme("op9", aristas=_aristas(doc, _arriba("linea"))[:1], radio="1 mm", cadena_tangente=False).a_dict()
    del d["params"]["version_cadena"]
    doc.agregar(ops.operacion_desde_dict(_migrar(d)))
    assert antes - _volumen(doc) > _esquina(1, 100)


def test_variable_sin_cadena_dice_por_que():
    doc = _prisma_redondeado()
    r = _empalmar(doc, _aristas(doc, _arriba("linea"))[:1], tipo_radio="variable", cadena_tangente=False)
    assert r.estado == "error" and "cadena tangente" in r.mensaje
