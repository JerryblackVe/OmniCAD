"""SOLIDO-25 y SOLIDO-41: B-1958 («Tramos rectos» no hacía nada con guía) y B-1959 (Aristas tangentes › Fusionar)."""
import pytest
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire
from OCP.GC import GC_MakeArcOfCircle, GC_MakeSegment
from OCP.gp import gp_Pnt

from omnicad.api import llamar
from omnicad.nucleo import curvas3d
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_crear as sc
from omnicad.nucleo import solidos_modificar as sm
from omnicad.nucleo import superficies as sfc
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


def _redondeado(lado, r, z):
    m, a, k = lado / 2, lado / 2 - r, r * 2**-0.5
    def p(x, y):
        return gp_Pnt(x, y, z)
    esquinas = [((a, -m), (a + k, -a - k), (m, -a)), ((m, a), (a + k, a + k), (a, m)),
                ((-a, m), (-a - k, a + k), (-m, a)), ((-m, -a), (-a - k, -a - k), (-a, -m))]
    curvas, desde = [], (-a, -m)
    for entra, medio, sale in esquinas:
        curvas += [GC_MakeSegment(p(*desde), p(*entra)).Value(), GC_MakeArcOfCircle(p(*entra), p(*medio), p(*sale)).Value()]
        desde = sale
    return _alambre(*curvas)


def _riel(lado, panza):
    puntos = [(10 * lado, 0, 0), (10.5 * lado, 0, 15), (6 * lado, 0, 30)]
    return curvas3d.arista_spline(puntos) if panza else _linea(puntos[0], puntos[-1])


# (rieles, volumen y área de Fusion con «Fusionar»): rectángulo redondeado 20×20 r3 a 12×12 r2, a 30 mm (2026-12-24)
CASOS = {"sin riel": ([], 7676.90, 2342.22),
         "1 riel recto": ([(1, False)], 7722.45, 2345.36),
         "1 riel con panza": ([(1, True)], 7750.48, 2362.80),
         "2 rieles rectos": ([(1, False), (-1, False)], 7684.51, 2342.17),
         "2 rieles con panza": ([(1, True), (-1, True)], 9075.62, 2501.58)}


@pytest.mark.parametrize("caso", CASOS)
def test_b1959_no_proporcionales_una_sola_pared_y_se_vacia(caso):
    rieles, volumen, area = CASOS[caso]
    forma = sc.solevar([_redondeado(20, 3, 0), _redondeado(12, 2, 30)], carriles=[_riel(*r) for r in rieles],
                       fusionar_tangentes=True)
    assert geo.es_valida(forma) and len(geo.caras(forma)) == 3              # pared y dos tapas, como Fusion
    assert geo.volumen(forma) == pytest.approx(volumen, rel=0.01)
    assert geo.area(forma) == pytest.approx(area, rel=0.01)
    hueca = _vaciado(forma)                                                 # la junta C0 no dejaba
    assert geo.es_valida(hueca) and 0 < geo.volumen(hueca) < 0.5 * geo.volumen(forma)


def test_b1959_la_superficie_no_proporcional_queda_en_una_cara():
    forma = sfc.solevar_superficie([_redondeado(20, 3, 0), _redondeado(12, 2, 30)], fusionar_tangentes=True)
    assert geo.es_valida(forma) and len(geo.caras(forma)) == 1
    assert geo.area(forma) == pytest.approx(1809.31, rel=0.01)
    con_riel = sfc.solevar_superficie([_redondeado(20, 3, 0), _redondeado(12, 2, 30)], rieles=[_riel(1, False)],
                                      fusionar_tangentes=True)
    assert geo.es_valida(con_riel) and len(geo.caras(con_riel)) == 1


@pytest.mark.parametrize("arriba", [_ranura(1, 30, medio=4), _ranura(0.6, 30, r=2)])
def test_b1959_unir_no_mueve_la_pared(arriba):
    secciones = [_ranura(1, 0), arriba]
    unida = sc.solevar(secciones, fusionar_tangentes=True)
    assert geo.es_valida(unida) and len(geo.caras(unida)) == 3
    assert geo.volumen(unida) == pytest.approx(geo.volumen(sc.solevar(secciones)), rel=2e-3)


@pytest.mark.parametrize(("version", "avisos"), [(1, []), (2, None), (5, None)])
def test_b1959_receta_vieja_no_proporcional_o_con_riel_abre_igual(version, avisos):
    """Como la abre la línea de tiempo (la versión 1 pide avisos): antes de la 6 no se unían."""
    secciones = [_redondeado(20, 3, 0), _redondeado(12, 2, 30)]
    viejo = {"version": version, "avisos": avisos, "fusionar_tangentes": True}
    assert len(geo.caras(sc.solevar(secciones, **viejo))) == 10
    assert len(geo.caras(sc.solevar(secciones, carriles=[_riel(1, False)], **viejo))) == 4
    assert len(geo.caras(sfc.solevar_superficie(secciones, **viejo))) == 8


def _rectangulo(ancho, alto, r, z):
    a, b, k = ancho / 2, alto / 2, r * (1 - 2**-0.5)
    def p(x, y):
        return gp_Pnt(x, y, z)
    curvas = []
    for desde, entra, medio, sale in [((-a + r, -b), (a - r, -b), (a - k, -b + k), (a, -b + r)),
                                      ((a, -b + r), (a, b - r), (a - k, b - k), (a - r, b)),
                                      ((a - r, b), (-a + r, b), (-a + k, b - k), (-a, b - r)),
                                      ((-a, b - r), (-a, -b + r), (-a + k, -b + k), (-a + r, -b))]:
        curvas += [GC_MakeSegment(p(*desde), p(*entra)).Value(), GC_MakeArcOfCircle(p(*entra), p(*medio), p(*sale)).Value()]
    return _alambre(*curvas)


def test_b1959_si_unir_moveria_la_pared_queda_como_mantener():
    """40×10 → 10×40: cada tramo cambia tanto de largo que unir juntaba otros puntos (14 692 mm³ en vez de 16 397)."""
    secciones = [_rectangulo(40, 10, 2, 0), _rectangulo(10, 40, 2, 30)]
    suelta = sc.solevar(secciones)
    unida = sc.solevar(secciones, fusionar_tangentes=True)
    assert geo.es_valida(unida) and len(geo.caras(unida)) == len(geo.caras(suelta))
    assert geo.volumen(unida) == pytest.approx(geo.volumen(suelta), rel=1e-6)
    lamina = sfc.solevar_superficie(secciones, fusionar_tangentes=True)
    assert geo.area(lamina) == pytest.approx(geo.area(sfc.solevar_superficie(secciones)), rel=1e-6)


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
