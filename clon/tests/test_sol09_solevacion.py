"""SOL-9: solevación con condiciones de borde de dirección y unión de aristas tangentes."""
import math

import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo


def llamar(sesion, nombre, **args):
    r = api.llamar(sesion, nombre, args)
    assert r["ok"], r
    return r["result"]


def _dos_circulos():
    s = api.Sesion()
    llamar(s, "create_sketch", plane="XY", name="Base")
    llamar(s, "draw_circle", radius=10, sketch="Base")
    plano = llamar(s, "create_construction_plane", plane="XY", offset=30)["plane"]["id"]
    llamar(s, "create_sketch", plane=plano, name="Tapa")
    llamar(s, "draw_circle", radius=10, sketch="Tapa")
    return s


def _volumen(s):
    (c,) = s.doc.estado_final.cuerpos.values()
    assert geo.es_valida(c.forma)
    return geo.volumen(c.forma)


def test_sin_condiciones_es_un_cilindro():
    s = _dos_circulos()
    llamar(s, "loft", sketches=["Base", "Tapa"])
    assert _volumen(s) == pytest.approx(math.pi * 100 * 30, rel=1e-3)


@pytest.mark.parametrize("invertir_carril", [False, True])
def test_b212_carril_recto_conserva_las_esquinas_y_el_volumen_del_tronco(invertir_carril):
    s = api.Sesion()
    llamar(s, "create_sketch", plane="XY", name="Base")
    llamar(s, "draw_rectangle", x1=-5, y1=-5, x2=5, y2=5)
    plano = llamar(s, "create_construction_plane", plane="XY", offset=10)["plane"]["id"]
    llamar(s, "create_sketch", plane=plano, name="Tapa")
    llamar(s, "draw_rectangle", x1=-10, y1=-10, x2=10, y2=10)
    llamar(s, "create_sketch", plane="XZ", name="Carril")
    inicio, fin = ((10, 10), (5, 0)) if invertir_carril else ((5, 0), (10, 10))
    curva = llamar(s, "draw_line", start_x=inicio[0], start_y=inicio[1], end_x=fin[0], end_y=fin[1])["entities"][0]["id"]
    llamar(s, "loft", sketches=["Base", "Tapa"], rails=[{"sketch": "Carril", "curve": curva}])
    # Tronco de pirámide: h/3 · (A_base + A_tapa + √(A_base · A_tapa)).
    assert _volumen(s) == pytest.approx(10 / 3 * (100 + 400 + 200), rel=1e-6)
    (cuerpo,) = s.doc.estado_final.cuerpos.values()
    minimo, maximo = geo.caja_envolvente(cuerpo.forma)
    assert minimo == pytest.approx([-10, -10, 0], abs=1e-5)
    assert maximo == pytest.approx([10, 10, 10], abs=1e-5)


@pytest.mark.parametrize("solido", [False, True])
def test_b212_nucleo_comparte_el_lateral_y_cierra_solo_el_solido(solido):
    from omnicad.nucleo import solidos_crear as sc
    from test_solidos_crear import linea, rect

    forma = sc.solevar([rect(-5, -5, 5, 5), rect(-10, -10, 10, 10, 10)],
                       carriles=[linea((5, 0, 0), (10, 0, 10))], solido=solido)
    assert geo.es_valida(forma)
    assert geo.area(forma) == pytest.approx(60 * math.sqrt(125) + (500 if solido else 0), rel=1e-6)
    if solido:
        from OCP.BRep import BRep_Tool
        from OCP.TopAbs import TopAbs_SOLID

        assert forma.ShapeType() == TopAbs_SOLID
        assert BRep_Tool.IsClosed_s(forma)
        assert geo.volumen(forma) == pytest.approx(7000 / 3, rel=1e-6)


def test_b212_carril_curvo_guia_el_medio_del_solido():
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
    from OCP.GC import GC_MakeArcOfCircle
    from OCP.gp import gp_Pnt

    from omnicad.nucleo import solidos_crear as sc
    from test_solidos_crear import rect

    carril = BRepBuilderAPI_MakeEdge(GC_MakeArcOfCircle(gp_Pnt(5, 0, 0), gp_Pnt(8, 0, 5), gp_Pnt(5, 0, 10)).Value()).Edge()
    forma = sc.solevar([rect(-5, -5, 5, 5), rect(-5, -5, 5, 5, 10)], carriles=[carril])
    assert geo.es_valida(forma)
    assert geo.volumen(forma) == pytest.approx(1000, rel=1e-5)
    lonja = geo.booleano(forma, geo.caja(40, 40, 0.01, (-20, -20, 4.995)), "intersecar")
    minimo, maximo = geo.caja_envolvente(lonja)
    assert minimo[0] == pytest.approx(-2, abs=0.02)
    assert maximo[0] == pytest.approx(8, abs=0.02)


