"""El plugin empaquetado, instalado y usado como lo haría una persona o un agente (MCP y CLI): una pieza real, un corte,
conectores con su holgura y el deshacer en un solo paso."""
import importlib.util
import os
import sys
from pathlib import Path

import pytest
from conftest import cargar_motor
from omnicad import api, sdk
from omnicad.api import registro
from omnicad.nucleo import aislado
from omnicad.nucleo import geometria as geo
from omnicad.timeline import operaciones

CARPETA = Path(__file__).resolve().parent.parent
TIPO = "plugin_cortar_unir__cortar_unir_v1"


def _quitar_del_catalogo():
    """Saca del catálogo lo que dejó un plugin de este mismo nombre (el instalado en la PC o un test anterior)."""
    for clave in [c for c in registro._CATALOGO if c.startswith("plugin_cortar_unir__")]:
        del registro._CATALOGO[clave]
    for clave in [c for c in operaciones.TIPOS_OPERACION if c.startswith("plugin_cortar_unir__")]:
        del operaciones.TIPOS_OPERACION[clave]
    sys.modules.pop("omnicad_plugin_cortar_unir", None)


@pytest.fixture
def activo(monkeypatch, tmp_path):
    """Empaqueta el plugin, lo instala en una carpeta de datos temporal, lo autoriza y lo carga como al arrancar."""
    _quitar_del_catalogo()
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    for nombre, valor in (("COMANDOS_VISUALES", {}), ("UBICACIONES", {}), ("SIGUIENTES", {}), ("CARGADOS", {}),
                          ("ERRORES_CARGA", {}), ("_MANEJADORES", {e: [] for e in sdk.EVENTOS})):
        monkeypatch.setattr(sdk, nombre, valor)
    monkeypatch.setattr(aislado, "UMBRAL_COSTO_AISLAR_S", float("inf"))
    monkeypatch.delenv("OMNICAD_PLUGINS", raising=False)
    respuesta = api.llamar(api.Sesion(), "pack_plugin", {"folder": str(CARPETA), "output": str(tmp_path / "dist")})
    assert respuesta["ok"], respuesta
    nombre = sdk.instalar_plugin(respuesta["result"]["path"])
    os.utime(tmp_path / "plugins" / f"{nombre}.whl", (1_700_000_000, 1_700_000_000))
    sdk.guardar_autorizados([nombre])
    sdk._cargar_plugins(registro.herramienta, registro._CATALOGO, operaciones)
    assert "cortar_unir" not in sdk.ERRORES_CARGA and "cortar_unir" in sdk.CARGADOS, sdk.ERRORES_CARGA
    yield
    _quitar_del_catalogo()


def _con():
    """El módulo de conectores, desde la carpeta: el plugin instalado corre en otro proceso y acá no se importa."""
    return cargar_motor().conectores


def _llamar(sesion, nombre, **argumentos):
    respuesta = api.llamar(sesion, nombre, argumentos)
    assert respuesta["ok"], respuesta
    return respuesta["result"]


def _falla(sesion, nombre, **argumentos):
    respuesta = api.llamar(sesion, nombre, argumentos)
    assert not respuesta["ok"], respuesta
    return respuesta


def _volumenes(sesion):
    """[(nombre, volumen)] de cada sólido, en el orden del documento (dos cuerpos pueden llamarse igual)."""
    return [(c.nombre, geo.volumen(c.forma)) for c in sesion.doc.estado_final.cuerpos.values() if c.tipo == "solido"]


def _solo_volumenes(sesion):
    return [v for _n, v in _volumenes(sesion)]


def _caja(sesion, largo=120, ancho=60, alto=40):
    _llamar(sesion, "create_box", length=largo, width=ancho, height=alto, anchor="center", name="Pieza")
    return largo * ancho * alto


