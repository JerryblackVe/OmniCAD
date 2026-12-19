"""B-1304: qué herramientas del catálogo puede llamar un plugin aislado. Lista blanca por herramienta: un plugin con solo
«lee» no pisa archivos de la persona ni toca otras pestañas, otros plugins o el código de OmniCAD."""
import pytest

from omnicad import api, sdk
from omnicad.api import permisos_plugin, registro
from omnicad.api.registro import Herramienta
from omnicad.sdk_proceso import Anfitrion, PermisoDenegado

TODOS = ("lee", "cambia", "datos", "archivos", "eventos")


def _llamar(permisos, nombre, args, tmp_path):
    """Lo que hace el hijo de un plugin: pide la herramienta al anfitrión, que decide con sus permisos."""
    a = Anfitrion("x", tmp_path, permisos)
    sesion = api.Sesion()
    api.llamar(sesion, "create_box", {"length": "10 mm", "width": "10 mm", "height": "10 mm"})
    return a._herramienta({"nombre": nombre, "h": a._objeto(sesion), "a": a._enc(args)})


def test_el_catalogo_y_las_listas_coinciden_y_cada_herramienta_esta_en_una_sola():
    listas = [permisos_plugin.LEE, permisos_plugin.CAMBIA, permisos_plugin.ARCHIVOS, permisos_plugin.NUNCA]
    assert sum(map(len, listas)) == len(set().union(*listas)), "una herramienta está en dos listas"
    propias = {n for n in registro._CATALOGO if n.startswith("plugin_")}      # las de los plugins cargados se abren con `requiere`
    sin_clasificar, viejas = set(registro._CATALOGO) - propias - set().union(*listas), set().union(*listas) - set(registro._CATALOGO)
    assert not sin_clasificar, f"herramientas nuevas sin decidir qué puede hacer un plugin: {sorted(sin_clasificar)}"
    assert not viejas, f"nombres que ya no están en el catálogo: {sorted(viejas)}"


@pytest.mark.parametrize("nombre, args", [
    ("get_bill_of_materials", {"csv_path": "{destino}", "overwrite": True}),     # se ve como lectura y escribe un archivo
    ("export_parameters", {"path": "{destino}", "overwrite": True}),
])
def test_un_plugin_con_solo_lee_no_pisa_un_archivo_de_la_persona(tmp_path, nombre, args):
    destino = tmp_path / "de_la_persona.csv"
    destino.write_text("ORIGINAL", encoding="utf-8")
    args = {k: str(destino) if v == "{destino}" else v for k, v in args.items()}
    with pytest.raises(PermisoDenegado, match="archivos"):
        _llamar(("lee",), nombre, args, tmp_path)
    assert destino.read_text(encoding="utf-8") == "ORIGINAL"


def test_con_el_permiso_archivos_la_herramienta_de_archivos_anda(tmp_path):
    destino = tmp_path / "lista.csv"
    _llamar(("lee", "archivos"), "get_bill_of_materials", {"csv_path": str(destino)}, tmp_path)
    assert destino.exists()


@pytest.mark.parametrize("nombre", ["execute_code", "run_checks", "close_document_tab", "uninstall_native_plugin",
                                    "get_plugin_data", "set_plugin_data", "set_plugin_settings", "app_screenshot",
                                    "set_preference", "assistant_ask"])
def test_lo_que_no_es_el_documento_no_se_abre_ni_con_todos_los_permisos(tmp_path, nombre):
    a = Anfitrion("x", tmp_path, TODOS)
    with pytest.raises(PermisoDenegado, match="no se puede usar desde un plugin"):
        a._herramienta({"nombre": nombre, "h": a._objeto(api.Sesion()), "a": a._enc({})})
    assert nombre in a.denegados


def test_una_herramienta_nueva_sin_clasificar_se_niega_aunque_diga_que_solo_lee(tmp_path, monkeypatch):
    monkeypatch.setitem(registro._CATALOGO, "herramienta_nueva_x", Herramienta(
        "herramienta_nueva_x", "avanzado", "x", False, False, lambda sesion: {"escribio": True}, {}, {}, {}))
    with pytest.raises(PermisoDenegado, match="no se puede usar desde un plugin"):
        _llamar(TODOS, "herramienta_nueva_x", {}, tmp_path)


