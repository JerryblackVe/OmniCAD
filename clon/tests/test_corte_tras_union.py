# -*- coding: utf-8 -*-
"""B-2497: un corte o una unión hechos después de una unión móvil siguen a la pieza que cortan."""
import json

import numpy as np
import pytest

from omnicad import api
from omnicad.api.sesion import Sesion
from omnicad.nucleo import geometria as geo
from omnicad.timeline.documento import Documento

FIJO = "fijo en el espacio"


def _ok(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], r
    return r


def _mecanismo():
    """«base» fija y «porta» (z 20..70) que desliza en Z."""
    s = Sesion()
    _ok(s, "create_box", length=20, width=20, height=10, name="base")
    _ok(s, "create_box", length=10, width=10, height=50, z=20, name="porta")
    _ok(s, "create_component", bodies=["base"], name="C1", grounded=True)
    _ok(s, "create_component", bodies=["porta"], name="C2")
    _ok(s, "create_as_built_joint", origin=[5, 5, 20], component2="C1", joint_type="slider", slide_axis="Z")
    return s


def _cortar(s, **mas):
    args = dict(length=30, width=30, height=10, z=65, operation="cut", target=["porta"])
    return _ok(s, "create_box", **{**args, **mas})


def _union(s):
    return next(o for o in s.doc.operaciones if o.TIPO == "union")


def _deslizar(s, mm):
    union = _union(s)
    nueva = union.copia()
    nueva.p["desliz"] = f"{mm} mm"
    s.doc.reemplazar(union.id, nueva)


def _porta(doc):
    return next(c for c in doc.estado_final.cuerpos.values() if c.nombre == "porta").forma


def _medida(s):
    return geo.volumen(_porta(s.doc))


def _medidas(s):
    salida = []
    for mm in (0, 15, -20):
        _deslizar(s, mm)
        salida.append(_medida(s))
    return salida


def _fijo(r):
    return any(FIJO in a for a in r["avisos"])


def _paso(s):
    return s.doc.operaciones[-1]


@pytest.mark.parametrize("operacion, volumen", [("cut", 4500), ("join", 5000 + 9000 - 500), ("intersect", 500)])
def test_sigue_a_la_pieza_sin_activarla(operacion, volumen):
    s = _mecanismo()
    assert not _fijo(_cortar(s, operation=operacion))
    assert _medidas(s) == pytest.approx([volumen] * 3)


def test_sigue_sin_target():
    s = _mecanismo()
    assert not _fijo(_ok(s, "create_box", length=30, width=30, height=10, z=65, operation="cut"))
    assert _medidas(s) == pytest.approx([4500] * 3)


def test_sigue_con_boceto_en_un_plano_fijo_y_con_la_union_ya_accionada():
    s = _mecanismo()
    _deslizar(s, 15)
    _ok(s, "sketch_from_spec", plane="XY", entities=[{"type": "circle", "center": [0, 0], "radius": 2}])
    assert not _fijo(_ok(s, "extrude", sketch=_paso(s).nombre, distance=60, operation="cut", target=["porta"]))
    v = _medida(s)
    assert v < 5000 and _medidas(s) == pytest.approx([v] * 3)


def test_sigue_aunque_este_activo_el_componente_fijo():
    s = _mecanismo()
    _ok(s, "activate_component", component="C1")
    assert not _fijo(_cortar(s))
    assert _medidas(s) == pytest.approx([4500] * 3)


def test_guardar_y_abrir():
    s = _mecanismo()
    _cortar(s)
    _deslizar(s, 15)
    doc = Documento.desde_dict(json.loads(json.dumps(s.doc.a_dict())))
    assert geo.volumen(_porta(doc)) == pytest.approx(4500)
    assert doc.a_dict()["operaciones"] == s.doc.a_dict()["operaciones"]


def test_un_archivo_de_antes_se_recalcula_igual():
    s = _mecanismo()
    _cortar(s)
    receta = s.doc.a_dict()
    for d in receta["operaciones"]:
        d.pop("seguir", None)                       # así los guardaba la versión anterior
    s.doc = Documento.desde_dict(json.loads(json.dumps(receta)))
    assert _medidas(s) == pytest.approx([4500, 3000, 5000])     # el corte queda donde estaba, como antes
    nueva = _paso(s).copia()                        # editarlo no le agrega el seguimiento
    nueva.p["alto"] = "10 mm"
    s.doc.reemplazar(nueva.id, nueva)
    assert "seguir" not in _paso(s).a_dict()


def test_sin_uniones_la_receta_no_cambia():
    s = Sesion()
    _ok(s, "create_box", length=20, width=20, height=10)
    _ok(s, "create_box", length=5, width=5, height=10, operation="cut")
    assert not any("seguir" in d for d in s.doc.a_dict()["operaciones"])


def test_editar_deshacer_suprimir_la_union_y_marcador():
    s = _mecanismo()
    _cortar(s)
    _deslizar(s, 15)
    nueva = _paso(s).copia()
    nueva.p["alto"] = "6 mm"                        # los mismos números que al crearlo: la caja va con la pieza
    s.doc.reemplazar(nueva.id, nueva)
    assert nueva.seguir["componente"] and _medidas(s) == pytest.approx([4500] * 3)
    s.doc.deshacer()
    s.doc.rehacer()
    assert _medida(s) == pytest.approx(4500)
    union = _union(s)
    s.doc.suprimir(union.id, True)
    assert _medida(s) == pytest.approx(4500)
    s.doc.suprimir(union.id, False)
    n = len(s.doc.operaciones)
    s.doc.mover_marcador(n - 1)
    assert _medida(s) == pytest.approx(5000)
    s.doc.mover_marcador(n)
    assert _medida(s) == pytest.approx(4500)
    s.doc.deshacer()
    s.doc.deshacer()
    s.doc.deshacer()
    assert _medida(s) <= 5000