def test_corta_por_plano_y_suma_volumenes(activo):
    s = api.Sesion()
    v0 = _caja(s)
    r = _llamar(s, "plugin_cortar_unir__split_and_connect", cut="YZ", piece="Pieza",
                joint_type="clavija_integral", width="8 mm", depth="8 mm", clearance="0.1 mm")
    assert r["type"] == TIPO and len(r["new_bodies"]) == 1
    vols = _volumenes(s)
    assert len(vols) == 2
    pz = _con().construir("clavija_integral", 8.0, 8.0, 0.1)         # lo que se agrega y lo que se vacía, por conector
    esp = 2 * (geo.volumen(pz.unir_A) - geo.volumen(pz.cortar_B))
    assert sum(v for _n, v in vols) == pytest.approx(v0 + esp, abs=1.0)
    assert all(geo.es_valida(c.forma) for c in s.doc.estado_final.cuerpos.values())


def test_deshacer_en_un_solo_paso(activo):
    s = api.Sesion()
    _caja(s)
    antes = _volumenes(s)
    _llamar(s, "plugin_cortar_unir__split_and_connect", cut="YZ", piece="Pieza", joint_type="riel", width="10 mm",
            depth="6 mm", clearance="0.1 mm")
    assert len(_volumenes(s)) == 2
    _llamar(s, "undo")
    assert _solo_volumenes(s) == pytest.approx([v for _n, v in antes])


TIPOS = ("clavija_suelta", "clavija_integral", "iman", "cruz", "lengueta", "llave_suelta", "riel", "bayoneta", "encastre")
MEDIDAS = {"lengueta": (12, 6), "bayoneta": (12, 8), "encastre": (12, 6)}      # (ancho, profundidad) que cada tipo admite


def test_todos_los_conectores_dan_partes_validas(activo):
    for tipo in TIPOS:
        s = api.Sesion()
        v0 = _caja(s)
        ancho, prof = MEDIDAS.get(tipo, (10, 6))
        _llamar(s, "plugin_cortar_unir__split_and_connect", cut="XZ", piece="Pieza", joint_type=tipo,
                width=f"{ancho} mm", depth=f"{prof} mm", clearance="0.1 mm")
        cuerpos = [c for c in s.doc.estado_final.cuerpos.values() if c.tipo == "solido"]
        assert len(cuerpos) >= 2, tipo
        assert all(geo.es_valida(c.forma) for c in cuerpos), tipo
        assert sum(geo.volumen(c.forma) for c in cuerpos) > 0.9 * v0, tipo


def test_sueltas_se_agregan_como_cuerpos_aparte(activo):
    s = api.Sesion()
    _caja(s)
    _llamar(s, "plugin_cortar_unir__split_and_connect", cut="YZ", piece="Pieza", joint_type="clavija_suelta",
            width="8 mm", depth="8 mm", clearance="0.1 mm")
    nombres = sorted(n for n, _v in _volumenes(s))
    assert nombres.count("Tarugo 1") == 1 and nombres.count("Tarugo 2") == 1 and "Pieza" in nombres and "Pieza (parte B)" in nombres


def test_corte_por_linea_de_boceto(activo):
    s = api.Sesion()
    _caja(s)
    _llamar(s, "create_sketch", plane="XY", name="Corte")
    linea = _llamar(s, "draw_line", start_x=0, start_y=-40, end_x=0, end_y=40, sketch="Corte")
    curva = linea["entities"][0]["id"]
    r = _llamar(s, "plugin_cortar_unir__split_and_connect", cut={"sketch": "Corte", "curve": curva}, piece="Pieza",
                joint_type="riel", width="10 mm", depth="6 mm", clearance="0.1 mm")
    assert r["type"] == TIPO
    assert len(_volumenes(s)) == 2


