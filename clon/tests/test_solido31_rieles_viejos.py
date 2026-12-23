"""SOLIDO-31 (B-2015): un diseño con rieles o cerrado guardado por una versión anterior abre con la misma pieza."""
import pytest

from omnicad.nucleo import geometria as geo
from omnicad.timeline.documento import Documento
from test_b1965_solevacion_rieles import Pieza, _circulo, _polar


def _con_rieles(angulos, medios, arriba=None):
    """Dos círculos de radio 10 a 40 mm y un riel por ángulo, que pasa por el radio `medio` a media altura."""
    d = Pieza()
    d.solevar([d.boceto(_circulo(10)), d.boceto(arriba or _circulo(10), 40)],
              [d.riel(_polar(10, g), _polar(m, g, 20), _polar(10, g, 40)) for g, m in zip(angulos, medios, strict=True)])
    return d


def _cuerpo(documento):
    (cuerpo,) = documento.estado_final.cuerpos.values()
    assert geo.es_valida(cuerpo.forma)
    return cuerpo.forma


def _como_antes(documento):
    """El mismo diseño como lo guardaba una versión anterior: sin `version_solevacion`."""
    receta = documento.a_dict()
    for op in receta["operaciones"]:
        if op["tipo"] == "solevacion":
            del op["params"]["version_solevacion"]
    return Documento.desde_dict(receta)


# volúmenes guardados por el código anterior a la tanda 18 (auditoría de Solevación)
@pytest.mark.parametrize("angulos,medios,volumen", [((0, 180), (16, 10), 14603.57), ((0, 90, 180, 270), (16,) * 4, 22251.09)])
def test_b2015_un_diseno_viejo_con_rieles_abre_con_la_misma_pieza(angulos, medios, volumen):
    d = _con_rieles(angulos, medios)
    viejo = _como_antes(d.s.doc)
    assert geo.volumen(_cuerpo(viejo)) == pytest.approx(volumen, rel=1e-4)
    assert viejo.resultados[-1].estado != "error", viejo.resultados[-1].mensaje      # con carga puede avisar (B-855)
    assert geo.volumen(_cuerpo(d.s.doc)) > 1.015 * volumen      # el nuevo sigue a Fusion (B-1967)


def test_b2015_un_anillo_viejo_abre_con_la_misma_pieza():
    d = Pieza()
    bocetos = []
    for plano, x in (("XZ", 30), ("YZ", 30), ("XZ", -30), ("YZ", -30)):
        bocetos.append(d.boceto([{"type": "circle", "center": [x, 0], "radius": 5}], plano=plano))
    d.L("loft", sketches=bocetos, closed=True)
    assert geo.volumen(_cuerpo(_como_antes(d.s.doc))) == pytest.approx(15957.3, rel=1e-4)
    assert geo.volumen(_cuerpo(d.s.doc)) != pytest.approx(15957.3, rel=0.05)   # el nuevo cierra liso (B-1956)
