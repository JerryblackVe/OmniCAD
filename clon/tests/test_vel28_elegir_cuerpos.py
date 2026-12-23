# -*- coding: utf-8 -*-
"""VEL-28 (B-1045): elegir a qué cuerpos une Extruir ya no pide la caja exacta del cuerpo (2 s cada vez en una tapa de
873 caras B-spline, y la pedía tres veces); descarta con la caja barata y decide igual que antes."""
import pytest
from OCP.BRepBuilderAPI import BRepBuilderAPI_NurbsConvert

from omnicad.nucleo import geometria as geo
from omnicad.timeline import operaciones as ops


class _Cuerpo:
    def __init__(self, forma):
        self.forma = forma


def _placa():
    """Placa ya modificada (dos agujeros), toda en B-spline."""
    p = geo.caja(60, 40, 4)
    for x in (12, 48):
        p = geo.booleano(p, geo.cilindro(3, 10, (x, 20, -3)), "cortar")
    return geo.solidos(BRepBuilderAPI_NurbsConvert(p, True).Shape())[0]


CASOS = {"apoyada": ((10, 10, 2, (2, 2, 4)), True), "solapada": ((10, 10, 2, (2, 2, 3)), True),
         "adentro": ((2, 2, 1, (30, 5, 1)), True), "por_un_canto": ((10, 10, 2, (60, 5, 4)), True),
         "separada_poco": ((10, 10, 2, (2, 2, 4.001)), False), "lejos": ((10, 10, 2, (100, 100, 100)), False),
         "en_un_agujero": ((1, 1, 2, (11.5, 19.5, 1)), False)}


@pytest.mark.parametrize("caso", CASOS)
def test_decide_lo_mismo_sin_la_caja_exacta_del_cuerpo(caso, monkeypatch):
    medidas, toca = CASOS[caso]
    placa, herramienta = _placa(), geo.caja(*medidas)
    caras = len(geo.caras(placa))
    exactas = []
    original_caja, original_exacta = geo._caja_occ, geo.caja_envolvente

    def anotar(forma):
        if len(geo.caras(forma)) >= caras:
            exactas.append(forma)

    def caja_occ(forma, holgura, holgada=False):
        if not holgada:
            anotar(forma)
        return original_caja(forma, holgura, holgada)

    monkeypatch.setattr(geo, "_caja_occ", caja_occ)
    monkeypatch.setattr(geo, "caja_envolvente", lambda f: anotar(f) or original_exacta(f))
    assert geo.se_tocan(placa, herramienta) is toca
    assert geo.se_tocan(herramienta, placa) is toca
    assert ops._toca(_Cuerpo(placa), herramienta) is toca
    assert not exactas


def test_extruir_unir_no_repite_la_prueba_de_los_apoyos(monkeypatch):
    """El punto del perfil cae en un agujero: se mide contra cada cuerpo una sola vez."""
    from omnicad.restricciones.boceto import Boceto
    from omnicad.timeline.documento import Documento

    doc = Documento()
    doc.agregar(ops.OpPrimitiva(doc.nuevo_id(), forma="caja", largo="60", ancho="40", alto="4"))
    agujero = Boceto()
    agujero.agregar_rectangulo((20, 12), (40, 28))
    b1 = ops.OpBoceto(doc.nuevo_id(), "H", desplazamiento="4 mm", boceto=agujero)
    doc.agregar(b1)
    perfil = [{"boceto": b1.id, "firma": sorted(agujero.curvas)}]
    assert doc.agregar(ops.OpExtrusion(doc.nuevo_id(), perfiles=perfil, distancia="-4 mm", operacion="cortar")).estado == "ok"
    marco = Boceto()
    marco.agregar_rectangulo((10, 5), (50, 35))           # su punto interior (23,3; 25) cae en el agujero
    b2 = ops.OpBoceto(doc.nuevo_id(), "M", desplazamiento="4 mm", boceto=marco)
    doc.agregar(b2)
    original, medidos = geo.apoyos_tocan, []
    monkeypatch.setattr(geo, "apoyos_tocan", lambda f, p, t: (p and medidos.append(f)) or original(f, p, t))
    r = doc.agregar(ops.OpExtrusion(doc.nuevo_id(), perfiles=[{"boceto": b2.id, "firma": sorted(marco.curvas)}],
                                    distancia="2 mm", operacion="unir"))
    assert r.estado == "aviso" and len(doc.estado_final.cuerpos) == 1, r     # sin base reconocida: avisa, como antes
    assert len(medidos) == 1