def test_recalcula_al_cambiar_un_parametro(activo):
    s = api.Sesion()
    _caja(s)
    _llamar(s, "create_parameter", name="corte", expression="40 mm")
    _llamar(s, "plugin_cortar_unir__split_and_connect", cut="YZ", piece="Pieza", position="corte",
            joint_type="clavija_integral", width="8 mm", depth="6 mm", clearance="0.1 mm")
    chico = min(_solo_volumenes(s))
    _llamar(s, "set_parameter", name="corte", expression="10 mm")
    assert min(_solo_volumenes(s)) > chico        # el plano se acercó al centro: la parte chica creció


def test_mide_la_holgura_pedida(activo):
    s = api.Sesion()
    _caja(s)
    _llamar(s, "plugin_cortar_unir__split_and_connect", cut="YZ", piece="Pieza",
            joint_type="clavija_suelta", width="8 mm", depth="8 mm", clearance="0.2 mm")
    cuerpos = list(s.doc.estado_final.cuerpos.values())
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    primera = next(c for c in cuerpos if c.nombre.startswith("Tarugo"))
    parte_b = next(c for c in cuerpos if c.nombre == "Pieza (parte B)")
    d = BRepExtrema_DistShapeShape(primera.forma, parte_b.forma)
    d.Perform()
    assert d.Value() == pytest.approx(0.2, abs=0.01)     # lo que hay entre la clavija y la pared del agujero


@pytest.mark.parametrize("campo,valor", [("width", "0 mm"), ("width", "-5 mm"), ("width", "9999 mm"), ("depth", "0 mm"),
                                          ("depth", "500 mm"), ("clearance", "-1 mm"), ("clearance", "50 mm")])
def test_valores_raros_no_rompen_el_documento(activo, campo, valor):
    s = api.Sesion()
    _caja(s)
    antes = _volumenes(s)
    args = {"cut": "YZ", "piece": "Pieza", "joint_type": "clavija_integral", "width": "8 mm", "depth": "6 mm",
            "clearance": "0.1 mm", campo: valor}
    r = api.llamar(s, "plugin_cortar_unir__split_and_connect", args)
    assert not r["ok"] and r["mensaje"]                                  # un valor así se rechaza, con su motivo
    assert _volumenes(s) == pytest.approx(antes)                         # y el documento queda como estaba


def test_sin_corte_ni_pieza_dice_que_falta(activo):
    s = api.Sesion()
    _llamar(s, "create_box", length=20, width=20, height=20, name="A")
    _llamar(s, "create_box", length=20, width=20, height=20, x=50, name="B")
    r = _falla(s, "plugin_cortar_unir__split_and_connect", cut="XY")
    assert "pieza" in r["mensaje"].lower()


def test_plano_fuera_de_la_pieza(activo):
    s = api.Sesion()
    _caja(s)
    r = _falla(s, "plugin_cortar_unir__split_and_connect", cut="YZ", piece="Pieza", position="500 mm")
    assert "no corta" in r["mensaje"].lower()


def test_verifica_la_impresion_sin_soportes(activo):
    s = api.Sesion()
    topes = {"clavija_integral": 0.5, "iman": 0.5, "cruz": 0.5, "lengueta": 0.5, "llave_suelta": 31, "riel": 31,
             "clavija_suelta": 45, "bayoneta": 45, "encastre": 45}
    for tipo, tope in topes.items():
        ancho, prof = MEDIDAS.get(tipo, (10, 6))
        r = _llamar(s, "plugin_cortar_unir__check_joint_printability", joint_type=tipo, width=ancho, depth=prof,
                    clearance=0.1)
        assert r["prints_without_supports"] is True and r["worst_angle_deg"] <= tope, tipo
        assert set(r["angles_deg"])


def test_holgura_por_defecto_es_la_de_fabrica(activo):
    """Sin holgura, el MCP usa la de fábrica (0,10 mm): da lo mismo que pedirla."""
    a, b = api.Sesion(), api.Sesion()
    for s, extra in ((a, {}), (b, {"clearance": "0.1 mm"})):
        _caja(s)
        _llamar(s, "plugin_cortar_unir__split_and_connect", cut="YZ", piece="Pieza", joint_type="clavija_integral",
                width="8 mm", depth="6 mm", **extra)
    assert _solo_volumenes(a) == pytest.approx(_solo_volumenes(b))


