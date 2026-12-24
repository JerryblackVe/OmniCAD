# -*- coding: utf-8 -*-
"""B-2146: si un paso insertado antes parte en dos la arista de un Empalme o Chaflán, el paso toma los dos tramos."""
import math

import pytest

from omnicad import api
from omnicad.api.sesion import Sesion
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import referencias as refs
from omnicad.timeline import operaciones as ops
from omnicad.timeline.documento import _migrar
from omnicad.timeline.ops_modificar import OpChaflan, OpEmpalme

SECCION = {"chamfer": 0.5, "fillet": 1 - math.pi / 4}      # área que saca 1 mm en una esquina de 90°
PASO = {"chamfer": (OpChaflan, "distancia"), "fillet": (OpEmpalme, "radio")}


def _ok(s, herramienta, **args):
    r = api.llamar(s, herramienta, args)
    assert r["ok"], r
    return r


def _placa():
    s = Sesion()
    _ok(s, "create_parameter", name="L", expression="100 mm")
    _ok(s, "create_box", length="L", width=60, height=8)
    return s


def _arista(s, y=-30.0):
    """Referencia a la arista larga de arriba en ese lado."""
    c = next(iter(s.doc.estado_final.cuerpos.values()))
    a = next(a for a in refs.subformas(c.forma, "arista")
             if refs.firma(a)["medio"] == pytest.approx([0, y, 8]))
    return refs.referencia(c.id, a, c.forma)


def _ranura(s, x=-22, ancho=8):
    """Inserta antes del último paso un corte que interrumpe las dos aristas largas."""
    fin = len(s.doc.operaciones)
    s.doc.mover_marcador(fin - 1)
    _ok(s, "create_box", length=ancho, width=200, height=4, x=x, y=0, z=5, operation="cut")
    s.doc.mover_marcador(fin + 1)


def _sacado(s):
    """Volumen que se lleva el último paso."""
    cuerpo = lambda: sum(geo.volumen(c.forma) for c in s.doc.estado_final.cuerpos.values())   # noqa: E731
    con, ultimo = cuerpo(), s.doc.operaciones[-1].id
    s.doc.suprimir(ultimo, True)
    sin = cuerpo()
    s.doc.suprimir(ultimo, False)
    return sin - con


def _poner(s, herramienta, ref, **mas):
    clase, medida = PASO[herramienta]
    s.doc.agregar(clase(s.doc.nuevo_id(), aristas=[ref], **{medida: "1 mm"}, **mas))
    assert s.doc.resultados[-1].estado == "ok", _mensaje(s)


def _mensaje(s):
    return s.doc.resultados[-1].mensaje


@pytest.mark.parametrize("y", [-30.0, 30.0])
@pytest.mark.parametrize("cadena", [True, False])
@pytest.mark.parametrize("herramienta", ["chamfer", "fillet"])
def test_los_dos_tramos(herramienta, cadena, y):
    s = _placa()
    _poner(s, herramienta, _arista(s, y), cadena_tangente=cadena)
    assert _sacado(s) == pytest.approx(SECCION[herramienta] * 100, abs=1e-3)
    _ranura(s)
    assert _sacado(s) == pytest.approx(SECCION[herramienta] * 92, abs=1e-3)
    assert s.doc.resultados[-1].estado == "ok" and not _mensaje(s)


def test_dos_mitades_iguales_no_pierde_la_referencia():
    s = _placa()
    _poner(s, "chamfer", _arista(s))
    _ranura(s, x=0)
    assert s.doc.resultados[-1].estado == "ok", _mensaje(s)
    assert _sacado(s) == pytest.approx(0.5 * 92, abs=1e-3)


