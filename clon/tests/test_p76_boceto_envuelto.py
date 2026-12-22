"""P-76 · F1 de `docs/plan_boceto_caras_curvas.md`: boceto sobre una cara cilíndrica o cónica por MCP/CLI (create_sketch con
una cara curva, get_sketch.wrapped, map_to_face, extrude = relieve o grabado, create_emboss). Medidas en mm sobre la cara."""
import json
import math

import numpy as np

import pytest

from omnicad import api


def ok(r):
    assert r["ok"], r
    return r["result"]


def llamar(s, nombre, **args):
    return ok(api.llamar(s, nombre, args))


def volumen(s):
    return sum(c["volume"] for c in llamar(s, "get_scene_info")["bodies"])


def _cilindro(s, radio="R"):
    llamar(s, "create_parameter", name="R", expression="10")
    llamar(s, "create_cylinder", height=60, radius=radio)
    return llamar(s, "find_faces", selector="%CYLINDER")["faces"][0]["id"]


def _rect_relieve(s, cara, profundidad=1, operacion="join", punto=None, **extra):
    sk = llamar(s, "create_sketch", plane=cara, face_point=punto, **extra)["sketch"]["id"]
    llamar(s, "draw_rectangle", sketch=sk, center_x=0, center_y=0, width=20, height=10)
    return sk, llamar(s, "extrude", sketch=sk, profile=0, distance=profundidad, operation=operacion)


def test_relieve_en_cilindro_cambia_de_radio_y_sobrevive_a_guardar_y_mover(tmp_path):
    s = api.Sesion()
    cara = _cilindro(s)
    base = volumen(s)
    info = llamar(s, "create_sketch", plane=cara, face_point=[10, 0, 30])
    assert info["wrapped"]["kind"] == "cilindro" and info["wrapped"]["limits"]["x"] == pytest.approx(math.pi * 10, abs=1e-3)
    sk = info["sketch"]["id"]
    llamar(s, "draw_rectangle", sketch=sk, center_x=0, center_y=0, width=20, height=10)
    assert llamar(s, "get_sketch", sketch=sk)["wrapped"]["kind"] == "cilindro"
    pasos = len(s.doc._deshacer)
    llamar(s, "extrude", sketch=sk, profile=0, distance=1, operation="join")
    assert len(s.doc._deshacer) == pasos + 1                                       # UN paso de deshacer
    assert volumen(s) - base == pytest.approx(210.0, abs=1e-3)                    # 200 · (1 + 1/(2·10))
    llamar(s, "set_parameter", name="R", expression="25")                         # recalcula solo, mismo dibujo en mm
    assert volumen(s) - math.pi * 25**2 * 60 == pytest.approx(204.0, abs=1e-3)
    ruta = str(tmp_path / "p.omnicad")
    llamar(s, "save_document", path=ruta)
    otra = api.Sesion()
    llamar(otra, "open_document", path=ruta)
    assert volumen(otra) == pytest.approx(volumen(s), abs=1e-6)
    llamar(s, "move_body", body="Cuerpo1", translate=[7, -3, 5], rotate=[0, 0, 33])                # el dibujo viaja con la cara
    assert volumen(s) - math.pi * 25**2 * 60 == pytest.approx(204.0, abs=1e-3)
    llamar(s, "undo")                                                              # deshace solo el movimiento
    assert volumen(s) - math.pi * 25**2 * 60 == pytest.approx(204.0, abs=1e-3)


def test_map_to_face_va_y_vuelve_sin_deformar_y_avisa_el_limite():
    s = api.Sesion()
    cara = _cilindro(s)
    sk = llamar(s, "create_sketch", plane=cara, face_point=[0, 10, 30])["sketch"]["id"]
    p = [[0, 0], [5, 3], [-8, -2]]
    en_cara = llamar(s, "map_to_face", sketch=sk, points=p)["points"]
    assert np.hypot(*np.array(en_cara)[:, :2].T) == pytest.approx(10.0, abs=1e-5)           # todo queda sobre la cara
    assert llamar(s, "map_to_face", sketch=sk, points=en_cara, direction="to_sheet")["points"] == pytest.approx(p, abs=1e-5) if False else np.allclose(
        llamar(s, "map_to_face", sketch=sk, points=en_cara, direction="to_sheet")["points"], p, atol=1e-5)
    r = api.llamar(s, "map_to_face", {"sketch": sk, "points": [[40, 0]]})
    assert r["ok"] and any("media vuelta" in a for a in r.get("avisos", []))