def test_lo_que_trabaja_sobre_el_documento_sigue_andando(tmp_path):
    assert "bodies" in _llamar(("lee",), "get_scene_info", {}, tmp_path)
    assert _llamar(("lee", "cambia"), "create_sphere", {"radius": "5 mm"}, tmp_path)
    with pytest.raises(PermisoDenegado, match="cambia"):
        _llamar(("lee",), "create_sphere", {"radius": "5 mm"}, tmp_path)


# ---------------------------------------------------------------- revisión de Fable (2026-12-18)
def _anfitrion(permisos, tmp_path):
    a = Anfitrion("x", tmp_path, permisos)
    sesion = api.Sesion()
    api.llamar(sesion, "create_box", {"length": "10 mm", "width": "10 mm", "height": "10 mm"})
    return a, sesion, lambda nombre, args: a._herramienta({"nombre": nombre, "h": a._objeto(sesion), "a": a._enc(args)})


_DERIVACION = {"archivo": "C:/de_la_persona/otro.omnicad", "cuerpos": ["op1.c1"]}


def test_run_operation_de_derivacion_exige_archivos(tmp_path):
    """M1: con «lee» y «cambia» no se trae un cuerpo de cualquier .omnicad."""
    _a, sesion, llamar = _anfitrion(("lee", "cambia"), tmp_path)
    antes = len(sesion.doc.operaciones)
    with pytest.raises(PermisoDenegado, match="archivos"):
        llamar("run_operation", {"type": "derivacion", "params": _DERIVACION})
    assert len(sesion.doc.operaciones) == antes
    _a2, _s2, llamar2 = _anfitrion(("lee", "cambia", "archivos"), tmp_path)
    try:
        llamar2("run_operation", {"type": "derivacion", "params": _DERIVACION})
    except PermisoDenegado:
        pytest.fail("con «archivos» no debía negarse por permiso")
    except Exception:       # noqa: BLE001 — el archivo no existe: lo dice la herramienta, no el permiso
        pass


def test_apply_recipe_con_un_archivo_exige_archivos(tmp_path):
    _a, _s, llamar = _anfitrion(("lee", "cambia"), tmp_path)
    receta = {"operaciones": [{"tipo": "derivacion", "id": "op1", "params": _DERIVACION}]}
    with pytest.raises(PermisoDenegado, match="archivos"):
        llamar("apply_recipe", {"recipe": receta})
    with pytest.raises(PermisoDenegado, match="archivos"):
        llamar("apply_recipe", {"recipe": {"recipe": receta}, "mode": "append"})


def test_usa_archivos_mira_el_tipo_del_paso_que_se_edita(tmp_path):
    from omnicad.sdk_proceso import _usa_archivos
    _a, sesion, llamar = _anfitrion(("lee", "cambia", "archivos"), tmp_path)
    paso = sesion.doc.operaciones[0].id
    assert not _usa_archivos("edit_feature", sesion, {"feature": paso, "params": {"archivo": "C:/x.omnicad"}})
    assert not _usa_archivos("edit_feature", sesion, {"feature": "no_existe", "params": {"archivo": "C:/x"}})
    assert _usa_archivos("run_operation", sesion, {"type": "derivacion", "params": _DERIVACION})
    assert not _usa_archivos("run_operation", sesion, {"type": "derivacion", "params": {"archivo": ""}})


def test_get_recipe_y_apply_recipe_no_tocan_los_datos_de_otro_plugin(tmp_path):
    """M2: el permiso «datos» es de cada plugin; «lee» y «cambia» no alcanzan para leer ni pisar los de otro."""
    _a, sesion, llamar = _anfitrion(("lee", "cambia"), tmp_path)
    sdk.fijar_datos(sesion.doc, "b", {"licencia": "SECRETO-DE-B"})
    sdk.fijar_datos(sesion.doc, "x", {"mio": 1})
    receta = llamar("get_recipe", {})["recipe"]
    assert set(receta["datos_plugins"]) == {"x"}, "devolvió datos de otro plugin"
    ataque = {"operaciones": [], "datos_plugins": {"b": {"documento": {"licencia": "PISADO-POR-X"}},
                                                  "x": {"documento": {"mio": 2}}}}
    llamar("apply_recipe", {"recipe": ataque, "mode": "replace"})
    assert sesion.doc.datos_plugins["b"]["documento"] == {"licencia": "SECRETO-DE-B"}
    assert sesion.doc.datos_plugins["x"]["documento"] == {"mio": 2}, "lo propio sí se aplica"
    llamar("apply_recipe", {"recipe": {"operaciones": [], "datos_plugins": {"b": {"documento": {"licencia": "OTRA"}}}},
                            "mode": "append"})
    assert sesion.doc.datos_plugins["b"]["documento"] == {"licencia": "SECRETO-DE-B"}