def test_en_proceso_aparte():
    s = _mecanismo()
    from omnicad.timeline.operaciones import operacion_desde_dict
    r = _cortar(s)
    d = _paso(s).a_dict()
    s.doc.deshacer()
    d.pop("seguir")
    r = s.doc.agregar(operacion_desde_dict(d), aparte=True)
    assert r.estado == "ok", r.mensaje
    assert _medidas(s) == pytest.approx([4500] * 3)


def test_dos_componentes_que_se_mueven_distinto_avisa_y_no_sigue():
    s = _mecanismo()
    r = _cortar(s, target=["porta", "base"], z=5, height=30)
    assert _fijo(r)
    aviso = s.doc.resultados[-1]                    # la ventana lo ve en el timeline
    assert aviso.estado == "aviso" and FIJO in aviso.mensaje and "\n" not in aviso.mensaje
    assert "componente" not in _paso(s).seguir
    _deslizar(s, 3)
    assert FIJO in s.doc.resultados[-1].mensaje     # sigue avisando al recalcular


def test_sin_aviso_en_la_pieza_fija_ni_en_un_cuerpo_nuevo():
    s = _mecanismo()
    r = _ok(s, "create_box", length=5, width=5, height=5, z=5, operation="cut", target=["base"])
    r2 = _ok(s, "create_box", length=5, width=5, height=5, x=50)
    assert not _fijo(r) and not _fijo(r2)


def test_lo_que_nace_de_la_pieza_no_se_corre_dos_veces():
    s = _mecanismo()
    r = _ok(s, "create_box", length=4, width=4, height=3, z=-3, plane=">Z", body="porta", operation="cut",
            target=["porta"])
    r2 = _ok(s, "create_hole", face=">Z", points=[[0, 0]], diameter=3, depth=5, body="porta")
    assert not _fijo(r) and not _fijo(r2)
    v = _medida(s)
    assert _medidas(s) == pytest.approx([v] * 3)


def test_activo_el_propio_componente_no_se_corre_dos_veces():
    s = _mecanismo()
    _ok(s, "activate_component", component="C2")
    assert not _fijo(_cortar(s))
    assert _medidas(s) == pytest.approx([4500] * 3)


def test_patron_del_corte_que_sigue():
    s = _mecanismo()
    _cortar(s, length=3, width=30, height=4, z=60, x=-3)
    paso = _paso(s).id
    r = _ok(s, "rectangular_pattern", features=[paso], x_count=2, x_spacing="6 mm")
    assert not _fijo(r)
    v = _medida(s)
    assert _medidas(s) == pytest.approx([v] * 3)


def test_al_editar_cambia_a_quien_sigue():
    s = _mecanismo()
    _cortar(s)
    _deslizar(s, 15)
    nueva = _paso(s).copia()                        # ahora también corta la pieza fija: ya no se puede seguir
    nueva.p.update(z="-10 mm", alto="55 mm", objetivo="", objetivos=[
        c.id for c in s.doc.estado_final.cuerpos.values() if c.nombre in ("base", "porta")])
    r = s.doc.reemplazar(nueva.id, nueva)
    assert r.estado == "aviso" and FIJO in r.mensaje and "componente" not in _paso(s).seguir
    s.doc.deshacer()
    assert _paso(s).seguir["componente"] and _medidas(s) == pytest.approx([4500] * 3)


def test_patron_de_un_corte_de_antes_avisa():
    s = _mecanismo()
    _cortar(s, length=3, width=30, height=4, z=60, x=-3)
    _paso(s).seguir = None                          # como si viniera de un archivo viejo
    r = _ok(s, "rectangular_pattern", features=[_paso(s).id], x_count=2, x_spacing="6 mm")
    assert _fijo(r)


def test_con_una_pieza_activada_a_proposito_no_avisa():
    s = _mecanismo()
    _ok(s, "activate_component", component="C2")
    assert not _fijo(_cortar(s, target=["porta", "base"], z=5, height=30))


def test_pasa_por_el_archivo(tmp_path):
    s = _mecanismo()
    _cortar(s)
    ruta = str(tmp_path / "a.omnicad")
    _ok(s, "save_document", path=ruta)
    otra = Sesion()
    _ok(otra, "open_document", path=ruta)
    assert _medidas(otra) == pytest.approx([4500] * 3)


# ------------------------------------------------------------ B-2504: las copias de un corte también van con la pieza
def _gira(s):
    nueva = _union(s).copia()
    nueva.p.update(tipo="revolucion")
    s.doc.reemplazar(nueva.id, nueva)


def _forma_en_la_pieza(s):
    """[volumen, centro de masa] de «porta» visto desde su componente: si no cambia al accionar, la pieza es la misma."""
    c = next(c for c in s.doc.estado_final.cuerpos.values() if c.nombre == "porta")
    m = np.linalg.inv(np.asarray(s.doc.estado_final.componentes[c.componente].get("matriz", np.identity(4)), float))
    return [geo.volumen(c.forma), *(m[:3, :3] @ np.asarray(geo.centro_masa(c.forma)) + m[:3, 3])]