def test_dos_distancias_del_mismo_lado_en_los_dos_tramos():
    s = _placa()
    _poner(s, "chamfer", _arista(s), tipo="dos_distancias", distancia2="3 mm")
    _ranura(s)
    forma = next(iter(s.doc.estado_final.cuerpos.values())).forma
    # las caras inclinadas de los dos tramos tienen la misma normal
    normales = {tuple(round(v, 6) for v in f["normal"]) for f in (refs.firma(c) for c in refs.subformas(forma, "cara"))
                if f["geom"] == "plano" and sum(abs(v) > 1e-6 for v in f["normal"]) == 2}
    assert len(normales) == 1
    assert _sacado(s) == pytest.approx(1.5 * 92, abs=1e-3)


@pytest.mark.parametrize("herramienta", ["chamfer", "fillet"])
def test_un_diseno_guardado_no_cambia_y_avisa(herramienta):
    s = _placa()
    _poner(s, herramienta, _arista(s))
    d = s.doc.operaciones[-1].a_dict()
    del d["params"]["version_tramos"]
    s.doc.eliminar(d["id"])
    s.doc.agregar(ops.operacion_desde_dict(_migrar(d)))
    _ranura(s)
    assert s.doc.operaciones[-1].p["version_tramos"] == 1
    assert _sacado(s) == pytest.approx(SECCION[herramienta] * 68, abs=1e-3)     # como estaba
    assert "puede haber tomado un solo tramo" in _mensaje(s)


def test_radio_variable_avisa():
    s = _placa()
    _poner(s, "fillet", _arista(s), tipo_radio="variable", radio_fin="2 mm")
    _ranura(s)
    assert "puede haber tomado un solo tramo" in _mensaje(s)


@pytest.mark.parametrize("largo", [120, 300])
def test_partida_y_alargada_toma_los_dos_o_avisa(largo):
    s = _placa()
    _poner(s, "chamfer", _arista(s))
    _ranura(s)
    r = api.llamar(s, "set_parameter", {"name": "L", "expression": f"{largo} mm"})
    if not r["ok"]:                             # se perdió la referencia: la API lo dice y deshace
        assert r["error_kind"] == "REFERENCE_LOST"
        return
    # nunca callado: los dos tramos o un aviso
    assert _mensaje(s) or _sacado(s) == pytest.approx(0.5 * (largo - 8), abs=1e-3)


def test_cota_sin_partir_no_suma_aristas():
    """Elegir un solo tramo de una arista ya partida sigue tomando ese solo, aunque la ranura se corra."""
    s = _placa()
    _ok(s, "create_box", length=8, width=200, height=4, x=-22, y=0, z=5, operation="cut")
    c = next(iter(s.doc.estado_final.cuerpos.values()))
    largo = next(a for a in refs.subformas(c.forma, "arista")
                 if refs.firma(a)["medio"] == pytest.approx([16, -30, 8]))
    _poner(s, "chamfer", refs.referencia(c.id, largo, c.forma))
    ranura = s.doc.operaciones[1]
    nueva = ranura.copia()
    nueva.p["x"] = "22 mm"
    s.doc.reemplazar(ranura.id, nueva)
    assert _sacado(s) < 0.5 * 80


@pytest.mark.parametrize("herramienta", ["chamfer", "fillet"])
def test_borde_redondo_partido_en_arcos(herramienta):
    """El borde de arriba de un cilindro, partido por una ranura que lo cruza: se toman los dos arcos."""
    s = Sesion()
    _ok(s, "create_cylinder", radius=20, height=8)
    c = next(iter(s.doc.estado_final.cuerpos.values()))
    borde = next(a for a in refs.subformas(c.forma, "arista")
                 if refs.firma(a)["geom"] == "circulo" and refs.firma(a)["centro"][2] == pytest.approx(8))
    _poner(s, herramienta, refs.referencia(c.id, borde, c.forma), cadena_tangente=False)
    entero = _sacado(s)
    _ranura(s, x=0)
    arcos = 2 * (math.pi - 2 * math.asin(4 / 20))      # lo que queda del círculo, en radianes
    assert not _mensaje(s), _mensaje(s)
    assert _sacado(s) == pytest.approx(entero * arcos / (2 * math.pi), rel=0.02)
