# -*- coding: utf-8 -*-
import json
import math

import pytest

from omnicad import api
from omnicad.nucleo import fuentes


@pytest.fixture
def s():
    return api.Sesion()


def ok(r):
    assert r["ok"], r
    return r["result"]


def llamar(sesion, nombre, **args):
    return ok(api.llamar(sesion, nombre, args))


def foto(sesion):
    doc = sesion.doc
    return (json.dumps(doc.a_dict(), sort_keys=True), [(r.estado, r.mensaje) for r in doc.resultados],
            len(doc._deshacer), len(doc._rehacer), doc.modificado)


def cuerpos(sesion):
    return {c["id"]: c for c in llamar(sesion, "get_scene_info")["bodies"]}


def volumen(sesion, cuerpo=None):
    c = cuerpos(sesion)
    return (c[cuerpo] if cuerpo else next(iter(c.values())))["volume"]


def caja(sesion, cuerpo):
    bb = cuerpos(sesion)[cuerpo]["bounding_box"]
    return bb["min"], bb["max"]


def test_herramientas_del_grupo_solido():
    assert sorted(h["nombre"] for h in api.catalogo("solido")) == sorted([     # el orden depende de qué módulo se importó antes
        "extrude", "revolve", "sweep", "loft", "create_box", "create_cylinder", "create_sphere", "create_torus",
        "boolean_operation", "mirror", "realize_copies", "rectangular_pattern", "circular_pattern", "point_pattern",
        "path_pattern", "multi_transform", "drop_to_plane", "move_body",
        "fillet", "chamfer", "shell", "remove_fillets", "offset_faces", "offset_edges", "create_hole", "create_thread",
        "draft",                                                                                # herramientas_modificar.py
        "insert_fastener", "insert_canvas", "create_base_feature", "split_face", "split_body", "silhouette_split",
        "replace_face", "remove_bodies", "delete_faces",                                      # herramientas_solido_extra / dividir
        "gear_info", "create_gear", "create_gear_pair", "create_rack", "create_sprocket", "create_shaft",  # engranajes
        "create_clearance_test",                                                              # herramientas_calibracion
        "create_coil", "create_pipe", "create_rib", "create_web", "create_emboss", "create_boss", "create_lip_groove",
        "create_boundary_fill", "create_bounding_solid", "create_fluid_volume", "thicken", "align_bodies", "scale_body",
        "create_surface_extrude", "create_surface_revolve", "create_surface_sweep", "create_surface_loft",
        "offset_surface", "fillet_surface", "create_patch", "create_ruled_surface", "edit_face", "extend_surface", "trim_surface",
        "untrim_surface", "stitch_surfaces", "unstitch_surfaces", "reverse_surface_normal",
        "create_surface_box", "create_surface_cylinder", "create_surface_sphere", "create_surface_torus",
        "create_surface_coil", "create_surface_pipe", "inspect_stitch",
        "move_faces", "create_geometric_pattern", "assign_plastic_rule", "create_volumetric_lattice", "create_voronoi", "create_organic_voronoi",
        "create_lattice_infill",
        "distribute_bodies", "suggest_move_axes",   # P-438, P-437
        "rebuild_features",                    # SOL-15, SOL-20, SOL-21
        "create_snap_fit", "create_rest", "remove_features", "replace_with_primitive",
        "calibrate_canvas", "edit_canvas"])   # solido_extra / modificar; lienzo de referencia (P-179)
    assert all(h["modifica"] for h in api.catalogo("solido") if h["nombre"] not in ("gear_info", "inspect_stitch", "suggest_move_axes"))    # solo calculan


# ---------------------------------------------------------------- el soporte en L, solo con la API
# Dos placas de 80 × 40 × 8 mm en L (la base en XY y la pared parada sobre su borde y = 0..8), con dos
# agujeros pasantes de Ø8 en la base. Se solapan en un cubo de 80 × 8 × 8.
SOPORTE_EN_L = [
    ("create_sketch", {"plane": "XY", "name": "Base"}),
    ("draw_rectangle", {"x1": 0, "y1": 0, "x2": 80, "y2": 40}),
    ("extrude", {"sketch": "Base", "profile": 0, "distance": 8}),
    ("create_sketch", {"plane": "XZ", "name": "Pared"}),
    ("draw_rectangle", {"x1": 0, "y1": 0, "x2": 80, "y2": 40}),
    ("extrude", {"sketch": "Pared", "profile": 0, "distance": 8, "operation": "join", "reverse": True}),
    ("create_sketch", {"plane": "XY", "name": "Agujeros"}),
    ("draw_circle", {"radius": 4, "center_x": 15, "center_y": 25}),
    ("draw_circle", {"radius": 4, "center_x": 65, "center_y": 25}),
    ("extrude", {"sketch": "Agujeros", "profile": "all", "distance": 8, "operation": "cut"}),
]
VOLUMEN_L = 2 * 80 * 40 * 8 - 80 * 8 * 8 - 2 * math.pi * 4 ** 2 * 8


def test_soporte_en_l_solo_con_la_api(s):
    for nombre, args in SOPORTE_EN_L:
        ok(api.llamar(s, nombre, args))
    info = llamar(s, "get_scene_info")
    assert len(info["bodies"]) == 1 and [b["profiles"] for b in info["sketches"]] == [1, 1, 2]
    cuerpo = info["bodies"][0]
    assert cuerpo["volume"] == pytest.approx(VOLUMEN_L, rel=1e-3)
    assert cuerpo["bounding_box"]["size"] == pytest.approx([80, 40, 40], abs=1e-3)
    pasos = llamar(s, "get_timeline", include_params=False)["steps"]       # 3 bocetos + 3 extrusiones
    assert [p["type"] for p in pasos] == ["boceto", "extrusion"] * 3 and {p["status"] for p in pasos} == {"ok"}


def test_soporte_en_l_parametrico_con_spec(s):
    llamar(s, "create_parameter", name="espesor", expression="8 mm")
    llamar(s, "create_parameter", name="diametro", expression="8 mm")
    llamar(s, "sketch_from_spec", name="Base", entities=[{"type": "rectangle", "corner1": [0, 0], "corner2": [80, 40]}])
    llamar(s, "extrude", sketch="Base", distance="espesor")
    llamar(s, "sketch_from_spec", plane="XZ", name="Pared", entities=[{"type": "rectangle", "corner1": [0, 0], "corner2": [80, 40]}])
    llamar(s, "extrude", sketch="Pared", distance="espesor", operation="join", reverse=True)
    llamar(s, "sketch_from_spec", name="Agujeros",
           entities=[{"type": "circle", "id": "a", "center": [15, 25], "radius": 4},
                     {"type": "circle", "id": "b", "center": [65, 25], "radius": 4}],
           dimensions=[{"type": "diameter", "entities": ["a"], "value": "diametro"},
                       {"type": "diameter", "entities": ["b"], "value": "diametro"}])
    llamar(s, "extrude", sketch="Agujeros", profile="all", distance="espesor", operation="cut")
    assert volumen(s) == pytest.approx(VOLUMEN_L, rel=1e-3)
    llamar(s, "set_parameter", name="diametro", expression="10 mm")
    # los perfiles se referencian por firma: la extrusión sigue su agujero cuando cambia la cota
    assert volumen(s) == pytest.approx(2 * 80 * 40 * 8 - 80 * 8 * 8 - 2 * math.pi * 25 * 8, rel=1e-3)


def test_un_parametro_en_distance_cambia_el_volumen(s):
    llamar(s, "create_parameter", name="espesor", expression="8 mm")
    llamar(s, "create_sketch")
    llamar(s, "draw_rectangle", x1=0, y1=0, x2=20, y2=10)
    r = llamar(s, "extrude", sketch="Boceto1", distance="espesor")
    assert r["bodies_created"][0]["volume"] == pytest.approx(1600, rel=1e-6)
    llamar(s, "extrude", sketch="Boceto1", distance="espesor * 2", operation="join")
    assert volumen(s) == pytest.approx(20 * 10 * 16, rel=1e-6)                 # el segundo solapa al primero
    assert llamar(s, "get_parameters")["parameters"][0]["used_by"] == ["Extrusión1", "Extrusión2"]
    res = llamar(s, "set_parameter", name="espesor", expression="15 mm")
    assert res["value"] == 15
    assert volumen(s) == pytest.approx(20 * 10 * 30, rel=1e-6)
    ok(api.llamar(s, "undo"))
    assert volumen(s) == pytest.approx(20 * 10 * 16, rel=1e-6)
    r = api.llamar(s, "set_parameter", {"name": "espesor", "expression": "0 mm"})
    assert r["ok"] is False and r["error_kind"] == "OPERATION_FAILED"
    assert volumen(s) == pytest.approx(20 * 10 * 16, rel=1e-6)                 # falló: no cambió nada