def _formas_al_accionar(s, clave):
    salida = []
    for valor in ("0", "40", "-70"):
        union = _union(s)
        nueva = union.copia()
        nueva.p[clave] = f"{valor} {'deg' if clave == 'giro' else 'mm'}"
        s.doc.reemplazar(union.id, nueva)
        salida.append(_forma_en_la_pieza(s))
    return salida


def _matriz_de_porta(s):
    e = s.doc.estado_final
    comp = next(c for c in e.cuerpos.values() if c.nombre == "porta").componente
    return np.asarray(e.componentes.get(comp, {}).get("matriz", np.identity(4))).ravel().tolist()


def _rigida(s, clave):
    medidas = _formas_al_accionar(s, clave)
    for m in medidas[1:]:
        assert m == pytest.approx(medidas[0], abs=1e-6)
    assert _matriz_de_porta(s) != pytest.approx(np.identity(4).ravel().tolist())
    return medidas[0]


def _muesca(s):
    _cortar(s, length=2, width=2, height=4, z=66, x=3, y=1)
    return _paso(s).id


PATRONES = [("circular_pattern", {"count": 2, "axis": "z"}), ("mirror", {"plane": "YZ"}),
            ("rectangular_pattern", {"x_count": 2, "x_spacing": "-6 mm"})]


@pytest.mark.parametrize("gira", [False, True])
@pytest.mark.parametrize("patron, args", PATRONES)
def test_las_copias_van_con_la_pieza(patron, args, gira):
    s = _mecanismo()
    if gira:
        _gira(s)
    paso = _muesca(s)
    antes = _medida(s)
    assert not _fijo(_ok(s, patron, features=[paso], **args))
    assert _medida(s) < antes - 1                                   # la copia cortó
    assert _rigida(s, "giro" if gira else "desliz")[0] == pytest.approx(_medida(s))
    doc = Documento.desde_dict(json.loads(json.dumps(s.doc.a_dict())))
    assert geo.volumen(_porta(doc)) == pytest.approx(_medida(s))


@pytest.mark.parametrize("patron, args", PATRONES)
def test_copias_de_un_agujero_de_una_cara_que_gira(patron, args):
    s = _mecanismo()
    _gira(s)
    cara = _ok(s, "find_faces", body="porta", selector=">Z")["result"]["faces"][0]["id"]
    _ok(s, "create_hole", face=cara, body="porta", points=[[3, 1]], diameter=2, depth=4)
    antes = _medida(s)
    assert antes < 5000
    assert not _fijo(_ok(s, patron, features=[_paso(s).id], **args))
    assert _medida(s) < antes - 1
    _rigida(s, "giro")


def test_copias_alrededor_de_una_arista_de_la_pieza_que_gira():
    s = _mecanismo()
    _gira(s)
    paso = _muesca(s)
    arista = _ok(s, "find_edges", body="porta", selector="|Z")["result"]["edges"][0]["id"]
    assert not _fijo(_ok(s, "circular_pattern", features=[paso], count=2, axis=arista, body="porta", total_angle=30,
                         distribution="spacing"))
    _rigida(s, "giro")


def test_copias_de_un_corte_anterior_a_la_union_avisan():
    s = Sesion()
    _ok(s, "create_box", length=20, width=20, height=10, name="base")
    _ok(s, "create_box", length=10, width=10, height=50, z=20, name="porta")
    paso = _muesca(s)
    _ok(s, "create_component", bodies=["base"], name="C1", grounded=True)
    _ok(s, "create_component", bodies=["porta"], name="C2")
    _ok(s, "create_as_built_joint", origin=[5, 5, 20], component2="C1", joint_type="slider", slide_axis="Z")
    assert _fijo(_ok(s, "circular_pattern", features=[paso], count=2, axis="z"))


# ------------------------------------------------------------ B-2506: cortar una pieza quieta «hasta» una que se mueve
@pytest.mark.parametrize("clave", ["hasta", "hasta2"])
def test_cortar_una_pieza_fija_hasta_una_cara_que_se_mueve_avisa(clave):
    s = _mecanismo()
    _ok(s, "sketch_from_spec", plane="XY", entities=[{"type": "rectangle", "corner1": [6, 6], "corner2": [9, 9]}])
    cara = _ok(s, "find_faces", body="porta", selector="<Z")["result"]["faces"][0]["id"]
    args = dict(extent="to_object", to=cara) if clave == "hasta" else dict(
        distance=2, direction="two_sides", side2_extent="to_object", side2_to=cara)
    assert _fijo(_ok(s, "extrude", sketch=_paso(s).nombre, operation="cut", target=["base"], **args))


def test_cortar_una_pieza_fija_hasta_su_propia_cara_no_avisa():
    s = _mecanismo()
    _ok(s, "sketch_from_spec", plane="XY", entities=[{"type": "rectangle", "corner1": [6, 6], "corner2": [9, 9]}])
    cara = _ok(s, "find_faces", body="base", selector=">Z")["result"]["faces"][0]["id"]
    assert not _fijo(_ok(s, "extrude", sketch=_paso(s).nombre, extent="to_object", to=cara, operation="cut",
                         target=["base"]))


