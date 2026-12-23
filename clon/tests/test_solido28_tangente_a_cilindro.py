"""SOLIDO-28 (B-1955): Tangente o Suave a un cilindro coaxial. Muestreada, la pared no salía con el círculo exacto y al
unir quedaban ~23 caras astilla que impedían el Vaciado. Medido en Fusion con Tangente y peso 1: 13 001,7 mm³."""
import math

import pytest
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire
from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
from OCP.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt

from omnicad.api import llamar
from omnicad.api.sesion import Sesion
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_crear as sc
from omnicad.nucleo import superficies as sf
from omnicad.timeline.documento import Documento
from test_solido23_solevacion_receta_vieja import _circulos, _ok


def _sobre_cilindro(tipo, peso=1):
    """Cilindro r10 × 20 y solevación unida desde su tapa hasta un círculo r5 en z = 50, siguiendo la cara lateral."""
    sesion = Sesion()
    _ok(sesion, "create_cylinder", radius=10, height=20)
    arriba = _circulos(sesion, 50, 5)
    cara = _ok(sesion, "find_faces", body="Cuerpo1", selector="%CYLINDER")["faces"][0]["id"]
    _ok(sesion, "loft", sections=[">Z", {"sketch": arriba, "profile": 0}], operation="join", body="Cuerpo1",
        start_condition={"type": tipo, "face": cara, "weight": peso})
    return sesion


def _forma(doc):
    (cuerpo,) = doc.estado_final.cuerpos.values()
    assert geo.es_valida(cuerpo.forma)
    return cuerpo.forma


@pytest.mark.parametrize("tipo,peso", [("tangent", 1), ("tangent", 0.5), ("smooth", 1), ("smooth", 0.5)])
def test_b1955_unir_sin_astillas_y_se_vacia(tipo, peso):
    sesion = _sobre_cilindro(tipo, peso)
    forma = _forma(sesion.doc)
    assert len(geo.caras(forma)) == 4
    if tipo == "tangent" and peso == 1:
        assert geo.volumen(forma) == pytest.approx(13001.7, rel=5e-3)
    vaciado = llamar(sesion, "shell", {"body": "Cuerpo1", "faces": "<Z", "thickness": 1})
    assert vaciado["ok"], vaciado


def test_b1955_receta_vieja_conserva_su_forma():
    """Sin `version_solevacion`: las mismas caras y volumen de antes (hay pasos posteriores que las usan)."""
    receta = _sobre_cilindro("tangent").doc.a_dict()
    del receta["operaciones"][-1]["params"]["version_solevacion"]
    forma = _forma(Documento.desde_dict(receta))
    # 24 caras en Windows, 27 en Linux; la vía nueva da 4
    assert len(geo.caras(forma)) > 4 and geo.volumen(forma) == pytest.approx(12431.7, rel=1e-4)


def _circulo(radio, z):
    circulo = gp_Circ(gp_Ax2(gp_Pnt(0, 0, z), gp_Dir(0, 0, 1)), radio)
    return BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(circulo).Edge()).Wire()


def _tangente_al_final(z_cilindro):
    cilindro = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0, 0, z_cilindro), gp_Dir(0, 0, 1)), 5, 20).Shape()
    return {"tipo": "tangente", "cara": max(geo.caras(cilindro), key=geo.area)}


def test_b1955_tangente_en_el_ultimo_perfil():
    """El cilindro sigue después del último círculo: la pared llega derecha y con ese círculo exacto."""
    forma = sc.solevar([_circulo(10, 0), _circulo(5, 30)], condicion_fin=_tangente_al_final(30), condicion_exacta=True)
    assert len(geo.caras(forma)) == 3 and geo.es_valida(forma)
    tapa = max(geo.caras(forma), key=lambda c: geo.caja_envolvente(c)[0][2])
    assert geo.area(tapa) == pytest.approx(math.pi * 25, rel=1e-9)


def test_b1955_cilindro_del_lado_de_la_pared_sigue_como_antes():
    """El cilindro llega al círculo desde el lado de la solevación: salir derecho por el eje sería darle la espalda."""
    secciones = [_circulo(10, 0), _circulo(5, 30)]
    condicion = _tangente_al_final(10)
    nueva = sc.solevar(secciones, condicion_fin=condicion, condicion_exacta=True)
    anterior = sc.solevar(secciones, condicion_fin=condicion, condicion_exacta=True, avisos=[])
    assert geo.volumen(nueva) == pytest.approx(geo.volumen(anterior), rel=1e-9)


def test_b1955_suave_en_los_dos_extremos():
    cilindro = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0, 0, -20), gp_Dir(0, 0, 1)), 10, 20).Shape()
    abajo = {"tipo": "suave", "cara": max(geo.caras(cilindro), key=geo.area)}
    arriba = dict(_tangente_al_final(30), tipo="suave")
    forma = sc.solevar([_circulo(10, 0), _circulo(5, 30)], condicion_inicio=abajo, condicion_fin=arriba,
                       condicion_exacta=True)
    assert len(geo.caras(forma)) == 3 and geo.es_valida(forma)


def test_b1955_superficie():
    condicion = _tangente_al_final(30)
    forma = sf.solevar_superficie([_circulo(10, 0), _circulo(5, 30)], condicion_fin=condicion, condicion_exacta=True)
    solido = sc.solevar([_circulo(10, 0), _circulo(5, 30)], condicion_fin=condicion, condicion_exacta=True)
    assert len(geo.caras(forma)) == 1
    assert geo.area(forma) == pytest.approx(max(geo.area(c) for c in geo.caras(solido)), rel=1e-6)
