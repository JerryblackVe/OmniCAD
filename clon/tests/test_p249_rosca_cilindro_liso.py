# -*- coding: utf-8 -*-
"""P-249: en un cilindro liso que la rosca cubre entero, la vía rápida (`_rosca_directa`) pone la varilla sola, sin las
tres booleanas (tornear, hueco, resto): M20×60 0,62 → 0,49 s. Da lo mismo que antes y, si sale mal, cae al corte."""
import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_crear as sc


def _cuerpo(caso):
    sesion = api.Sesion()
    if caso == "liso":
        pasos = [("create_cylinder", {"radius": 5, "height": 30})]
    else:     # ya modificado por un paso anterior: un cilindro de 40 al que una caja le saca los 10 de arriba
        pasos = [("create_cylinder", {"radius": 5, "height": 40}),
                 ("create_box", {"length": 20, "width": 20, "height": 10, "z": 30,
                                 "operation": "cut"})]
    for herramienta, argumentos in pasos:
        resultado = api.llamar(sesion, herramienta, argumentos)
        assert resultado["ok"], resultado
    (cuerpo,) = sesion.doc.estado_final.cuerpos.values()
    return cuerpo.forma


def _roscar(forma, clase="", **k):
    sc._surco_en_origen.cache_clear()
    return sc.rosca(forma, None, designacion="M10x1.5", clase=clase, **k)


@pytest.mark.parametrize("caso, clase", [("liso", ""), ("recortado", "6g")])     # 6g: tornea la cresta
def test_p249_varilla_sola_da_lo_mismo_que_con_booleanas(monkeypatch, caso, clase):
    forma = _cuerpo(caso)
    radios, original = [], sc._cilindro_liso
    monkeypatch.setattr(sc, "_cilindro_liso", lambda *a: radios.append(original(*a)) or radios[-1])
    sola = _roscar(forma, clase)
    assert radios and radios[0] == pytest.approx(5.0), "el cilindro liso de largo completo va sin booleanas"
    monkeypatch.setattr(sc, "_cilindro_liso", lambda *a: 0.0)
    con_booleanas = _roscar(forma, clase)
    monkeypatch.setattr(sc, "_rosca_directa", lambda *a: None)
    corte = _roscar(forma, clase)
    assert geo.es_valida(sola) and len(geo.solidos(sola)) == 1
    v = geo.volumen_exacto(sola, 1e-6)
    assert v == pytest.approx(geo.volumen_exacto(con_booleanas, 1e-6), rel=1e-9)
    assert v == pytest.approx(geo.volumen_exacto(corte, 1e-6), rel=2e-5)
    caja = lambda f: [x for punto in geo.caja_envolvente(f) for x in punto]     # noqa: E731
    assert caja(sola) == pytest.approx(caja(con_booleanas), abs=1e-6)


def test_p249_rosca_parcial_no_toma_el_atajo(monkeypatch):
    forma = _cuerpo("liso")
    radios, original = [], sc._cilindro_liso
    monkeypatch.setattr(sc, "_cilindro_liso", lambda *a: radios.append(original(*a)) or radios[-1])
    parcial = _roscar(forma, longitud=10)
    assert radios == [0.0]      # sobra cilindro fuera de la rosca: lleva el resto pegado
    assert geo.es_valida(parcial) and len(geo.solidos(parcial)) == 1
    assert geo.volumen_exacto(parcial, 1e-6) > geo.volumen_exacto(_roscar(forma), 1e-6)


def test_p249_si_la_varilla_sola_sale_mal_cae_al_corte(monkeypatch):
    forma = _cuerpo("recortado")
    monkeypatch.setattr(sc, "_rosca_directa", lambda *a: None)
    corte = _roscar(forma)
    monkeypatch.undo()
    monkeypatch.setattr(sc, "_varilla_roscada", lambda *a: geo.cilindro(5, 30))     # válida, sin surco: se descarta
    rota = _roscar(forma)
    assert geo.es_valida(rota)
    assert geo.volumen_exacto(rota, 1e-6) == pytest.approx(geo.volumen_exacto(corte, 1e-6), rel=1e-9)
