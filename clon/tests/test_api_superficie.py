"""Superficies por MCP/CLI: áreas, referencias persistentes, errores atómicos y deshacer."""
import inspect
import json
import math

import pytest

from omnicad import api
from omnicad.api import herramientas_superficie as hs
from omnicad.nucleo import geometria as geo


TIPOS = {
    "create_surface_extrude": "sup_extruir", "create_surface_revolve": "sup_revolucion",
    "create_surface_sweep": "sup_barrido", "create_surface_loft": "sup_solevacion",
    "offset_surface": "sup_desfase", "fillet_surface": "sup_empalme", "create_patch": "parche",
    "create_ruled_surface": "reglada", "extend_surface": "extender_sup", "trim_surface": "recortar_sup",
    "untrim_surface": "destrimar", "stitch_surfaces": "coser", "unstitch_surfaces": "descoser",
    "reverse_surface_normal": "invertir_normal",
}


def llamar(sesion, nombre, **args):
    respuesta = api.llamar(sesion, nombre, args)
    assert respuesta["ok"], respuesta
    resultado = respuesta["result"]
    if nombre in TIPOS:
        assert resultado["feature"]["type"] == TIPOS[nombre]
        assert sesion.doc.operaciones[-1].TIPO == TIPOS[nombre]
    return resultado


def creado(sesion, nombre, **args):
    return llamar(sesion, nombre, **args)["bodies_created"][0]["id"]


def linea(sesion, nombre="Perfil", inicio=(0, 0), fin=(20, 0), plano="XY"):
    llamar(sesion, "create_sketch", name=nombre, plane=plano)
    llamar(sesion, "draw_line", sketch=nombre, start_x=inicio[0], start_y=inicio[1], end_x=fin[0], end_y=fin[1])
    curvas = sesion.doc.estado_final.bocetos[sesion.paso(nombre).id].boceto.curvas
    return {"sketch": nombre, "curve": next(iter(curvas))}


def parche(sesion, nombre="Contorno", x1=0, x2=10, plano="XY"):
    llamar(sesion, "create_sketch", name=nombre, plane=plano)
    llamar(sesion, "draw_rectangle", sketch=nombre, x1=x1, y1=0, x2=x2, y2=10)
    return creado(sesion, "create_patch", boundary={"sketch": nombre, "profile": 0})


def area(sesion, cid, esperada, tolerancia=1e-5):
    forma = sesion.cuerpo(cid).forma
    assert geo.es_valida(forma)
    assert geo.area(forma) == pytest.approx(esperada, rel=tolerancia)
    return forma


def test_catalogo_y_documentacion_completa():
    catalogo = {h["nombre"]: h for h in api.catalogo("solido")}
    for nombre in TIPOS:
        h = catalogo[nombre]
        assert h["modifica"]
        parametros = set(inspect.signature(getattr(hs, nombre)).parameters) - {"sesion"}
        assert set(h["esquema"]["properties"]) == parametros
        assert all(p.get("description") for p in h["esquema"]["properties"].values())


def test_extrusion_abierta_simetrica_y_deshacer():
    s = api.Sesion()
    perfil = linea(s)
    antes = json.dumps(s.doc.a_dict(), sort_keys=True)
    pila = len(s.doc._deshacer)
    cid = creado(s, "create_surface_extrude", profiles=perfil, distance=5, symmetric=True)
    forma = area(s, cid, 100)
    assert [p[2] for p in geo.caja_envolvente(forma)] == pytest.approx([-2.5, 2.5])
    assert llamar(s, "get_scene_info")["bodies"][0]["type"] == "surface"
    assert len(s.doc._deshacer) == pila + 1
    llamar(s, "undo")
    assert json.dumps(s.doc.a_dict(), sort_keys=True) == antes


def test_extrusion_perfil_y_conicidad_con_expresion():
    s = api.Sesion()
    llamar(s, "create_parameter", name="altura", expression="5 mm")
    llamar(s, "create_sketch", name="Rectángulo")
    llamar(s, "draw_rectangle", x1=0, y1=0, x2=20, y2=10)
    cid = creado(s, "create_surface_extrude", profiles={"sketch": "Rectángulo", "profile": "largest"},
                 direction="Z", distance="altura", taper_angle=5)
    t = 5 * math.tan(math.radians(5))
    area(s, cid, (60 + 4 * t) * 5 / math.cos(math.radians(5)))