def test_b212_carril_que_no_toca_el_perfil_da_error():
    from omnicad.nucleo import solidos_crear as sc
    from test_solidos_crear import linea, rect

    with pytest.raises(geo.ErrorGeometria, match="no toca el perfil"):
        sc.solevar([rect(-5, -5, 5, 5), rect(-10, -10, 10, 10, 10)],
                   carriles=[linea((6, 0, 0), (10, 0, 10))])


def test_b212_nucleo_no_mezcla_carril_y_linea_central():
    from omnicad.nucleo import solidos_crear as sc
    from test_solidos_crear import linea, rect

    with pytest.raises(geo.ErrorGeometria, match="no los dos"):
        sc.solevar([rect(-5, -5, 5, 5), rect(-10, -10, 10, 10, 10)],
                   carriles=[linea((5, 0, 0), (10, 0, 10))],
                   linea_central=[linea((0, 0, 0), (0, 0, 10))])


def test_condicion_de_direccion_abre_la_superficie_sin_importar_el_signo():
    """P-147: como Loft de Fusion (medido por API), el signo del ángulo no cuenta: −45° da lo mismo que 45°."""
    mas, menos = _dos_circulos(), _dos_circulos()
    llamar(mas, "loft", sketches=["Base", "Tapa"], start_condition={"type": "direction", "angle": 45})
    llamar(menos, "loft", sketches=["Base", "Tapa"], start_condition={"type": "direction", "angle": -45})
    cilindro = math.pi * 100 * 30
    assert _volumen(menos) == pytest.approx(_volumen(mas)) and _volumen(mas) > cilindro      # se ensancha


def test_condicion_libre_y_peso():
    s, t = _dos_circulos(), _dos_circulos()
    llamar(s, "loft", sketches=["Base", "Tapa"], end_condition={"type": "free"})
    assert _volumen(s) == pytest.approx(math.pi * 100 * 30, rel=1e-3)
    llamar(t, "loft", sketches=["Base", "Tapa"], end_condition={"type": "direction", "angle": 30, "weight": 2},
           merge_tangent_edges=True)
    assert _volumen(t) < math.pi * 100 * 30     # Fusion (H-91): el final llega desde adentro; con 30° y peso 1 el radio baja a ~5


@pytest.mark.parametrize("peso, se_pliega", [(1, False), (5, True)])
def test_b243_direccion_con_peso_alto_que_se_autointersecta_falla(peso, se_pliega):
    # Círculo r30 → ranura 120x60 a 60 mm: con peso 1 la seta es válida; con peso 5 la pared se pliega.
    s = api.Sesion()
    llamar(s, "create_sketch", plane="XY", name="C")
    llamar(s, "draw_circle", radius=30, sketch="C")
    plano = llamar(s, "create_construction_plane", plane="XY", offset=60)["plane"]["id"]
    llamar(s, "create_sketch", plane=plano, name="R")
    llamar(s, "draw_slot", points=[[-60, 0], [60, 0]], width=60, sketch="R")
    r = api.llamar(s, "loft", {"sketches": ["C", "R"],
                               "start_condition": {"type": "direction", "angle": 0, "weight": peso}})
    if se_pliega:
        assert not r["ok"] and "autointersecta" in r["mensaje"]
    else:
        assert r["ok"], r
        assert _volumen(s) == pytest.approx(274239.3, rel=1e-3)     # B-1245: daba 265452.6 (mal integrado; la malla da 274243)


def test_errores():
    s = _dos_circulos()
    for args in ({"start_condition": {"type": "tangent"}}, {"start_condition": {"type": "direction", "angle": 120}},
                 {"start_condition": {"type": "direction", "weight": 0}}, {"start_condition": {"clase": "x"}},
                 {"start_condition": {"type": "direction"}, "ruled": True}):
        r = api.llamar(s, "loft", {"sketches": ["Base", "Tapa"], **args})
        assert not r["ok"], args