def test_la_tarjeta_siempre_deja_elegir_la_pieza(activo):
    """«Pieza» nunca se oculta (al ocultarse se descartaba su valor y con 2 sólidos no se podía cortar ni editar), se
    ve entre los 5 primeros campos y el renglón bajo el mosaico dice qué es cada unión."""
    campos = sdk.COMANDOS_VISUALES[TIPO][1]
    claves = [c[0] for c in campos]
    assert "visible_si" not in dict(campos[claves.index("pieza")][3]) and claves.index("pieza") < 5
    tipo = dict(campos[claves.index("tipo")][3])
    assert all(tipo["grupo_hint"]({"tipo": t}) for t in tipo["opciones"]) and tipo["grupo"] == "Unión"


def test_corta_una_de_dos_piezas_y_se_edita(activo):
    """Con 2 sólidos hay que nombrar la pieza: cortar la segunda por id y volver a editar el paso sigue andando."""
    s = api.Sesion()
    _caja(s)
    _llamar(s, "create_box", length=50, width=50, height=30, anchor="center", name="Otra")
    ids = {c.nombre: k for k, c in s.doc.estado_final.cuerpos.items()}
    _falla(s, "plugin_cortar_unir__split_and_connect", cut="YZ", joint_type="riel", width="8 mm", depth="6 mm")
    r = _llamar(s, "plugin_cortar_unir__split_and_connect", cut="YZ", piece=ids["Otra"], joint_type="clavija_suelta",
                width="6 mm", depth="6 mm")
    nombres = sorted(n for n, _v in _volumenes(s))
    assert "Otra (parte B)" in nombres and nombres.count("Tarugo 1") == 1 and "Pieza" in nombres
    _llamar(s, "edit_feature", feature=r["id"], params={"tipo": "riel", "ancho": "8 mm", "pieza": ids["Otra"]})
    assert "Tarugo 1" not in [n for n, _v in _volumenes(s)]


def _cortar_caja(s, **kw):
    args = {"cut": "YZ", "piece": "Pieza", "joint_type": "clavija_integral", "width": "6 mm", "depth": "6 mm",
            "clearance": "0.1 mm"} | kw
    return _llamar(s, "plugin_cortar_unir__split_and_connect", **args)


def test_mas_conectores_en_fila_a_distancia_exacta(activo):
    """120 x 60 x 40, corte YZ: la sección mide 60 x 40; cuatro conectores a 12 mm entre centros, en fila."""
    s = api.Sesion()
    _caja(s)
    _cortar_caja(s, count=4, spacing="12 mm")
    assert len(_volumenes(s)) == 2 and all(geo.es_valida(c.forma) for c in s.doc.estado_final.cuerpos.values())
    pz = _con().construir("clavija_integral", 6.0, 6.0, 0.1)
    esp = 4 * (geo.volumen(pz.unir_A) - geo.volumen(pz.cortar_B))
    assert sum(_solo_volumenes(s)) == pytest.approx(120 * 60 * 40 + esp, abs=1.0)


def test_separacion_muy_chica_falla_con_motivo(activo):
    s = api.Sesion()
    _caja(s)
    r = _falla(s, "plugin_cortar_unir__split_and_connect", cut="YZ", piece="Pieza", count=3, spacing="3 mm",
               joint_type="clavija_integral", width="6 mm", depth="6 mm")
    assert "Separación mínima" in r["mensaje"] and len(_volumenes(s)) == 1


