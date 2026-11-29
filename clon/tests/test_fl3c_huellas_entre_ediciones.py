# -*- coding: utf-8 -*-
"""FL-3c: `_conservar_formas` guarda las huellas entre ediciones: las formas viejas ya conservadas no se serializan otra
vez (editar un paso del llavero gastaba ~300 ms en la ventana, la mitad en volver a leer lo que ya conocía)."""
from omnicad import api
from omnicad.nucleo import intercambio
from omnicad.timeline.documento import Documento


def _doc():
    s = api.Sesion()
    for nombre, args in (("create_cylinder", {"radius": 5, "height": 30}), ("chamfer", {"edges": ">Z", "distance": 1})):
        assert api.llamar(s, nombre, args)["ok"]
    return s.doc


def _recalcular(doc):
    viejos = list(doc._estados)
    doc._memo.clear()                        # sin memo el recálculo rehace las formas: objetos nuevos, mismo contenido
    doc.recalcular(0)
    return viejos


def test_fl3c_la_segunda_edicion_no_vuelve_a_serializar_las_formas_conservadas(monkeypatch):
    doc, llamadas, original = _doc(), [], intercambio.huella_visual
    monkeypatch.setattr(intercambio, "huella_visual", lambda f: llamadas.append(1) or original(f))
    viejos = _recalcular(doc)
    Documento._conservar_formas(viejos, doc._estados, doc._huellas_formas)
    primera = len(llamadas)
    viejos = _recalcular(doc)
    llamadas.clear()
    Documento._conservar_formas(viejos, doc._estados, doc._huellas_formas)
    assert primera > 0
    assert len(llamadas) < primera           # sin la caché entre ediciones eran las mismas (2 por cuerpo y paso)


def test_fl3c_la_caja_de_huellas_no_crece_con_las_ediciones():
    doc = _doc()
    for _ in range(3):
        viejos = _recalcular(doc)
        Documento._conservar_formas(viejos, doc._estados, doc._huellas_formas)
    en_uso = {id(c.forma) for e in doc._estados for c in e.cuerpos.values()}
    assert set(doc._huellas_formas) <= en_uso