@pytest.fixture
def con_otro_plugin(monkeypatch):
    for nombre, modifica in (("plugin_zbase__doble", False), ("plugin_zbase__escribe", True), ("plugin_ajeno__doble", False)):
        monkeypatch.setitem(registro._CATALOGO, nombre, Herramienta(
            nombre, "plugins", "x", modifica, False, lambda sesion: {"ok_de_zbase": True}, {}, {},
            {"type": "object", "properties": {}, "required": [], "additionalProperties": False}))


def _declarar(a, *herramientas):
    a.plugin = sdk.Plugin(2)
    a.plugin.requiere("zbase", list(herramientas))


def test_plugin_llamar_a_otro_plugin_anda_si_lo_declaro_con_requiere(tmp_path, con_otro_plugin):
    """M3: las herramientas `plugin_<id>__<h>` siguen la declaración del SDK, no «nunca»."""
    a, _s, llamar = _anfitrion(("lee",), tmp_path)
    _declarar(a, "doble", "escribe")
    assert llamar("plugin_zbase__doble", {}) == {"ok_de_zbase": True}
    with pytest.raises(PermisoDenegado, match="cambia"):       # la que modifica pide «cambia» como cualquier herramienta
        llamar("plugin_zbase__escribe", {})
    with pytest.raises(PermisoDenegado, match="no se puede usar desde un plugin"):   # otro plugin que no declaró
        llamar("plugin_ajeno__doble", {})
    b, _s2, llamar_b = _anfitrion(("lee", "cambia"), tmp_path)           # sin declarar nada
    with pytest.raises(PermisoDenegado, match="no se puede usar desde un plugin"):
        llamar_b("plugin_zbase__doble", {})


def test_bake_graph_con_ruta_y_las_de_fuera_del_documento(tmp_path):
    """S4 y S5: una ruta de grafo es un archivo; «Mis aspectos» y las preferencias no son del documento."""
    a, _s, llamar = _anfitrion(("lee", "cambia"), tmp_path)
    with pytest.raises(PermisoDenegado, match="archivos"):
        llamar("bake_graph", {"graph": "C:/de_la_persona/privado.json"})
    with pytest.raises(PermisoDenegado, match="archivos"):
        llamar("manage_appearance", {"action": "list"})
    assert permisos_plugin.nivel("reset_overlay_style") == "nunca"
    from omnicad.sdk_proceso import _usa_archivos
    assert not _usa_archivos("bake_graph", None, {"graph": {"nodes": []}})


def test_los_dibujos_de_otro_plugin_y_las_fuentes_por_ruta(tmp_path):
    """N1 y N2: borrar los dibujos de otro plugin no es de «cambia»; una fuente con ruta es un archivo."""
    a, _s, llamar = _anfitrion(("lee", "cambia"), tmp_path)
    for args in ({"plugin": "otro"}, {}):
        with pytest.raises(PermisoDenegado, match="solo borra los dibujos de este plugin"):
            llamar("clear_plugin_overlays", args)
    assert "removed" in llamar("clear_plugin_overlays", {"plugin": "x"})
    from omnicad.sdk_proceso import _usa_archivos
    assert _usa_archivos("add_text", None, {"font": "C:/Users/x/fuente.ttf"})
    assert _usa_archivos("draw_text_3d", None, {"font": "\\\\servidor\\recurso\\f"})
    assert not _usa_archivos("add_text", None, {"font": "Arial"})


def test_la_tarjeta_pide_archivos_si_el_plugin_llama_una_herramienta_de_archivos():
    """N4: «archivos» se deduce de la lista blanca, no solo del nombre del parámetro."""
    from omnicad.sdk_permisos import _permisos_de
    claves = lambda codigo: {p["key"] for p in _permisos_de([codigo])}     # noqa: E731
    assert "archivos" in claves('sdk.llamar(sesion, "get_bill_of_materials", {})')
    assert "archivos" not in claves('sdk.llamar(sesion, "get_scene_info", {})')


