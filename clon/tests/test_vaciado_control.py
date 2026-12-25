"""El Vaciado nunca contesta ok con una pieza mala (B-2036, B-2037)."""
import math

import pytest
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
from OCP.gp import gp_Pnt
from OCP.GeomAbs import GeomAbs_Cylinder
from OCP.TopAbs import TopAbs_EDGE, TopAbs_SHELL
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS
from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import revision
from omnicad.nucleo import solidos_modificar as sm
from omnicad.timeline.ops_modificar import OpVaciado


def _ok(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], r
    return r["result"]


def _boceto(s, z, entidad, i):
    plano = "XY"
    if z:
        plano = f"P{i}"
        _ok(s, "create_construction_plane", plane="XY", offset=z, name=plano)
    _ok(s, "sketch_from_spec", plane=plano, name=f"S{i}", entities=entidad if isinstance(entidad, list) else [entidad])
    return f"S{i}"


def _cascaras(forma):
    return len(list(geo._explorar(forma, TopAbs_SHELL)))


def _o_hueco_o_intacto(s, nombre, antes):
    r = api.llamar(s, "shell", {"body": nombre, "faces": [], "thickness": 1})
    forma = s.cuerpo(nombre).forma
    if r["ok"]:
        assert _cascaras(forma) == 2 and geo.volumen_exacto(forma) < antes * 0.9
    else:
        assert "\n" not in r["mensaje"] and geo.volumen_exacto(forma) == pytest.approx(antes, rel=1e-9)
    assert geo.es_valida(forma)


def test_b2036_cerrado_suave_que_cortaba_nada_no_miente():
    """El desfase afilado sale bien y el corte devuelve la pieza maciza."""
    s = api.Sesion()
    _ok(s, "create_cylinder", radius=10, height=20)
    b = _boceto(s, 50, {"type": "circle", "center": [0, 0], "radius": 5}, 1)
    lado = _ok(s, "find_faces", body="Cuerpo1", selector="not (>Z or <Z)")["faces"][0]["id"]
    _ok(s, "loft", sections=[">Z", {"sketch": b, "profile": 0}], operation="join", body="Cuerpo1",
        start_condition={"type": "smooth", "face": lado, "weight": 3})
    _o_hueco_o_intacto(s, "Cuerpo1", geo.volumen_exacto(s.cuerpo("Cuerpo1").forma))


@pytest.mark.parametrize("escala_final", [1.0, 0.4])
def test_b2036_cerrado_sobre_elipses_que_giran_no_miente(escala_final):
    """Con un desfase de volumen casi nulo el corte no quitaba nada y contestaba ok: ahora hueco de verdad o error
    con la pieza como estaba."""
    s = api.Sesion()
    bocetos = []
    for i in range(7):
        e = 1 + (escala_final - 1) * i / 6
        bocetos.append(_boceto(s, 10 * i, {"type": "ellipse", "center": [0, 0], "major_radius": 10 * e,
                                           "minor_radius": 6 * e, "angle": 30 * i}, i + 1))
    _ok(s, "loft", sketches=bocetos, ruled=escala_final == 1.0)
    cuerpo = next(iter(s.doc.estado_final.cuerpos.values()))
    _o_hueco_o_intacto(s, cuerpo.nombre, geo.volumen_exacto(cuerpo.forma))


@pytest.mark.parametrize("espesor", [1.0, 0.8])
def test_b2037_el_resultado_del_proceso_aparte_vuelve_valido(espesor):
    """L que gira 180° con dos tapas: válido adentro e inválido al volver por el BREP de texto."""
    s = api.Sesion()
    puntos = [(-8, -8), (8, -8), (8, -3), (-3, -3), (-3, 8), (-8, 8)]
    bocetos = []
    for i in range(7):
        c, n = math.cos(math.radians(30 * i)), math.sin(math.radians(30 * i))
        q = [[round(x * c - y * n, 9), round(x * n + y * c, 9)] for x, y in puntos]
        lineas = [{"type": "line", "start": q[k], "end": q[(k + 1) % 6]} for k in range(6)]
        bocetos.append(_boceto(s, 10 * i, lineas, i + 1))
    _ok(s, "loft", sketches=bocetos)
    nombre = next(iter(s.doc.estado_final.cuerpos.values())).nombre
    antes = geo.volumen_exacto(s.cuerpo(nombre).forma)
    r = api.llamar(s, "shell", {"body": nombre, "faces": ">Z or <Z", "thickness": espesor})
    forma = s.cuerpo(nombre).forma
    informe = _ok(s, "check_geometry")
    assert informe["all_valid"] and informe["bodies"][0]["self_intersections"] == 0, informe     # ruido de tolerancias
    assert r["ok"] and 0 < geo.volumen_exacto(forma) < antes, r