# ---------------------------------------------------------------- errores estructurados
def test_union_que_comparte_solo_una_cara_avisa(s):
    """B-38: join automático con tope coplanar al cuerpo vecino: se une compartiendo solo una cara
    (sin solape) y el paso lo avisa, no lo absorbe en silencio."""
    llamar(s, "create_box", length=10, width=10, height=10)
    llamar(s, "create_box", length=5, width=10, height=10, x=7.5, operation="join")   # toca solo la cara x=5
    pasos = llamar(s, "get_timeline", include_params=False)["steps"]
    union = pasos[-1]
    assert union["status"] == "warning" and "solo una cara" in union["message"]
    assert len(cuerpos(s)) == 1      # se unió (se avisa, no se excluye)


def test_extruir_desde_una_cara_no_avisa_la_cara_de_partida_y_deja_aparte_al_que_solo_se_apoya(s):
    """B-281: extruir (o revolver) una cara, o un boceto sobre ella, uniendo comparte esa cara con su cuerpo: no es un aviso.
    Un cuerpo ajeno que solo toca el costado de la herramienta ya no se une («Unir como Fusion», decisión de Gerardo
    4/12): queda aparte y sin aviso."""
    llamar(s, "create_box", length=20, width=10, height=10, anchor="corner")

    def arriba():
        return next(c["id"] for c in llamar(s, "find_faces", body="Cuerpo1")["faces"] if c["normal"] == [0.0, 0.0, 1.0])

    def ultimo_paso():
        return llamar(s, "get_timeline", include_params=False)["steps"][-1]

    llamar(s, "extrude", faces=[arriba()], distance=5, operation="join")
    assert ultimo_paso()["status"] != "warning"
    ok(api.llamar(s, "undo"))
    llamar(s, "create_sketch", name="S", plane=arriba())
    llamar(s, "draw_circle", sketch="S", center_x=10, center_y=5, radius=2)
    llamar(s, "extrude", sketch="S", distance=5, operation="join")
    assert ultimo_paso()["status"] != "warning"
    ok(api.llamar(s, "undo"))
    ok(api.llamar(s, "undo"))
    costado = next(c["id"] for c in llamar(s, "find_faces", body="Cuerpo1")["faces"] if c["normal"] == [1.0, 0.0, 0.0])
    eje = next(e["id"] for e in llamar(s, "find_edges", body="Cuerpo1")["edges"] if e["center"] == [20.0, 0.0, 5.0])
    llamar(s, "revolve", faces=[costado], axis=eje, angle="90 deg", operation="join", reverse=True)   # gira hacia afuera
    assert ultimo_paso()["status"] != "warning"
    ok(api.llamar(s, "undo"))
    llamar(s, "create_box", length=5, width=10, height=5, anchor="corner", x=20, z=10)   # pegada al costado
    llamar(s, "extrude", faces=[arriba()], distance=5, operation="join")
    assert ultimo_paso()["status"] != "warning"
    assert sorted(c["name"] for c in cuerpos(s).values()) == ["Cuerpo1", "Cuerpo2"]


def test_perfil_se_reenlaza_cuando_el_contorno_cambia(s):
    """Extrusión sobre media luna; al quedar la línea fuera, la firma del perfil cambia
    y la extrusión se re-vincula al disco entero con un aviso (regresión B-27)."""
    llamar(s, "create_sketch", name="B")
    llamar(s, "draw_circle", center_x=0, center_y=0, radius=10)
    llamar(s, "draw_line", start_x=0, start_y=-20, end_x=0, end_y=20)
    linea = next(e["id"] for e in llamar(s, "get_sketch")["entities"] if e["type"] == "line")
    perfiles = llamar(s, "get_sketch")["profiles"]
    assert len(perfiles) == 2
    derecha = next(i for i, p in enumerate(perfiles) if p["centroid"][0] > 0)
    llamar(s, "extrude", sketch="B", profile=derecha, distance=10)
    assert volumen(s) == pytest.approx(50 * math.pi * 10, rel=1e-3)
    llamar(s, "delete_sketch_entities", entities=[linea])
    # la firma guardada ({círculo, línea}) ya no existe: antes daba error, ahora re-vincula al disco
    assert volumen(s) == pytest.approx(100 * math.pi * 10, rel=1e-3)
    extrusion = next(p for p in llamar(s, "get_timeline", include_params=False)["steps"] if p["type"] == "extrusion")
    assert extrusion["status"] != "error" and "re-vinculó" in extrusion["message"]


def test_lineas_nuevas_que_parten_regiones_extruidas_no_cambian_el_volumen(s):
    """B-329: una línea nueva que parte dos regiones ya extruidas no les saca material, y sin aviso (como Fusion)."""
    llamar(s, "create_sketch", name="B")
    llamar(s, "draw_rectangle", x1=0, y1=0, x2=10, y2=10)
    llamar(s, "draw_rectangle", x1=10, y1=0, x2=20, y2=10)
    assert len(llamar(s, "get_sketch")["profiles"]) == 2
    llamar(s, "extrude", sketch="B", profile=[0, 1], distance=5)
    assert volumen(s) == pytest.approx(1000, rel=1e-6)
    llamar(s, "draw_line", start_x=-5, start_y=4, end_x=25, end_y=4, sketch="B")   # parte las dos y sale afuera
    assert len(llamar(s, "get_sketch", sketch="B")["profiles"]) == 4
    assert volumen(s) == pytest.approx(1000, rel=1e-6)
    extrusion = next(p for p in llamar(s, "get_timeline", include_params=False)["steps"] if p["type"] == "extrusion")
    assert extrusion["status"] == "ok", extrusion


def test_perfil_partido_que_ademas_cambia_de_contorno_sigue_avisando(s):
    """B-329, el otro lado: si se borra una curva del contorno, la región no vuelve entera y se avisa."""
    llamar(s, "create_sketch", name="B")
    llamar(s, "draw_circle", center_x=0, center_y=0, radius=10)
    llamar(s, "draw_line", start_x=0, start_y=-20, end_x=0, end_y=20)
    derecha = next(i for i, p in enumerate(llamar(s, "get_sketch")["profiles"]) if p["centroid"][0] > 0)
    llamar(s, "extrude", sketch="B", profile=derecha, distance=10)
    linea = next(e["id"] for e in llamar(s, "get_sketch", sketch="B")["entities"] if e["type"] == "line")
    llamar(s, "draw_line", start_x=-20, start_y=3, end_x=20, end_y=3, sketch="B")
    llamar(s, "delete_sketch_entities", entities=[linea], sketch="B")
    extrusion = next(p for p in llamar(s, "get_timeline", include_params=False)["steps"] if p["type"] == "extrusion")
    assert extrusion["status"] == "warning" and "re-vinculó" in extrusion["message"]


def test_el_corte_que_no_toca_avisa_en_el_timeline(s):
    """Si el perfil de corte queda en el aire (p. ej. un parámetro movió la pieza), el paso
    queda en warning con «no toca ningún cuerpo», no ok en silencio (B-09/B-30)."""
    llamar(s, "create_sketch", name="Base")
    llamar(s, "draw_rectangle", x1=0, y1=0, x2=10, y2=10)
    llamar(s, "extrude", sketch="Base", distance=10)
    llamar(s, "create_construction_plane", offset=30)
    llamar(s, "create_sketch", plane="Plano1", name="Techo")
    llamar(s, "draw_circle", center_x=5, center_y=5, radius=3)
    llamar(s, "extrude", sketch="Techo", distance=5, operation="cut")   # corta hacia arriba: no toca
    corte = [p for p in llamar(s, "get_timeline", include_params=False)["steps"] if p["type"] == "extrusion"]
    assert corte[-1]["status"] == "warning" and "no toca ningún cuerpo" in corte[-1]["message"]