def test_revolucion_segmento_alrededor_de_z():
    s = api.Sesion()
    perfil = linea(s, inicio=(5, 0), fin=(5, 10), plano="XZ")
    cid = creado(s, "create_surface_revolve", profiles=perfil, axis="Z", angle=180)
    area(s, cid, 50 * math.pi)
    # B-210: «Dos lados» toma la magnitud de cada ángulo (el lado lo elige la dirección), igual que en el sólido.
    for ang2 in (45, -45):
        cid = creado(s, "create_surface_revolve", profiles=perfil, axis="Z", angle=90, angle2=ang2,
                     direction="two_sides")
        area(s, cid, 100 * math.pi * 135 / 360)


@pytest.mark.parametrize("orientacion,giro", [("perpendicular", 90), ("parallel", 0)])
def test_barrido_orientacion_y_torsion(orientacion, giro):
    s = api.Sesion()
    perfil = linea(s, inicio=(-5, 0), fin=(5, 0))
    ruta = linea(s, nombre="Ruta", inicio=(0, 0), fin=(0, 100), plano="XZ")
    cid = creado(s, "create_surface_sweep", profiles=perfil, path=ruta, orientation=orientacion, twist_angle=giro)
    k = math.radians(giro) / 100
    esperada = 1000 if not giro else 100 * (5 * math.sqrt(1 + (5 * k) ** 2) + math.asinh(5 * k) / k)
    # El barrido con torsión aproxima el helicoide con B-splines (misma tolerancia que test_superficies).
    area(s, cid, esperada, tolerancia=1e-4)


def test_barrido_hasta_una_fraccion_de_la_ruta():
    s = api.Sesion()
    perfil = linea(s, inicio=(-5, 0), fin=(5, 0))
    ruta = linea(s, nombre="Ruta", inicio=(0, 0), fin=(0, 100), plano="XZ")
    cid = creado(s, "create_surface_sweep", profiles=perfil, path=ruta, path_distance=0.4)
    area(s, cid, 400)
    paso = s.doc.operacion(s.doc.operaciones[-1].id)
    assert paso.p["distancia"] == "0.4"
    malo = api.llamar(s, "create_surface_sweep", {"profiles": perfil, "path": ruta, "path_distance": 2})
    assert not malo["ok"]
    # una receta anterior, sin el parámetro, barre toda la ruta
    from omnicad.timeline.ops_superficie import OpSupBarrido
    viejo = {k: v for k, v in paso.p.items() if k != "distancia"}
    s.doc.reemplazar(paso.id, OpSupBarrido(paso.id, paso.nombre, False, **viejo))
    area(s, cid, 1000)


def test_solevacion_abierta_reglada():
    s = api.Sesion()
    perfiles = [linea(s, nombre=f"Sección{i}", inicio=(x, y), fin=(x, y + 10))
                for i, (x, y) in enumerate([(0, 0), (4, 0)])]
    cid = creado(s, "create_surface_loft", profiles=perfiles, ruled=True)
    area(s, cid, 40)


def test_solevacion_cerrada_reglada():
    s = api.Sesion()
    llamar(s, "create_construction_plane", plane="XZ", offset=-3, name="Desfasado")
    perfiles = [linea(s, nombre="Primera", inicio=(0, 0), fin=(0, 10), plano="XZ"),
                linea(s, nombre="Segunda", inicio=(4, 0), fin=(4, 10), plano="XZ"),
                linea(s, nombre="Tercera", inicio=(0, 0), fin=(0, 10), plano="Desfasado")]
    cid = creado(s, "create_surface_loft", profiles=perfiles, ruled=True, closed=True)
    area(s, cid, 120)


def test_solevacion_de_perfiles_cerrados():
    s = api.Sesion()
    llamar(s, "create_construction_plane", offset=10, name="Superior")
    for nombre, plano in [("Abajo", "XY"), ("Arriba", "Superior")]:
        llamar(s, "create_sketch", name=nombre, plane=plano)
        llamar(s, "draw_circle", radius=5, sketch=nombre)
    cid = creado(s, "create_surface_loft", profiles=[{"sketch": nombre, "profile": 0} for nombre in ["Abajo", "Arriba"]])
    area(s, cid, 100 * math.pi)


