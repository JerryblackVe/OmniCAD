"""B-1384: un plugin aislado que se detiene en plena llamada salía por la API como «INTERNAL_ERROR: ErrorPlugin: …» con la pista
«falla interna de OmniCAD: reportalo». No es una falla de OmniCAD: ahora es PLUGIN_ERROR, con pistas de qué hacer."""
import pytest

from omnicad import api, sdk
from omnicad.api import errores, registro
from omnicad.sdk_proceso import ErrorPlugin, ManifiestoViejo, PermisoDenegado
from omnicad.timeline import operaciones

NOMBRE = "muere"
CODIGO = '''import os
from omnicad.sdk import Plugin

plugin = Plugin(2, descripcion="Se cae a mitad de una llamada.")


@plugin.herramienta("cae", "Termina el proceso sin contestar.")
def cae(sesion):
    os._exit(1)
'''
PYPROJECT = ('[project]\nname = "omnicad-plugin-muere"\nversion = "1.0.0"\n\n[project.entry-points."omnicad.plugins"]\n'
             'muere = "omnicad_plugin_muere:plugin"\n\n[build-system]\nrequires = ["setuptools>=61"]\n'
             'build-backend = "setuptools.build_meta"\n')


@pytest.mark.parametrize("exc, kind", [(ErrorPlugin("El plugin «x» se detuvo (cerrado)."), "PLUGIN_ERROR"),
                                        (ManifiestoViejo("cambió"), "PLUGIN_ERROR"),
                                        (PermisoDenegado("no aprobado"), "PLUGIN_NOT_GRANTED")])
def test_traducir_error_de_plugin(exc, kind):
    e = errores.traducir(exc)
    assert e.error_kind == kind and e.mensaje == str(exc) and "ErrorPlugin" not in e.mensaje and e.pistas


def test_un_plugin_que_se_cae_en_plena_llamada_es_plugin_error(monkeypatch, tmp_path):
    from omnicad import sdk_aprobaciones
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    for nombre, valor in (("COMANDOS_VISUALES", {}), ("UBICACIONES", {}), ("CARGADOS", {}), ("ERRORES_CARGA", {}),
                          ("_MANEJADORES", {e: [] for e in sdk.EVENTOS})):
        monkeypatch.setattr(sdk, nombre, valor)
    monkeypatch.delenv("OMNICAD_PLUGINS", raising=False)
    carpeta = tmp_path / "fuente"
    carpeta.mkdir()
    (carpeta / "pyproject.toml").write_text(PYPROJECT, encoding="utf-8")
    (carpeta / "omnicad_plugin_muere.py").write_text(CODIGO, encoding="utf-8")
    paquete = api.llamar(api.Sesion(), "pack_plugin", {"folder": str(carpeta), "output": str(tmp_path / "dist")})
    assert paquete["ok"], paquete
    sdk.instalar_plugin(paquete["result"]["path"])
    sdk.guardar_autorizados([NOMBRE])
    sdk_aprobaciones.aprobar(NOMBRE, tmp_path / "plugins" / f"{NOMBRE}.whl", ("lee",))
    sdk._cargar_plugins(registro.herramienta, registro._CATALOGO, operaciones)
    try:
        r = api.llamar(api.Sesion(), f"plugin_{NOMBRE}__cae", {})
    finally:
        for cargado in list(sdk.CARGADOS.values()):
            host = getattr(cargado, "_anfitrion", None)
            if host is not None:
                host.cerrar()
        for clave in [c for c in registro._CATALOGO if c.startswith(f"plugin_{NOMBRE}__")]:
            del registro._CATALOGO[clave]
    assert r["ok"] is False and r["error_kind"] == "PLUGIN_ERROR", r
    assert "se detuvo" in r["mensaje"] and "ErrorPlugin" not in r["mensaje"]
    assert any("reload_plugin" in p for p in r["pistas"]) and not any("reportalo" in p for p in r["pistas"])