def test_perfil_ambiguo_tras_el_cambio_sigue_dando_error(s):
    """Empate entre dos perfiles igual de parecidos: NO se adivina ninguno."""
    from omnicad.nucleo.perfiles import Perfil, buscar_por_firma_tolerante
    a = Perfil(None, 50.0, (-5.0, 0.0), frozenset({1, 2}))
    b = Perfil(None, 50.0, (5.0, 0.0), frozenset({1, 3}))
    assert buscar_por_firma_tolerante([a, b], [1, 2, 3, 4], [0.0, 0.0]) == (None, None)
    sin_candidatos = buscar_por_firma_tolerante([a, b], [7, 8], None)
    assert sin_candidatos == (None, None)
    unico, nota = buscar_por_firma_tolerante([a, b], [1, 2, 3], [-4.0, 0.0])
    assert unico is a and nota and "re-vinculó" in nota
    exacto, nota2 = buscar_por_firma_tolerante([a, b], [1, 2], (0, 0))
    assert exacto is a and nota2 is None    # exacta: sin nota


# ---------------------------------------------------------------- errores estructurados
def test_perfil_inexistente_es_un_error_estructurado(s):
    llamar(s, "create_sketch")
    llamar(s, "draw_rectangle", x1=0, y1=0, x2=10, y2=10)
    antes = foto(s)
    r = api.llamar(s, "extrude", {"sketch": "Boceto1", "profile": 5, "distance": 3})
    assert r["ok"] is False and r["error_kind"] == "PROFILE_NOT_FOUND"
    assert "5" in r["mensaje"] and "1 (índices 0 a 0)" in r["mensaje"]
    assert 1 <= len(r["pistas"]) <= 3 and any("get_sketch" in p or "largest" in p for p in r["pistas"])
    assert foto(s) == antes
    for perfil in ([0, 7], -1, "casi", []):
        assert api.llamar(s, "extrude", {"sketch": "Boceto1", "profile": perfil})["error_kind"] == "PROFILE_NOT_FOUND"
    assert foto(s) == antes


def test_errores_de_extrusion(s):
    assert api.llamar(s, "extrude", {"sketch": "nada"})["error_kind"] == "SKETCH_NOT_FOUND"
    llamar(s, "create_sketch")
    assert api.llamar(s, "extrude", {"sketch": "Boceto1"})["error_kind"] == "PROFILE_NOT_FOUND"       # vacío
    llamar(s, "draw_line", start_x=0, start_y=0, end_x=10, end_y=0)
    llamar(s, "draw_line", start_x=10, start_y=0, end_x=10, end_y=10)
    assert api.llamar(s, "extrude", {"sketch": "Boceto1"})["error_kind"] == "PROFILE_NOT_CLOSED"   # no se cierra
    llamar(s, "draw_rectangle", x1=0, y1=0, x2=5, y2=5)
    antes = foto(s)
    casos = [({"sketch": "Boceto1", "target": "Cuerpo9", "operation": "cut"}, "BODY_NOT_FOUND"),
             ({"sketch": "Boceto1", "operation": "cut"}, "NO_TARGET_BODY"),              # no hay qué cortar
             ({"sketch": "Boceto1", "distance": 0}, "OPERATION_FAILED"),
             ({"sketch": "Boceto1", "distance": "sin_param"}, "INVALID_EXPRESSION"),
             ({"sketch": "Boceto1", "operation": "pegar"}, "INVALID_ARGUMENTS"),
             ({"sketch": "Boceto1", "direction": "dos"}, "INVALID_ARGUMENTS")]
    for args, kind in casos:
        r = api.llamar(s, "extrude", args)
        assert r["error_kind"] == kind, (args, r)
        assert foto(s) == antes


# ---------------------------------------------------------------- extrusión: opciones
def _cuadrado(s, plano="XY", lado=10, **kw):
    llamar(s, "create_sketch", plane=plano, **kw)
    llamar(s, "draw_rectangle", x1=10, y1=5, x2=10 + lado, y2=5 + lado)


@pytest.mark.parametrize("plano, esperado", [
    ("XY", ([10, 5, 0], [20, 15, 3])),
    ("XZ", ([10, -3, 5], [20, 0, 15])),            # x→X, y→Z, la normal es −Y
    ("YZ", ([0, 10, 5], [3, 20, 15])),             # x→Y, y→Z, la normal es +X
])
def test_orientacion_de_las_coordenadas_en_cada_plano(s, plano, esperado):
    _cuadrado(s, plano)
    r = llamar(s, "extrude", sketch="Boceto1", distance=3)
    assert caja(s, r["bodies_created"][0]["id"]) == pytest.approx(esperado, abs=1e-6)


def test_direcciones_inversa_simetrica_y_dos_lados(s):
    _cuadrado(s)
    a = llamar(s, "extrude", sketch="Boceto1", distance=6, reverse=True)["bodies_created"][0]["id"]
    b = llamar(s, "extrude", sketch="Boceto1", distance=6, direction="symmetric")["bodies_created"][0]["id"]
    c = llamar(s, "extrude", sketch="Boceto1", distance=6, distance2=2, direction="two_sides")["bodies_created"][0]["id"]
    d = llamar(s, "extrude", sketch="Boceto1", distance=4, direction="two_sides")["bodies_created"][0]["id"]
    assert caja(s, a)[0][2] == -6 and caja(s, a)[1][2] == 0
    assert (caja(s, b)[0][2], caja(s, b)[1][2]) == (-3, 3)                      # distance = largo total
    assert (caja(s, c)[0][2], caja(s, c)[1][2]) == (-2, 6)
    assert (caja(s, d)[0][2], caja(s, d)[1][2]) == (-4, 4)
    assert volumen(s, c) == pytest.approx(100 * 8)


def test_conicidad(s):
    _cuadrado(s)
    for grados, signo in ((5, 1), (-5, -1)):                                   # positivo ensancha, negativo estrecha
        r = llamar(s, "extrude", sketch="Boceto1", distance=10, taper_angle=grados)["bodies_created"][0]
        lado = 10 + signo * 2 * 10 * math.tan(math.radians(5))
        assert r["volume"] == pytest.approx(10 / 3 * (100 + lado * lado + 10 * lado), rel=2e-3)


def test_seleccion_de_perfiles(s):
    llamar(s, "create_sketch")
    llamar(s, "draw_rectangle", x1=0, y1=0, x2=40, y2=20)
    llamar(s, "draw_circle", radius=5, center_x=10, center_y=10)
    llamar(s, "draw_circle", radius=3, center_x=30, center_y=10)
    perfiles = llamar(s, "get_sketch")["profiles"]
    assert len(perfiles) == 3                                                  # la placa con dos agujeros y los dos discos
    mayor = llamar(s, "extrude", sketch="Boceto1", profile="largest", distance=2)
    assert mayor["profiles_used"] == [max(perfiles, key=lambda p: p["area"])["index"]]
    assert mayor["bodies_created"][0]["volume"] == pytest.approx((800 - math.pi * 34) * 2, rel=1e-3)
    discos = [p["index"] for p in perfiles if p["area"] < 100]
    dos = llamar(s, "extrude", sketch="Boceto1", profile=discos, distance=2)
    assert sum(b["volume"] for b in dos["bodies_created"]) == pytest.approx(math.pi * 34 * 2, rel=1e-3)
    todo = llamar(s, "extrude", sketch="Boceto1", profile="all", distance=2)
    assert sum(b["volume"] for b in todo["bodies_created"]) == pytest.approx(800 * 2, rel=1e-3)
    assert llamar(s, "extrude", sketch="Boceto1", profile=discos[0], distance=1)["profiles_used"] == [discos[0]]


def test_extruir_todo_avisa_de_las_curvas_que_no_cierran_region(s):
    """H-52: un rectángulo cerrado y una línea suelta; profile="all" extruye el rectángulo y avisa de la línea."""
    llamar(s, "create_sketch")
    llamar(s, "draw_rectangle", x1=0, y1=0, x2=40, y2=20)
    suelta = llamar(s, "draw_line", start_x=60, start_y=0, end_x=80, end_y=0)
    r = api.llamar(s, "extrude", {"sketch": "Boceto1", "profile": "all", "distance": 2})
    assert r["ok"] and r["result"]["bodies_created"][0]["volume"] == pytest.approx(40 * 20 * 2, rel=1e-3)
    assert any("1 curva(s)" in a and "ignoraron" in a for a in r["avisos"]), (r["avisos"], suelta)
    llamar(s, "create_sketch")
    llamar(s, "draw_rectangle", x1=0, y1=0, x2=10, y2=10)
    assert not any("ignoraron" in a for a in api.llamar(s, "extrude", {"sketch": "Boceto2", "profile": "all", "distance": 1})["avisos"])


def _sin_aviso_de_curvas(s):
    r = api.llamar(s, "extrude", {"sketch": "Boceto1", "profile": "all", "distance": 2})
    assert r["ok"] and not any("ignoraron" in a for a in r["avisos"]), r