def test_selector_con_prefijo_respeta_body_y_cuerpo_como_perfil():
    s = api.Sesion()
    base = parche(s)
    otra = creado(s, "offset_surface", faces=base, distance=20)
    cid = creado(s, "create_surface_extrude", profiles="edges:all", body=base, distance=5)
    area(s, cid, 200)
    cid = creado(s, "create_surface_extrude", profiles={"body": otra}, distance=5)
    area(s, cid, 200)


def test_parche_con_ids_de_aristas_y_desfase_de_cara():
    s = api.Sesion()
    base = parche(s)
    aristas = llamar(s, "find_edges", body=base)["edges"]
    copia = creado(s, "create_patch", boundary=[a["id"] for a in aristas])
    area(s, copia, 100)
    cara = llamar(s, "find_faces", body=copia)["faces"][0]["id"]
    cid = creado(s, "offset_surface", faces=cara, distance=2, offset_type="rounded")
    forma = area(s, cid, 100)
    assert geo.caja_envolvente(forma)[0][2] == pytest.approx(2)


@pytest.mark.parametrize("tipo", ["sharp", "rounded"])
def test_desfase_cuerpo_por_nombre(tipo):
    s = api.Sesion()
    base = parche(s)
    cid = creado(s, "offset_surface", faces=s.nombre_cuerpo(s.cuerpo(base)), distance=-2, offset_type=tipo)
    area(s, cid, 100)


@pytest.mark.parametrize("tipo,direccion,angulo", [("normal", None, 45), ("tangent", None, 0), ("direction", "Z", 0)])
def test_reglada_opciones(tipo, direccion, angulo):
    s = api.Sesion()
    base = parche(s)
    cid = creado(s, "create_ruled_surface", edges="<Y", body=base, distance=5,
                 surface_type=tipo, direction=direccion, angle=angulo)
    area(s, cid, 50)


def _revision(s, cid):
    cuerpos = llamar(s, "check_geometry", self_intersection=True)["bodies"]
    return next(c for c in cuerpos if c["id"] == cid)


def test_b392_reglada_desde_aristas_de_un_prisma_extruido():
    """B-392: las aristas de una extrusión traen su ubicación y la cara salía corrida (tolerancias de 10,5 mm y 3
    autointersecciones); las caras de un lazo sin inglete que se tocan en una esquina contaban como autointersección,
    y las que se cruzan se rechazan con un mensaje claro."""
    s = api.Sesion()
    llamar(s, "create_sketch")
    llamar(s, "draw_rectangle", x1=0, y1=0, x2=60, y2=40)
    llamar(s, "extrude", sketch="Boceto1")
    arista = next(e["id"] for e in llamar(s, "find_edges", body="Cuerpo1")["edges"] if e["center"] == [30.0, 0.0, 10.0])
    for args, caras, superficie in (({"edges": [arista]}, 1, 600), ({"edges": ">Z", "body": "Cuerpo1"}, 4, 2000),
                                    ({"edges": ">Z", "body": "Cuerpo1", "surface_type": "tangent", "angle": 30}, 4, 2000)):
        r = _revision(s, creado(s, "create_ruled_surface", **args))
        assert (r["valid"], r["self_intersections"], r["faces"], r["high_tolerances"]) == (True, 0, caras, 0), args
        assert r["area"] == pytest.approx(superficie)
    malo = api.llamar(s, "create_ruled_surface", {"edges": ">Z", "body": "Cuerpo1", "surface_type": "tangent", "angle": -30})
    assert malo["ok"] is False and "se cruzan entre sí. Activá Esquinas en inglete" in malo["mensaje"]


@pytest.mark.parametrize("alineacion", ["align", "free"])
def test_b448_extender_natural_un_anillo_reglado_sigue_sus_reglas(alineacion):
    """B-448: el anillo r5→r15 (Reglada tangente de un círculo r5) extendido «Natural» 5 mm en su borde exterior daba
    1160,14 mm² (BRepLib.ExtendFace curvaba las reglas); Fusion da 1178,097, el anillo ideal r5→r20."""
    s = api.Sesion()
    llamar(s, "create_sketch")
    llamar(s, "draw_circle", radius=5)
    cid = creado(s, "create_ruled_surface", edges=[{"sketch": "Boceto1", "curve": 1}], distance=10, surface_type="tangent")
    borde = next(e["id"] for e in llamar(s, "find_edges", body=cid)["edges"] if e["length"] == pytest.approx(30 * math.pi))
    llamar(s, "extend_surface", edges=[borde], distance=5, edge_alignment=alineacion)
    r = llamar(s, "check_geometry", body=cid)["bodies"][0]
    assert r["area"] == pytest.approx(math.pi * (20 ** 2 - 5 ** 2), rel=1e-6)
    assert r["valid"] and r["bounding_box"]["size"][:2] == pytest.approx([40, 40], abs=1e-4)