def test_grabado_con_cut_y_create_emboss_sin_decir_la_cara():
    s = api.Sesion()
    cara = _cilindro(s)
    base = volumen(s)
    sk, _ = _rect_relieve(s, cara, operacion="cut")
    assert base - volumen(s) == pytest.approx(200 * (1 - 1 / 20), abs=1e-3)           # grabado: R −1, 200 · (1 − 1/(2·10))
    llamar(s, "undo")
    llamar(s, "create_emboss", sketch=sk, depth=1)
    assert volumen(s) - base == pytest.approx(210.0, abs=1e-3)


def test_cono_relieve_y_las_demas_operaciones_quedan_en_gris():
    s = api.Sesion()
    base_sk = llamar(s, "create_sketch", plane="XY")["sketch"]["id"]
    llamar(s, "draw_circle", sketch=base_sk, center_x=0, center_y=0, radius=20)
    llamar(s, "extrude", sketch=base_sk, profile=0, distance=30, taper_angle=15)         # tronco de cono
    cara = llamar(s, "find_faces", selector="%CONE")["faces"][0]["id"]
    base = volumen(s)
    sk, _ = _rect_relieve(s, cara, profundidad=0.04)
    sumo = volumen(s) - base
    assert sumo == pytest.approx(200 * 0.04, rel=0.01)
    for herramienta, args in (("revolve", {"sketch": sk, "axis": "X"}), ("create_sweep", {"sketch": sk})):
        r = api.llamar(s, herramienta, args)
        assert not r["ok"] or "No disponible" in str(r), (herramienta, r)


def test_un_boceto_sobre_un_plano_no_cambia():
    t = api.Sesion()
    llamar(t, "create_cylinder", height=20, radius=5)
    llamar(t, "create_sketch", plane="XY")
    assert "wrapped" not in llamar(t, "get_sketch")


def test_map_to_face_un_plugin_con_lee_la_usa_pero_con_tope_de_puntos(tmp_path):
    """M1 (revisión de Fable): estaba sin clasificar y sin tope (2 M de puntos = 9 s)."""
    from omnicad.api import permisos_plugin
    from omnicad.api.herramientas_boceto import TOPE_PUNTOS_MAPA
    from omnicad.sdk_proceso import Anfitrion
    assert "map_to_face" in permisos_plugin.LEE
    s = api.Sesion()
    cara = _cilindro(s)
    sk = llamar(s, "create_sketch", plane=cara, face_point=[0, 10, 30])["sketch"]["id"]
    r = api.llamar(s, "map_to_face", {"sketch": sk, "points": [[0, 0]] * (TOPE_PUNTOS_MAPA + 1)})
    assert not r["ok"] and r["error_kind"] == "INVALID_ARGUMENTS"
    assert api.llamar(s, "map_to_face", {"sketch": sk, "points": [[0, 0]] * TOPE_PUNTOS_MAPA})["ok"]
    una_fila = api.llamar(s, "map_to_face", {"sketch": sk, "points": [[0.0] * (2 * (TOPE_PUNTOS_MAPA + 1))]})
    assert not una_fila["ok"] and una_fila["error_kind"] == "INVALID_ARGUMENTS"      # R1: el tope cuenta puntos, no filas
    class Enorme(list):                                  # decenas de millones de filas: rechazada sin convertirla
        def __len__(self):
            return 50_000_000

        def __iter__(self):
            raise AssertionError("se recorrió la lista antes de rechazarla")
    from omnicad.api.herramientas_boceto import map_to_face
    with pytest.raises(api.ErrorAPI) as e:
        map_to_face(s, Enorme(), sk)
    assert e.value.error_kind == "INVALID_ARGUMENTS"
    r = api.llamar(s, "map_to_face", {"sketch": sk, "points": Enorme()})          # R2: ya en el registro, antes de _convertir
    assert not r["ok"] and r["error_kind"] == "INVALID_ARGUMENTS" and "pasa de" in r["mensaje"]
    for mal, direccion in (([[0, 0, 0], [0, 0, 0]], "to_face"), ([0, 0, 0, 0], "to_face"), ([[0, 0]], "to_sheet"),
                           ([[0, 0], [1]], "to_face"), ([[0, None]], "to_face")):         # R2: ni reagrupa ni adivina
        r = api.llamar(s, "map_to_face", {"sketch": sk, "points": mal, "direction": direccion})
        assert not r["ok"] and r["error_kind"] == "INVALID_ARGUMENTS", (mal, r)
    una = api.llamar(s, "map_to_face", {"sketch": sk, "points": [[0.0] * 2_500_000]})       # una fila de 2,5 M de números
    assert not una["ok"] and "pasa de" in una["mensaje"]
    vacio = api.llamar(s, "map_to_face", {"sketch": sk, "points": []})
    assert vacio["ok"] and vacio["result"]["points"] == []
    a = Anfitrion("x", tmp_path, ("lee",))
    assert a._herramienta({"nombre": "map_to_face", "h": a._objeto(s), "a": a._enc({"sketch": sk, "points": [[1, 1]]})})


