"""B-1304: qué herramientas del catálogo puede llamar un plugin aislado. Lista blanca por herramienta: un plugin con solo
«lee» no pisa archivos de la persona ni toca otras pestañas, otros plugins o el código de OmniCAD."""
import pytest

from omnicad import api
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
    sin_clasificar, viejas = set(registro._CATALOGO) - set().union(*listas), set().union(*listas) - set(registro._CATALOGO)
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