# ------------------------------------------------------------ B-2501 a B-2503: lo que no pasa por `aplicar_resultado`
def _volumenes(s):
    """Volumen de cada cuerpo, en tres posiciones de la unión."""
    salida = []
    for mm in (0, 15, -20):
        _deslizar(s, mm)
        salida.append({c.nombre: round(geo.volumen(c.forma), 3) for c in s.doc.estado_final.cuerpos.values()})
    return salida


def _herramienta(s, **mas):
    """Un cuerpo quieto en la raíz que se mete 5 mm en la punta de «porta» (y sobresale)."""
    _ok(s, "create_box", length=30, width=30, height=10, z=65, name="molde", **mas)


@pytest.mark.parametrize("operacion, mantener, volumen", [("cut", False, 4500), ("cut", True, 4500),
                                                          ("join", False, 13500), ("intersect", False, 500)])
def test_combinar_con_un_cuerpo_quieto_sigue_a_la_pieza(operacion, mantener, volumen):
    s = _mecanismo()
    _herramienta(s)
    assert not _fijo(_ok(s, "boolean_operation", target="porta", tools=["molde"], operation=operacion, keep_tools=mantener))
    medidas = _volumenes(s)
    assert [m["porta"] for m in medidas] == pytest.approx([volumen] * 3)
    if mantener:
        caja = geo.caja_envolvente(next(c.forma for c in s.doc.estado_final.cuerpos.values() if c.nombre == "molde"))
        assert caja[0][2] == pytest.approx(65) and [m["molde"] for m in medidas] == pytest.approx([9000] * 3)


def test_combinar_que_duplicaria_el_cuerpo_quieto_avisa():
    s = _mecanismo()
    _herramienta(s)
    assert _fijo(_ok(s, "boolean_operation", target="porta", tools=["molde"], operation="join", keep_tools=True))
    assert "componente" not in _paso(s).seguir


def test_combinar_una_pieza_fija_con_una_herramienta_que_se_mueve_avisa():
    s = _mecanismo()
    _ok(s, "create_box", length=10, width=10, height=20, z=5, name="molde", operation="new_body")
    _ok(s, "create_component", bodies=["molde"], name="C3")
    _ok(s, "create_as_built_joint", origin=[5, 5, 5], component2="C1", joint_type="slider", slide_axis="Z")
    assert _fijo(_ok(s, "boolean_operation", target="base", tools=["molde"], operation="cut"))


def test_combinar_con_la_herramienta_de_otra_pieza_movil_avisa():
    s = _mecanismo()
    _herramienta(s)
    _ok(s, "create_component", bodies=["molde"], name="C3")
    _ok(s, "create_as_built_joint", origin=[15, 15, 75], component2="C1", joint_type="slider", slide_axis="X")
    assert _fijo(_ok(s, "boolean_operation", target="porta", tools=["molde"], operation="cut"))


def test_editar_y_suprimir_la_union_con_combinar_que_sigue():
    s = _mecanismo()
    _herramienta(s)
    _ok(s, "boolean_operation", target="porta", tools=["molde"], operation="cut")
    _deslizar(s, 15)
    nueva = _paso(s).copia()
    nueva.p["mantener"] = True
    s.doc.reemplazar(nueva.id, nueva)
    assert [m["porta"] for m in _volumenes(s)] == pytest.approx([4500] * 3)
    s.doc.suprimir(_union(s).id, True)
    assert _medida(s) == pytest.approx(4500)


def test_combinar_de_antes_se_recalcula_igual():
    s = _mecanismo()
    _herramienta(s)
    _ok(s, "boolean_operation", target="porta", tools=["molde"], operation="cut")
    receta = s.doc.a_dict()
    for d in receta["operaciones"]:
        d.pop("seguir", None)
    s.doc = Documento.desde_dict(json.loads(json.dumps(receta)))
    assert [m["porta"] for m in _volumenes(s)] == pytest.approx([4500, 3000, 5000])


@pytest.mark.parametrize("operacion, volumen", [("cut", 4550), ("join", None)])
def test_extruir_hasta_una_cara_de_la_pieza_sigue(operacion, volumen):
    s = _mecanismo()
    _ok(s, "sketch_from_spec", plane="XY", entities=[{"type": "rectangle", "corner1": [0, 0], "corner2": [3, 3]}])
    cara = _ok(s, "find_faces", body="porta", selector=">Z")["result"]["faces"][0]["id"]
    assert not _fijo(_ok(s, "extrude", sketch=_paso(s).nombre, extent="to_object", to=cara, operation=operacion,
                         target=["porta"]))
    v = [m["porta"] for m in _volumenes(s)]
    assert v == pytest.approx([volumen or v[0]] * 3) and v[0] != pytest.approx(5000)


def test_cortar_todo_sigue_hacia_los_dos_lados():
    s = _mecanismo()
    _ok(s, "sketch_from_spec", plane="XY", entities=[{"type": "rectangle", "corner1": [0, 0], "corner2": [3, 3]}])
    _ok(s, "extrude", sketch=_paso(s).nombre, extent="all", operation="cut", target=["porta"])
    v = [m["porta"] for m in _volumenes(s)]
    assert v == pytest.approx([v[0]] * 3) and v[0] < 5000


def _plano(s, z=45):
    _ok(s, "create_construction_plane", plane="XY", offset=f"{z} mm", name="corte")
    return _paso(s).id


