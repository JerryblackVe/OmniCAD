"""B-845: solevaciones entre perfiles lisos, con una pared continua que admite desfases."""
import numpy as np
import pytest
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakePolygon, BRepBuilderAPI_MakeWire
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepTools import BRepTools
from OCP.GC import GC_MakeArcOfCircle
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Elips, gp_Pnt

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_crear as sc
from omnicad.nucleo import solidos_crear_solevacion as sl
from omnicad.nucleo import solidos_modificar as sm
from omnicad.nucleo import superficies as sf

ALTO = 85.34
VOLUMEN_TINA_ANTERIOR = 420763.8117431697     # loft de una cara por arista; malla fina 420 721
# B-1204: la pared lisa mide 4,2 % menos que el loft anterior. Las cifras de antes (≈ la anterior) eran error de Gauss sin
# partir en los nudos; malla fina 403 261 mm³.
VOLUMEN_TINA = 403272.339


def _alambre(aristas):
    mk = BRepBuilderAPI_MakeWire()
    for arista in aristas:
        mk.Add(arista)
    assert mk.IsDone()
    return mk.Wire()


def _circulo(radio, z):
    eje = gp_Ax2(gp_Pnt(0, 0, z), gp_Dir(0, 0, 1))
    return _alambre([BRepBuilderAPI_MakeEdge(gp_Circ(eje, radio)).Edge()])


def _elipse(z):
    eje = gp_Ax2(gp_Pnt(0, 0, z), gp_Dir(0, 0, 1))
    return _alambre([BRepBuilderAPI_MakeEdge(gp_Elips(eje, 35, 20)).Edge()])


def _ranura(z):
    """Contorno de draw_slot center_to_center, en sentido horario para cubrir también la orientación inversa."""
    p = [gp_Pnt(-55, 25, z), gp_Pnt(55, 25, z), gp_Pnt(55, -25, z), gp_Pnt(-55, -25, z)]
    return _alambre([
        BRepBuilderAPI_MakeEdge(p[0], p[1]).Edge(),
        BRepBuilderAPI_MakeEdge(GC_MakeArcOfCircle(p[1], gp_Pnt(80, 0, z), p[2]).Value()).Edge(),
        BRepBuilderAPI_MakeEdge(p[2], p[3]).Edge(),
        BRepBuilderAPI_MakeEdge(GC_MakeArcOfCircle(p[3], gp_Pnt(-80, 0, z), p[0]).Value()).Edge(),
    ])


def _redondeado(z):
    """Rectángulo 80 × 40 con cuatro empalmes R8."""
    p = [(-32, -20, z), (32, -20, z), (40, -12, z), (40, 12, z),
         (32, 20, z), (-32, 20, z), (-40, 12, z), (-40, -12, z)]
    medios = [(37.656854, -17.656854), (37.656854, 17.656854),
              (-37.656854, 17.656854), (-37.656854, -17.656854)]
    aristas = []
    for i in range(4):
        j = 2 * i
        a, b, c = p[j], p[(j + 1) % 8], p[(j + 2) % 8]
        aristas += [BRepBuilderAPI_MakeEdge(gp_Pnt(*a), gp_Pnt(*b)).Edge(),
                    BRepBuilderAPI_MakeEdge(GC_MakeArcOfCircle(gp_Pnt(*b), gp_Pnt(*medios[i], z), gp_Pnt(*c)).Value()).Edge()]
    return _alambre(aristas)


def _rectangulo(z):
    mk = BRepBuilderAPI_MakePolygon()
    for p in [(-40, -20, z), (40, -20, z), (40, 20, z), (-40, 20, z)]:
        mk.Add(gp_Pnt(*p))
    mk.Close()
    return mk.Wire()


def _tapa(forma):
    z = geo.caja_envolvente(forma)[1][2]
    return next(c for c in geo.caras(forma) if geo.plano_de_cara(c) is not None
                and abs(geo.centro_masa(c, superficie=True)[2] - z) < 1e-3)


def _comprobar_vaciado(forma, espesor=1.0, medir_volumen=True):
    hueco = sm.vaciado(forma, [_tapa(forma)], espesor_interior=espesor)
    assert geo.es_valida(hueco)
    assert len(geo.solidos(hueco)) == 1
    if medir_volumen:
        assert 0 < geo.volumen_exacto(hueco) < geo.volumen_exacto(forma)
    return hueco


@pytest.fixture(scope="module")
def tina():
    return sc.solevar([_circulo(30, 0), _ranura(ALTO)])


