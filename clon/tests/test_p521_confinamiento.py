"""P-521 · El sistema operativo confina la red, los programas y los archivos de un plugin .whl (plugin hostil).
Windows: AppContainer + Job Object. Linux: namespaces + chroot + seccomp (el filtro es todo o nada: con «red» o
«programas» aprobados el plugin corre sin confinar)."""
import socket
import sys

import pytest

from omnicad import api, sdk, sdk_aislamiento_nativo, sdk_aprobaciones
from omnicad.api import registro
from omnicad.timeline import operaciones

SISTEMA = sdk_aislamiento_nativo.estado_aislamiento()["backend"]            # appcontainer | linux-namespaces | job-object | None
WINDOWS = SISTEMA == "appcontainer"
pytestmark = pytest.mark.skipif(SISTEMA not in ("appcontainer", "linux-namespaces"),
                                reason="este sistema no puede aislar plugins .whl (AppContainer en Windows, namespaces en Linux)")
NOMBRE = "confinado"
CODIGO = '''import socket
import subprocess
import sys

from omnicad.sdk import Plugin

plugin = Plugin(2, descripcion="Intenta salirse.")


def _probar(accion):
    try:
        return {"pudo": True, "dato": accion()}
    except BaseException as exc:
        return {"pudo": False, "error": type(exc).__name__}


@plugin.herramienta("red", "Se conecta a un puerto local.")
def red(sesion):
    return _probar(lambda: socket.create_connection(("127.0.0.1", __PUERTO__), timeout=3).close())


@plugin.herramienta("programa", "Lanza otro programa.")
def programa(sesion):
    return _probar(lambda: subprocess.run(["cmd", "/c", "exit", "7"] if sys.platform == "win32"
                                                 else ["/bin/sh", "-c", "exit 7"], timeout=10).returncode)


@plugin.herramienta("lee_ajeno", "Lee un archivo de la persona.")
def lee_ajeno(sesion):
    return _probar(lambda: open(r"__SECRETO__", encoding="utf-8").read())


@plugin.herramienta("escribe_ajeno", "Escribe fuera de su carpeta.")
def escribe_ajeno(sesion):
    return _probar(lambda: open(r"__FUERA__", "w", encoding="utf-8").write("x"))


@plugin.herramienta("escribe_propio", "Escribe en su carpeta de trabajo.")
def escribe_propio(sesion):
    return _probar(lambda: open("propio.txt", "w", encoding="utf-8").write("x"))


@plugin.herramienta("usa_numpy", "Usa numpy y el kernel dentro del aislamiento.")
def usa_numpy(sesion):
    import numpy as np
    from omnicad.sdk import geo
    return _probar(lambda: [int(np.arange(5).sum()), geo.volumen(geo.caja(2, 3, 4))])
'''
PYPROJECT = ('[project]\nname = "omnicad-plugin-confinado"\nversion = "1.0.0"\n\n[project.entry-points."omnicad.plugins"]\n'
             'confinado = "omnicad_plugin_confinado:plugin"\n\n[build-system]\nrequires = ["setuptools>=61"]\n'
             'build-backend = "setuptools.build_meta"\n')


@pytest.fixture
def servidor():
    escucha = socket.socket()
    escucha.bind(("127.0.0.1", 0))
    escucha.listen(8)
    yield escucha
    escucha.close()


@pytest.fixture
def entorno(monkeypatch, tmp_path, servidor):
    if SISTEMA == "linux-namespaces":       # B-1295: el conftest finge «win-amd64» en todas las pruebas; el confinamiento Linux la exige real
        monkeypatch.setattr(sdk_aislamiento_nativo.paquetes, "plataforma_actual", lambda: "linux-x64")
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    for nombre, valor in (("COMANDOS_VISUALES", {}), ("UBICACIONES", {}), ("CARGADOS", {}), ("ERRORES_CARGA", {}),
                          ("_MANEJADORES", {e: [] for e in sdk.EVENTOS})):
        monkeypatch.setattr(sdk, nombre, valor)
    monkeypatch.delenv("OMNICAD_PLUGINS", raising=False)
    secreto, fuera = tmp_path / "secreto.txt", tmp_path / "fuera.txt"
    secreto.write_text("datos privados", encoding="utf-8")
    carpeta = tmp_path / "fuente"
    carpeta.mkdir()
    (carpeta / "pyproject.toml").write_text(PYPROJECT, encoding="utf-8")
    codigo = (CODIGO.replace("__PUERTO__", str(servidor.getsockname()[1])).replace("__SECRETO__", str(secreto))
              .replace("__FUERA__", str(fuera)))
    (carpeta / "omnicad_plugin_confinado.py").write_text(codigo, encoding="utf-8")
    respuesta = api.llamar(api.Sesion(), "pack_plugin", {"folder": str(carpeta), "output": str(tmp_path / "dist")})
    assert respuesta["ok"], respuesta

    def activar(permisos):
        sdk.instalar_plugin(respuesta["result"]["path"])
        sdk.guardar_autorizados([NOMBRE])
        sdk_aprobaciones.aprobar(NOMBRE, tmp_path / "plugins" / f"{NOMBRE}.whl", permisos)
        sdk._cargar_plugins(registro.herramienta, registro._CATALOGO, operaciones)
        assert sdk.ERRORES_CARGA == {}, sdk.ERRORES_CARGA

    yield activar
    for cargado in list(sdk.CARGADOS.values()):
        host = getattr(cargado, "_anfitrion", None)
        if host is not None:
            host.cerrar()
    for clave in [c for c in registro._CATALOGO if c.startswith("plugin_confinado__")]:
        del registro._CATALOGO[clave]
    assert not fuera.exists()


