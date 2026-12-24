"""Exactitud de Solevación: oráculo E11 y derivadas sobre la geometría entregada."""
import math

import pytest
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepTools import BRepTools
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire
from OCP.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt, gp_Vec

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import revision
from omnicad.nucleo import solidos_crear as sc
from omnicad.nucleo import superficies as sf
from test_h91_solevacion_condiciones import circulo


def test_seis_perfiles_como_fusion():
    secciones = [circulo(r, 30 * i) for i, r in enumerate((10, 6, 10, 7, 9, 5))]
    forma = sc.solevar(secciones, condicion_exacta=True)
    assert geo.es_valida(forma)
    assert geo.volumen_exacto(forma, 1e-7) == pytest.approx(29978.5, rel=0.00499)
    assert geo.caja_envolvente(forma)[1][2] == pytest.approx(150, abs=1e-5)
    lamina = sf.solevar_superficie(secciones, condicion_exacta=True)
    assert geo.es_valida(lamina)
    assert geo.area(lamina) == pytest.approx(geo.area(forma) - math.pi * (10**2 + 5**2), rel=1e-5)


def test_b1059_codo_abierto_sin_cruce_de_aristas():
    eje = gp_Ax2(gp_Pnt(5, 0, 30), gp_Dir(0, -1, 0), gp_Dir(1, 0, 0))
    lateral = BRepBuilderAPI_MakeEdge(gp_Circ(eje, 10)).Edge()
    forma = sf.solevar_superficie([circulo(10), lateral], condicion_exacta=True)
    assert geo.es_valida(forma)
    assert geo.area(forma) == pytest.approx(2068.77, rel=0.005)
    cantidad, _, completa = revision._autointersecciones_seguras(forma, 1, 10)
    assert completa and cantidad == 0


@pytest.mark.parametrize("solido", [True, False])
@pytest.mark.parametrize("extremo", ["inicio", "fin"])
def test_b1060_el_peso_no_cambia_el_angulo_del_borde(solido, extremo):
    construir = sc.solevar if solido else sf.solevar_superficie
    areas = []
    for peso in (0.2, 1, 5) if extremo == "inicio" else (0.2, 1, 2):
        forma = construir([circulo(10), circulo(10, 60)], condicion_exacta=True, version=6,
                          **{f"condicion_{extremo}": {"tipo": "direccion", "angulo": 20, "peso": peso}})
        assert geo.es_valida(forma)
        cara = max(geo.caras(forma), key=geo.area)
        areas.append(geo.area(cara))
        u0, u1, v0, v1 = BRepTools.UVBounds_s(cara)
        # en los cuartos sale con el ángulo pedido; entre ellos Fusion no gira el meridiano (B-1077)
        for f in (0.0, 0.25, 0.5, 0.75):
            p, du, dv = gp_Pnt(), gp_Vec(), gp_Vec()
            BRepAdaptor_Surface(cara).D1(u0 + f * (u1 - u0), v0 if extremo == "inicio" else v1, p, du, dv)
            dr = (dv.X() * p.X() + dv.Y() * p.Y()) / 10
            angulo = math.degrees(math.atan2(dr if extremo == "inicio" else -dr, dv.Z()))
            assert angulo == pytest.approx(20 if extremo == "inicio" else -20, abs=0.02)   # Fusion: el final llega desde adentro
    # al final llega desde adentro: más peso, más hundida la pared
    assert areas[0] < areas[1] < areas[2] if extremo == "inicio" else areas[0] > areas[1] > areas[2]
    if extremo == "fin":            # con peso 5 la pared tocaría el eje: error claro, nunca otro ángulo
        with pytest.raises(geo.ErrorGeometria, match="toca el eje"):
            construir([circulo(10), circulo(10, 60)], condicion_exacta=True, version=6,
                      condicion_fin={"tipo": "direccion", "angulo": 20, "peso": 5})


def _llamar(s, herramienta, **args):
    r = api.llamar(s, herramienta, args)
    assert r["ok"], r
    return r["result"]


def _radiales(n=4, R=30, r=5):
    """Círculos en planos radiales (tangentes a un anillo de radio R), a igual ángulo: el lazo del toro."""
    secciones = []
    for k in range(n):
        a = 2 * math.pi * k / n
        eje = gp_Ax2(gp_Pnt(R * math.cos(a), R * math.sin(a), 0), gp_Dir(-math.sin(a), math.cos(a), 0),
                     gp_Dir(math.cos(a), math.sin(a), 0))
        secciones.append(BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(gp_Circ(eje, r)).Edge()).Wire())
    return secciones