def test_b448_una_reglada_recta_extendida_en_dos_bordes_vecinos_conserva_la_esquina():
    s = api.Sesion()
    llamar(s, "create_sketch")
    curva = llamar(s, "draw_line", start_x=0, start_y=0, end_x=20, end_y=0)["entities"][0]["id"]
    cid = creado(s, "create_ruled_surface", edges=[{"sketch": "Boceto1", "curve": curva}], distance=10, surface_type="tangent")
    bordes = [e["id"] for e in llamar(s, "find_edges", body=cid)["edges"]][:2]          # uno de 20 y uno de 10
    llamar(s, "extend_surface", edges=bordes, distance=5, chain=False)
    r = llamar(s, "check_geometry", body=cid)["bodies"][0]
    assert (r["area"], r["faces"]) == (pytest.approx(25 * 15), 1)


def dos_superficies(s):
    base = parche(s)
    pared = parche(s, nombre="Pared", plano="XZ")
    return base, pared


def test_coser_y_descoser_conservan_area_y_un_solo_cuerpo():
    s = api.Sesion()
    base, pared = dos_superficies(s)
    llamar(s, "stitch_surfaces", bodies=[base, pared], tolerance="0.001 mm")
    assert len(s.doc.estado_final.cuerpos) == 1
    forma = area(s, base, 200)
    assert len(geo.caras(forma)) == 2
    r = llamar(s, "unstitch_surfaces", bodies=base)
    assert len(r["bodies_created"]) == 2 and r["bodies_removed"] == [base]
    for cuerpo in r["bodies_created"]:
        area(s, cuerpo["id"], 100)
    llamar(s, "undo")
    assert len(s.doc.estado_final.cuerpos) == 1
    area(s, base, 200)


def test_coser_avisa_si_no_cose_nada_y_cose_con_mayor_tolerancia():
    """SUP-31: dos superficies a 0,05 mm; con la tolerancia por defecto de Fusion (0,01 mm) no se cosen y llega un aviso."""
    s = api.Sesion()
    a = parche(s, nombre="A", x1=0, x2=10)
    b = parche(s, nombre="B", x1=10.05, x2=20)
    r = api.llamar(s, "stitch_surfaces", {"bodies": [a, b]})
    assert r["ok"] and any("No se cosió nada" in t and "mayor" in t for t in r["avisos"]), r
    assert len(s.doc.estado_final.cuerpos) == 2          # B-1393: sin nada que coser, los cuerpos quedan aparte
    s = api.Sesion()
    a = parche(s, nombre="A", x1=0, x2=10)
    b = parche(s, nombre="B", x1=10.05, x2=20)
    r = api.llamar(s, "stitch_surfaces", {"bodies": [a, b], "tolerance": "0.1 mm"})
    assert r["ok"] and not any("No se cosió nada" in t for t in r["avisos"]), r
    assert len(s.doc.estado_final.cuerpos) == 1


@pytest.mark.parametrize("tolerancia", ["0", "-1"])
def test_coser_rechaza_tolerancia_cero_o_negativa(tolerancia):
    """SUP-8: una tolerancia ≤ 0 no cose nada y antes pasaba en silencio."""
    s = api.Sesion()
    base, pared = dos_superficies(s)
    antes = json.dumps(s.doc.a_dict(), sort_keys=True)
    r = api.llamar(s, "stitch_surfaces", {"bodies": [base, pared], "tolerance": tolerancia})
    assert not r["ok"] and r["error_kind"] == "INVALID_ARGUMENTS", r
    assert json.dumps(s.doc.a_dict(), sort_keys=True) == antes