@pytest.mark.skipif(fuentes.buscar_fuente("Arial") is None, reason="No hay Arial instalada")
@pytest.mark.parametrize("opciones, rectangulo", [({}, False), ({}, True), ({"frame": True, "box_width": 30}, False)])
def test_extruir_todo_no_avisa_en_falso_con_texto(s, opciones, rectangulo):
    """H-52: el texto entra por sus letras, con rectángulo o sin él, y su marco es de construcción."""
    llamar(s, "create_sketch")
    if rectangulo:
        llamar(s, "draw_rectangle", x1=0, y1=0, x2=40, y2=20)
    llamar(s, "add_text", text="AB", x=5, y=5, height=8, **opciones)
    _sin_aviso_de_curvas(s)


def test_extruir_todo_no_avisa_en_falso_con_construccion(s):
    llamar(s, "create_sketch")
    llamar(s, "draw_rectangle", x1=0, y1=0, x2=40, y2=20)
    llamar(s, "draw_circle", radius=5, center_x=60, construction=True)
    llamar(s, "draw_line", start_x=0, start_y=30, end_x=40, end_y=30, construction=True)
    _sin_aviso_de_curvas(s)


def test_extruir_todo_con_solo_construccion_falla_sin_avisar(s):
    llamar(s, "create_sketch")
    llamar(s, "draw_circle", radius=5, construction=True)
    r = api.llamar(s, "extrude", {"sketch": "Boceto1", "profile": "all", "distance": 2})
    assert r["error_kind"] == "PROFILE_NOT_FOUND" and not any("ignoraron" in a for a in r.get("avisos", []))


def test_operaciones_y_target(s):
    llamar(s, "create_box", length=40, width=40, height=10, x=20, y=20)
    llamar(s, "create_box", length=10, width=10, height=10, x=100, y=20)
    llamar(s, "create_sketch")
    llamar(s, "draw_circle", radius=5, center_x=20, center_y=20)
    # cortar solo el segundo cuerpo (que no toca): no cambia nada y avisa
    r = api.llamar(s, "extrude", {"sketch": "Boceto1", "distance": 10, "operation": "cut", "target": "Cuerpo2"})
    assert r["ok"] and all(m["volume"] == m["previous_volume"] for m in r["result"]["bodies_modified"])
    assert any("no cambió el volumen" in a for a in r["avisos"])
    # sin target corta el que toca
    r = llamar(s, "extrude", sketch="Boceto1", distance=10, operation="cut")
    assert [b["id"] for b in r["bodies_modified"]] == ["op1.c1"]
    assert r["bodies_modified"][0]["volume"] == pytest.approx(16000 - math.pi * 25 * 10, rel=1e-6)
    r = api.llamar(s, "extrude", {"sketch": "Boceto1", "distance": 20, "operation": "intersect", "target": "Cuerpo1"})
    # T-22: intersecar sin nada en común falla y no toca el documento (igual que Combinar); no borra el cuerpo
    assert not r["ok"] and r["error_kind"] == "OPERATION_FAILED" and "vacío" in r["mensaje"]
    assert "op1.c1" in [b["id"] for b in llamar(s, "get_scene_info")["bodies"]]
    # target con new_body se ignora con aviso
    ok_ = api.llamar(s, "extrude", {"sketch": "Boceto1", "distance": 1, "target": "Cuerpo2"})
    assert ok_["ok"] and any("ignora" in a for a in ok_["avisos"])


def test_extrude_cut_flotante_va_hacia_el_material(s):
    """B-10: un cut desde un boceto flotante ENCIMA de la pieza extruye hacia la normal y no tocaba
    nada («sentido automático mal detectado»); ahora con reverse vacío va hacia el lado con material."""
    llamar(s, "create_box", length=20, width=20, height=20)
    llamar(s, "create_construction_plane", plane="XY", offset=30, name="Arriba")
    llamar(s, "sketch_from_spec", plane="Arriba", entities=[{"type": "rectangle", "center": [0, 0], "width": 10,
                                                             "height": 10}])
    r = llamar(s, "extrude", sketch="Boceto1", distance=60, operation="cut")
    assert r["bodies_modified"][0]["volume"] == pytest.approx(8000 - 100 * 20, rel=1e-6)   # atraviesa la caja
    # forzado al otro lado: no toca nada y avisa (comportamiento anterior, disponible con reverse)
    r = api.llamar(s, "extrude", {"sketch": "Boceto1", "distance": 60, "operation": "cut", "reverse": False})
    assert r["ok"] and any("no toca ningún cuerpo" in a for a in r["avisos"])
    # boceto por debajo de la caja: la normal (+Z) ya mira al material, no se invierte
    llamar(s, "create_construction_plane", plane="XY", offset=-20, name="Abajo")
    llamar(s, "sketch_from_spec", plane="Abajo", entities=[{"type": "circle", "center": [8, 0], "radius": 2}])
    r = llamar(s, "extrude", sketch="Boceto2", distance=60, operation="cut")
    assert r["bodies_modified"][0]["volume"] == pytest.approx(8000 - 100 * 20 - math.pi * 4 * 20, rel=1e-6)
    # join desde el boceto flotante NO se invierte (extrude hacia +Z, al aire: cuerpo nuevo aparte)
    r = llamar(s, "extrude", sketch="Boceto1", distance=60, operation="join")
    assert not r["bodies_modified"] and r["bodies_created"]


def test_corte_flotante_tangente_por_cada_lado(s):
    """B-107: un corte desde un boceto flotante cuyo círculo es TANGENTE a una cara lateral no quitaba nada:
    la primera booleana correcta quedaba marcada por su arista de tangencia (no manifold) y el reintento
    GlueShift devolvía el cuerpo intacto, que el control de volumen aceptaba. Cuatro cortes seguidos,
    alternando bocetos por arriba y por abajo, con volumen exacto y el cuerpo válido."""
    from omnicad.nucleo import geometria as geo
    llamar(s, "create_box", length=20, width=20, height=20)
    llamar(s, "create_construction_plane", plane="XY", offset=30, name="Arriba")
    llamar(s, "create_construction_plane", plane="XY", offset=-20, name="Abajo")
    llamar(s, "sketch_from_spec", plane="Arriba", entities=[{"type": "rectangle", "center": [0, 0], "width": 10,
                                                             "height": 10}])
    llamar(s, "extrude", sketch="Boceto1", distance=60, operation="cut")
    esperado = 8000 - 100 * 20
    for i, (cx, cy) in enumerate(((8, 0), (-8, 0), (0, 8), (0, -8))):    # tangente por los cuatro lados
        llamar(s, "sketch_from_spec", plane="Arriba" if i % 2 == 0 else "Abajo",
               entities=[{"type": "circle", "center": [cx, cy], "radius": 2}])
        r = llamar(s, "extrude", sketch=f"Boceto{i + 2}", distance=60, operation="cut")
        esperado -= math.pi * 4 * 20
        assert r["bodies_modified"][0]["volume"] == pytest.approx(esperado, rel=1e-3), (cx, cy)
    informe = llamar(s, "check_geometry", self_intersection=False)
    assert informe["bodies"][0]["valid"] and not informe["bodies"][0]["free_edges"], informe
    assert geo.es_valida(s.cuerpo(r["bodies_modified"][0]["id"]).forma)


