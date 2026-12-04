# -*- coding: utf-8 -*-
"""P-253: la 1.ª previa tras abrir no espera a que el trabajador rehaga el documento. Antes, si ya tenía otro (el vacío
del arranque), ignoraba la caché de la ventana y lo rehacía todo («paleta lucia»: 31 s); ahora abre el archivo a la vez
que la ventana."""
import time

from omnicad import api
from omnicad.io_archivos import proyecto
from omnicad.nucleo import aislado, geometria as geo
from omnicad.timeline import documento as doc_mod
from omnicad.timeline.documento import Documento


def _pieza(monkeypatch):
    """Un cuerpo YA modificado por un paso anterior (el corte), con sus pasos en la caché."""
    monkeypatch.setattr(doc_mod, "_SEGUNDOS_CACHE", 0.0)
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 40, "width": 30, "height": 20})["ok"]
    assert api.llamar(s, "create_cylinder", {"radius": 5, "height": 30, "x": 20, "y": 15})["ok"]
    assert api.llamar(s, "boolean_operation", {"target": "op1.c1", "tools": ["op2.c1"], "operation": "cut"})["ok"]
    monkeypatch.setattr(s.doc, "_prevuelo_corresponde", lambda *a, **k: True)
    return s.doc


def _volumenes(doc):
    return {cid: round(geo.volumen(c.forma), 3) for cid, c in doc.estado_final.cuerpos.items()}


def test_con_otro_documento_vivo_el_trabajador_usa_la_cache(monkeypatch):
    pieza = _pieza(monkeypatch)
    receta, cache = pieza.a_dict(), aislado._cache_para_trabajador(pieza)
    monkeypatch.setattr(aislado, "formas_enviadas", {})                 # modo trabajador
    monkeypatch.setattr(aislado, "documento_vivo", Documento())         # el documento vacío del arranque
    ejecutados = []
    original = Documento._de_cache
    monkeypatch.setattr(Documento, "_de_cache", lambda self, i, op, estado: ejecutados.append(
        original(self, i, op, estado) is not None) or original(self, i, op, estado))
    aislado._calentar(receta, cache)
    assert ejecutados and all(ejecutados)                                # ningún paso se rehízo
    assert aislado.documento_vivo.a_dict() == receta and _volumenes(aislado.documento_vivo) == _volumenes(pieza)


def test_sin_receta_el_trabajador_abre_el_archivo(tmp_path, monkeypatch):
    pieza = _pieza(monkeypatch)
    ruta = tmp_path / "pieza.omnicad"
    proyecto.guardar(pieza, ruta)
    monkeypatch.setattr(aislado, "formas_enviadas", {})
    monkeypatch.setattr(aislado, "documento_vivo", Documento())
    aislado._calentar(ruta=str(ruta))
    assert _volumenes(aislado.documento_vivo) == _volumenes(pieza)


def test_abrir_para_la_ventana_avisa_al_trabajador_antes_de_armar(tmp_path, monkeypatch):
    pieza = _pieza(monkeypatch)
    ruta = tmp_path / "pieza.omnicad"
    proyecto.guardar(pieza, ruta)
    pedidos = []
    monkeypatch.setattr(aislado, "precalentar", lambda **k: pedidos.append(k))
    proyecto.abrir(ruta)
    assert pedidos == []                                                 # la API y la CLI no usan el trabajador
    doc = proyecto.abrir(ruta, trabajador=True)
    assert pedidos == [{"archivo": str(ruta.resolve())}] and _volumenes(doc) == _volumenes(pieza)


def test_un_calentado_ya_contestado_no_frena_el_siguiente(monkeypatch):
    """En Windows el calentado del arranque seguía «en curso» hasta la 1.ª previa y el del proyecto abierto no salía."""
    receta = _pieza(monkeypatch).a_dict()
    aislado.cerrar_trabajador()
    aislado.precalentar(receta)
    primero = aislado._previa_en_curso
    limite = time.monotonic() + 60
    while not primero.trabajador.termino() and time.monotonic() < limite:
        time.sleep(0.05)
    aislado.precalentar(receta)
    assert aislado._previa_en_curso not in (None, primero)
    aislado.cerrar_trabajador()
