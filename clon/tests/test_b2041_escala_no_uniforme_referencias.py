# -*- coding: utf-8 -*-
"""B-2041: editar una escala no uniforme no pierde las referencias de los pasos de después."""
import numpy as np
import pytest

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import referencias as refs
from omnicad.timeline import operaciones as ops
from omnicad.timeline.documento import Documento, _migrar
from omnicad.timeline.ops_modificar import OpChaflan, OpEmpalme, OpEscala
from omnicad.timeline.ops_solido import OpAgujero


def _escala(ident, cid, fx, **mas):
    return OpEscala(ident, cuerpos=[cid], tipo="no_uniforme", fx=str(fx), **mas)


def _armar(fx, primitiva, **mas):
    doc = Documento()
    doc.agregar(ops.OpPrimitiva(doc.nuevo_id(), **primitiva))
    (cid, _), = doc.estado_final.cuerpos.items()
    escala = _escala(doc.nuevo_id(), cid, fx, **mas)
    doc.agregar(escala)
    return doc, cid, escala


def _ref(doc, cid, tipo, clave):
    forma = doc.estado_final.cuerpos[cid].forma
    sub = max(refs.subformas(forma, tipo), key=lambda s: clave(np.asarray(refs.firma(s)["medio" if tipo == "arista"
                                                                                     else "centro"])))
    return refs.referencia(cid, sub, forma)


def _estados(doc):
    return [(r.estado, r.mensaje) for r in doc.resultados]


@pytest.mark.parametrize("antes,despues", [(1, 2), (2, 1), (2, 3)])
def test_caja_los_pasos_siguen(antes, despues):
    doc, cid, escala = _armar(antes, dict(forma="caja", ancho="40", largo="20", alto="10"))
    doc.agregar(OpChaflan(doc.nuevo_id(), aristas=[_ref(doc, cid, "arista", lambda p: p[2] + p[1] / 100)],
                          distancia="1 mm"))
    tapa = _ref(doc, cid, "cara", lambda p: p[2])
    punto = [float(v) for v in tapa["firma"]["centro"]]
    doc.agregar(OpAgujero(doc.nuevo_id(), puntos_cara=[{"cara": tapa, "punto": punto}], diametro="4 mm"))
    doc.agregar(OpEmpalme(doc.nuevo_id(), aristas=[_ref(doc, cid, "arista", lambda p: -p[2] - p[1] / 100)],
                          radio="1 mm"))
    assert [e for e, _ in _estados(doc)] == ["ok"] * 5, _estados(doc)
    doc.reemplazar(escala.id, _escala(escala.id, cid, despues))
    assert _estados(doc) == [("ok", "")] * 5
    forma = doc.estado_final.cuerpos[cid].forma
    assert geo.es_valida(forma)
    assert geo.caja_envolvente(forma)[1][0] - geo.caja_envolvente(forma)[0][0] == pytest.approx(40 * despues, abs=1e-3)


@pytest.mark.parametrize("antes,despues", [(1, 2), (2, 1), (2, 3)])
def test_cilindro_el_borde_que_pasa_a_elipse_sigue(antes, despues):
    doc, cid, escala = _armar(antes, dict(forma="cilindro", radio="10", alto="8"))
    doc.agregar(OpChaflan(doc.nuevo_id(), aristas=[_ref(doc, cid, "arista", lambda p: p[2])], distancia="1 mm"))
    doc.reemplazar(escala.id, _escala(escala.id, cid, despues))
    assert doc.resultados[-1].estado != "error", doc.resultados[-1].mensaje
    forma = doc.estado_final.cuerpos[cid].forma
    chaflan = [refs.firma(c)["centro"][2] for c in refs.subformas(forma, "cara")]
    assert any(7 < z < 8 for z in chaflan)          # el chaflán quedó en el borde de arriba


def test_receta_vieja_conserva_sus_caras_b_spline_y_al_editar_pasa_a_las_de_hoy():
    doc, cid, escala = _armar(2, dict(forma="caja", ancho="40", largo="20", alto="10"), version_escala=1)
    geoms = {refs.firma(c)["geom"] for c in refs.subformas(doc.estado_final.cuerpos[cid].forma, "cara")}
    assert geoms == {"bspline"}
    d = escala.a_dict()
    del d["params"]["version_escala"]
    assert ops.operacion_desde_dict(_migrar(d)).p["version_escala"] == 1
    assert "version_escala" in ops.VERSIONES_QUE_SE_RENUEVAN