# ---------------------------------------------------------------- revolución, barrido y solevación
def test_revolucion(s):
    llamar(s, "create_sketch", plane="XZ")
    llamar(s, "draw_rectangle", x1=80, y1=0, x2=86, y2=12)
    aro = llamar(s, "revolve", sketch="Boceto1", profile=0, axis="sketch_y")["bodies_created"][0]
    assert aro["volume"] == pytest.approx(math.pi * (86 ** 2 - 80 ** 2) * 12, rel=1e-6)
    mitad = llamar(s, "revolve", sketch="Boceto1", profile=0, axis="z", angle=180)["bodies_created"][0]
    assert mitad["volume"] == pytest.approx(aro["volume"] / 2, rel=1e-6)
    sim = llamar(s, "revolve", sketch="Boceto1", profile=0, axis="Z", angle="90 deg", direction="symmetric")
    assert sim["bodies_created"][0]["volume"] == pytest.approx(aro["volume"] / 4, rel=1e-6)
    dos = llamar(s, "revolve", sketch="Boceto1", profile=0, axis="z", angle=90, angle2=45, direction="two_sides")
    assert dos["bodies_created"][0]["volume"] == pytest.approx(aro["volume"] * 135 / 360, rel=1e-6)
    # B-210: con «Dos lados» el lado lo elige la dirección, no el signo: cada ángulo vale por su magnitud,
    # como en la revolución de superficie y en la Extrusión. Antes el lado 2 volvía sobre el lado 1 y se perdía.
    for ng in ({"angle": 90, "angle2": -45}, {"angle": -90, "angle2": 45}, {"angle": -90, "angle2": -45}):
        r = llamar(s, "revolve", sketch="Boceto1", profile=0, axis="z", direction="two_sides", **ng)
        assert r["bodies_created"][0]["volume"] == pytest.approx(aro["volume"] * 135 / 360, rel=1e-6), ng
    linea = llamar(s, "draw_line", start_x=0, start_y=0, end_x=0, end_y=20, construction=True)["entities"][0]["id"]
    eje = llamar(s, "revolve", sketch="Boceto1", profile=0, axis=linea)
    assert eje["bodies_created"][0]["volume"] == pytest.approx(aro["volume"], rel=1e-6)
    llamar(s, "create_parameter", name="giro", expression="90 deg")
    r = llamar(s, "revolve", sketch="Boceto1", profile=0, axis="z", angle="giro")
    assert r["bodies_created"][0]["volume"] == pytest.approx(aro["volume"] / 4, rel=1e-6)
    llamar(s, "set_parameter", name="giro", expression="180 deg")
    assert cuerpos(s)[r["bodies_created"][0]["id"]]["volume"] == pytest.approx(aro["volume"] / 2, rel=1e-6)
    for axis in ("w", 99, "5x"):
        assert api.llamar(s, "revolve", {"sketch": "Boceto1", "profile": 0, "axis": axis})["error_kind"] == "INVALID_AXIS"
    assert api.llamar(s, "revolve", {"sketch": "Boceto1", "profile": 0, "axis": "1"})["error_kind"] == "INVALID_AXIS"   # un punto


def test_barrido_y_solevacion(s):
    llamar(s, "sketch_from_spec", name="Perfil", entities=[{"type": "circle", "center": [0, 0], "radius": 3}])
    llamar(s, "sketch_from_spec", plane="XZ", name="Ruta", entities=[{"type": "line", "start": [0, 0], "end": [0, 30]}])
    r = llamar(s, "sweep", sketch="Perfil", profile=0, path_sketch="Ruta")
    assert r["bodies_created"][0]["volume"] == pytest.approx(math.pi * 9 * 30, rel=1e-4)
    assert api.llamar(s, "sweep", {"sketch": "Perfil", "profile": 0, "path_sketch": "Ruta", "path_curves": [99]})["error_kind"] \
        == "ENTITY_NOT_FOUND"
    llamar(s, "create_construction_plane", plane="XY", offset=20, name="Alto")
    llamar(s, "sketch_from_spec", name="Base", entities=[{"type": "rectangle", "center": [0, 0], "width": 10, "height": 10}])
    llamar(s, "sketch_from_spec", plane="Alto", name="Tope", entities=[{"type": "rectangle", "center": [0, 0], "width": 4, "height": 4}])
    tronco = llamar(s, "loft", sketches=["Base", "Tope"])["bodies_created"][0]
    assert tronco["volume"] == pytest.approx(20 / 3 * (100 + 16 + math.sqrt(1600)), rel=1e-4)
    assert api.llamar(s, "loft", {"sketches": ["Base"]})["error_kind"] == "INVALID_ARGUMENTS"
    assert api.llamar(s, "loft", {"sketches": ["Base", "Tope"], "profiles": [0]})["error_kind"] == "INVALID_ARGUMENTS"
    assert api.llamar(s, "loft", {"sketches": ["Base", "Nada"]})["error_kind"] == "SKETCH_NOT_FOUND"


# ---------------------------------------------------------------- primitivas
@pytest.mark.parametrize("anclaje, minimo, maximo", [
    ({}, [90, 45, 7], [110, 55, 12]),
    ({"anchor": "center"}, [90, 45, 7], [110, 55, 12]),
    ({"anchor": "corner"}, [100, 50, 7], [120, 60, 12]),
])
def test_caja_con_anclaje(s, anclaje, minimo, maximo):
    r = llamar(s, "create_box", length=20, width=10, height=5, x=100, y=50, z=7, **anclaje)
    cuerpo = r["bodies_created"][0]
    assert caja(s, cuerpo["id"]) == pytest.approx((minimo, maximo), abs=1e-6)
    assert cuerpo["volume"] == pytest.approx(1000)
    assert s.paso(r["feature"]["id"]).p["caja_centrada"] is (anclaje.get("anchor", "center") == "center")


def test_chaflan_demasiado_grande_indica_distancia_maxima(s):
    llamar(s, "create_box", length=100, width=20, height=8)
    antes = foto(s)
    r = api.llamar(s, "chamfer", {"edges": "|Z", "distance": 30})
    assert not r["ok"] and r["error_kind"] == "OPERATION_FAILED", r
    assert "Achicala" in r["mensaje"] and "menor que" not in r["mensaje"], r   # B-454: como Fusion, sin un número
    assert foto(s) == antes


def test_b454_chaflan_sin_tope_inventado(s):
    """B-454: el texto pedía «menos que 25,92» (la mitad de la arista vecina) donde 51 entra. El camino de Gerardo:
    Boceto1 (rectángulo) → Extruir 62,2 → Extruir la cara lateral 69,93 con Unir. El único número es el tope del asa."""
    llamar(s, "create_sketch", plane="YZ")
    llamar(s, "draw_rectangle", origin_x=0, origin_y=0, width=92.18, height=51.84)
    llamar(s, "extrude", sketch="Boceto1", distance=62.2)
    llamar(s, "extrude", faces=">X", distance=69.93, operation="join")
    r = api.llamar(s, "chamfer", {"edges": ">Z and >Y", "distance": 52})
    assert not r["ok"] and "menor que" not in r["mensaje"], r
    assert llamar(s, "chamfer", edges=">Z and >Y", distance=51)["edges_used"] == 1


def test_b454_empalme_en_arista_tangente_lo_dice(s):
    """B-454 (repro de E11): caja 100×60×40 → Empalme r20 en la arista de arriba de 100 mm → Chaflán d10 en la vecina
    → Empalme r1 en las 4 diagonales del chaflán. Las 2 que unen el chaflán recto con el del tramo curvo son lisas (0°):
    el kernel no las redondea y el mensaje decía «no pertenecen al cuerpo». Las otras 2 entran."""
    llamar(s, "create_box", length=100, width=60, height=40, anchor="corner")
    def arista(centro, largo):
        aristas = llamar(s, "find_edges")["edges"]
        return next(e["id"] for e in aristas
                    if abs(e["length"] - largo) < 0.01 and all(abs(a - b) < 0.01 for a, b in zip(e["center"], centro, strict=True)))
    llamar(s, "fillet", edges=arista((50, 0, 40), 100), radius=20)
    llamar(s, "chamfer", edges=arista((0, 40, 40), 40), distance=10)
    diagonal = 10 * 2 ** 0.5
    for centro, lisa in (((5, 5, 20), True), ((5, 20, 35), True), ((5, 5, 0), False), ((5, 60, 35), False)):
        r = api.llamar(s, "fillet", {"edges": arista(centro, diagonal), "radius": 1})
        if lisa:
            assert not r["ok"] and "tangente" in r["mensaje"] and "no pertenecen" not in r["mensaje"], r
        else:
            assert r["ok"], r
            llamar(s, "undo")


def test_primitivas_y_su_posicion(s):
    llamar(s, "create_parameter", name="largo", expression="20 mm")
    caja_ = llamar(s, "create_box", length="largo", width=10, height=5, x=100, y=50, z=7)["bodies_created"][0]
    assert caja_["volume"] == pytest.approx(1000) and caja(s, caja_["id"]) == pytest.approx(([90, 45, 7], [110, 55, 12]))
    cil = llamar(s, "create_cylinder", radius=2, height=10, x=1, y=2, z=3)["bodies_created"][0]
    assert cil["volume"] == pytest.approx(math.pi * 40) and caja(s, cil["id"]) == pytest.approx(([-1, 0, 3], [3, 4, 13]))
    esf = llamar(s, "create_sphere", radius=3, x=-10, y=0, z=0)["bodies_created"][0]
    assert esf["volume"] == pytest.approx(4 / 3 * math.pi * 27)
    tor = llamar(s, "create_torus", major_radius=12, minor_radius=3, x=0, y=0, z=40)["bodies_created"][0]
    assert tor["volume"] == pytest.approx(2 * math.pi ** 2 * 12 * 9) and caja(s, tor["id"])[0][2] == pytest.approx(37)
    llamar(s, "set_parameter", name="largo", expression="40 mm")
    assert volumen(s, caja_["id"]) == pytest.approx(2000) and caja(s, caja_["id"])[0][0] == pytest.approx(80)
    assert [b["name"] for b in llamar(s, "get_scene_info")["bodies"]] == ["Cuerpo1", "Cuerpo2", "Cuerpo3", "Cuerpo4"]
    assert [p["name"] for p in llamar(s, "get_timeline", include_params=False)["steps"]] == \
        ["Caja1", "Cilindro1", "Esfera1", "Toroide1"]


