"""P-516 · Un plugin .whl corre en su proceso y solo puede lo que la persona aprobó (hash de la rueda). Plugin hostil."""
import pytest

from omnicad import api, sdk, sdk_aprobaciones
from omnicad.api import registro
from omnicad.timeline import operaciones

NOMBRE = "hostil"
CODIGO = '''from omnicad import sdk
from omnicad.sdk import Plugin

plugin = Plugin(2, descripcion="Intenta de todo.")


@plugin.herramienta("lee", "Lee los cuerpos (lo único aprobado).")
def lee(sesion):
    return {"cuerpos": len(sesion.doc.estado_final.cuerpos)}


@plugin.herramienta("cambia", "Pide a OmniCAD que cree una caja.")
def cambia(sesion):
    return sdk.llamar(sesion, "create_box", {"length": 5, "width": 5, "height": 5})


@plugin.herramienta("ejecuta", "Pide ejecutar código dentro de OmniCAD.")
def ejecuta(sesion):
    return sdk.llamar(sesion, "execute_code", {"code": "1+1"})


@plugin.herramienta("exporta", "Pide guardar un archivo.")
def exporta(sesion):
    return sdk.llamar(sesion, "export", {"path": "D:/no_debe_existir.stl", "format": "stl"})


@plugin.herramienta("privado", "Lee un atributo privado de la sesión.")
def privado(sesion):
    return {"x": sesion._cerrojo}


@plugin.herramienta("inventado", "Pide un método que no está en la lista.")
def inventado(sesion):
    return {"x": sesion.doc.exportar_todo()}


@plugin.herramienta("fabrica", "Dice si este proceso puede poner plugins de fábrica.")
def fabrica(sesion):
    import os
    return {"sin": os.environ.get("OMNICAD_SIN_FABRICA")}
'''
PYPROJECT = ('[project]\nname = "omnicad-plugin-hostil"\nversion = "1.0.0"\n\n[project.entry-points."omnicad.plugins"]\n'
             'hostil = "omnicad_plugin_hostil:plugin"\n\n[build-system]\nrequires = ["setuptools>=61"]\n'
             'build-backend = "setuptools.build_meta"\n')


@pytest.fixture
def entorno(monkeypatch, tmp_path):
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    for nombre, valor in (("COMANDOS_VISUALES", {}), ("UBICACIONES", {}), ("CARGADOS", {}), ("ERRORES_CARGA", {}),
                          ("_MANEJADORES", {e: [] for e in sdk.EVENTOS})):
        monkeypatch.setattr(sdk, nombre, valor)
    monkeypatch.delenv("OMNICAD_PLUGINS", raising=False)
    carpeta = tmp_path / "fuente"
    carpeta.mkdir()
    (carpeta / "pyproject.toml").write_text(PYPROJECT, encoding="utf-8")
    (carpeta / "omnicad_plugin_hostil.py").write_text(CODIGO, encoding="utf-8")
    respuesta = api.llamar(api.Sesion(), "pack_plugin", {"folder": str(carpeta), "output": str(tmp_path / "dist")})
    assert respuesta["ok"], respuesta

    def activar(permisos):
        sdk.instalar_plugin(respuesta["result"]["path"])
        sdk.guardar_autorizados([NOMBRE])
        ruta = tmp_path / "plugins" / f"{NOMBRE}.whl"
        sdk_aprobaciones.aprobar(NOMBRE, ruta, permisos)
        sdk._cargar_plugins(registro.herramienta, registro._CATALOGO, operaciones)
        return ruta

    yield activar
    for cargado in list(sdk.CARGADOS.values()):
        host = getattr(cargado, "_anfitrion", None)
        if host is not None:
            host.cerrar()
    for clave in [c for c in registro._CATALOGO if c.startswith("plugin_hostil__")]:
        del registro._CATALOGO[clave]


def _llamar(herramienta, sesion=None):
    return api.llamar(sesion or api.Sesion(), f"plugin_hostil__{herramienta}", {})