def test_puntos_elegidos_a_distintas_distancias_por_mcp(activo):
    """Tres puntos de boceto separados 9 y 17 mm: un conector en cada uno, sin repartir nada solo."""
    s = api.Sesion()
    v0 = _caja(s)
    _llamar(s, "create_sketch", plane="YZ", name="Lugares")
    ref, puntos = None, []
    for x in (-12, -3, 14):
        r = _llamar(s, "draw_point", x=x, y=20, sketch="Lugares")
        ref = r["sketch"]["id"]
        puntos.append({"tipo": "punto_boceto", "boceto": ref, "punto": r["points"][-1]})
    r = _cortar_caja(s, points=puntos)
    assert r["type"] == TIPO and len(_volumenes(s)) == 2
    pz = _con().construir("clavija_integral", 6.0, 6.0, 0.1)
    esp = 3 * (geo.volumen(pz.unir_A) - geo.volumen(pz.cortar_B))
    assert sum(_solo_volumenes(s)) == pytest.approx(v0 + esp, abs=1.0)


def test_conector_propio_es_cualquier_cuerpo(activo):
    s = api.Sesion()
    _caja(s)
    _llamar(s, "create_box", length=10, width=10, height=20, anchor="center", name="Mi conector", x=200)
    _cortar_caja(s, joint_type="propio", connector="Mi conector", width="8 mm", depth="6 mm")
    nombres = [n for n, _v in _volumenes(s)]
    assert "Pieza (parte B)" in nombres and any(n.startswith("Conector ") for n in nombres)      # las piezas nuevas, no solo tu cuerpo
    assert all(geo.es_valida(c.forma) for c in s.doc.estado_final.cuerpos.values())
    _falla(s, "plugin_cortar_unir__split_and_connect", cut="YZ", piece="Pieza", joint_type="propio",
           width="8 mm", depth="6 mm")                              # sin cuerpo conector


def test_la_tarjeta_nueva_pone_lo_justo_a_la_vista(activo):
    campos = sdk.COMANDOS_VISUALES[TIPO][1]
    claves = [c[0] for c in campos]
    assert claves[:5] == ["pieza", "corte", "tipo", "ancho", "profundidad"]          # los 5 visibles
    extras = {c[0]: dict(c[3]) for c in campos}
    assert extras["cantidad"]["maximo"] == 12 and extras["cantidad"]["grupo"] == "Colocación"
    ver = extras["distancia"]["visible_si"]
    assert ver({"tipo": "clavija_suelta", "cantidad": 3}) and not ver({"tipo": "clavija_suelta", "cantidad": 1})
    assert not ver({"tipo": "riel", "cantidad": 3})
    assert extras["cantidad"]["visible_si"]({"tipo": "propio"})


def test_la_previa_dice_la_condicion_de_sin_soportes():
    """B-2561: el renglón dice cómo apoyar las partes, y avisa cuando una queda con dos caras de corte."""
    carpeta = CARPETA / "omnicad_plugin_cortar_unir"
    spec = importlib.util.spec_from_file_location("cu_tarjeta", carpeta / "__init__.py",
                                                  submodule_search_locations=[str(carpeta)])
    modulo = sys.modules["cu_tarjeta"] = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    vista = modulo.vista
    s = api.Sesion()
    _caja(s)
    valores = {"pieza": "", "corte": {"tipo": "plano", "id": "YZ"}, "tipo": "clavija_suelta", "ancho": 8.0, "profundidad": 6.0, "holgura": 0.1,
               "cantidad": 2, "puntos": [], "conector": "", "invertir": False, "distancia": 0.0, "posicion": 0.0}
    textos = [getattr(d, "texto", "") for d in vista(valores, s.doc.estado_final.copia())]
    assert "✓ Sin soportes si imprimís cada parte con el corte arriba" in textos, textos
    s.doc.agregar(modulo.CortarUnir("c1", corte=valores["corte"]))
    pieza = next(c.id for c in s.doc.estado_final.cuerpos.values() if "Tarugo" not in c.nombre)
    textos = [getattr(d, "texto", "") for d in vista({**valores, "pieza": pieza, "position": -20.0, "posicion": -20.0},
                                                     s.doc.estado_final.copia())]
    assert "La parte con 2 cortes pide soporte en una de esas caras" in textos, textos