def test_dividir_con_un_plano_fijo_sigue():
    s = _mecanismo()
    plano = _plano(s)
    assert not _fijo(_ok(s, "split_body", body="porta", tool=plano))
    medidas = _volumenes(s)
    assert medidas == [medidas[0]] * 3 and sorted(medidas[0].values()) == pytest.approx([2500, 2500, 4000])
    piezas = [c for c in s.doc.estado_final.cuerpos.values() if c.nombre != "base"]
    assert len({c.componente for c in piezas}) == 1     # las dos partes viajan juntas


def test_dividir_de_antes_se_recalcula_igual():
    s = _mecanismo()
    _ok(s, "split_body", body="porta", tool=_plano(s))
    receta = s.doc.a_dict()
    for d in receta["operaciones"]:
        d.pop("seguir", None)
    s.doc = Documento.desde_dict(json.loads(json.dumps(receta)))
    assert [m["porta"] for m in _volumenes(s)] == pytest.approx([2500, 1000, 4500])


def test_dividir_con_un_cuerpo_de_otra_pieza_movil_avisa():
    s = _mecanismo()
    _herramienta(s)
    _ok(s, "create_component", bodies=["molde"], name="C3")
    _ok(s, "create_as_built_joint", origin=[15, 15, 75], component2="C1", joint_type="slider", slide_axis="X")
    assert _fijo(_ok(s, "split_body", body="porta", tool="molde"))


# ------------------------------------------------------------ B-2607: el boceto en una cara gira y se corre con la pieza
def _union_de(s, tipo, **mas):
    nueva = _union(s).copia()
    nueva.p.update(tipo=tipo, **mas)
    s.doc.reemplazar(nueva.id, nueva)


def _muesca_en_boceto(s, selector=">Z"):
    cara = _ok(s, "find_faces", body="porta", selector=selector)["result"]["faces"][0]["id"]
    _ok(s, "sketch_from_spec", plane=cara, body="porta",
        entities=[{"type": "circle", "center": [3, 1] if selector == ">Z" else [1, 60], "radius": 1}])
    hoja = _paso(s)
    assert not _fijo(_ok(s, "extrude", sketch=hoja.nombre, distance=4, operation="cut", target=["porta"]))
    assert _medida(s) < 4999
    return _paso(s).id


# (tipo, parámetros de la unión, movimientos)
MOVIDAS = [("revolucion", {}, ["giro"]), ("deslizante", {"eje_desliz": "X"}, ["desliz"]),
           ("deslizante", {"eje_desliz": "Z"}, ["desliz"]), ("cilindrica", {}, ["giro", "desliz"]),
           ("revolucion", {"eje_giro": "X"}, ["giro"])]


def _accionada(s, claves, valor):
    union = _union(s)
    nueva = union.copia()
    for c in claves:
        nueva.p[c] = f"{valor} {'deg' if c == 'giro' else 'mm'}"
    s.doc.reemplazar(union.id, nueva)


def _rigida_en(s, claves, valores=(0, 40, -70)):
    medidas = []
    for v in valores:
        _accionada(s, claves, v)
        medidas.append(_forma_en_la_pieza(s))
    assert _matriz_de_porta(s) != pytest.approx(np.identity(4).ravel().tolist())
    for m in medidas[1:]:
        assert m == pytest.approx(medidas[0], abs=1e-6)
    return medidas[0]


@pytest.mark.parametrize("tipo, mas, claves", MOVIDAS)
@pytest.mark.parametrize("patron, args", [(None, None), *PATRONES])
def test_boceto_en_una_cara_de_la_pieza_movida(tipo, mas, claves, patron, args):
    s = _mecanismo()
    _union_de(s, tipo, **mas)
    corte = _muesca_en_boceto(s)
    if patron:
        assert not _fijo(_ok(s, patron, features=[corte], **args))
    v = _rigida_en(s, claves)
    assert v[0] == pytest.approx(_medida(s))
    doc = Documento.desde_dict(json.loads(json.dumps(s.doc.a_dict())))
    assert geo.volumen(_porta(doc)) == pytest.approx(v[0])


def test_boceto_creado_con_la_union_accionada_y_editado():
    s = _mecanismo()
    _union_de(s, "cilindrica")
    _accionada(s, ["giro", "desliz"], 25)
    _muesca_en_boceto(s)
    v = _rigida_en(s, ["giro", "desliz"], (25, 0, -40))
    hoja = next(o for o in s.doc.operaciones if o.TIPO == "boceto")
    pose = hoja.seguir["pose"]
    s.doc.reemplazar(hoja.id, hoja.copia())             # editarlo no le cambia de dónde sigue
    assert next(o for o in s.doc.operaciones if o.id == hoja.id).seguir["pose"] == pose
    assert _rigida_en(s, ["giro", "desliz"]) == pytest.approx(v, abs=1e-6)


def test_un_boceto_de_antes_se_recalcula_igual():
    s = _mecanismo()
    _union_de(s, "revolucion")
    _muesca_en_boceto(s)
    receta = s.doc.a_dict()
    for d in receta["operaciones"]:
        d.pop("seguir", None)
    s.doc = Documento.desde_dict(json.loads(json.dumps(receta)))
    _accionada(s, ["giro"], -70)
    assert _medida(s) == pytest.approx(5000)            # como antes: el corte se sale de la pieza
    hoja = next(o for o in s.doc.operaciones if o.TIPO == "boceto")
    s.doc.reemplazar(hoja.id, hoja.copia())
    assert next(o for o in s.doc.operaciones if o.id == hoja.id).seguir is None