def _radio_a(forma, z):
    """Radio de la sección circular del sólido a la altura z (por el volumen de una lonja fina)."""
    lonja = geo.booleano(forma, geo.caja(100, 100, 0.2, (-50, -50, z)), "intersecar")
    return math.sqrt(geo.volumen(lonja) / 0.2 / math.pi)


def _cilindro_y_circulo_grande():
    s = api.Sesion()
    llamar(s, "create_cylinder", radius=10, height=10, name="Cil")
    plano = llamar(s, "create_construction_plane", plane="XY", offset=30)["plane"]["id"]
    llamar(s, "create_sketch", plane=plano, name="Tapa")
    llamar(s, "draw_circle", radius=20, sketch="Tapa")
    return s


def test_condicion_tangente_sale_siguiendo_la_cara():
    libre, tangente = _cilindro_y_circulo_grande(), _cilindro_y_circulo_grande()
    seccion = {"sketch": "Tapa", "profile": 0}
    borde = "edges:%CIRCLE and >Z"
    llamar(libre, "loft", sections=[borde, seccion], body="Cil", operation="new_body")
    llamar(tangente, "loft", sections=[borde, seccion], body="Cil", operation="new_body",
           start_condition={"type": "tangent", "face": "%CYLINDER", "weight": 1})
    f_libre = [c for c in libre.doc.estado_final.cuerpos.values() if c.nombre != "Cil"][0].forma
    f_tang = [c for c in tangente.doc.estado_final.cuerpos.values() if c.nombre != "Cil"][0].forma
    assert geo.es_valida(f_tang)
    assert _radio_a(f_libre, 12) == pytest.approx(10 + 2 * 10 / 20, abs=0.6)     # el cono sube 0,5 mm por mm
    assert _radio_a(f_tang, 12) == pytest.approx(10, abs=0.6)                    # la tangente sigue vertical
    assert geo.volumen(f_tang) < geo.volumen(f_libre)


def test_tangente_sin_cara_o_suave_fallan_con_mensaje():
    s = _dos_circulos()
    r = api.llamar(s, "loft", {"sketches": ["Base", "Tapa"], "start_condition": {"type": "tangent"}})
    assert not r["ok"] and "face" in r["mensaje"]
    r = api.llamar(s, "loft", {"sketches": ["Base", "Tapa"], "start_condition": {"type": "smooth"}})
    assert not r["ok"] and "face" in r["mensaje"]


def test_direccion_en_una_seccion_intermedia():
    s = api.Sesion()
    for nombre, z, radio in (("A", 0, 10), ("B", 20, 10), ("C", 40, 10)):
        plano = "XY" if z == 0 else llamar(s, "create_construction_plane", plane="XY", offset=z)["plane"]["id"]
        llamar(s, "create_sketch", plane=plano, name=nombre)
        llamar(s, "draw_circle", radius=radio, sketch=nombre)
    llamar(s, "loft", sketches=["A", "B", "C"], section_conditions={"2": {"type": "direction", "angle": 45}})
    (c,) = s.doc.estado_final.cuerpos.values()
    assert geo.es_valida(c.forma)
    recto = math.pi * 100 * 40
    assert geo.volumen(c.forma) != pytest.approx(recto, rel=1e-3)                # la sección del medio cambia la forma
    assert _radio_a(c.forma, 20) == pytest.approx(10, abs=0.5)                   # y sigue pasando por ella
    r = api.llamar(s, "loft", {"sketches": ["A", "B", "C"], "section_conditions": {"1": {"type": "direction"}}})
    assert not r["ok"] and r["error_kind"] == "INVALID_ARGUMENTS"


def test_tangente_con_un_selector_de_varias_caras_falla():
    s = _cilindro_y_circulo_grande()
    r = api.llamar(s, "loft", {"sections": ["edges:%CIRCLE and >Z", {"sketch": "Tapa", "profile": 0}], "body": "Cil",
                               "operation": "new_body", "start_condition": {"type": "tangent", "face": "all"}})
    assert not r["ok"] and "UNA cara" in r["mensaje"], r