def test_unir_dos_piezas_en_un_solo_paso(activo):
    s = api.Sesion()
    _llamar(s, "create_box", length=40, width=40, height=30, anchor="corner", name="Columna")
    _llamar(s, "create_box", length=40, width=40, height=20, anchor="corner", z=30, operation="new_body", name="Tapa")
    antes, pasos = _solo_volumenes(s), len(s.doc.operaciones)
    ids = [c.id for c in s.doc.estado_final.cuerpos.values()]
    _llamar(s, "plugin_cortar_unir__connect_bodies", piece_a=ids[0], piece_b=ids[1], joint_type="clavija_integral",
            count=2, spacing="14 mm")
    despues = _solo_volumenes(s)
    assert len(s.doc.operaciones) == pasos + 1
    assert despues[0] > antes[0] and despues[1] < antes[1]           # perno en la columna, hueco en la tapa
    _llamar(s, "undo")
    assert _solo_volumenes(s) == pytest.approx(antes)
    _llamar(s, "plugin_cortar_unir__connect_bodies", piece_a=ids[0], piece_b=ids[1], swap=True,
            joint_type="clavija_integral")
    assert _solo_volumenes(s)[1] > antes[1]
    _falla(s, "run_operation", type="plugin_cortar_unir__unir_piezas_v1", params={"pieza_a": ids[0], "pieza_b": ids[0]})


def test_check_joint_printability_valida_los_valores(activo):
    s = api.Sesion()
    for malo in ({"width": 0}, {"width": -5}, {"width": 1e9}, {"depth": -1}, {"clearance": -1}, {"width": float("nan")}):
        r = _falla(s, "plugin_cortar_unir__check_joint_printability", joint_type="clavija_suelta", **malo)
        assert r["error_kind"] == "INVALID_ARGUMENTS" and "Bnd_Box" not in r["mensaje"], (malo, r)


def test_cortar_dos_veces_no_repite_nombres(activo):
    s = api.Sesion()
    _caja(s)
    _cortar_caja(s, joint_type="clavija_suelta")
    _cortar_caja(s, cut="XZ", joint_type="clavija_suelta")
    nombres = [n for n, _v in _volumenes(s)]
    assert len(nombres) == len(set(nombres)), nombres


def test_el_conector_propio_no_puede_ser_la_pieza(activo):
    s = api.Sesion()
    _caja(s)
    r = _falla(s, "plugin_cortar_unir__split_and_connect", cut="YZ", piece="Pieza", joint_type="propio",
               width="8 mm", depth="6 mm", connector="Pieza")
    assert "pieza" in r["mensaje"].lower()


def test_la_lengueta_de_fabrica_entra_con_aviso(activo):
    s = api.Sesion()
    _caja(s)
    r = _cortar_caja(s, joint_type="lengueta", width="8 mm", depth="8 mm")
    assert r["status"] == "aviso" and "lengüeta" in r["message"].lower(), r         # se achica el alto y lo avisa
    assert len(_volumenes(s)) == 2


# ------------------------------------------------------------------ B-2556: una mitad queda en 2 o más pedazos
def _u(s, ancho, huecos, alto):
    """Peine visto desde arriba: caja `ancho` × 80 × `alto` con ranuras de 40 mm en y > 0; `huecos` = [(x, ancho)]."""
    _llamar(s, "create_box", length=ancho, width=80, height=alto, name="Pieza")
    for x, largo in huecos:
        _llamar(s, "create_box", length=largo, width=40, height=alto, x=x, y=20, operation="cut", target="Pieza")


def _solidos(s):
    return [c for c in s.doc.estado_final.cuerpos.values() if c.tipo == "solido" and c.nombre != "Mi conector"]


