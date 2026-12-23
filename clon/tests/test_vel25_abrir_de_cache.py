# -*- coding: utf-8 -*-
"""VEL-25 (B-1045): abierto desde la caché, el trabajador devuelve solo el cuerpo que cambió, no todos."""
import os

import pytest

from omnicad import api
from omnicad.io_archivos import proyecto
from omnicad.nucleo import aislado
from omnicad.nucleo import geometria as geo
from omnicad.timeline import calculo_aislado


@pytest.fixture(autouse=True)
def sin_trabajador(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))     # la caché local de apertura, también la del trabajador
    aislado.cerrar_trabajador()
    yield
    aislado.cerrar_trabajador()


def _abrir_de_cache(tmp_path):
    """Dos cuerpos, uno YA modificado por un paso anterior, guardados y abiertos con su caché."""
    s = api.Sesion()
    for nombre, args in (("create_box", dict(length=40, width=40, height=10, name="Placa")),
                         ("create_cylinder", dict(height=10, radius=5, operation="cut", target="Placa")),
                         ("create_box", dict(length=5, width=5, height=5, x=100, name="Suelta"))):
        r = api.llamar(s, nombre, args)
        assert r["ok"], r
    ruta = tmp_path / "dos.omnicad"
    proyecto.guardar(s.doc, ruta)
    proyecto.abrir(ruta)            # la 1.ª apertura deja la caché; la 2.ª sale de ella
    doc = proyecto.abrir(ruta)
    assert doc._abierto_de_cache
    return doc


def _agregar_aparte(doc):
    """Lo que hace Aceptar un paso nuevo: la ventana lo calcula en el trabajador y compara con lo que ya tenía."""
    aislado.precalentar(doc.a_dict(), doc)
    otra = api.Sesion()
    assert api.llamar(otra, "create_box", dict(length=2, width=2, height=2, x=-100))["ok"]
    op = dict(otra.doc.operaciones[0].a_dict(), id="op99")
    antes = dict(doc.estado_final.cuerpos)
    calculo = doc.calcular_aparte("prevuelo_cambio", {
        "receta": doc.a_dict(), "previa": False,
        "cambio": {"tipo": "agregar", "operacion": op, "indice": len(doc.operaciones)}})
    final = calculo["estados"][-1].cuerpos
    vuelven = [k for k, c in final.items() if k not in antes or c.forma is not antes[k].forma]
    assert len(final) == 3
    assert sum(geo.volumen(c.forma) for c in final.values()) == pytest.approx(
        sum(geo.volumen(c.forma) for c in antes.values()) + 8)
    return calculo, vuelven


def test_vuelve_solo_el_cuerpo_nuevo(tmp_path):
    calculo, vuelven = _agregar_aparte(_abrir_de_cache(tmp_path))
    assert calculo["parcial"]
    assert len(vuelven) == 1


@pytest.mark.parametrize("falla", ["no coincide", "rompe"])
def test_sin_acuerdo_vuelve_todo_como_antes(tmp_path, monkeypatch, falla):
    def roto(*args):
        raise RuntimeError("roto")

    doc = _abrir_de_cache(tmp_path)
    if falla == "rompe":
        monkeypatch.setattr(calculo_aislado, "acordar_ventana", roto)
    else:           # la marca de este proceso ya no es la que calcula el trabajador
        monkeypatch.setattr(calculo_aislado, "_marca_de_apertura", lambda receta, estados: "apertura:otra")
    calculo, vuelven = _agregar_aparte(doc)
    assert not calculo["parcial"]
    assert len(vuelven) == 3


def test_el_trabajador_que_falla_al_acordar_contesta_igual(monkeypatch):
    def roto(marca):
        raise RuntimeError("roto")

    monkeypatch.setattr(calculo_aislado, "acordar_trabajador", roto)
    monkeypatch.setattr(aislado, "_TAREAS_JSON", {"x": lambda: {"hecho": True}})
    monkeypatch.setattr(aislado, "documento_vivo", None)
    monkeypatch.setattr(aislado, "formas_enviadas", {})
    monkeypatch.setattr(aislado, "huellas_enviadas", {})
    assert aislado._atender("x", {"_marca": "apertura:x", "_cwd": os.getcwd()}) == {"hecho": True}