def test_condicion_suave_sigue_la_curvatura_de_la_cara_mejor_que_la_tangente():
    """Esfera de radio 10 cortada en z = -5 y un círculo de radio 3 en z = -9,5: la superficie ideal sigue la esfera
    (radio √(100 − z²) a cada altura). Tangente sale del plano tangente; Suave (G2) se acerca bastante más."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
    from OCP.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt

    from omnicad.nucleo import referencias as refs
    from omnicad.nucleo import solidos_crear as sc
    cuerpo = geo.booleano(geo.esfera(10.0), geo.caja(40, 40, 20, (-20, -20, -25)), "cortar")
    borde = [e for e in refs.subformas(cuerpo, "arista")
             if all(abs(geo.caja_envolvente(e)[i][2] + 5) < 1e-6 for i in (0, 1))]
    cara = next(c for c in geo.caras(cuerpo) if abs(geo.caja_envolvente(c)[1][2] - 10) < 1e-3)
    tapa = BRepBuilderAPI_MakeEdge(gp_Circ(gp_Ax2(gp_Pnt(0, 0, -9.5), gp_Dir(0, 0, 1)), 3.0)).Edge()

    def errores(tipo):
        f = sc.solevar([sc._alambre(borde), sc._alambre([tapa])],
                       condicion_inicio={"tipo": tipo, "cara": cara, "peso": 1.0, "angulo": 0.0})
        assert geo.es_valida(f)
        salida = []
        for z in (-6.0, -8.0):
            caja = geo.caja_envolvente(geo.booleano(f, geo.caja(60, 60, 0.02, (-30, -30, z - 0.01)), "intersecar"))
            salida.append(abs((caja[1][0] - caja[0][0]) / 2 - math.sqrt(100 - z * z)))
        return salida
    tangente, suave = errores("tangente"), errores("suave")
    assert max(suave) < 0.12 and max(suave) < 0.6 * max(tangente), (tangente, suave)


@pytest.mark.parametrize("suave", [False, True])
def test_el_contorno_auxiliar_no_se_tuerce_en_la_costura_de_la_esfera(suave):
    from omnicad.nucleo import referencias as refs
    from omnicad.nucleo import solidos_crear as sc

    cuerpo = geo.booleano(geo.esfera(10), geo.caja(40, 40, 20, (-20, -20, -25)), "cortar")
    borde = [e for e in refs.subformas(cuerpo, "arista")
             if all(abs(geo.caja_envolvente(e)[i][2] + 5) < 1e-6 for i in (0, 1))]
    cara = next(c for c in geo.caras(cuerpo) if abs(geo.caja_envolvente(c)[1][2] - 10) < 1e-3)
    _tipo, contorno = sc._auxiliar_tangente(sc._alambre(borde), cara, 0.5, suave)
    assert geo.es_valida(contorno)
    minimo, maximo = geo.caja_envolvente(contorno)
    assert maximo[2] == pytest.approx(minimo[2], abs=1e-5)
    assert maximo[0] == pytest.approx(-minimo[0], abs=0.01)
    assert maximo[2] < -5


@pytest.mark.parametrize("peso, fusion", [(0.2, 11352.4), (0.5, 12828.8), (1.0, 15708.3), (2.0, 23037.5), (5.0, 57588.1)])
def test_b464_punto_tangente_da_la_cupula_de_fusion(peso, fusion):
    """Círculo r10 → punto a 100 mm con Punto tangente: los volúmenes que da Fusion (E11, 2026-11-14)."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeVertex
    from OCP.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt

    from omnicad.nucleo import revision as rv
    from omnicad.nucleo import solidos_crear as sc

    circulo = BRepBuilderAPI_MakeEdge(gp_Circ(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), 10)).Edge()
    punta = BRepBuilderAPI_MakeVertex(gp_Pnt(0, 0, 100)).Vertex()
    cupula = sc.solevar([circulo, punta], condicion_fin={"tipo": "punto_tangente", "peso": peso})
    assert geo.es_valida(cupula) and geo.volumen(cupula) == pytest.approx(fusion, rel=2e-4)
    assert rv.revisar(cupula)["autointersecciones"] == 0
    al_reves = sc.solevar([punta, circulo], condicion_inicio={"tipo": "punto_tangente", "peso": peso})
    assert geo.volumen(al_reves) == pytest.approx(fusion, rel=2e-4)