def test_tina_tiene_una_cara_lateral_y_conserva_el_perfil(tina):
    assert geo.es_valida(tina)
    assert len(geo.caras(tina)) == 3                    # dos tapas y UNA pared lateral
    assert geo.volumen(tina) == pytest.approx(VOLUMEN_TINA, rel=0.005)
    tapa = _tapa(tina)
    assert geo.area(tapa) == pytest.approx(110 * 50 + 25**2 * 3.141592653589793, rel=0.005)
    minimo, maximo = geo.caja_envolvente(tapa)
    assert minimo == pytest.approx([-80, -25, ALTO], rel=0.005, abs=1e-3)
    assert maximo == pytest.approx([80, 25, ALTO], rel=0.005, abs=1e-3)
    minimo, maximo = geo.caja_envolvente(tina)
    assert minimo == pytest.approx([-80, -30, 0], rel=0.005, abs=1e-3)
    assert maximo == pytest.approx([80, 30, ALTO], rel=0.005, abs=1e-3)


def test_b1184_la_pared_de_la_tina_es_liviana(tina):
    """El vaciado del kernel tarda más cuantos más nudos tiene la pared: con 4527 polos de grado 14 eran ~14 s."""
    pared = max(geo.caras(tina), key=geo.area)
    b = BRepAdaptor_Surface(pared).BSpline()
    assert b.NbUPoles() <= 200 and b.UDegree() == 3 and b.VDegree() == 1


@pytest.mark.parametrize("espesor", [0.5, 1.0, 2.0])
def test_tina_se_vacia(tina, espesor):
    _comprobar_vaciado(tina, espesor)


def test_la_tapa_de_la_tina_se_desfasa(tina):
    desplazada = sm.desfasar_caras(tina, [_tapa(tina)], 0.1, tangente=False)
    assert geo.es_valida(desplazada) and len(geo.solidos(desplazada)) == 1
    assert geo.volumen_exacto(desplazada) > geo.volumen_exacto(tina)


def test_ranura_a_circulo_tambien_es_lisa_y_vaciable():
    forma = sc.solevar([_ranura(0), _circulo(30, ALTO)])
    assert geo.es_valida(forma) and len(geo.caras(forma)) == 3
    assert geo.volumen(forma) == pytest.approx(VOLUMEN_TINA, rel=0.005)
    _comprobar_vaciado(forma)


def test_rectangulo_redondeado_a_circulo_no_se_deforma_y_se_vacia():
    forma = sc.solevar([_redondeado(0), _circulo(30, ALTO)])
    assert geo.es_valida(forma) and len(geo.caras(forma)) == 4
    assert geo.volumen(forma) == pytest.approx(256706.881, rel=0.005)     # malla fina 256 695
    _comprobar_vaciado(forma)


def test_circulo_a_elipse_no_cambia():
    forma = sc.solevar([_circulo(30, 0), _elipse(ALTO)])
    assert geo.es_valida(forma) and len(geo.caras(forma)) == 3
    assert geo.volumen_exacto(forma) == pytest.approx(216717.010151, rel=1e-8)
    _comprobar_vaciado(forma)


def test_tres_secciones_tienen_una_pared_lisa_y_se_vacian():
    forma = sc.solevar([_circulo(30, 0), _ranura(ALTO), _circulo(25, 2 * ALTO)])
    assert geo.es_valida(forma) and len(geo.solidos(forma)) == 1
    assert len(geo.caras(forma)) == 3                    # dos tapas y UNA pared lateral
    assert geo.volumen(forma) == pytest.approx(923702.264, rel=1e-6)      # malla fina 923 676
    _comprobar_vaciado(forma, medir_volumen=False)


def test_reglada_tambien_usa_la_pared_lisa():
    forma = sc.solevar([_circulo(30, 0), _ranura(ALTO)], reglada=True)
    assert geo.es_valida(forma) and len(geo.caras(forma)) == 3
    assert geo.volumen(forma) == pytest.approx(VOLUMEN_TINA, rel=0.005)
    _comprobar_vaciado(forma)


def test_cerrada_tiene_una_sola_pared_periodica():
    forma = sc.solevar([_circulo(30, 0), _ranura(ALTO), _circulo(30, 2 * ALTO)], cerrada=True)
    assert geo.es_valida(forma) and len(geo.solidos(forma)) == 1
    assert len(geo.caras(forma)) == 1
    assert geo.volumen(forma) == pytest.approx(554813.949, rel=1e-6)      # malla fina 554 807


@pytest.mark.parametrize("extremo,esperado", [("condicion_inicio", 349798.481),
                                              ("condicion_fin", 513920.801)])
def test_condiciones_conservan_el_volumen_con_una_pared_lisa(extremo, esperado):
    """B-243: la condición conserva el volumen sin volver a las caras partidas. B-1204: 754 tramos por cara, arriba del
    tope de partir, así que informa la malla fina (349 804 y 513 960 con otra deflexión; antes 342 214 y 510 136)."""
    forma = sc.solevar([_circulo(30, 0), _ranura(ALTO)],
                       **{extremo: {"tipo": "direccion", "angulo": 0, "peso": 1}})
    assert geo.es_valida(forma) and len(geo.solidos(forma)) == 1
    assert len(geo.caras(forma)) == 3
    assert geo.volumen(forma) == pytest.approx(esperado, rel=0.001)