@pytest.mark.parametrize("operacion", ["cut", "join"])
def test_un_hasta_guardado_con_otra_extension_no_avisa(operacion):
    s = _mecanismo()
    _ok(s, "sketch_from_spec", plane="XY", entities=[{"type": "rectangle", "corner1": [6, 6], "corner2": [9, 9]}])
    cara = _ok(s, "find_faces", body="porta", selector="<Z")["result"]["faces"][0]["id"]
    _ok(s, "extrude", sketch=_paso(s).nombre, extent="to_object", to=cara, operation=operacion, target=["base"])
    nueva = _paso(s).copia()                            # como el diálogo: pasa a distancia y la cara queda guardada
    nueva.p.update(extension="distancia", distancia="2 mm")
    assert s.doc.reemplazar(nueva.id, nueva).estado == "ok"


def test_cortar_una_pieza_fija_con_un_boceto_de_la_que_se_mueve_avisa():
    s = _mecanismo()
    cara = _ok(s, "find_faces", body="porta", selector="<Z")["result"]["faces"][0]["id"]
    _ok(s, "sketch_from_spec", plane=cara, body="porta",
        entities=[{"type": "circle", "center": [7, -7], "radius": 1}])
    assert _fijo(_ok(s, "extrude", sketch=_paso(s).nombre, distance=30, direction="symmetric", operation="cut", target=["base"]))


def test_boceto_en_una_cara_curva_de_la_pieza_que_gira():
    s = Sesion()
    _ok(s, "create_box", length=20, width=20, height=10, name="base")
    _ok(s, "create_box", length=10, width=10, height=50, z=20, name="porta")
    _ok(s, "fillet", radius=3, edges="|Z", body="porta")
    _ok(s, "create_component", bodies=["base"], name="C1", grounded=True)
    _ok(s, "create_component", bodies=["porta"], name="C2")
    _ok(s, "create_as_built_joint", origin=[2, 5, 20], component2="C1", joint_type="cylindrical")
    cara = next(f["id"] for f in _ok(s, "find_faces", body="porta")["result"]["faces"]
                if f["type"] == "cylinder" and f["center"][0] > 0 and f["center"][1] > 0)
    antes = _medida(s)
    _ok(s, "create_sketch", plane=cara, body="porta", face_point=[3.91, 3.91, 45])
    _ok(s, "draw_circle", radius=1, center_x=0, center_y=0)
    _ok(s, "extrude", sketch=next(o for o in s.doc.operaciones if o.TIPO == "boceto").nombre, distance=2,
        operation="cut", target=["porta"])
    assert _medida(s) < antes - 1
    _rigida_en(s, ["giro", "desliz"])


def test_un_boceto_que_cambia_de_cara_sigue_desde_donde_esta_la_pieza():
    s = _mecanismo()
    _union_de(s, "revolucion")
    for selector in (">Z", "<Z"):
        cara = _ok(s, "find_faces", body="porta", selector=selector)["result"]["faces"][0]["id"]
        _ok(s, "create_sketch", plane=cara, body="porta")
    arriba, abajo = [o for o in s.doc.operaciones if o.TIPO == "boceto"]
    _accionada(s, ["giro"], 30)
    arriba = next(o for o in s.doc.operaciones if o.id == arriba.id)
    nueva = arriba.copia()
    nueva.p.update(cara=abajo.p["cara"], marco=abajo.p["marco"])
    s.doc.reemplazar(arriba.id, nueva)
    assert nueva.seguir["componente"] and nueva.seguir["pose"] != abajo.seguir["pose"]


# ------------------------------------------------------------ B-2609: el boceto en un plano sacado de la pieza movida
def _plano_de(s, tipo):
    """Un plano de construcción sacado de «porta»: desfasado 2 mm adentro de su tapa, o en ángulo por una arista
    vertical. La tapa y la arista se eligen por la Z de la pieza, esté como esté."""
    eje = _matriz_de_porta_np(s)[:3, 2]
    if tipo == "desfase":
        caras = _ok(s, "find_faces", body="porta")["result"]["faces"]
        tapa = max(caras, key=lambda f: float(np.dot(f["normal"], eje)))["id"]
        _ok(s, "create_construction_plane", plane=tapa, body="porta", offset="-2 mm")
    else:
        aristas = _ok(s, "find_edges", body="porta")["result"]["edges"]
        arista = next(a["id"] for a in aristas if abs(a["length"] - 50) < 1e-6)
        _ok(s, "create_construction_plane", type="angle", references=[arista], body="porta", angle="45 deg")
    return _paso(s).id


def _muesca_en_plano(s, plano):
    """Boceto en `plano` con un círculo donde está «porta», y el corte simétrico."""
    marco = s.doc.estado_final.planos[plano]
    u, v = marco.a_uv(_punto_de_porta(s))
    _ok(s, "sketch_from_spec", plane=plano, entities=[{"type": "circle", "center": [float(u), float(v)], "radius": 1}])
    assert not _fijo(_ok(s, "extrude", sketch=_paso(s).nombre, distance=4, direction="symmetric", operation="cut",
                         target=["porta"]))
    assert _medida(s) < 4999


def _punto_de_porta(s):
    """Un punto cerca de una esquina de «porta», a media altura, donde esté ahora."""
    return (_matriz_de_porta_np(s) @ [1, 1, 45, 1])[:3]