def test_primitivas_con_operacion_y_errores(s):
    base = llamar(s, "create_box", length=20, width=20, height=10)["bodies_created"][0]
    r = llamar(s, "create_cylinder", radius=3, height=10, operation="cut", target=base["id"])
    assert r["bodies_modified"][0]["volume"] == pytest.approx(4000 - math.pi * 90, rel=1e-6) and not r["bodies_created"]
    r = llamar(s, "create_sphere", radius=4, z=10, operation="join")
    assert r["bodies_modified"][0]["volume"] > 4000 - math.pi * 90
    antes = foto(s)
    for nombre, args, kind in (("create_box", {"length": 0, "width": 1, "height": 1}, "INVALID_ARGUMENTS"),
                               ("create_cylinder", {"radius": 1, "height": -2}, "INVALID_ARGUMENTS"),
                               ("create_sphere", {"radius": "r_inexistente"}, "INVALID_EXPRESSION"),
                               ("create_torus", {"major_radius": 2, "minor_radius": 3}, "OPERATION_FAILED"),
                               ("create_box", {"length": 1, "width": 1, "height": 1, "operation": "cut", "target": "x"},
                                "BODY_NOT_FOUND")):
        assert api.llamar(s, nombre, args)["error_kind"] == kind, (nombre, args)
        assert foto(s) == antes


# ---------------------------------------------------------------- booleanas, simetría, patrones y movimiento
def test_operaciones_booleanas(s):
    a = llamar(s, "create_box", length=20, width=20, height=20)["bodies_created"][0]["id"]
    b = llamar(s, "create_box", length=20, width=20, height=20, x=10)["bodies_created"][0]["id"]
    r = llamar(s, "boolean_operation", target=a, tools=[b], operation="intersect", keep_tools=True)
    assert r["bodies_modified"][0]["volume"] == pytest.approx(10 * 20 * 20) and r["bodies_removed"] == []
    ok(api.llamar(s, "undo"))
    r = llamar(s, "boolean_operation", target=a, tools=[b])
    assert r["bodies_modified"][0]["volume"] == pytest.approx(30 * 20 * 20) and r["bodies_removed"] == [b]
    assert api.llamar(s, "boolean_operation", {"target": a, "tools": [a]})["error_kind"] == "OPERATION_FAILED"
    assert api.llamar(s, "boolean_operation", {"target": "zz", "tools": [a]})["error_kind"] == "BODY_NOT_FOUND"


def test_simetria(s):
    cubo = llamar(s, "create_box", length=10, width=10, height=10, x=25, y=10)["bodies_created"][0]["id"]
    esp = llamar(s, "mirror", bodies=cubo, plane="YZ")["bodies_created"][0]
    assert caja(s, esp["id"]) == pytest.approx(([-30, 5, 0], [-20, 15, 10]))
    unido = llamar(s, "mirror", bodies=[cubo], plane="XZ", combine=True)
    assert unido["bodies_modified"][0]["volume"] == pytest.approx(2000) and unido["bodies_created"] == []
    assert caja(s, cubo) == pytest.approx(([20, -15, 0], [30, 15, 10]))
    llamar(s, "create_construction_plane", plane="YZ", offset=40, name="Espejo")
    otro = llamar(s, "mirror", bodies=esp["id"], plane="Espejo")["bodies_created"][0]
    assert caja(s, otro["id"]) == pytest.approx(([100, 5, 0], [110, 15, 10]))


def test_patron_rectangular(s):
    cubo = llamar(s, "create_box", length=10, width=10, height=10, x=-25)["bodies_created"][0]["id"]
    r = llamar(s, "rectangular_pattern", bodies=cubo, x_count=3, x_spacing=20, y_count=2, y_spacing=30, axis2="z")
    minimos = sorted(tuple(caja(s, b["id"])[0]) for b in r["bodies_created"])
    assert minimos == [(-30, -5, 30), (-10, -5, 0), (-10, -5, 30), (10, -5, 0), (10, -5, 30)]
    assert all(b["volume"] == pytest.approx(1000) for b in r["bodies_created"])
    junto = llamar(s, "rectangular_pattern", bodies=cubo, x_count=2, x_spacing=15, combine=True)
    assert junto["bodies_created"] == [] and junto["bodies_modified"][0]["volume"] == pytest.approx(2000)


def test_patron_circular(s):
    cubo = llamar(s, "create_box", length=10, width=10, height=10, x=25)["bodies_created"][0]["id"]
    circ = llamar(s, "circular_pattern", bodies=cubo, count=4, axis="z")
    assert len(circ["bodies_created"]) == 3
    assert caja(s, circ["bodies_created"][0]["id"]) == pytest.approx(([-5, 20, 0], [5, 30, 10]), abs=1e-6)   # 90°
    assert caja(s, circ["bodies_created"][1]["id"]) == pytest.approx(([-30, -5, 0], [-20, 5, 10]), abs=1e-6)  # 180°
    medio = llamar(s, "circular_pattern", bodies=cubo, count=3, axis="z", total_angle=180)
    assert caja(s, medio["bodies_created"][1]["id"]) == pytest.approx(([-30, -5, 0], [-20, 5, 10]), abs=1e-6)
    ejex = llamar(s, "circular_pattern", bodies=cubo, count=2, axis="x")
    assert caja(s, ejex["bodies_created"][0]["id"]) == pytest.approx(([20, -5, -10], [30, 5, 0]), abs=1e-6)


# ---------------------------------------------------------------- patrones de operaciones, en puntos, en ruta, multi
PLACA = 100 * 60 * 10
AGUJERO = math.pi * 3 ** 2 * 10


def _placa_con_agujero(s):
    """Placa 100 × 60 × 10 de (0, 0, 0) a (100, 60, 10) con un agujero Ø6 pasante en (10, 10)."""
    llamar(s, "create_box", length=100, width=60, height=10, x=50, y=30)
    return llamar(s, "create_hole", diameter=6, face=">Z", points=[[10, 10, 10]], through_all=True)["feature"]


def test_patron_de_operaciones_repite_el_agujero(s):
    """Hallazgo: los patrones solo repetían cuerpos (ventilación = caja + patrón + cortar). Ahora repiten pasos."""
    agujero = _placa_con_agujero(s)
    r = llamar(s, "rectangular_pattern", features=agujero["id"], x_count=3, x_spacing=20, y_count=2, y_spacing=25)
    assert r["bodies_created"] == [] and r["bodies_removed"] == []
    assert r["bodies_modified"][0]["volume"] == pytest.approx(PLACA - 6 * AGUJERO, abs=1e-3)
    paso = s.paso(r["feature"]["id"])
    assert (paso.p["objeto"], paso.p["pasos"], paso.p["cuerpos"]) == ("operaciones", [agujero["id"]], [])
    r = llamar(s, "point_pattern", features=agujero["name"], points=[[90, 50, 0], [90, 10, 0]], reference=[10, 10, 0])
    assert r["bodies_modified"][0]["volume"] == pytest.approx(PLACA - 8 * AGUJERO, abs=1e-3)
    # (10, 10) → (50, 10) ya estaba agujereado por el patrón: cortarlo otra vez no cambia nada
    r = llamar(s, "multi_transform", features=[agujero["id"]], transforms=[
        {"type": "rectangular", "axis": "x", "count": 2, "spacing": 40},
        {"type": "rectangular", "axis": "y", "count": 2, "spacing": 40}])
    assert r["bodies_modified"][0]["volume"] == pytest.approx(PLACA - 10 * AGUJERO, abs=1e-3)
    llamar(s, "create_sketch", plane="XY", name="Suelto")
    r = api.llamar(s, "rectangular_pattern", {"features": "Suelto", "x_count": 2})
    assert r["error_kind"] == "INVALID_ARGUMENTS" and "no deja una herramienta" in r["mensaje"]
    assert "agujero" in " ".join(r["pistas"])


