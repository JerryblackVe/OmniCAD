"""SOLIDO-25: B-1958 («Tramos rectos» no hacía nada con guía) y B-1959 (Aristas tangentes › Fusionar no fusionaba)."""
import pytest
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire
from OCP.GC import GC_MakeArcOfCircle, GC_MakeSegment
from OCP.gp import gp_Pnt

from omnicad.api import llamar
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_crear as sc
from omnicad.nucleo import solidos_modificar as sm
from test_solido23_solevacion_receta_vieja import _curva, _ok, _pieza, _vieja, _volumen


def _alambre(*curvas):
    hacer = BRepBuilderAPI_MakeWire()
    for curva in curvas:
        hacer.Add(BRepBuilderAPI_MakeEdge(curva).Edge())
    return hacer.Wire()


def _ranura(k, z, medio=10, r=5):
    def p(x, y):
        return gp_Pnt(x * k, y * k, z)
    return _alambre(GC_MakeSegment(p(-medio, -r), p(medio, -r)).Value(),
                    GC_MakeArcOfCircle(p(medio, -r), p(medio + r, 0), p(medio, r)).Value(),
                    GC_MakeSegment(p(medio, r), p(-medio, r)).Value(),
                    GC_MakeArcOfCircle(p(-medio, r), p(-medio - r, 0), p(-medio, -r)).Value())


def _linea(a, b):
    return _alambre(GC_MakeSegment(gp_Pnt(*a), gp_Pnt(*b)).Value())


def _vaciado(forma):
    tapa = max(geo.caras(forma), key=lambda c: geo.caja_envolvente(c)[0][2])
    return sm.vaciado(forma, [tapa], espesor_interior=1.0)


def test_b1959_fusionar_une_la_pared_sin_moverla():
    secciones = [_ranura(1, 0), _ranura(0.6, 30)]
    suelta = sc.solevar(secciones)
    unida = sc.solevar(secciones, fusionar_tangentes=True)
    assert len(geo.caras(suelta)) == 6 and len(geo.caras(unida)) == 3        # las 3 de Fusion
    assert geo.es_valida(unida)
    assert geo.volumen(unida) == pytest.approx(geo.volumen(suelta), rel=1e-5)
    hueca = _vaciado(unida)                                                   # la junta exacta (nudos C0) no dejaba
    assert geo.es_valida(hueca) and geo.volumen(hueca) == pytest.approx(geo.volumen(_vaciado(suelta)), rel=5e-3)


@pytest.mark.parametrize("arriba", [_ranura(1, 30, medio=4), _ranura(0.6, 30, r=2)])
def test_b1959_perfiles_no_proporcionales_quedan_como_estaban(arriba):
    secciones = [_ranura(1, 0), arriba]
    assert geo.volumen(sc.solevar(secciones, fusionar_tangentes=True)) == pytest.approx(
        geo.volumen(sc.solevar(secciones)), rel=1e-6)


def test_b1959_las_esquinas_no_se_redondean():
    def media_luna(k, z):
        return _alambre(GC_MakeSegment(gp_Pnt(0, -8 * k, z), gp_Pnt(0, 8 * k, z)).Value(),
                        GC_MakeArcOfCircle(gp_Pnt(0, 8 * k, z), gp_Pnt(-8 * k, 0, z), gp_Pnt(0, -8 * k, z)).Value())

    forma = sc.solevar([media_luna(1, 0), media_luna(0.6, 30)], fusionar_tangentes=True)
    assert len(geo.caras(forma)) == 4


def test_b1959_receta_vieja_conserva_sus_caras():
    secciones = [_ranura(1, 0), _ranura(0.6, 30)]
    assert len(geo.caras(sc.solevar(secciones, fusionar_tangentes=True, avisos=[]))) == 6


@pytest.mark.parametrize("guia", [{"linea_central": _linea((0, 0, 0), (0, 0, 30))},
                                  {"carriles": [_linea((15, 0, 0), (9, 0, 30))]}])
def test_b1958_tramos_rectos_con_guia(guia):
    secciones = [_ranura(1, 0), _ranura(0.6, 30)]
    with pytest.raises(geo.ErrorGeometria, match="sin rieles ni línea central"):
        sc.solevar(secciones, reglada=True, **guia)
    avisos = []                                                               # receta vieja: el cuerpo de antes y aviso
    vieja = sc.solevar(secciones, reglada=True, avisos=avisos, **guia)
    assert len(avisos) == 1 and "Tramos rectos" in avisos[0]
    assert geo.volumen(vieja) == pytest.approx(geo.volumen(sc.solevar(secciones, avisos=[], **guia)), rel=1e-6)


@pytest.mark.parametrize("guia", ["carriles", "linea_central"])
def test_b1958_diseno_viejo_recalcula_igual_y_avisa(guia):
    """Receta sin `version_solevacion`: cono de r10 a r6 con «Tramos rectos» y guía; volumen medido en main (8210)."""
    sesion, tipo, params = _pieza((10,), (6,))
    linea = _ok(sesion, "sketch_from_spec", plane="XZ", entities=[
        {"type": "line", "start": [10, 0] if guia == "carriles" else [0, 0],
         "end": [6, 40] if guia == "carriles" else [0, 40]}])["sketch"]["id"]
    params.update({"reglada": True, guia: [_curva(sesion, linea)]})
    nuevo = llamar(sesion, "run_operation", {"type": tipo, "params": params})
    assert not nuevo["ok"] and "sin rieles ni línea central" in nuevo["mensaje"], nuevo
    doc, resultado, _ = _vieja(sesion, tipo, params)
    assert resultado.estado == "aviso" and "Tramos rectos" in resultado.mensaje, resultado.mensaje
    assert _volumen(doc) == pytest.approx(8210.0, rel=1e-4)