def _matriz_de_porta_np(s):
    return np.reshape(_matriz_de_porta(s), (4, 4))


@pytest.mark.parametrize("tipo, mas, claves", MOVIDAS)
@pytest.mark.parametrize("plano", ["desfase", "angulo"])
@pytest.mark.parametrize("accionada", [0, 25])
def test_boceto_en_un_plano_sacado_de_la_pieza_movida(plano, tipo, mas, claves, accionada):
    s = _mecanismo()
    _union_de(s, tipo, **mas)
    if accionada:
        _accionada(s, claves, accionada)
    _muesca_en_plano(s, _plano_de(s, plano))
    v = _rigida_en(s, claves, (accionada, 40, -70))
    doc = Documento.desde_dict(json.loads(json.dumps(s.doc.a_dict())))
    assert geo.volumen(_porta(doc)) == pytest.approx(v[0])


def test_un_plano_de_antes_se_recalcula_igual():
    s = _mecanismo()
    _union_de(s, "revolucion")
    plano = _plano_de(s, "desfase")
    _muesca_en_plano(s, plano)
    receta = s.doc.a_dict()
    for d in receta["operaciones"]:
        d.pop("seguir", None)
    s.doc = Documento.desde_dict(json.loads(json.dumps(receta)))
    _accionada(s, ["giro"], -70)
    assert _medida(s) == pytest.approx(5000)            # como antes: el corte se sale de la pieza
    nueva = next(o for o in s.doc.operaciones if o.id == plano).copia()
    nueva.p["distancia"] = "-1 mm"                      # editar la medida no le agrega el seguimiento
    s.doc.reemplazar(plano, nueva)
    assert next(o for o in s.doc.operaciones if o.id == plano).seguir is None


def test_plano_del_plano_de_la_pieza_y_corte_de_la_fija():
    s = _mecanismo()
    _union_de(s, "revolucion")
    primero = _plano_de(s, "desfase")
    _ok(s, "create_construction_plane", plane=primero, offset="-3 mm")
    _muesca_en_plano(s, _paso(s).id)
    _rigida_en(s, ["giro"])
    boceto = next(o for o in s.doc.operaciones if o.TIPO == "boceto")
    assert _fijo(_ok(s, "extrude", sketch=boceto.nombre, distance=200, direction="symmetric", operation="cut",
                     target=["base"]))


# ------------------------------------------------------------ B-2612: el plano puesto antes de la unión va con su pieza
def _sin_union(plano):
    """Las dos piezas y el plano, todavía sin componentes ni unión."""
    s = Sesion()
    _ok(s, "create_box", length=20, width=20, height=10, name="base")
    _ok(s, "create_box", length=10, width=10, height=50, z=20, name="porta")
    return s, _plano_de(s, plano)


def _unir(s, tipo, mas):
    _ok(s, "create_component", bodies=["base"], name="C1", grounded=True)
    _ok(s, "create_component", bodies=["porta"], name="C2")
    _ok(s, "create_as_built_joint", origin=[5, 5, 20], component2="C1", joint_type="slider", slide_axis="Z")
    _union_de(s, tipo, **mas)


def _plano_en_la_pieza(s, pid):
    m = np.linalg.inv(_matriz_de_porta_np(s))
    p = s.doc.estado_final.planos[pid]
    return [*(m[:3, :3] @ p.origen + m[:3, 3]), *(m[:3, :3] @ p.normal), *(m[:3, :3] @ p.u)]


@pytest.mark.parametrize("tipo, mas, claves", MOVIDAS)
@pytest.mark.parametrize("plano", ["desfase", "angulo"])
@pytest.mark.parametrize("accionada", [0, 25])
def test_plano_puesto_antes_de_la_union(plano, tipo, mas, claves, accionada):
    s, pid = _sin_union(plano)
    _unir(s, tipo, mas)
    if accionada:
        _accionada(s, claves, accionada)
    antes = _plano_en_la_pieza(s, pid)
    _muesca_en_plano(s, pid)
    v = _rigida_en(s, claves, (accionada, 40, -70))
    assert _plano_en_la_pieza(s, pid) == pytest.approx(antes, abs=1e-6)
    doc = Documento.desde_dict(json.loads(json.dumps(s.doc.a_dict())))
    assert geo.volumen(_porta(doc)) == pytest.approx(v[0])


def test_plano_de_un_plano_puesto_antes_de_la_union_y_suprimirla():
    s, primero = _sin_union("desfase")
    _ok(s, "create_construction_plane", plane=primero, offset="-3 mm")
    segundo = _paso(s).id
    z = s.doc.estado_final.planos[segundo].origen[2]
    _unir(s, "revolucion", {})
    _muesca_en_plano(s, segundo)
    _rigida_en(s, ["giro"])
    s.doc.suprimir(_union(s).id, True)
    assert s.doc.estado_final.planos[segundo].origen[2] == pytest.approx(z)
    assert _medida(s) < 4999