def test_coser_rechaza_una_expresion_que_da_cero():
    """El núcleo también valida la tolerancia ya evaluada (expresión o panel)."""
    s = api.Sesion()
    base, pared = dos_superficies(s)
    r = api.llamar(s, "stitch_surfaces", {"bodies": [base, pared], "tolerance": "0 mm"})
    assert not r["ok"] and "Tolerancia: mayor que 0" in r["mensaje"], r


def test_dividir_un_cuerpo_de_superficie():
    """SUP-2: dividir un tubo de superficie da dos cuerpos de superficie, no un error."""
    s = api.Sesion()
    llamar(s, "create_sketch", name="Circulo")
    llamar(s, "draw_circle", sketch="Circulo", radius=10)
    tubo = creado(s, "create_surface_extrude", profiles={"sketch": "Circulo", "profile": 0}, distance=20)
    llamar(s, "create_construction_plane", plane="XY", offset=10, name="Mitad")
    r = llamar(s, "split_body", body=tubo, tool="Mitad")
    assert len(r["bodies_created"]) == 1
    for cid in [tubo] + [b["id"] for b in r["bodies_created"]]:
        assert s.cuerpo(cid).tipo == "superficie"
        area(s, cid, 200 * math.pi)


def test_barrido_por_una_esquina_viva_no_aplasta_el_perfil():
    """SUP-3: con una ruta en L el perfil también gira en la esquina (dos tubos, no una tira plana)."""
    s = api.Sesion()
    llamar(s, "create_sketch", name="Perfil")
    llamar(s, "draw_circle", sketch="Perfil", radius=2)
    llamar(s, "create_sketch", name="Ruta", plane="XZ")
    llamar(s, "draw_line", sketch="Ruta", start_x=0, start_y=0, end_x=0, end_y=20)
    llamar(s, "draw_line", sketch="Ruta", start_x=0, start_y=20, end_x=20, end_y=20)
    curvas = s.doc.estado_final.bocetos[s.paso("Ruta").id].boceto.curvas
    ruta = [{"sketch": "Ruta", "curve": c} for c in curvas]
    cid = creado(s, "create_surface_sweep", profiles=_curva_de(s, "Perfil"), path=ruta)
    forma = area(s, cid, 2 * 2 * math.pi * 2 * 20)
    assert geo.caja_envolvente(forma)[1][2] == pytest.approx(22)      # el codo ocupa el radio, no queda aplastado


@pytest.mark.parametrize("tipo,esperada", [("fillet", 160 + 10 * math.pi), ("chamfer", 160 + 20 * math.sqrt(2))])
def test_empalme_y_chaflan_superficie(tipo, esperada):
    s = api.Sesion()
    base, pared = dos_superficies(s)
    llamar(s, "stitch_surfaces", bodies=[base, pared])
    llamar(s, "fillet_surface", edges="nearest:[5,0,0]", body=base, size=2, fillet_type=tipo)
    area(s, base, esperada)


@pytest.mark.parametrize("tipo,caras", [("natural", 1), ("tangent", 2), ("perpendicular", 2)])
def test_extender_opciones(tipo, caras):
    s = api.Sesion()
    base = parche(s)
    llamar(s, "extend_surface", edges=">X", body=base, distance=5, extension_type=tipo)
    forma = area(s, base, 150)
    assert len(geo.caras(forma)) == caras


def test_recortar_por_plano_y_por_cuerpo():
    s = api.Sesion()
    base = parche(s, x1=-5, x2=5)
    llamar(s, "trim_surface", surface=base, tool="YZ", remove_point=[3, 5, 0])
    area(s, base, 50)
    s = api.Sesion()
    base = parche(s)
    ruta = linea(s, nombre="Corte", inicio=(0, 3), fin=(10, 3))
    corte = creado(s, "create_surface_extrude", profiles=ruta, distance=10, symmetric=True)
    llamar(s, "trim_surface", surface=base, tool=corte, remove_point=[5, 1, 0])
    area(s, base, 70)


def test_destrimar_cilindro_recupera_limites_naturales():
    s = api.Sesion()
    perfil = linea(s, inicio=(5, 0), fin=(5, 10), plano="XZ")
    cid = creado(s, "create_surface_revolve", profiles=perfil, axis="Z", angle=120)
    llamar(s, "untrim_surface", faces="all", body=cid, boundaries="outer")
    area(s, cid, 100 * math.pi)