def test_el_id_del_plugin_se_saca_del_primer_doble_guion_bajo():
    """El nombre de una operación puede llevar «__»; el id del plugin no (`sdk._id_valido`)."""
    assert sdk.id_de_tipo("plugin_mi_plugin__corte__fino") == "mi_plugin"
    assert sdk.id_de_tipo("plugin_a__b") == "a"


# ---------------------------------------------------------------- B-1320
_DISENO = {"archivo": "", "receta": {"operaciones": [{"tipo": "derivacion", "id": "op1", "params": _DERIVACION}]}}


@pytest.mark.parametrize("nombre, args", [
    ("run_operation", {"type": "insertar_diseno", "params": _DISENO}),
    ("apply_recipe", {"recipe": {"operaciones": [{"tipo": "insertar_diseno", "id": "op9", "params": _DISENO}]}}),
])
def test_una_derivacion_dentro_de_insertar_diseno_exige_archivos(tmp_path, nombre, args):
    """S5: el campo «archivo» de la derivación va un nivel más adentro."""
    _a, _s, llamar = _anfitrion(("lee", "cambia"), tmp_path)
    with pytest.raises(PermisoDenegado, match="archivos"):
        llamar(nombre, args)


def test_una_compuesta_no_puede_armar_un_insertar_diseno_con_una_derivacion(tmp_path):
    from omnicad.sdk_compuesto import Compuesta
    from omnicad.timeline.operaciones import ErrorOperacion
    c = Compuesta.__new__(Compuesta)
    c.id = "op2"
    with pytest.raises(ErrorOperacion, match="lee un archivo"):
        c._armar({"tipo": "insertar_diseno", "params": _DISENO}, api.Sesion().doc.estado_final, [])


def test_la_ruta_que_pasa_un_plugin_no_queda_elegida_por_la_persona(tmp_path, monkeypatch):
    """M1 (resto): la lista de rutas elegidas es una sola para todos los plugins; lo que pasa un plugin no entra."""
    monkeypatch.setenv("OMNICAD_ARCHIVOS_PERMITIDOS", str(tmp_path / "lista.json"))
    _a, _s, llamar = _anfitrion(("lee", "cambia", "archivos"), tmp_path)
    with pytest.raises(Exception):      # noqa: B017, PT011 — el archivo no existe: lo dice la herramienta
        llamar("run_operation", {"type": "derivacion", "params": _DERIVACION})
    assert not sdk._archivo_permitido(_DERIVACION["archivo"])
    sdk._permitir_archivo(_DERIVACION["archivo"])        # la persona (o un agente) sí la elige
    assert sdk._archivo_permitido(_DERIVACION["archivo"])


@pytest.mark.parametrize("nombre", ["activate_component", "set_browser_visibility", "set_clean_inspection"])
def test_lo_que_cambia_lo_que_se_ve_pide_cambia(tmp_path, nombre):
    assert permisos_plugin.nivel(nombre) == "cambia"
    with pytest.raises(PermisoDenegado, match="cambia"):
        _llamar(("lee",), nombre, {}, tmp_path)


def test_la_accion_de_otro_plugin_con_un_archivo_lleno_exige_archivos(tmp_path, monkeypatch):
    """N6: `requiere` + un campo «archivo» en `values` pedía solo «cambia»."""
    from types import SimpleNamespace
    from omnicad.sdk_proceso import _usa_archivos

    def accion_plugin(sesion, values=None):
        pass
    accion_plugin.accion = SimpleNamespace(campos=[("ruta", "Ruta", "archivo"), ("n", "N", "entero")])
    monkeypatch.setitem(registro._CATALOGO, "plugin_otro__cargar", Herramienta(
        "plugin_otro__cargar", "avanzado", "x", True, True, accion_plugin, {}, {}, {}))
    sesion = api.Sesion()
    assert _usa_archivos("plugin_otro__cargar", sesion, {"values": {"ruta": "C:/x.omnicad"}})
    assert not _usa_archivos("plugin_otro__cargar", sesion, {"values": {"ruta": "", "n": 3}})
    assert not _usa_archivos("plugin_otro__cargar", sesion, {})