def test_ancla_y_face_point_con_nan_o_inf_dan_error_claro_y_no_un_boceto_roto():
    """S5 (revisión de Fable): NaN/inf en face_point o en el ancla guardada."""
    s = api.Sesion()
    cara = _cilindro(s)
    for malo in ([float("nan"), 0, 0], [0, float("inf"), 0], [1, 2], [1, 2, 3, 4], [1e300, 0, 0]):
        r = api.llamar(s, "create_sketch", {"plane": cara, "face_point": malo})      # N1 (2 o 4 números) y N2 (1e300)
        assert not r["ok"] and r["error_kind"] == "UNSUPPORTED_ELEMENT", (malo, r)
    assert not s.doc.operaciones[-1].TIPO == "boceto"
    sk = llamar(s, "create_sketch", plane=cara, face_point=[10, 0, 30])["sketch"]["id"]
    op = next(o for o in s.doc.operaciones if o.id == sk)
    from omnicad.timeline.operaciones import ErrorOperacion, _plano_de_cara_asociada
    for malo in ([float("nan"), 3.0], [1.0, float("inf")], [1.0], 5, [1e300, 0.0]):    # una receta editada a mano
        with pytest.raises(ErrorOperacion, match="hasta 1e6"):
            _plano_de_cara_asociada(op.p["cara"], s.doc.estado_final, malo)


def test_r3_el_tope_de_elementos_cuenta_a_cualquier_hondura_el_borde_exacto_y_no_vuelca_el_valor():
    """R3 (revisión de Fable): `[{"type":"spline","points":[[0,1]]*4M}]` tardaba 6 s; 60 MB de texto volvían en el mensaje."""
    import time
    from omnicad.api import registro
    tope = registro.TOPE_ELEMENTOS_ARGUMENTO
    grande = registro._demasiado_grande
    assert not grande([0.0] * tope) and grande([0.0] * (tope + 1))                      # el borde exacto
    assert not grande([[0.0, 0.0, 0.0]] * 500_000)                                       # 500 000 puntos de 3 números: pasa
    assert grande([[0.0, 0.0, 0.0]] * 500_001)
    assert not grande({"a": [1, 2], "b": "texto", "c": None, "d": 1.5}) and not grande([]) and not grande(None)
    hondo = [0.0]
    for _ in range(5000):                                   # ni recursión ni cuelgue
        hondo = [hondo]
    assert "niveles" in grande(hondo) and not grande([[[0.0]] * 10] * 10)       # 5000 niveles: se rechaza; los normales pasan
    s = api.Sesion()
    t0 = time.perf_counter()
    r = api.llamar(s, "sketch_from_spec", {"entities": [{"type": "spline", "points": [[0, 1]] * 4_000_000}]})
    assert not r["ok"] and r["error_kind"] == "INVALID_ARGUMENTS" and "pasa de" in r["mensaje"]
    assert time.perf_counter() - t0 < 1.5
    r = api.llamar(s, "map_to_face", {"sketch": "x", "points": "a" * (registro.TOPE_TEXTO_ARGUMENTO + 1)})   # texto donde va una lista
    assert not r["ok"] and "pasa de" in r["mensaje"] and len(r["mensaje"]) < 300
    r = api.llamar(s, "map_to_face", {"sketch": "x", "points": "a" * 30_000_000})       # cabe en el tope: el error muestra unas letras
    assert not r["ok"] and r["error_kind"] == "INVALID_ARGUMENTS" and len(r["mensaje"]) < 300
    r = api.llamar(s, "map_to_face", {"sketch": "x", "points": "a" * 5_000})           # chico: el error muestra unas letras
    assert not r["ok"] and r["error_kind"] == "INVALID_ARGUMENTS" and len(r["mensaje"]) < 300
    r = api.llamar(s, "map_to_face", {"sketch": "x", "points": [[1, 2], "b" * 5_000]})
    assert not r["ok"] and len(r["mensaje"]) < 300


