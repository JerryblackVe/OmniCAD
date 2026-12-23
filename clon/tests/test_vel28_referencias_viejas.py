# -*- coding: utf-8 -*-
"""VEL-28/29, REF-1 (B-2022): un proyecto con un empalme y un agujero hechos DESPUÉS de Unir los conserva en su lugar
al editar cotas, también cuando lo unido pasa de apoyarse en la placa a solaparse con ella (y al revés)."""
import math

import numpy as np
import pytest

from omnicad.io_archivos import proyecto
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import referencias as refs
from omnicad.restricciones.boceto import Boceto
from omnicad.timeline import operaciones as ops
from omnicad.timeline.documento import Documento
from omnicad.timeline.ops_modificar import OpEmpalme
from omnicad.timeline.ops_solido import OpAgujero


def _placa(paso, alto):
    return ops.OpPrimitiva(paso, forma="caja", ancho="60", largo="40", alto=alto)


def _guardar(ruta, alto="4"):
    """Placa con un agujero, un taco de 2 mm unido desde Z = 4, un empalme en una arista del taco y un agujero en su
    tapa. Con `alto` 4 el taco se apoya en la placa; con 5 se solapa 1 mm."""
    doc = Documento()
    doc.agregar(_placa(doc.nuevo_id(), alto))
    doc.agregar(ops.OpPrimitiva(doc.nuevo_id(), forma="cilindro", radio="3", alto="20", x="50", y="20",
                                operacion="cortar"))
    boceto = Boceto()
    boceto.agregar_rectangulo((2, 2), (22, 22))
    dibujo = ops.OpBoceto(doc.nuevo_id(), "T", desplazamiento="4 mm", boceto=boceto)
    doc.agregar(dibujo)
    doc.agregar(ops.OpExtrusion(doc.nuevo_id(), perfiles=[{"boceto": dibujo.id, "firma": sorted(boceto.curvas)}],
                                distancia="2 mm", operacion="unir"))
    (cid, cuerpo), = doc.estado_final.cuerpos.items()
    medio = (22, 22, (float(alto) + 6) / 2)
    arista = next(s for s in refs.subformas(cuerpo.forma, "arista")
                  if np.allclose(refs.firma(s).get("medio", (0, 0, 0)), medio, atol=1e-6))
    assert doc.agregar(OpEmpalme(doc.nuevo_id(), aristas=[refs.referencia(cid, arista, cuerpo.forma)],
                                 radio="1 mm")).estado == "ok"
    forma = doc.estado_final.cuerpos[cid].forma
    tapa = next(s for s in refs.subformas(forma, "cara") if np.allclose(refs.firma(s)["centro"][2], 6, atol=1e-6))
    posiciones = [{"cara": refs.referencia(cid, tapa, forma), "punto": [8, 8, 6]}]
    assert doc.agregar(OpAgujero(doc.nuevo_id(), puntos_cara=posiciones, diametro="4 mm",
                                 extension="todo")).estado == "ok"
    proyecto.guardar(doc, ruta, incluir_cache=False)


def _editar(doc, tipo, **cambios):
    op = next(o for o in doc.operaciones if o.TIPO == tipo)
    doc.reemplazar(op.id, type(op)(op.id, **{**op.p, **cambios}))


def _cilindros(doc):
    """(radio, x, y) del empalme (radio 1) y del agujero de la tapa (radio 2)."""
    cuerpo, = doc.estado_final.cuerpos.values()
    firmas = [refs.firma(c) for c in refs.subformas(cuerpo.forma, "cara")]
    return sorted((round(f["radio"], 3), round(f["centro"][0], 1), round(f["centro"][1], 1))
                  for f in firmas if f["geom"] == "cilindro" and f["radio"] < 2.5)


def _en_su_lugar(doc):
    assert [r.estado for r in doc.resultados] == ["ok"] * len(doc.operaciones)
    empalme, agujero = _cilindros(doc)
    assert empalme[0] == 1 and np.allclose(empalme[1:], (21.5, 21.5), atol=0.3)    # la arista (22, 22) del taco
    assert agujero == (2, 8, 8)


def test_al_editar_mucho_la_altura_toma_las_mismas_aristas_y_caras(tmp_path):
    ruta = tmp_path / "viejo.omnicad"
    _guardar(ruta)
    doc = proyecto.abrir(ruta)
    _editar(doc, "extrusion", distancia="14 mm")
    _en_su_lugar(doc)
    cuerpo, = doc.estado_final.cuerpos.values()
    placa, taco = 60 * 40 * 4 - math.pi * 9 * 4, 400 * 14 - (1 - math.pi / 4) * 14
    assert geo.es_valida(cuerpo.forma)
    assert geo.volumen(cuerpo.forma) == pytest.approx(placa + taco - math.pi * 4 * 18, rel=1e-6)


@pytest.mark.parametrize("de, a", [("4", "5"), ("5", "4")], ids=["de_apoyado_a_solapado", "de_solapado_a_apoyado"])
def test_al_cruzar_entre_apoyado_y_solapado_siguen_en_su_lugar(tmp_path, de, a):
    ruta = tmp_path / "cruce.omnicad"
    _guardar(ruta, de)
    doc = proyecto.abrir(ruta)
    _editar(doc, "primitiva", alto=a)       # la primera primitiva es la placa
    _en_su_lugar(doc)


def test_al_cruzar_con_una_cota_grande_siguen_en_su_lugar(tmp_path):
    ruta = tmp_path / "cruce.omnicad"
    _guardar(ruta)
    doc = proyecto.abrir(ruta)
    _editar(doc, "extrusion", distancia="14 mm")
    _editar(doc, "primitiva", alto="5")
    _en_su_lugar(doc)       # antes de REF-1 avisaba que había perdido la arista