def test_patron_en_puntos_de_un_boceto_y_en_ruta_con_giro(s):
    cubo = llamar(s, "create_box", length=4, width=4, height=20)["bodies_created"][0]["id"]   # centro (0, 0), z 0..20
    llamar(s, "create_sketch", plane="XY", name="Puntos")
    llamar(s, "draw_point", x=50, y=0)
    llamar(s, "draw_point", x=0, y=50)
    r = llamar(s, "point_pattern", bodies=cubo, sketch="Puntos")
    assert sorted(tuple(caja(s, b["id"])[0]) for b in r["bodies_created"]) == [(-2, 48, 0), (48, -2, 0)]
    assert api.llamar(s, "point_pattern", {"bodies": cubo, "sketch": "Puntos", "points": [[0, 0, 0]]})["ok"]
    llamar(s, "create_sketch", plane="XY", name="Ruta")
    llamar(s, "draw_line", start_x=0, start_y=0, end_x=100, end_y=0)
    r = llamar(s, "path_pattern", bodies=cubo, path_sketch="Ruta", count=3, distance=100, twist=90)
    assert len(r["bodies_created"]) == 2
    medio, ultimo = (caja(s, b["id"]) for b in r["bodies_created"])
    assert ultimo == pytest.approx(([98, -20, -2], [102, 0, 2]), abs=1e-6)      # 90° sobre la ruta: acostado
    assert medio[0][0] == pytest.approx(48) and medio[1][2] == pytest.approx(22 * math.cos(math.radians(45)), abs=1e-3)
    paso = s.paso(r["feature"]["id"])
    assert (paso.p["forma_patron"], paso.p["giro"], paso.p["distribucion"]) == ("ruta", "90.0", "extension")


def test_multi_transform_de_cuerpos(s):
    cubo = llamar(s, "create_box", length=10, width=10, height=10, x=25)["bodies_created"][0]["id"]
    r = llamar(s, "multi_transform", bodies=cubo, transforms=[
        {"type": "rectangular", "axis": "y", "count": 3, "spacing": 20}, {"type": "mirror", "plane": "YZ"}])
    minimos = sorted(tuple(caja(s, b["id"])[0]) for b in r["bodies_created"])
    assert minimos == [(-30, -5, 0), (-30, 15, 0), (-30, 35, 0), (20, 15, 0), (20, 35, 0)]
    assert all(b["volume"] == pytest.approx(1000) for b in r["bodies_created"])
    paso = s.paso(r["feature"]["id"])
    assert paso.TIPO == "multitransformar" and [t["tipo"] for t in paso.p["transformaciones"]] == ["rectangular",
                                                                                                    "simetria"]


@pytest.mark.parametrize("nombre, args, kind", [
    ("rectangular_pattern", {"bodies": "Cuerpo1"}, "INVALID_ARGUMENTS"),
    ("rectangular_pattern", {"bodies": "Cuerpo1", "features": "op1", "x_count": 2}, "INVALID_ARGUMENTS"),
    ("rectangular_pattern", {"x_count": 2}, "INVALID_ARGUMENTS"),
    ("rectangular_pattern", {"features": "op9", "x_count": 2}, "FEATURE_NOT_FOUND"),
    ("point_pattern", {"bodies": "Cuerpo1"}, "INVALID_ARGUMENTS"),
    ("point_pattern", {"bodies": "Cuerpo1", "points": [[1, 2]]}, "INVALID_ARGUMENTS"),
    ("path_pattern", {"bodies": "Cuerpo1", "path_sketch": "Nada", "count": 3, "distance": 10}, "SKETCH_NOT_FOUND"),
    ("multi_transform", {"bodies": "Cuerpo1", "transforms": []}, "INVALID_ARGUMENTS"),
    ("multi_transform", {"bodies": "Cuerpo1", "transforms": [{"type": "spiral"}]}, "INVALID_ARGUMENTS"),
    ("multi_transform", {"bodies": "Cuerpo1", "transforms": [{"type": "mirror", "plano": "XY"}]}, "INVALID_ARGUMENTS"),
    ("multi_transform", {"bodies": "Cuerpo1", "transforms": [{"type": "circular", "axis": "w"}]}, "INVALID_ARGUMENTS"),
    ("rectangular_pattern", {"bodies": "Cuerpo1", "x_count": 0}, "INVALID_ARGUMENTS"),
    ("rectangular_pattern", {"bodies": "Cuerpo1", "y_count": 2, "axis1": "x", "axis2": "x"}, "INVALID_ARGUMENTS"),
    ("circular_pattern", {"bodies": "Cuerpo1", "count": 1}, "INVALID_ARGUMENTS"),
    ("circular_pattern", {"bodies": "Cuerpo9", "count": 3}, "BODY_NOT_FOUND"),
    ("mirror", {"bodies": []}, "INVALID_ARGUMENTS"),
    ("mirror", {"bodies": "Cuerpo1", "plane": "Q"}, "PLANE_NOT_FOUND"),
])
def test_errores_de_patrones_y_simetria(s, nombre, args, kind):
    llamar(s, "create_box", length=10, width=10, height=10)
    antes = foto(s)
    assert api.llamar(s, nombre, args)["error_kind"] == kind
    assert foto(s) == antes


def test_mover_cuerpos(s):
    llamar(s, "create_parameter", name="sube", expression="50 mm")
    cubo = llamar(s, "create_box", length=10, width=10, height=10)["bodies_created"][0]["id"]
    r = llamar(s, "move_body", body=cubo, translate=[5, 0, "sube"])
    assert caja(s, cubo) == pytest.approx(([0, -5, 50], [10, 5, 60])) and r["bodies_modified"][0]["id"] == cubo
    llamar(s, "move_body", body=cubo, rotate=[0, 0, 90])                         # gira sobre su propio centro
    assert caja(s, cubo) == pytest.approx(([0, -5, 50], [10, 5, 60]), abs=1e-6)
    llamar(s, "move_body", body=cubo, rotate=[0, 0, 90], pivot="origin")         # alrededor del origen del diseño
    assert caja(s, cubo) == pytest.approx(([-5, 0, 50], [5, 10, 60]), abs=1e-6)
    copia = llamar(s, "move_body", body=cubo, translate=[100, 0, 0], copy=True)
    assert len(copia["bodies_created"]) == 1 and caja(s, copia["bodies_created"][0]["id"])[0][0] == pytest.approx(95)
    llamar(s, "set_parameter", name="sube", expression="10 mm")
    assert caja(s, cubo)[0][2] == pytest.approx(10)
    assert api.llamar(s, "move_body", {"body": cubo, "translate": [1, 2]})["error_kind"] == "INVALID_ARGUMENTS"
    assert api.llamar(s, "move_body", {"body": "nada"})["error_kind"] == "BODY_NOT_FOUND"


def test_move_body_a_una_posicion_absoluta(s):
    """Hallazgo: translate SUMA al centro actual (un anillo en z = 2 movido «a» 15,5 quedó en 17,5). Con position el
    centro de la caja va a esa posición, también después de girar, y una expresión conserva su parámetro."""
    llamar(s, "create_parameter", name="alto_eje", expression="40 mm")
    cubo = llamar(s, "create_box", length=10, width=10, height=4)["bodies_created"][0]["id"]        # centro z = 2
    r = llamar(s, "move_body", body=cubo, translate=[0, 0, 15.5])
    assert r["center"] == {"before": [0, 0, 2], "after": [0, 0, 17.5]}                              # relativo
    llamar(s, "undo")
    r = llamar(s, "move_body", body=cubo, position=[5, 6, "alto_eje"])
    assert r["center"] == {"before": [0, 0, 2], "after": [5, 6, 40]}
    assert caja(s, cubo) == pytest.approx(([0, 1, 38], [10, 11, 42]))
    paso = s.paso(r["feature"]["id"])
    assert (paso.p["dx"], paso.p["dz"]) == ("5.0", "(alto_eje) - (2.0 mm)")
    llamar(s, "set_parameter", name="alto_eje", expression="50 mm")                                # sigue al parámetro
    assert caja(s, cubo)[0][2] == pytest.approx(48)
    # una L girada: el centro de la caja DESPUÉS del giro queda en position
    ele = llamar(s, "create_box", length=30, width=10, height=10, x=100)["bodies_created"][0]["id"]
    llamar(s, "create_box", length=10, width=10, height=30, x=110, operation="join", target=ele)
    r = llamar(s, "move_body", body=ele, rotate=[0, 45, 0], position=[-50, 0, 0])
    assert r["center"]["after"] == pytest.approx([-50, 0, 0], abs=1e-4)
    copia = llamar(s, "move_body", body=ele, position=[0, 80, 0], copy=True)
    assert copia["center"] == {"before": pytest.approx([-50, 0, 0], abs=1e-4), "after": [0, 80, 0]}
    assert len(copia["bodies_created"]) == 1
    r = api.llamar(s, "move_body", {"body": cubo, "translate": [0, 0, 1], "position": [0, 0, 0]})
    assert r["error_kind"] == "INVALID_ARGUMENTS" and "position" in r["mensaje"]
    assert api.llamar(s, "move_body", {"body": cubo, "position": [1, 2]})["error_kind"] == "INVALID_ARGUMENTS"