@pytest.mark.parametrize("extension, cuerpos", [(0, 1), (5, 2), (200, 2)])
def test_b1037_destrimar_y_estirar_una_cara_de_caja_no_cruza_el_cuerpo(extension, cuerpos):
    """B-1037: la cara estirada ya no calza con sus vecinas: queda como superficie aparte, sin autointersecciones."""
    s = api.Sesion()
    caja = creado(s, "create_surface_box", length=40, width=30, height=20)
    antes = geo.area(s.cuerpo(caja).forma)
    r = api.llamar(s, "untrim_surface", {"faces": [f"{caja}/F3"], "extend": extension})
    revision = llamar(s, "check_geometry", self_intersection=True)["bodies"]
    assert len(revision) == cuerpos and all(c["self_intersections"] == 0 and c["valid"] for c in revision)
    if cuerpos == 2:
        assert len(geo.caras(s.cuerpo(caja).forma)) == 5
        assert geo.area(s.cuerpo(r["result"]["bodies_created"][0]["id"]).forma) > antes / 6
        assert "superficie aparte" in " ".join(r["avisos"])


@pytest.mark.parametrize("contornos", ["outer", "inner", "all"])
def test_destrimar_despues_de_recortar_recupera_el_tubo(contornos):
    """SUP-5: Destrimar deshace el recorte con los límites de la cara sin recortar."""
    s = api.Sesion()
    llamar(s, "create_sketch", name="Circulo")
    llamar(s, "draw_circle", sketch="Circulo", radius=10)
    tubo = creado(s, "create_surface_extrude", profiles={"sketch": "Circulo", "profile": 0}, distance=20)
    llamar(s, "create_construction_plane", plane="XY", offset=10, name="Mitad")
    llamar(s, "trim_surface", surface=tubo, tool="Mitad", remove_point=[0, 10, 15])
    area(s, tubo, 200 * math.pi)
    llamar(s, "untrim_surface", faces="all", body=tubo, boundaries=contornos)
    area(s, tubo, 400 * math.pi)


def test_invertir_normal_conserva_area_y_cambia_orientacion():
    s = api.Sesion()
    base = parche(s)
    normal = geo.plano_de_cara(geo.caras(s.cuerpo(base).forma)[0]).normal.copy()
    llamar(s, "reverse_surface_normal", bodies=base)
    forma = area(s, base, 100)
    assert geo.plano_de_cara(geo.caras(forma)[0]).normal == pytest.approx(-normal)


@pytest.mark.parametrize("nombre,clave", [
    ("create_surface_extrude", "profiles"),
    ("create_ruled_surface", "edges"),
])
@pytest.mark.parametrize("seleccion", ["XY", {"sketch": "Perfil"}, {"sketch": "Perfil", "profile": 0}])
def test_b511_seleccion_invalida_o_boceto_abierto(nombre, clave, seleccion):
    s = api.Sesion()
    linea(s)
    antes = json.dumps(s.doc.a_dict(), sort_keys=True)
    r = api.llamar(s, nombre, {clave: seleccion})
    assert not r["ok"] and r["error_kind"] == "INVALID_ARGUMENTS", r
    assert "Elegí" in r["mensaje"] and len(r["mensaje"]) <= 45
    assert json.dumps(s.doc.a_dict(), sort_keys=True) == antes


@pytest.mark.parametrize("nombre,args,kind", [
    ("create_surface_extrude", {"profiles": []}, "INVALID_ARGUMENTS"),
    ("create_surface_revolve", {"profiles": {"sketch": "Nada", "curve": 1}, "axis": "Z"}, "SKETCH_NOT_FOUND"),
    ("create_surface_sweep", {"profiles": [], "path": []}, "INVALID_ARGUMENTS"),
    ("create_surface_loft", {"profiles": []}, "INVALID_ARGUMENTS"),
    ("offset_surface", {"faces": "Nada"}, "BODY_NOT_FOUND"),
    ("fillet_surface", {"edges": "all", "size": -1}, "INVALID_ARGUMENTS"),
    ("create_patch", {"boundary": []}, "INVALID_ARGUMENTS"),
    ("create_ruled_surface", {"edges": "all", "surface_type": "direction"}, "INVALID_ARGUMENTS"),
    ("extend_surface", {"edges": []}, "INVALID_ARGUMENTS"),
    ("trim_surface", {"surface": "Nada", "tool": "YZ", "remove_point": [1, 2]}, "INVALID_ARGUMENTS"),
    ("untrim_surface", {"faces": []}, "INVALID_ARGUMENTS"),
    ("stitch_surfaces", {"bodies": []}, "INVALID_ARGUMENTS"),
    ("unstitch_surfaces", {"bodies": "Nada"}, "BODY_NOT_FOUND"),
    ("reverse_surface_normal", {"bodies": []}, "INVALID_ARGUMENTS"),
])
def test_error_por_herramienta_no_modifica_documento(nombre, args, kind):
    s = api.Sesion()
    antes = json.dumps(s.doc.a_dict(), sort_keys=True)
    r = api.llamar(s, nombre, args)
    assert not r["ok"] and r["error_kind"] == kind, r
    assert json.dumps(s.doc.a_dict(), sort_keys=True) == antes
    assert not s.doc._deshacer