def test_r3_m1_una_receta_con_un_stl_de_20_mb_se_aplica_y_un_mensaje_enorme_se_recorta(tmp_path):
    """M1 (re-chequeo 3 de Fable): el tope de texto de 16 M rechazaba una receta real; ahora es el del transporte (64 MiB)."""
    import numpy as np
    from omnicad.api import registro
    assert registro.TOPE_TEXTO_ARGUMENTO == 64 * 1024 * 1024
    n = 400_000
    azar = np.random.default_rng(1)
    tri = np.zeros(n, dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
    tri["v"] = azar.random((n, 3, 3)).astype(np.float32)
    (tmp_path / "g.stl").write_bytes(b"\0" * 80 + np.uint32(n).tobytes() + tri.tobytes())
    s = api.Sesion()
    assert api.llamar(s, "insert_file", {"path": str(tmp_path / "g.stl")})["ok"]
    receta = api.llamar(s, "get_recipe", {})["result"]
    assert len(json.dumps(receta)) > 18_000_000                    # es la receta grande de verdad
    otra = api.Sesion()
    r = api.llamar(otra, "apply_recipe", {"recipe": receta})
    assert r["ok"] and r["result"]["added_steps"] == 1, r
    r = api.llamar(otra, "apply_recipe", {"recipe": {"operaciones": [], "x": "a" * 5_000}, "mode": "nada"})
    assert not r["ok"] and len(r["mensaje"]) <= registro.TOPE_MENSAJE_ERROR + 1


def test_r3_s2_textos_no_se_cae_con_anidado_hondo():
    from omnicad.api import registro
    hondo = ["hola "]
    for _ in range(5000):
        hondo = [hondo, {"k": " chau"}]
    assert sorted(set(registro._textos(hondo))) == ["chau", "hola"]
    r = api.llamar(api.Sesion(), "apply_recipe", {"recipe": {"operaciones": hondo}})      # nunca lanza
    assert r["ok"] is False


def test_r3_s1_miles_de_argumentos_desconocidos_o_una_clave_enorme_no_cuelgan_ni_se_vuelcan():
    import time
    s = api.Sesion()
    args = {f"k{i}": 0 for i in range(300_000)}
    args["x" * 5_000_000] = 1
    t0 = time.perf_counter()
    r = api.llamar(s, "get_parameters", args)
    assert not r["ok"] and r["error_kind"] == "INVALID_ARGUMENTS" and len(r["mensaje"]) <= 2001
    assert time.perf_counter() - t0 < 2


def test_r3_el_recorte_del_mensaje_deja_pasar_la_traza_de_execute_code():
    from omnicad.api import herramientas_avanzado, registro
    assert registro.TOPE_MENSAJE_ERROR > herramientas_avanzado._TRAZA_MAXIMA       # no le corta la traza que ya acota


def test_r3_final_nombrar_el_argumento_no_cuelga_con_un_valor_enorme_citado_muchas_veces():
    """Must (Fable, re-chequeo final): 565 KB de «'a0' 'a1'…» tardaban 11 s en `_nombrar_argumento`."""
    import time
    s = api.Sesion()
    llamar(s, "create_box", length=10, width=10, height=10)
    ref = " " + " ".join(f"'a{i}'" for i in range(100_000))           # unos 1,2 MB, 100 000 citas; el espacio de adelante hace que `strip` copie
    t0 = time.perf_counter()
    r = api.llamar(s, "get_physical_properties", {"bodies": [ref]})
    assert not r["ok"] and len(r["mensaje"]) <= 2001
    assert time.perf_counter() - t0 < 0.5


def test_r3_final_no_se_buscan_parecidos_en_un_texto_largo_ni_se_cae_con_20000_niveles():
    import time
    s = api.Sesion()
    llamar(s, "create_box", length=10, width=10, height=10)
    largo = "cuerpo" * 3_000_000                                        # 18 M de letras donde va el nombre de algo
    t0 = time.perf_counter()
    for nombre, args in (("get_physical_properties", {"bodies": largo}), (largo, {})):
        r = api.llamar(s, nombre, args)
        assert not r["ok"] and len(r["mensaje"]) <= 2001 and not r.get("pistas", [""])[0].startswith("¿Quisiste")
    assert time.perf_counter() - t0 < 3
    from omnicad.api.errores import cercanos
    assert cercanos("bodyy", ["body", "bodies"], 1, 0.5) == ["body"] and cercanos(largo, ["body"]) == []
    hondo = {"k": "x"}
    for _ in range(20_000):
        hondo = {"k": hondo}
    r = api.llamar(s, "find_snap_points", {"entity": hondo})
    assert not r["ok"] and r["error_kind"] == "INVALID_ARGUMENTS" and "niveles" in r["mensaje"]


def test_r3_final_la_pista_de_un_argumento_enorme_manda_a_save_document():
    s = api.Sesion()
    r = api.llamar(s, "apply_recipe", {"recipe": {"operaciones": [0] * 2_000_001}})
    assert not r["ok"] and any("save_document" in p and "open_document" in p for p in r["pistas"])


def test_r3_final_el_grafo_y_la_cli_tampoco_buscan_parecidos_en_un_texto_largo():
    """Opus (revisión de f0382d55): `run_graph` con un tipo de nodo de 60 MB tardaba 5,3 s y pedía 2,2 GB."""
    import time
    from pathlib import Path
    s = api.Sesion()
    largo = "x" * 60_000_000
    t0 = time.perf_counter()
    r = api.llamar(s, "run_graph", {"graph": {"nodos": [{"id": "a", "tipo": largo}]}})
    assert not r["ok"] and len(r["mensaje"]) <= 2001
    r = api.llamar(s, "run_graph", {"graph": {"nodos": [{"id": "a", "tipo": "numero", "entradas": {"valor": {"de": largo + ".valor"}}}]}})
    assert not r["ok"] and len(r["mensaje"]) <= 2001
    assert time.perf_counter() - t0 < 3
    cuerpo = Path(__file__).resolve().parent.parent / "omnicad"
    sueltos = [str(p.relative_to(cuerpo)) for p in cuerpo.rglob("*.py")
               if "difflib.get_close_matches" in p.read_text(encoding="utf-8") and p.name != "parecidos.py"]
    assert not sueltos, f"usá omnicad.parecidos.cercanos (tope de letras): {sueltos}"


@pytest.mark.parametrize("soporte", ["cilindro", "cono"])
def test_f3_el_texto_omni_de_8_mm_sobre_una_cara_curva_da_un_solido_valido_y_se_mide_el_tiempo(soporte):
    """F3 del plan: «OMNI» de 8 mm es un boceto de varias curvas (letras con agujero); con el mapa sale como relieve.
    Medido el 19/12 (servidor, sin carga): 0,4 s en el cilindro R=10 y 0,6 s en el cono (Extruir)."""
    import time
    from omnicad.nucleo import geometria as geo
    s = api.Sesion()
    if soporte == "cilindro":
        llamar(s, "create_cylinder", height=60, radius=10)
        selector, punto = "%CYLINDER", [10, 0, 30]
    else:
        base = llamar(s, "create_sketch", plane="XY")["sketch"]["id"]
        llamar(s, "draw_circle", sketch=base, center_x=0, center_y=0, radius=20)
        llamar(s, "extrude", sketch=base, profile=0, distance=30, taper_angle=15)
        selector, punto = "%CONE", None
    cara = llamar(s, "find_faces", selector=selector)["faces"][0]["id"]
    antes = volumen(s)
    sk = llamar(s, "create_sketch", plane=cara, face_point=punto)["sketch"]["id"]
    llamar(s, "add_text", sketch=sk, text="OMNI", x=-12, y=-4, height=8)
    perfiles = llamar(s, "get_sketch", sketch=sk)["profiles"]
    area = sum(p["area"] for p in perfiles)
    t0 = time.perf_counter()
    llamar(s, "extrude", sketch=sk, profile=list(range(len(perfiles))), distance=0.6, operation="join")
    tiempo = time.perf_counter() - t0
    assert all(geo.es_valida(c.forma) for c in s.doc.estado_final.cuerpos.values())
    # relieve de 0,6 mm sobre una cara de radio R: área · 0,6 · (1 + 0,6 / 2R); en el cono R ronda 17 a 20 mm
    esperado = area * 0.6
    assert antes < volumen(s) and volumen(s) - antes == pytest.approx(esperado * (1.03 if soporte == "cilindro" else 1.02), rel=0.03)
    assert tiempo < 10, tiempo                                        # holgura para una máquina cargada; lo medido es < 1 s


def test_f3_un_patron_de_puntos_sobre_un_cilindro_con_el_mapa_del_sdk():
    """El ejemplo de `docs/plugins/README.md`: una grilla de 10 mm de la hoja queda a 10 mm medidos sobre la cara."""
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Cylinder
    from omnicad import sdk
    from omnicad.nucleo import referencias
    forma = sdk.geo.cilindro(10, 60, (0, 0, 0))
    cara = next(c for c in referencias.subformas(forma, "cara") if BRepAdaptor_Surface(c).GetType() == GeomAbs_Cylinder)
    mapa = sdk.geo.mapa_de_cara(cara, (10, 0, 30))
    hoja = [(x, y) for x in (-15, -5, 5, 15) for y in (-10, 0, 10)]
    puntos = np.asarray(mapa.a_cara(hoja))
    assert puntos.shape == (12, 3) and np.allclose(np.hypot(puntos[:, 0], puntos[:, 1]), 10, atol=1e-6)    # todos sobre el cilindro
    assert np.allclose(np.asarray(mapa.a_hoja(puntos)), hoja, atol=1e-6)
    fila = puntos[3:6]                                                   # x = -5 y +5 en y = -10: dos puntos a 10 mm de arco
    arco = 10 * (math.atan2(puntos[6][1], puntos[6][0]) - math.atan2(fila[0][1], fila[0][0]))
    assert abs(arco) == pytest.approx(10.0, abs=1e-6)


@pytest.mark.parametrize(("radio", "se_ve"), [(40.0, True), (1000.0, False)])
def test_b1521_las_curvas_de_un_boceto_terminado_no_pasan_de_la_hoja_de_la_cara(radio, se_ve):
    """B-1521: un círculo mucho más grande que la cara (Ø20) se dibuja recortado a la hoja de la cara, como el relleno: ni a metros
    de la pieza (r1000, que no toca la hoja, no se dibuja) ni asomando arriba y abajo (r40)."""
    from omnicad.ui.visor3d import polilineas_boceto
    s = api.Sesion()
    cara = _cilindro(s)
    sk = llamar(s, "create_sketch", plane=cara, face_point=[10, 0, 30])["sketch"]["id"]
    llamar(s, "draw_circle", sketch=sk, center_x=0, center_y=0, radius=radio)
    br = s.doc.estado_final.bocetos[sk]
    assert br.caja_hoja is not None
    polis = polilineas_boceto(br)
    assert bool(polis) == se_ve                                                   # r1000 no toca la hoja (62 × 60): nada que dibujar
    if not polis:
        return
    todo = np.vstack(polis)
    assert np.hypot(todo[:, 0], todo[:, 1]).max() < 10 + 1e-3                   # sobre el cilindro, no a metros
    assert todo[:, 2].min() >= 0 - 1e-3 and todo[:, 2].max() <= 60 + 1e-3        # dentro de la altura de la cara