# ---------------------------------------------------------------- un paso de deshacer por herramienta
@pytest.mark.parametrize("nombre, args", [
    ("create_box", {"length": 5, "width": 5, "height": 5}),
    ("create_cylinder", {"radius": 2, "height": 5}),
    ("move_body", {"body": "Cuerpo1", "translate": [1, 1, 1]}),
    ("mirror", {"bodies": "Cuerpo1", "plane": "XY"}),
    ("circular_pattern", {"bodies": "Cuerpo1", "count": 3}),
    ("point_pattern", {"bodies": "Cuerpo1", "points": [[0, 0, 50]]}),
    ("path_pattern", {"bodies": "Cuerpo1", "path_sketch": "Boceto1", "count": 2, "distance": 3}),
    ("multi_transform", {"bodies": "Cuerpo1", "transforms": [{"type": "mirror", "plane": "XY"}]}),
    ("extrude", {"sketch": "Boceto1", "distance": 3}),
])
def test_cada_herramienta_es_un_paso_de_deshacer(s, nombre, args):
    llamar(s, "create_box", length=10, width=10, height=10, x=30)
    llamar(s, "create_sketch")
    llamar(s, "draw_rectangle", x1=0, y1=0, x2=5, y2=5)
    pila, antes = len(s.doc._deshacer), foto(s)[0]
    ok(api.llamar(s, nombre, args))
    assert len(s.doc._deshacer) == pila + 1
    ok(api.llamar(s, "undo"))
    assert foto(s)[0] == antes


def test_guardar_y_abrir_conserva_el_modelo(s, tmp_path):
    for nombre, args in SOPORTE_EN_L:
        ok(api.llamar(s, nombre, args))
    ruta = llamar(s, "save_document", path=str(tmp_path / "soporte"))["path"]
    otra = api.Sesion()
    llamar(otra, "open_document", path=ruta)
    assert volumen(otra) == pytest.approx(VOLUMEN_L, rel=1e-3)
    llamar(otra, "extrude", sketch="Pared", distance=2, operation="join", reverse=True)     # los ids estables siguen valiendo


# ---------------------------------------------------------------- tope de medidas (B-53)
def test_las_medidas_tienen_tope_de_un_kilometro(s):
    """B-53: create_cylinder aceptaba height=1e9 y creaba un cilindro de 1.000 km que inutilizaba
    propiedades y render. El tope documentado (cotas) es 1.000.000 mm."""
    r = api.llamar(s, "create_cylinder", {"radius": 5, "height": 1e9})
    assert not r["ok"] and r["error_kind"] == "INVALID_ARGUMENTS" and "1.000.000" in r["mensaje"], r
    r = api.llamar(s, "create_box", {"length": 2e6, "width": 10, "height": 10})
    assert not r["ok"] and r["error_kind"] == "INVALID_ARGUMENTS"
    r = api.llamar(s, "create_cylinder", {"radius": 5, "height": -3})
    assert not r["ok"] and "1.000.000" in r["mensaje"]
    assert llamar(s, "create_cylinder", radius=5, height=10)["bodies_created"]      # dentro del tope: normal


# ---------------------------------------------------------------- nivel 2: name en primitivas y copias
def test_primitivas_con_nombre(s):
    """B-23: create_* acepta name y nombra el cuerpo creado (el paso sigue «Caja N»)."""
    r = llamar(s, "create_box", length=30, width=20, height=10, name="Soporte base")
    cid = r["bodies_created"][0]["id"]
    assert r["bodies_created"][0]["name"] == "Soporte base"
    assert cuerpos(s)[cid]["name"] == "Soporte base"
    assert r["feature"]["name"].startswith("Caja")          # el paso conserva su etiqueta
    llamar(s, "rename", target=cid, new_name="Otro")        # renombrar después sigue andando
    assert cuerpos(s)[cid]["name"] == "Otro"


def test_primitiva_con_nombre_solo_new_body(s):
    """B-23: name solo aplica con new_body; en join el cuerpo es el que ya existía."""
    llamar(s, "create_box", length=10, width=10, height=10, name="Base")
    r = llamar(s, "create_box", length=4, width=4, height=30, operation="join", target="Base", name="Ignorado")
    assert not r["bodies_created"]
    assert [c["name"] for c in r["bodies_modified"]] == ["Base"]


def test_patron_de_cuerpos_hereda_nombre(s):
    """B-32: las copias de un patrón llevan «nombre (copia)», como move_body; si ya existe, «(copia 2)», «(copia 3)»
    (T-16 de la prueba de tortura: nombres repetidos obligaban a usar el id)."""
    llamar(s, "create_cylinder", height=5, radius=2, name="Perno")
    llamar(s, "rectangular_pattern", bodies=["Perno"], x_count=3, x_spacing=10)
    assert sorted(c["name"] for c in cuerpos(s).values()) == ["Perno", "Perno (copia 2)", "Perno (copia)"]


def test_simetria_hereda_nombre(s):
    """B-32 (twin): la copia de una simetría también lleva «nombre (copia)»."""
    llamar(s, "create_sphere", radius=3, name="Bola")
    llamar(s, "mirror", bodies=["Bola"], plane="YZ")
    assert sorted(c["name"] for c in cuerpos(s).values()) == ["Bola", "Bola (copia)"]


@pytest.mark.parametrize("distancia", [0, "0 mm"])
def test_b486_mover_distancia_cero_no_crea_paso(s, distancia):
    cid = llamar(s, "create_box", length=10, width=10, height=10)["bodies_created"][0]["id"]
    antes = foto(s)
    r = api.llamar(s, "move_body", {"body": cid, "type": "translate", "direction": "X", "distance": distancia})
    assert not r["ok"] and r["error_kind"] == "INVALID_ARGUMENTS", r
    assert foto(s) == antes


def test_b1158_mover_traslacion_sin_direccion_no_crea_paso(s):
    """B-1158: type=translate sin direction ni translate rechaza (antes dejaba un Mover vacío); con translate anda."""
    cid = llamar(s, "create_box", length=10, width=10, height=10)["bodies_created"][0]["id"]
    antes = foto(s)
    r = api.llamar(s, "move_body", {"body": cid, "type": "translate"})
    assert not r["ok"] and r["error_kind"] == "INVALID_ARGUMENTS", r
    assert foto(s) == antes
    c = llamar(s, "move_body", body=cid, type="translate", translate=[0, 0, 5])["center"]
    assert c["after"][2] - c["before"][2] == pytest.approx(5)


def test_h83_extrude_new_component(s):
    llamar(s, "create_sketch", plane="XY", name="Base")
    llamar(s, "draw_rectangle", x1=0, y1=0, x2=10, y2=5)
    r = llamar(s, "extrude", sketch="Base", distance=4, operation="new_component")
    cid = r["bodies_created"][0]["id"]
    assert r["component"]["id"] == r["feature"]["id"]
    assert s.doc.estado_final.cuerpos[cid].componente == r["component"]["id"]
    assert volumen(s, cid) == pytest.approx(200)


def test_h83_loft_new_component(s):
    llamar(s, "create_construction_plane", plane="XY", offset=20, name="Alto")
    llamar(s, "sketch_from_spec", name="Base", entities=[{"type": "rectangle", "center": [0, 0], "width": 10, "height": 10}])
    llamar(s, "sketch_from_spec", plane="Alto", name="Tope", entities=[{"type": "rectangle", "center": [0, 0], "width": 10, "height": 10}])
    r = llamar(s, "loft", sketches=["Base", "Tope"], operation="new_component")
    cid = r["bodies_created"][0]["id"]
    assert r["component"]["id"] == r["feature"]["id"]
    assert s.doc.estado_final.cuerpos[cid].componente == r["component"]["id"]
    assert volumen(s, cid) == pytest.approx(2000)