def test_error_del_kernel_revierte_transaccion():
    s = api.Sesion()
    perfil = linea(s)
    antes = json.dumps(s.doc.a_dict(), sort_keys=True)
    pila = len(s.doc._deshacer)
    r = api.llamar(s, "create_patch", {"boundary": perfil})
    assert not r["ok"] and r["error_kind"] == "OPERATION_FAILED", r
    assert "debe ser cerrado" in r["mensaje"]
    assert json.dumps(s.doc.a_dict(), sort_keys=True) == antes
    assert len(s.doc._deshacer) == pila


def test_b163_extender_y_destrimar_rechazan_un_solido():
    """B-163: como Extend y Untrim de Fusion, solo tocan superficies; un sólido da un error claro y el documento
    queda igual (antes el paso salía ok y dejaba el sólido abierto)."""
    s = api.Sesion()
    caja = creado(s, "create_box", length=80, width=60, height=40)
    antes = json.dumps(s.doc.a_dict(), sort_keys=True)
    r = api.llamar(s, "extend_surface", {"edges": [f"{caja}/E4"], "extension_type": "tangent"})
    assert not r["ok"] and r["error_kind"] == "OPERATION_FAILED", r
    assert "Extender: «" in r["mensaje"] and "Cuerpo1" in r["mensaje"]
    r = api.llamar(s, "untrim_surface", {"faces": [f"{caja}/F3"]})
    assert not r["ok"] and r["error_kind"] == "OPERATION_FAILED", r
    assert "Destrimar: «" in r["mensaje"] and "Cuerpo1" in r["mensaje"]
    assert json.dumps(s.doc.a_dict(), sort_keys=True) == antes


def test_b163_un_documento_guardado_con_destrimar_sobre_un_solido_abre_y_muestra_el_error(tmp_path):
    """B-163: un documento guardado con el paso viejo abre igual: el paso falla (y lo dice) y el resto del modelo
    queda como estaba."""
    from omnicad.timeline.documento import Documento
    s = api.Sesion()
    caja = creado(s, "create_box", length=80, width=60, height=40)
    # cara del sólido con su firma, como la guardaba un paso de la época del bug
    llamar(s, "run_operation", type="sup_desfase", params={"caras": [f"{caja}/F3"], "distancia": "2 mm"})
    cara = s.doc.operaciones[-1].p["caras"][0]
    datos = s.doc.a_dict()
    datos["operaciones"] = [o for o in datos["operaciones"] if o["tipo"] != "sup_desfase"]
    datos["operaciones"].append({"tipo": "destrimar", "id": "opX", "nombre": "Destrimar",
                                 "params": {"caras": [cara], "contornos": "exteriores", "aristas": [],
                                            "extension": "0 mm", "mantener_copia": False}})
    ruta = str(tmp_path / "viejo.omnicad")
    api.Sesion(Documento.desde_dict(datos)).guardar(ruta)
    s2 = api.Sesion()
    llamar(s2, "open_document", path=ruta)
    pasos = llamar(s2, "get_timeline", include_params=False)["steps"]
    roto = next(p for p in pasos if p["type"] == "destrimar")
    assert roto["status"] == "error" and "Destrimar: «" in roto["message"]
    assert [b["name"] for b in llamar(s2, "get_scene_info")["bodies"]] == ["Cuerpo1"]


def _curva_de(sesion, nombre):
    curvas = sesion.doc.estado_final.bocetos[sesion.paso(nombre).id].boceto.curvas
    return {"sketch": nombre, "curve": next(iter(curvas))}


