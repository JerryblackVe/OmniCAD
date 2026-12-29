"""B-2437: el tamaño automático de la Rosca da en el agujero la misma rosca que en el eje (antes el agujero salía de
paso fino y las piezas no enroscaban); una receta guardada conserva la suya."""
import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_crear as sc
from omnicad.nucleo.solidos_crear_roscas import _caras_cilindricas, _radio_cilindro
from omnicad.timeline.documento import Documento


def _anillo(diametro, afuera, largo=10):
    return geo.booleano(geo.cilindro(afuera / 2, largo), geo.cilindro(diametro / 2, largo), "cortar")


def _cara(cuerpo, diametro):
    return next(c for c in _caras_cilindricas(cuerpo) if _radio_cilindro(c) == pytest.approx(diametro / 2))


def _elegida(diametro, *, interna):
    cuerpo = _anillo(diametro, diametro + 30) if interna else geo.cilindro(diametro / 2, 10)
    return sc.analizar_rosca(cuerpo, _cara(cuerpo, diametro), version=3)["datos"]["designacion"]


@pytest.mark.parametrize("agujero, eje, rosca", [(18, 20, "M20x2.5"), (27, 30, "M30x3.5"), (36, 40, "M40x3"),
                                                 (45, 50, "M50x4"), (90, 96, "M95x6")])
def test_agujero_y_eje_de_la_misma_union_eligen_la_misma_rosca(agujero, eje, rosca):
    assert _elegida(agujero, interna=True) == _elegida(eje, interna=False) == rosca


@pytest.mark.parametrize("agujero, eje", [(18, 20), (27, 30)])
def test_tuerca_y_perno_automaticos_no_se_interfieren(agujero, eje):
    tuerca = _anillo(agujero, eje + 10)
    tuerca = sc.rosca(tuerca, _cara(tuerca, agujero))
    perno = sc.rosca(geo.cilindro(eje / 2, 10))
    comun = geo.booleano(tuerca, perno, "intersecar")
    assert geo.es_valida(tuerca) and geo.es_valida(perno)
    assert geo.esta_vacia(comun) or geo.volumen(comun) < 0.5


def test_una_receta_guardada_conserva_la_rosca_de_su_agujero():
    s = api.Sesion()
    assert api.llamar(s, "create_cylinder", {"radius": 15, "height": 20, "name": "tubo"})["ok"]
    assert api.llamar(s, "create_hole", {"face": "%PLANE and >Z", "diameter": 18, "through_all": True})["ok"]
    caras = api.llamar(s, "find_faces", {"selector": "%CYLINDER"})["result"]["faces"]
    agujero = min(caras, key=lambda c: c["radius"])["id"]
    r = api.llamar(s, "create_thread", {"faces": agujero})
    assert r["ok"] and r["result"]["threads"][0]["designation"] == "M20x2.5", r
    datos = s.doc.a_dict()
    datos["operaciones"][-1]["params"]["version_tamano"] = 2
    viejo = Documento.desde_dict(datos)
    viejo.estado_final                                      # recalcula
    assert viejo.operaciones[-1].roscas[0]["designacion"] == "M20x2"