def test_cuerpo_de_dos_solidos_con_uno_solo_hueco_no_pasa():
    s = api.Sesion()
    for x in (0, 40):
        _ok(s, "create_box", length=10, width=10, height=10, x=x)
    a, b = (c.forma for c in s.doc.estado_final.cuerpos.values())
    original = geo.compuesto([a, b])
    medio = geo.compuesto([sm.vaciado(a, [], espesor_interior=1), b])
    assert not sm._ahuecado(original, medio, 0, True)
    assert sm._ahuecado(original, geo.compuesto([sm.vaciado(f, [], espesor_interior=1) for f in (a, b)]), 0, True)


@pytest.mark.parametrize("peso,espesor", [(3, 1), (3, 0.5), (5, 1)])
def test_vaciado_cerrado_no_parte_la_pieza_en_dos(peso, espesor):
    """Cilindro con una Solevación «Suave» de peso alto encima: el desfase afilado dejaba 2 sólidos unidos por una arista
    y contestaba ok. Sale por el redondeado, en un solo sólido."""
    s = api.Sesion()
    _ok(s, "create_cylinder", radius=10, height=20)
    b = _boceto(s, 50, {"type": "circle", "center": [0, 0], "radius": 5}, 1)
    lado = _ok(s, "find_faces", body="Cuerpo1", selector="not (>Z or <Z)")["faces"][0]["id"]
    _ok(s, "loft", sections=[">Z", {"sketch": b, "profile": 0}], operation="join", body="Cuerpo1",
        start_condition={"type": "smooth", "face": lado, "weight": peso})
    antes = geo.volumen_exacto(s.cuerpo("Cuerpo1").forma)
    _ok(s, "shell", body="Cuerpo1", faces=[], thickness=espesor)
    forma = s.cuerpo("Cuerpo1").forma
    assert geo.es_valida(forma) and len(geo.solidos(forma)) == 1 and _cascaras(forma) == 2
    assert 0 < geo.volumen_exacto(forma) < antes * 0.5


@pytest.mark.parametrize("espesor,direccion", [(0.5, "inside"), (1, "inside"), (0.5, "both")])
def test_b2085_vaciado_sin_la_cara_de_abajo_de_una_suave_de_peso_alto(espesor, direccion):
    """El kernel dejaba un vértice con tolerancia mayor que la pared: autointersección, y hacia ambos lados 2 sólidos."""
    s = api.Sesion()
    _ok(s, "create_cylinder", radius=10, height=20)
    b = _boceto(s, 50, {"type": "circle", "center": [0, 0], "radius": 5}, 1)
    lado = _ok(s, "find_faces", body="Cuerpo1", selector="not (>Z or <Z)")["faces"][0]["id"]
    _ok(s, "loft", sections=[">Z", {"sketch": b, "profile": 0}], operation="join", body="Cuerpo1",
        start_condition={"type": "smooth", "face": lado, "weight": 3})
    _ok(s, "shell", body="Cuerpo1", faces="<Z", thickness=espesor, direction=direccion)
    cuerpo = _ok(s, "check_geometry")["bodies"][0]
    assert cuerpo["solids"] == 1 and not cuerpo["issues"], cuerpo


def test_un_cruce_real_se_sigue_informando():
    """El descarte de cruces por ruido de tolerancias no tapa dos cajas encimadas."""
    cajas = geo.compuesto([geo.caja(10, 10, 10), geo.caja(10, 10, 10, origen=(5, 5, 5))])
    assert revision.revisar(cajas)["autointersecciones"] > 0


@pytest.mark.parametrize("salida,ruido", [((0, [], True), True), ((0, [], False), False), ((None, [], False), False),
                                          ((2, [], True), False)])
def test_b2037_un_analisis_cortado_no_descarta_cruces(monkeypatch, salida, ruido):
    monkeypatch.setattr(revision, "_autointersecciones_seguras", lambda *a, **k: salida)
    assert revision._cruce_solo_por_tolerancia(geo.caja(10, 10, 10), 5.0) is ruido