def test_superficies_degeneradas_avisan_y_no_crean_el_paso():
    """SUP-6: un resultado sin área o inválido no puede pasar como correcto."""
    s = api.Sesion()
    llamar(s, "create_sketch", name="Circulo")
    llamar(s, "draw_circle", sketch="Circulo", radius=5)
    circulo = _curva_de(s, "Circulo")
    recta = linea(s, nombre="Recta", inicio=(5, 0), fin=(5, 10), plano="XZ")
    casos = [
        ("create_surface_sweep", {"profiles": circulo, "path": circulo}),
        ("create_surface_revolve", {"profiles": recta, "axis": "Z", "angle": "1e-6 deg"}),
        ("create_surface_extrude", {"profiles": recta, "distance": "1e-6 mm"}),
    ]
    for nombre, args in casos:
        antes = json.dumps(s.doc.a_dict(), sort_keys=True)
        r = api.llamar(s, nombre, args)
        assert not r["ok"], (nombre, r)
        assert r["error_kind"] == "OPERATION_FAILED", (nombre, r)
        assert "degenerada" in r["mensaje"], (nombre, r)
        assert json.dumps(s.doc.a_dict(), sort_keys=True) == antes


def test_h83_surface_loft_new_component():
    s = api.Sesion()
    perfiles = [linea(s, "L1"), linea(s, "L2", (0, 10), (20, 10))]
    r = llamar(s, "create_surface_loft", profiles=perfiles, ruled=True, operation="new_component")
    cid = r["bodies_created"][0]["id"]
    assert r["component"]["id"] == r["feature"]["id"]
    assert s.cuerpo(cid).componente == r["component"]["id"]
    area(s, cid, 200)
    assert "component" not in llamar(s, "create_surface_loft", profiles=perfiles, ruled=True)


def test_extender_natural_una_extrusion_de_spline_si_extiende():
    """B-1392: ExtendFace devolvía igual la cara de una extrusión de curva; ahora crece en v (recta) y en u (curva base)."""
    from OCP.TopAbs import TopAbs_EDGE
    from OCP.TopoDS import TopoDS
    from omnicad.nucleo import curvas3d, superficies as sf
    base = sf.extruir_superficie(curvas3d.arista_spline([(0, 0, 0), (10, 8, 0), (20, -4, 0), (30, 6, 0)]), (0, 0, 1), 15)
    a0 = geo.area(base)
    aristas = [TopoDS.Edge(e) for e in geo._explorar(base, TopAbs_EDGE)]
    for tipo_alineacion in ("alinear", "libre"):
        r = sf.extender(base, aristas, 5, tipo="natural", alineacion=tipo_alineacion)
        assert geo.es_valida(r) and geo.area(r) > a0 * 1.5, geo.area(r)
    from OCP.BRepTools import BRepTools
    cara = geo.caras(base)[0]
    lados = [sf._lado_iso(cara, e, BRepTools.UVBounds_s(cara))[0] for e in aristas]
    for e, lado in zip(aristas, lados, strict=True):          # una arista de u extiende 5 mm × 15 mm; una de v, 5 mm × el largo de la curva
        r = sf.extender(base, [e], 5)
        assert geo.es_valida(r) and abs(geo.area(r) - a0 - (75 if lado == "u" else 5 * a0 / 15)) < 1.0, (lado, geo.area(r))


def test_reglada_que_se_cruza_a_si_misma_se_rechaza():
    """B-1403: ángulo 135° sobre una arista de un extruido con conicidad −5° dejaba una reglada con 1 autointersección."""
    s = api.Sesion()
    llamar(s, "create_sketch", plane="YZ")
    llamar(s, "draw_rectangle", x1=0, y1=0, x2=60, y2=40)
    llamar(s, "draw_circle", center_x=30, center_y=20, radius=8)
    llamar(s, "extrude", sketch="Boceto1", profile="all", distance=45, taper_angle=-5)
    r = api.llamar(s, "create_ruled_surface", {"body": "op2.c1", "edges": ["Cuerpo1/E2"], "distance": 32.093874, "angle": 135})
    assert not r["ok"] and "La reglada se cruza" in r["mensaje"], r
    assert not [c for c in s.doc.estado_final.cuerpos.values() if c.tipo == "superficie"]   # nada a medias