def test_b1059_lazo_radial_cerrado_es_sano():
    """Cuatro círculos r5 sobre una circunferencia R30: una sola cara tipo toro. BOPAlgo la marcaba como cruce por su
    propia costura; partida en caras sencillas no cruza (y el sólido pesa casi lo de un toro)."""
    secciones = _radiales()
    lamina = sf.solevar_superficie(secciones, cerrada=True)
    assert geo.es_valida(lamina) and len(geo.caras(lamina)) == 1
    cantidad, _, completa = revision._autointersecciones_seguras(lamina, 1, 10)
    assert completa and cantidad == 0
    solido = sc.solevar(secciones, cerrada=True)
    # un toro de R30 r5 pesa 14804
    assert geo.es_valida(solido) and geo.volumen_exacto(solido) == pytest.approx(14373, rel=1e-3)   # B-1956: liso, 97 % del toro


def test_b1059_un_cruce_real_sigue_marcado():
    """Moño: cuatro círculos cuyo camino se cruza en el centro. El arreglo de la costura no puede tapar este cruce."""
    puntos = [(20, 20, 0), (-20, -20, 0), (20, -20, 0), (-20, 20, 0)]
    secciones = []
    for i, c in enumerate(puntos):
        sig, ant = puntos[(i + 1) % 4], puntos[i - 1]
        t = gp_Dir(sig[0] - ant[0], sig[1] - ant[1], 0)
        eje = gp_Ax2(gp_Pnt(*c), t, gp_Dir(0, 0, 1))
        secciones.append(BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(gp_Circ(eje, 3)).Edge()).Wire())
    lamina = sf.solevar_superficie(secciones, cerrada=True)
    cantidad, _, completa = revision._autointersecciones_seguras(lamina, 1, 10)
    assert completa and cantidad >= 1


def test_b1059_tres_circulos_coaxiales_cerrados_dan_una_lamina_sin_cruces():
    """Radios 10, 6 y 10 en z = 0, 30 y 60 con Cerrado: el perfil de revolución del retorno queda por fuera del de ida
    (r 14 contra 10) y la malla propia no encuentra ningún cruce; antes se rechazaba por la costura (falso)."""
    s = api.Sesion()
    secciones = []
    for i, (r, z) in enumerate(((10, 0), (6, 30), (10, 60))):
        plano = _llamar(s, "create_construction_plane", plane="XY", offset=z)["plane"]["id"] if z else "XY"
        nombre = f"Perfil{i}"
        _llamar(s, "create_sketch", name=nombre, plane=plano)
        _llamar(s, "draw_circle", sketch=nombre, radius=r)
        secciones.append({"sketch": nombre, "profile": 0})
    _llamar(s, "create_surface_loft", profiles=secciones, closed=True)
    (cuerpo,) = s.doc.estado_final.cuerpos.values()
    assert geo.es_valida(cuerpo.forma) and geo.area(cuerpo.forma) == pytest.approx(8393.4, rel=1e-3)
    _llamar(s, "create_surface_loft", profiles=[secciones[0], secciones[-1]])
    assert len(s.doc.estado_final.cuerpos) == 2


def test_b1065_si_el_kernel_no_solevia_el_mensaje_dice_que_cambiar(monkeypatch):
    """Cuando ThruSections no termina, el error nombra la causa probable y qué hacer (1 renglón, ≤ 45 caracteres)."""
    from omnicad.nucleo import solidos_crear_solevacion as sol

    class SinTerminar:
        def __init__(self, *a):
            pass

        def CheckCompatibility(self, *a):
            pass

        def AddWire(self, *a):
            pass

        def Build(self):
            pass

        def IsDone(self):
            return False

    monkeypatch.setattr(sol, "BRepOffsetAPI_ThruSections", SinTerminar)
    with pytest.raises(geo.ErrorGeometria, match="Perfiles muy finos o juntos") as e:
        sol._loft_directo([("alambre", circulo(5, 0)), ("alambre", circulo(5, 10))], False, False, False)
    assert len(str(e.value)) <= 45