@pytest.mark.parametrize("paso,espesor", [(30, 2), (15, 1)])
def test_b2115_un_vaciado_que_dejaria_bordes_abiertos_es_error_y_lo_guardado_abre_con_aviso(paso, espesor):
    """L que gira 180° sin las dos tapas: contestaba ok con la pieza abierta."""
    s = api.Sesion()
    puntos = [(-8, -8), (8, -8), (8, -3), (-3, -3), (-3, 8), (-8, 8)]
    bocetos = []
    for i in range(180 // paso + 1):
        c, n = math.cos(math.radians(paso * i)), math.sin(math.radians(paso * i))
        q = [[round(x * c - y * n, 9), round(x * n + y * c, 9)] for x, y in puntos]
        lineas = [{"type": "line", "start": q[k], "end": q[(k + 1) % 6]} for k in range(6)]
        bocetos.append(_boceto(s, paso / 3 * i, lineas, i + 1))
    _ok(s, "loft", sketches=bocetos)
    nombre = next(iter(s.doc.estado_final.cuerpos.values())).nombre
    antes = geo.volumen_exacto(s.cuerpo(nombre).forma)
    r = api.llamar(s, "shell", {"body": nombre, "faces": ">Z or <Z", "thickness": espesor})
    forma = s.cuerpo(nombre).forma
    if r["ok"]:
        assert not revision._topologia(forma)["libres"]
    else:       # el kernel a veces lo rechaza antes, también con 1 renglón
        assert "\n" not in r["mensaje"] and geo.volumen_exacto(forma) == pytest.approx(antes, rel=1e-9), r


def test_b2115_una_pieza_abierta_es_error_y_lo_guardado_solo_avisa():
    entera = geo.caja(10, 10, 10)
    abierta = geo.compuesto(geo.caras(entera)[:5])
    avisos = []
    with pytest.raises(geo.ErrorGeometria, match="abierta"):
        sm._control_bordes(entera, abierta, True, avisos)
    sm._control_bordes(entera, entera, True, avisos)
    assert not avisos
    sm._control_bordes(entera, abierta, False, avisos)
    assert avisos == ["El vaciado dejó la pieza abierta: revisala."]
    assert OpVaciado.migrar_receta({"params": {}})["params"]["version_vaciado"] == 1
    assert OpVaciado("v").p["version_vaciado"] == 4


@pytest.mark.parametrize("version,es_error", [(1, False), (2, True), (3, True)])
def test_b2115_el_paso_guardado_pide_solo_aviso(monkeypatch, version, es_error):
    s = api.Sesion()
    _ok(s, "create_box", length=10, width=10, height=10)
    _ok(s, "shell", body="Cuerpo1", faces=">Z", thickness=1)
    pedido = {}
    monkeypatch.setattr(sm, "vaciado", lambda forma, caras, **k: pedido.update(k) or forma)
    s.doc.operaciones[-1].p["version_vaciado"] = version
    _ok(s, "recompute_all")
    assert pedido["abierta_es_error"] is es_error
    assert pedido["rapido"] is (version >= 3)       # B-1982: solo los pasos nuevos van directo a la pared liviana


@pytest.mark.parametrize("direccion", ["interior", "exterior"])
def test_b2175_una_pieza_ya_hueca_lo_dice(direccion):
    caja = geo.booleano(BRepPrimAPI_MakeBox(60, 40, 30).Shape(),
                        BRepPrimAPI_MakeBox(gp_Pnt(25, 15, 10), 10, 10, 10).Shape(), "cortar")
    tapa = max(geo.caras(caja), key=lambda c: geo.caja_envolvente(c)[0][2])
    for quitar in ([tapa], []):
        with pytest.raises(geo.ErrorGeometria, match="ya está hueca"):
            sm.vaciado(caja, quitar, espesor_interior=2, espesor_exterior=2, direccion=direccion)


def test_b2172_caja_redondeada_sin_un_empalme():
    caja = BRepPrimAPI_MakeBox(40, 30, 20).Shape()
    redondeo = BRepFilletAPI_MakeFillet(caja)
    exp = TopExp_Explorer(caja, TopAbs_EDGE)
    while exp.More():
        redondeo.Add(3, TopoDS.Edge(exp.Current()))
        exp.Next()
    forma = redondeo.Shape()
    cara = max((c for c in geo.caras(forma) if BRepAdaptor_Surface(c).GetType() == GeomAbs_Cylinder), key=geo.area)
    hueca = sm.vaciado(forma, [cara], espesor_interior=1, tangente=False)
    assert geo.volumen_exacto(hueca) == pytest.approx(4333.04, abs=0.01)      # lo que da Fusion