def test_rectangulo_con_esquinas_vivas_sigue_el_camino_anterior():
    forma = sc.solevar([_rectangulo(0), _circulo(30, ALTO)])
    assert geo.es_valida(forma) and len(geo.caras(forma)) == 7
    assert geo.volumen_exacto(forma) == pytest.approx(259541.025785, rel=1e-8)


def test_si_la_conversion_falla_devuelve_el_loft_anterior(monkeypatch):
    monkeypatch.setattr(sl, "_una_arista_lisa", lambda _w, **_kwargs: None)
    monkeypatch.setattr(sl, "_interpolada", lambda _w, _rejilla, **_kwargs: None)
    forma = sc.solevar([_circulo(30, 0), _ranura(ALTO)])
    assert geo.es_valida(forma) and len(geo.caras(forma)) == 7
    assert geo.volumen_exacto(forma) == pytest.approx(VOLUMEN_TINA_ANTERIOR, rel=1e-8)


def test_superficie_lisa_se_desfasa():
    lamina = sc.solevar([_circulo(30, 0), _ranura(ALTO)], solido=False)
    assert geo.es_valida(lamina) and len(geo.caras(lamina)) == 1
    desfasada = sf.desfasar_superficie(lamina, 0.1)
    assert geo.es_valida(desfasada) and geo.area(desfasada) > 0


@pytest.mark.parametrize("espesor", [0.5, 1.0, 2.0])
def test_superficie_lisa_engrosa_con_espesor_medido(espesor):
    """B-846: la cara opuesta queda al espesor dentro del 1 % y la compuerta de autointersecciones no cuenta cruces
    (la banda de cierre se parte donde el borde desfasado se quiebra), sin aceptar el offset incompleto del kernel."""
    lamina = sc.solevar([_circulo(30, 0), _ranura(ALTO)], solido=False)
    resultado = sf.engrosar_superficie(lamina, espesor)
    assert geo.es_valida(resultado) and len(geo.solidos(resultado)) == 1
    original = geo.caras(lamina)[0]
    lejos = None
    for cara in geo.caras(resultado):
        medida = BRepExtrema_DistShapeShape(original, cara)
        medida.Perform()
        if medida.IsDone() and medida.Value() > 0.95 * espesor:
            assert lejos is None
            lejos = cara
            minimo = medida.Value()
    assert lejos is not None
    superficie = BRep_Tool.Surface_s(lejos)
    u0, u1, v0, v1 = BRepTools.UVBounds_s(lejos)
    base = BRepAdaptor_Surface(original).BSpline()
    distancias = []
    for u in np.linspace(u0, u1, 17):
        for v in np.linspace(v0, v1, 9):
            proyeccion = GeomAPI_ProjectPointOnSurf(base.Value(u, v), superficie, u0, u1, v0, v1, 1e-7)
            distancias.append(proyeccion.LowerDistance())
    assert min([minimo, *distancias]) == pytest.approx(espesor, rel=0.01)
    assert max(distancias) == pytest.approx(espesor, rel=0.01)
    assert abs(geo.volumen(resultado)) == pytest.approx(geo.area(lamina) * espesor, rel=0.05)
    if espesor == 2.0:
        alternativo = sc.engrosar(lamina, 2.0)
        assert geo.es_valida(alternativo)
        assert not sf._desfase_imposible(lamina, alternativo, 2.0, engrosado=True)


def test_b846_la_previa_no_espera_la_revision_de_la_via_exacta(monkeypatch):
    """B-846: la vista previa (`diferir_libres`) no espera el análisis en la vía exacta: lo hace Aceptar."""
    from omnicad.nucleo import revision

    def no_esperar(*_):
        raise AssertionError("la previa no revisa autointersecciones")
    monkeypatch.setattr(revision, "_autointersecciones_seguras", no_esperar)
    lamina = sc.solevar([_circulo(30, 0), _ranura(ALTO)], solido=False)
    resultado = sf.engrosar_superficie(lamina, 2.0, diferir_libres=True)
    assert geo.es_valida(resultado) and len(geo.solidos(resultado)) == 1


def test_una_cara_suelta_de_la_superficie_lisa_engrosa_como_el_cascaron():
    """B-1782: una cara (no un cascarón) se saltaba la vía exacta de B-846 y el kernel daba «Espesor 2 mm: probá menos»."""
    lamina = sc.solevar([_circulo(30, 0), _ranura(ALTO)], solido=False)
    resultado = sf.engrosar_superficie(geo.caras(lamina)[0], 2.0)
    assert geo.es_valida(resultado) and len(geo.solidos(resultado)) == 1
    assert geo.volumen(resultado) == pytest.approx(49169.407, rel=1e-3)      # malla fina 49 168
