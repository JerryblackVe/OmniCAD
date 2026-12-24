# -*- coding: utf-8 -*-
"""B-2154: en Superficie, Empalme y Chaflán con la cadena apagada tocan solo la arista elegida."""
import math

import pytest
from OCP.BRepBuilderAPI import BRepBuilderAPI_Sewing
from test_b2070_empalme_sin_cadena import _aristas, _arriba, _prisma_redondeado

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import referencias as refs
from omnicad.nucleo import superficies as sf
from omnicad.timeline.ops_superficie import OpSupEmpalme

# lo que cambia el área por mm de arista, y las dos tapas donde la cadena sigue
AREA = {"empalme": (math.pi / 2 - 2, 1 - math.pi / 4), "chaflan": (math.sqrt(2) - 2, 0.5)}
FUNCION = {"empalme": sf.empalme_superficie, "chaflan": sf.chaflan_superficie}


def _superficie():
    """El prisma de esquinas redondeadas sin la tapa de abajo (cuerpo de superficie) y la referencia a su recta larga."""
    doc = _prisma_redondeado()
    forma = next(iter(doc.estado_final.cuerpos.values())).forma
    costura = BRepBuilderAPI_Sewing(1e-6)
    for cara in refs.subformas(forma, "cara"):
        if refs.firma(cara).get("normal") != [0, 0, -1]:
            costura.Add(cara)
    costura.Perform()
    ref = max(_aristas(doc, _arriba("linea")), key=lambda r: r["firma"]["largo"])
    sup = costura.SewedShape()
    arista = next(a for a in refs.subformas(sup, "arista") if refs.firma(a)["medio"] == pytest.approx(ref["firma"]["medio"]))
    return sup, arista, ref["firma"]["largo"]


@pytest.mark.parametrize("tipo", ["empalme", "chaflan"])
def test_solo_la_arista_elegida(tipo):
    sup, arista, largo = _superficie()
    nueva = FUNCION[tipo](sup, [arista], 1.0, None, False, solo_elegidas=True)
    assert geo.es_valida(nueva)
    por_mm, tapa = AREA[tipo]
    assert geo.area(nueva) - geo.area(sup) == pytest.approx(por_mm * largo + 2 * tapa, abs=1e-3)


def test_un_arco_solo():
    sup, _arista, _largo = _superficie()
    arco = next(a for a in refs.subformas(sup, "arista")
                if refs.firma(a)["geom"] == "circulo" and refs.firma(a)["medio"][2] == pytest.approx(10))
    nueva = sf.chaflan_superficie(sup, [arco], 1.0, None, False, solo_elegidas=True)
    assert geo.es_valida(nueva)
    # franjas de arriba y del cilindro, menos el cono del bisel y las dos tapas
    cambio = math.pi / 4 * (4 ** 2 - 3 ** 2) + 2 * math.pi - math.sqrt(2) * math.pi / 2 * 3.5 - 1
    assert geo.area(sup) - geo.area(nueva) == pytest.approx(cambio, abs=1e-3)


@pytest.mark.parametrize("tipo", ["empalme", "chaflan"])
def test_sin_la_marca_se_lleva_la_cadena_como_antes(tipo):
    sup, arista, largo = _superficie()
    nueva = FUNCION[tipo](sup, [arista], 1.0, None, False)
    assert geo.area(sup) - geo.area(nueva) > 2 * (-AREA[tipo][0]) * largo


@pytest.mark.parametrize("tipo", ["empalme", "chaflan"])
def test_borde_concavo(tipo):
    """El pie de un resalte redondeado sobre una placa: la arista recta cóncava, sola."""
    doc = _prisma_redondeado()
    resalte = next(iter(doc.estado_final.cuerpos.values())).forma
    largo = max(r["firma"]["largo"] for r in _aristas(doc, _arriba("linea")))
    forma = geo.booleano(resalte, geo.caja(80, 60, 4, (-20, -20, -4)), "unir")
    arista = next(a for a in refs.subformas(forma, "arista")
                  if refs.firma(a)["geom"] == "linea" and refs.firma(a)["largo"] == pytest.approx(largo)
                  and refs.firma(a)["medio"][2] == pytest.approx(0))
    costura = BRepBuilderAPI_Sewing(1e-6)
    for cara in refs.subformas(forma, "cara"):
        costura.Add(cara)
    costura.Perform()
    sup = costura.SewedShape()
    arista = next(a for a in refs.subformas(sup, "arista")
                  if refs.firma(a)["medio"] == pytest.approx(refs.firma(arista)["medio"])
                  and refs.firma(a)["largo"] == pytest.approx(largo))
    nueva = FUNCION[tipo](sup, [arista], 1.0, None, False, solo_elegidas=True)
    assert geo.es_valida(nueva)
    por_mm, tapa = AREA[tipo]
    assert geo.area(nueva) - geo.area(sup) == pytest.approx(por_mm * largo + 2 * tapa, abs=1e-3)


def test_receta_vieja_queda_sin_la_marca():
    d = OpSupEmpalme("op9").a_dict()
    assert d["params"]["version_cadena"] == 2
    del d["params"]["version_cadena"]
    assert OpSupEmpalme.migrar_receta(d)["params"]["version_cadena"] == 1


def test_extremo_libre_no_lleva_tapa():
    """Sin el cilindro de una esquina, ese extremo queda al aire: ahí no se agrega la tapa."""
    sup, arista, largo = _superficie()
    a, _b = refs.firma(arista)["extremos"]
    costura = BRepBuilderAPI_Sewing(1e-6)
    quitada = 0
    for cara in refs.subformas(sup, "cara"):
        if refs.firma(cara)["geom"] == "cilindro" and geo.punto_toca(cara, tuple(a), 1e-6):
            quitada += 1
            continue
        costura.Add(cara)
    costura.Perform()
    abierta = costura.SewedShape()
    assert quitada == 1
    arista = next(x for x in refs.subformas(abierta, "arista")
                  if refs.firma(x)["medio"] == pytest.approx(refs.firma(arista)["medio"]))
    nueva = sf.empalme_superficie(abierta, [arista], 1.0, None, False, solo_elegidas=True)
    assert geo.es_valida(nueva)
    por_mm, tapa = AREA["empalme"]
    assert geo.area(nueva) - geo.area(abierta) == pytest.approx(por_mm * largo + tapa, abs=1e-3)