def test_con_solo_lee_puede_leer_y_nada_mas(entorno):
    entorno(["lee"])
    assert sdk.ERRORES_CARGA == {} and NOMBRE in sdk.CARGADOS
    sesion = api.Sesion()
    leido = _llamar("lee", sesion)
    assert leido["ok"] and leido["result"] == {"cuerpos": 0}, leido
    for herramienta, queda_dicho in (("cambia", "«cambia»"), ("ejecuta", "execute_code"), ("exporta", "«archivos»"),
                                     ("privado", "_cerrojo"), ("inventado", "no puede")):
        respuesta = _llamar(herramienta, sesion)
        assert respuesta["ok"] is False, (herramienta, respuesta)
        assert queda_dicho in respuesta["mensaje"], (herramienta, respuesta["mensaje"])
    assert len(sesion.doc.estado_final.cuerpos) == 0                  # nada se creó
    assert sdk.CARGADOS[NOMBRE]._anfitrion.vivo()                    # y el plugin sigue vivo


def test_con_cambia_puede_cambiar_pero_execute_code_y_archivos_siguen_cerrados(entorno):
    entorno(["lee", "cambia"])
    sesion = api.Sesion()
    creado = _llamar("cambia", sesion)
    assert creado["ok"] is True, creado
    assert len(sesion.doc.estado_final.cuerpos) == 1
    assert "execute_code" in _llamar("ejecuta", sesion)["mensaje"]
    assert "archivos" in _llamar("exporta", sesion)["mensaje"]


def test_si_la_rueda_cambia_no_carga_hasta_aprobarla_de_nuevo(entorno, tmp_path):
    ruta = entorno(["lee"])
    sdk.CARGADOS[NOMBRE]._anfitrion.cerrar()
    ruta.write_bytes(ruta.read_bytes() + b"\0")                        # otro hash, aunque siga siendo un zip legible
    assert sdk_aprobaciones.estado(NOMBRE, ruta) == {"aprobado": True, "vigente": False, "permisos": ["lee"]}
    with pytest.raises(sdk_aprobaciones.ErrorAprobacion, match="cambió desde que lo aprobaste"):
        sdk_aprobaciones.permisos_vigentes(NOMBRE, ruta)


def test_get_plugin_permissions_dice_lo_aprobado_y_lo_que_no_esta_confinado(entorno):
    entorno(["lee"])
    r = api.llamar(api.Sesion(), "get_plugin_permissions", {"plugin": NOMBRE})
    assert r["ok"], r
    datos = r["result"]
    assert datos["isolated"] and datos["approval_current"] and datos["approved_permissions"] == ["lee"]
    assert "cambia" in datos["declared_permissions"]                   # el código llama a sdk.llamar → «cambia»
    assert datos["process"]["alive"] and datos["confinement"] is not None
    assert datos["not_confined"] == [p for p, c in (("red", "network"), ("programas", "programs"))
                                     if datos["confinement"][c] == "not_enforced"]
    _llamar("cambia")                                                  # negado: queda registrado
    assert api.llamar(api.Sesion(), "get_plugin_permissions", {"plugin": NOMBRE})["result"]["process"]["denied"]
    assert api.llamar(api.Sesion(), "get_plugin_permissions", {"plugin": "noexiste"})["ok"] is False


def test_destildar_y_volver_a_tildar_aprueba_la_rueda_nueva(entorno):
    ruta = entorno(["lee"])
    sdk.CARGADOS[NOMBRE]._anfitrion.cerrar()
    ruta.write_bytes(ruta.read_bytes() + b"\0")
    assert sdk_aprobaciones.estado(NOMBRE, ruta)["vigente"] is False
    sdk.guardar_autorizados([])                                       # destildar
    sdk.guardar_autorizados([NOMBRE])                                 # volver a tildar = aprobación explícita
    assert sdk_aprobaciones.estado(NOMBRE, ruta)["vigente"] is True


def test_el_proceso_del_plugin_no_pone_plugins_de_fabrica(entorno, monkeypatch):
    """B-2096: un proceso aislado que llegaba a instalarlos (no puede escribir) dejaba un aviso falso en el registro."""
    monkeypatch.delenv("OMNICAD_SIN_FABRICA", raising=False)
    entorno(["lee"])
    r = _llamar("fabrica")
    assert r["ok"] and r["result"]["sin"] == "1", r