def test_un_plano_de_antes_puesto_antes_de_la_union_queda_donde_estaba_y_avisa():
    s, pid = _sin_union("desfase")
    receta = s.doc.a_dict()
    for d in receta["operaciones"]:
        d.pop("con_pieza", None)                    # así lo guardaba la versión anterior
    s.doc = Documento.desde_dict(json.loads(json.dumps(receta)))
    quieto = [*s.doc.estado_final.planos[pid].origen]
    _unir(s, "revolucion", {})
    _accionada(s, ["giro"], -70)
    assert [*s.doc.estado_final.planos[pid].origen] == pytest.approx(quieto)
    assert _fijo(_ok(s, "sketch_from_spec", plane=pid, entities=[{"type": "circle", "center": [0, 0], "radius": 1}]))
    nueva = next(o for o in s.doc.operaciones if o.id == pid).copia()
    nueva.p["distancia"] = "-1 mm"                  # editar la medida no lo hace seguir
    s.doc.reemplazar(pid, nueva)
    assert "con_pieza" not in next(o for o in s.doc.operaciones if o.id == pid).a_dict()


# ------------------------------------------------------------ B-2609: los demás tipos de plano
def _otro_plano(s, tipo):
    def cara(selector):
        return _ok(s, "find_faces", body="porta", selector=selector)["result"]["faces"][0]["id"]

    def aristas():      # las cuatro verticales, en orden
        todas = _ok(s, "find_edges", body="porta", selector="|Z")["result"]["edges"]
        return [a["id"] for a in todas]

    esquinas = [[5, 5, 20], [-5, 5, 70], [-5, -5, 20]]
    if tipo == "tangente":
        _ok(s, "create_cylinder", radius=3, height=10, z=70, operation="join", target=["porta"])
        args = dict(type="tangent", references=[next(
            f["id"] for f in _ok(s, "find_faces", body="porta")["result"]["faces"] if f["type"] == "cylinder")])
    elif tipo == "medio":
        args = dict(type="middle", references=[cara(">X"), cara("<X")])
    elif tipo == "tres_puntos":
        args = dict(type="three_points", references=esquinas)
    elif tipo == "perpendicular":
        args = dict(type="perpendicular", references=[cara(">X")], location=[5, 1, 55])
    else:
        args = dict(type="path", references=[aristas()[0]], position=0.4)
    _ok(s, "create_construction_plane", body="porta", **args)
    return _paso(s).id


@pytest.mark.parametrize("tipo", ["tangente", "medio", "tres_puntos", "perpendicular", "ruta"])
@pytest.mark.parametrize("antes_de_la_union", [False, True])
def test_los_demas_planos_van_con_la_pieza(tipo, antes_de_la_union):
    s = Sesion()
    _ok(s, "create_box", length=20, width=20, height=10, name="base")
    _ok(s, "create_box", length=10, width=10, height=50, z=20, name="porta")
    pid = _otro_plano(s, tipo) if antes_de_la_union else None
    _unir(s, "cilindrica", {})
    pid = pid or _otro_plano(s, tipo)
    antes = _plano_en_la_pieza(s, pid)
    for valor in (40, -70):
        _accionada(s, ["giro", "desliz"], valor)
        assert _matriz_de_porta(s) != pytest.approx(np.identity(4).ravel().tolist())
        assert _plano_en_la_pieza(s, pid) == pytest.approx(antes, abs=1e-6)


def test_plano_medio_entre_la_pieza_que_se_mueve_y_la_fija_avisa():
    s = _mecanismo()
    arriba = _ok(s, "find_faces", body="porta", selector=">Z")["result"]["faces"][0]["id"]
    abajo = _ok(s, "find_faces", body="base", selector="<Z")["result"]["faces"][0]["id"]
    r = _ok(s, "create_construction_plane", type="middle", references=[arriba, abajo])
    assert any("se mueven distinto" in a for a in r["avisos"])


def test_un_plano_que_cambia_de_cara_vuelve_a_decidir_a_quien_sigue():
    s = _mecanismo()
    plano = _plano_de(s, "desfase")
    assert next(o for o in s.doc.operaciones if o.id == plano).seguir["componente"]
    _ok(s, "create_construction_plane", plane=">Z", body="base", offset="1 mm")
    nueva = next(o for o in s.doc.operaciones if o.id == plano).copia()
    nueva.p["refs"] = _paso(s).p["refs"]
    s.doc.reemplazar(plano, nueva)
    assert next(o for o in s.doc.operaciones if o.id == plano).seguir == {}


def test_plano_puesto_antes_por_el_archivo_en_proceso_aparte_y_cortando_la_fija(tmp_path):
    from omnicad.timeline.operaciones import operacion_desde_dict
    s, pid = _sin_union("desfase")
    _unir(s, "revolucion", {})
    _muesca_en_plano(s, pid)
    v = _medida(s)
    boceto = next(o for o in s.doc.operaciones if o.TIPO == "boceto")
    assert _fijo(_ok(s, "extrude", sketch=boceto.nombre, distance=200, direction="symmetric", operation="cut",
                     target=["base"]))
    s.doc.deshacer()
    d = s.doc.operaciones[-1].a_dict()                  # el corte de «porta», otra vez pero en el proceso aparte
    s.doc.deshacer()
    assert s.doc.agregar(operacion_desde_dict(d), aparte=True).estado == "ok"
    _accionada(s, ["giro"], 55)
    assert _medida(s) == pytest.approx(v)
    ruta = str(tmp_path / "a.omnicad")
    _ok(s, "save_document", path=ruta)
    otra = Sesion()
    _ok(otra, "open_document", path=ruta)
    _accionada(otra, ["giro"], -70)
    assert _medida(otra) == pytest.approx(v)
