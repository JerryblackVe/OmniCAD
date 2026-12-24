# -*- coding: utf-8 -*-
"""B-2143: Empalme G2 o asimétrico en el borde de un hueco (la cara lo rodea: su centro queda del otro lado) quita
material; en la base de un saliente lo agrega. Una receta vieja sale igual que antes y lo avisa."""
import pytest

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import referencias as refs
from omnicad.timeline import operaciones as ops
from omnicad.timeline.documento import Documento, _migrar
from omnicad.timeline.ops_modificar import OpEmpalme
from omnicad.timeline.ops_superficie import OpSupEmpalme

CASOS = [{"continuidad": "g2"}, {"tipo_radio": "asimetrico", "radio2": "3 mm"}]
BORDE = [(10.0, 10.0, 20.0), (30.0, 10.0, 20.0)]


def _doc(modo, z):
    """Caja 40 × 40 × 20 con una cavidad (`cortar`) o un saliente (`unir`) de 20 × 20 × 10 en el medio."""
    doc = Documento()
    doc.agregar(ops.OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="40", largo="40", alto="20"))
    doc.agregar(ops.OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="20", largo="20", alto="10", x="10", y="10", z=z, operacion=modo))
    return doc


def _volumen(doc):
    (c,) = doc.estado_final.cuerpos.values()
    assert geo.es_valida(c.forma) and len(geo.solidos(c.forma)) == 1
    return geo.volumen_exacto(c.forma)


def _borde(doc):
    """La arista y = mín, z = 20 del contorno de 20 × 20."""
    (cid, c), = doc.estado_final.cuerpos.items()
    for a in refs.subformas(c.forma, "arista"):
        p, q = sorted(tuple(x) for x in refs.firma(a)["extremos"])
        if abs(q[0] - p[0] - 20) < 1e-6 and abs(p[2] - 20) < 1e-6 and p[1] == q[1] and p[1] < _centro_y(c.forma):
            return refs.referencia(cid, a, c.forma)
    raise AssertionError("sin borde")


def _centro_y(forma):
    mn, mx = geo.caja_envolvente(forma)
    return (mn[1] + mx[1]) / 2


@pytest.mark.parametrize("caso", CASOS)
@pytest.mark.parametrize("modo,z,signo", [("cortar", "10", -1), ("unir", "20", 1)])
def test_va_del_lado_correcto(caso, modo, z, signo):
    doc = _doc(modo, z)
    antes = _volumen(doc)
    doc.agregar(OpEmpalme(doc.nuevo_id(), aristas=[_borde(doc)], radio="2 mm", **caso))
    r = doc.resultados[-1]
    assert r.estado == "ok", r.mensaje
    assert 5 < signo * (_volumen(doc) - antes) < 40


@pytest.mark.parametrize("clase,aristas", [(OpEmpalme, {"radio": "2 mm"}), (OpSupEmpalme, {"medida": "2 mm"})])
def test_receta_vieja_sale_igual_y_avisa(clase, aristas):
    doc = _doc("cortar", "10")
    antes = _volumen(doc)
    d = clase("op9", aristas=[_borde(doc)], continuidad="g2", **aristas).a_dict()
    del d["params"]["version_perfil"]
    doc.agregar(ops.operacion_desde_dict(_migrar(d)))
    r = doc.resultados[-1]
    assert _volumen(doc) - antes > 5        # como antes: suma material
    assert "lado equivocado" in r.mensaje, (r.estado, r.mensaje)