def _sin_choques(s, caso):
    from itertools import combinations
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
    cuerpos = _solidos(s)
    assert all(geo.es_valida(c.forma) for c in cuerpos), caso
    for a, b in combinations(cuerpos, 2):
        v = geo.volumen(BRepAlgoAPI_Common(a.forma, b.forma).Shape())
        assert v == pytest.approx(0, abs=1e-3), (caso, a.nombre, b.nombre, v)


@pytest.mark.parametrize("swap", [False, True])
@pytest.mark.parametrize("ancho,huecos,esperado", [(100, [(0, 60)], 167941.26), (160, [(-30, 30), (30, 30)], 311911.89)])
def test_u_partida_cada_pata_lleva_su_agujero(activo, ancho, huecos, esperado, swap):
    s = api.Sesion()
    _u(s, ancho, huecos, 30)
    _llamar(s, "plugin_cortar_unir__split_and_connect", cut="XZ", position=-10, joint_type="clavija_suelta",
            width=4, depth=4, count=1, clearance=0.1, swap=swap)
    _sin_choques(s, swap)
    assert sum(_solo_volumenes(s)) == pytest.approx(esperado, abs=0.01)
    nombres = [n for n, _v in _volumenes(s)]
    assert sum(n.startswith("Tarugo") for n in nombres) == len(huecos) + 1        # uno por pata


@pytest.mark.parametrize("swap", [False, True])
@pytest.mark.parametrize("patas", [2, 3])
@pytest.mark.parametrize("tipo", [*TIPOS, "propio"])
def test_u_partida_con_cada_conector(activo, tipo, patas, swap):
    """El documento queda con el mismo material que calcula el motor sobre la pieza entera, y nada se pisa."""
    s = api.Sesion()
    _u(s, 200, [(0, 100)] if patas == 2 else [(-37.5, 25), (37.5, 25)], 60)
    pieza = next(c for c in _solidos(s)).forma
    extra, conector = {}, None
    if tipo == "propio":
        _llamar(s, "create_box", length=10, width=10, height=20, name="Mi conector", x=400)
        conector = next(c for c in s.doc.estado_final.cuerpos.values() if c.nombre == "Mi conector").forma
        extra = {"connector": "Mi conector"}
    ancho, prof = MEDIDAS.get(tipo, (6, 4))
    _llamar(s, "plugin_cortar_unir__split_and_connect", cut="XZ", piece="Pieza", position=-10, joint_type=tipo,
            width=ancho, depth=prof, count=2, clearance=0.1, swap=swap, **extra)
    _sin_choques(s, tipo)
    motor = cargar_motor()
    # XZ tiene normal -Y: position -10 es el plano y = +10
    res = motor.dividir(pieza, (0, 10, 0), (0, -1, 0), tipo, ancho, prof, 0.1, 2, conector=conector, invertir=swap)
    assert motor.n_solidos(res.B if swap else res.A) == patas
    esperado = sum(motor.volumen(f) for f in (res.A, res.B, *(f for _n, f in res.sueltas)))
    assert sum(geo.volumen(c.forma) for c in _solidos(s)) == pytest.approx(esperado, abs=0.01)


def test_u_con_una_pata_sin_lugar_no_lleva_nada_y_avisa(activo):
    """Patas de 30 y 5 mm: la fina no admite conector; queda entera, sin avisos de «la herramienta no toca»."""
    s = api.Sesion()
    _u(s, 100, [(12.5, 65)], 30)
    r = _llamar(s, "plugin_cortar_unir__split_and_connect", cut="XZ", position=-10, joint_type="clavija_integral",
                width=4, depth=4, count=1, clearance=0.1)
    _sin_choques(s, "pata fina")
    assert "muy chica" in r["message"] and "no toca" not in r["message"], r
    assert min(_solo_volumenes(s)) == pytest.approx(5 * 30 * 30)