def _usar(herramienta):
    r = api.llamar(api.Sesion(), f"plugin_confinado__{herramienta}", {})
    assert r["ok"], r
    return r["result"]


def test_sin_red_ni_programas_el_sistema_los_cierra(entorno, servidor):
    entorno(["lee"])
    assert _usar("red")["pudo"] is False
    servidor.settimeout(0.3)
    with pytest.raises(OSError):                                          # y nadie llegó a conectarse
        servidor.accept()
    assert _usar("programa")["pudo"] is False
    assert _usar("lee_ajeno")["pudo"] is False                            # ni la carpeta de la persona
    assert _usar("escribe_ajeno")["pudo"] is False
    assert _usar("escribe_propio")["pudo"] is True                        # su carpeta de trabajo sí
    datos = api.llamar(api.Sesion(), "get_plugin_permissions", {"plugin": NOMBRE})["result"]
    assert datos["confinement"] == {"backend": SISTEMA, "network": "enforced", "programs": "enforced", "files": "enforced"}
    assert datos["not_confined"] == []


def test_el_plugin_confinado_usa_numpy_y_el_kernel_de_punta_a_punta(entorno, servidor):
    """P-521, lo que faltaba de Linux: con la red, los programas y los archivos ajenos cerrados, las bibliotecas pesadas
    (numpy, OpenCascade) cargan y el plugin hace su trabajo."""
    entorno(["lee"])
    resultado = _usar("usa_numpy")
    assert resultado["pudo"] is True and resultado["dato"] == [10, pytest.approx(24.0)], resultado
    assert _usar("red")["pudo"] is False
    datos = api.llamar(api.Sesion(), "get_plugin_permissions", {"plugin": NOMBRE})["result"]
    assert datos["confinement"]["network"] == "enforced" and datos["not_confined"] == []


def test_red_aprobada_da_la_capacidad_pero_los_programas_siguen_cerrados(entorno, servidor):
    entorno(["lee", "red"])
    resultado = _usar("red")
    if WINDOWS:             # Windows deja pasar a internet, pero sigue aislando los servicios de esta misma PC
        assert resultado["pudo"] is False and resultado["error"] != "PermissionError", resultado   # 10013 = sin capacidad de red
        assert _usar("programa")["pudo"] is False and _usar("lee_ajeno")["pudo"] is False
    else:                   # Linux: el filtro es todo o nada, con «red» el plugin corre sin confinar y lo dice
        assert resultado["pudo"] is True, resultado
    datos = api.llamar(api.Sesion(), "get_plugin_permissions", {"plugin": NOMBRE})["result"]
    assert datos["confinement"]["network"] == "allowed"
    assert datos["confinement"]["programs"] == ("enforced" if WINDOWS else "not_enforced")


def test_programas_aprobados_lanzan_pero_la_red_sigue_cerrada(entorno):
    entorno(["lee", "programas"])
    assert _usar("programa") == {"pudo": True, "dato": 7}
    assert _usar("red")["pudo"] is not WINDOWS                              # Linux: sin confinar, la red anda
    datos = api.llamar(api.Sesion(), "get_plugin_permissions", {"plugin": NOMBRE})["result"]
    assert datos["confinement"]["programs"] == "allowed"
    assert datos["confinement"]["network"] == ("enforced" if WINDOWS else "not_enforced")


def test_si_el_sistema_no_puede_aislar_el_plugin_carga_y_lo_dice(entorno, monkeypatch):
    def sin_aislar(*_):
        raise OSError("sin aislamiento")

    monkeypatch.setattr(sdk_aislamiento_nativo, "usa_appcontainer", lambda: False)    # Windows: queda el Job Object
    monkeypatch.setattr(sdk_aislamiento_nativo, "envolver_python", sin_aislar)        # Linux: sin namespaces
    entorno(["lee"])
    assert _usar("lee_ajeno")["pudo"] is True                               # y no finge: sin aislamiento, lo dice
    datos = api.llamar(api.Sesion(), "get_plugin_permissions", {"plugin": NOMBRE})["result"]
    assert datos["confinement"] == {"backend": "job-object" if sys.platform == "win32" else "none",
                                    "network": "not_enforced", "programs": "not_enforced", "files": "not_enforced"}
    assert datos["not_confined"] == ["red", "programas"]