def test_b1074_seleccion_de_cadena_suma_los_tramos_tangentes_del_carril():
    """Con «Selección de cadena» un carril de dos tramos tangentes se elige por uno solo y llega a ambas secciones;
    sin cadena el tramo suelto no toca la tapa y falla. Igual a un carril de un solo tramo."""
    def tronco(partido, cadena):
        s = api.Sesion()
        llamar(s, "create_sketch", plane="XY", name="Base")
        llamar(s, "draw_circle", radius=5)
        plano = llamar(s, "create_construction_plane", plane="XY", offset=10)["plane"]["id"]
        llamar(s, "create_sketch", plane=plano, name="Tapa")
        llamar(s, "draw_circle", radius=8)
        llamar(s, "create_sketch", plane="XZ", name="Carril")
        tramos = [((5, 0), (6.5, 5)), ((6.5, 5), (8, 10))] if partido else [((5, 0), (8, 10))]
        ids = [llamar(s, "draw_line", start_x=a[0], start_y=a[1], end_x=b[0], end_y=b[1])["entities"][0]["id"]
               for a, b in tramos]
        return s, api.llamar(s, "loft", {"sketches": ["Base", "Tapa"], "rails": [{"sketch": "Carril", "curve": ids[0]}],
                                         "chain": cadena})
    s0, r0 = tronco(False, False)
    assert r0["ok"], r0
    s1, r1 = tronco(True, True)
    assert r1["ok"], r1
    assert _volumen(s1) == pytest.approx(_volumen(s0), rel=1e-6)
    assert not tronco(True, False)[1]["ok"]


def test_h116_varios_carriles():
    """Fusion admite cualquier cantidad de raíles: dos rectos sobre un cilindro dan 18849,56 mm³ (medido en Fusion por E11);
    cuatro, uno por lado, dan el tronco de pirámide exacto."""
    def con_carriles(base, tapa, alto, carriles):
        s = api.Sesion()
        llamar(s, "create_sketch", plane="XY", name="Base")
        base(s)
        plano = llamar(s, "create_construction_plane", plane="XY", offset=alto)["plane"]["id"]
        llamar(s, "create_sketch", plane=plano, name="Tapa")
        tapa(s)
        refs = []
        for i, (plano_carril, (x0, y0), (x1, y1)) in enumerate(carriles):
            llamar(s, "create_sketch", plane=plano_carril, name=f"C{i}")
            curva = llamar(s, "draw_line", start_x=x0, start_y=y0, end_x=x1, end_y=y1)["entities"][0]["id"]
            refs.append({"sketch": f"C{i}", "curve": curva})
        llamar(s, "loft", sketches=["Base", "Tapa"], rails=refs)
        return _volumen(s)

    def circulo(s):
        return llamar(s, "draw_circle", radius=10)

    assert con_carriles(circulo, circulo, 60, [("XZ", (10, 0), (10, 60)), ("XZ", (-10, 0), (-10, 60))]) == pytest.approx(
        18849.56, rel=1e-5)
    lados = [(plano, (5 * sg, 0), (10 * sg, 10)) for plano in ("XZ", "YZ") for sg in (1, -1)]
    assert con_carriles(lambda s: llamar(s, "draw_rectangle", x1=-5, y1=-5, x2=5, y2=5),
                        lambda s: llamar(s, "draw_rectangle", x1=-10, y1=-10, x2=10, y2=10),
                        10, lados) == pytest.approx(10 / 3 * (100 + 400 + 200), rel=1e-6)


def test_cerrada_con_un_riel_en_lazo_da_un_toro_solido():
    """Solevación cerrada con un riel en lazo: sólido válido (antes lo rechazaba); con línea central sigue prohibido."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
    from OCP.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt
    from omnicad.nucleo import solidos_crear_solevacion as sv

    anillos = []
    for a in (0, 120, 240):
        c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
        anillos.append(BRepBuilderAPI_MakeEdge(gp_Circ(gp_Ax2(gp_Pnt(30 * c, 30 * s, 0), gp_Dir(-s, c, 0), gp_Dir(c, s, 0)), 5.0)).Edge())
    riel = BRepBuilderAPI_MakeEdge(gp_Circ(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1), gp_Dir(1, 0, 0)), 35.0)).Edge()
    f = sv.solevar(anillos, carriles=[riel], cerrada=True)
    assert geo.es_valida(f) and not geo.sin_volumen(f)
    assert geo.volumen(f) == pytest.approx(2 * math.pi ** 2 * 30 * 25, rel=0.08)       # toro R=30, r=5 (3 secciones: algo menos)
    with pytest.raises(geo.ErrorGeometria, match="línea central"):
        sv.solevar(anillos, linea_central=riel, cerrada=True)
