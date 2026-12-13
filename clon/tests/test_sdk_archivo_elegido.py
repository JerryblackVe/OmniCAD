"""B-1220 · Un plugin .whl confinado por el sistema (P-521) puede leer y escribir el archivo que la persona eligió en un
campo «archivo», y nada más de su carpeta. Con el confinamiento real, sin simularlo."""
import sys

import pytest

from omnicad import api, sdk, sdk_aprobaciones
from omnicad.api import registro
from omnicad.timeline import operaciones

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="el confinamiento por AppContainer es de Windows")

NOMBRE = "elegido"
CODIGO = '''from pathlib import Path

from omnicad.sdk import Plugin

plugin = Plugin(2, sdk_minimo="1.12", descripcion="Copia un archivo elegido a otro elegido.")


def _intento(escribir):
    try:
        escribir()
        return "escrito"
    except OSError:
        return "negado"


@plugin.accion("copiar", "Copiar", [
    ("origen", "Origen", "archivo"),
    ("destino", "Destino", "archivo", {"modo": "guardar"}),
    ("vecino", "Vecino", "texto"),
], ayuda="Copia un archivo.", valores={"origen": "", "destino": "", "vecino": ""})
def copiar(sesion, valores):
    """Copia el origen al destino y prueba escribir un archivo vecino que nadie eligió."""
    if valores["vecino"] == "falla":
        raise RuntimeError("falla a propósito")
    Path(valores["destino"]).write_bytes(Path(valores["origen"]).read_bytes())
    vecino = Path(valores["vecino"])
    return {"vecino": _intento(lambda: vecino.write_text("no", encoding="utf-8")),
            "origen_cambia": _intento(lambda: Path(valores["origen"]).write_text("no", encoding="utf-8"))}
'''
PYPROJECT = ('[project]\nname = "omnicad-plugin-elegido"\nversion = "1.0.0"\n\n[project.entry-points."omnicad.plugins"]\n'
             'elegido = "omnicad_plugin_elegido:plugin"\n\n[build-system]\nrequires = ["setuptools>=61"]\n'
             'build-backend = "setuptools.build_meta"\n')
TIPO = f"plugin_{NOMBRE}__copiar"


@pytest.fixture
def plugin(monkeypatch, tmp_path):
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    for nombre, valor in (("COMANDOS_VISUALES", {}), ("UBICACIONES", {}), ("CARGADOS", {}), ("ERRORES_CARGA", {}),
                          ("_MANEJADORES", {e: [] for e in sdk.EVENTOS})):
        monkeypatch.setattr(sdk, nombre, valor)
    monkeypatch.delenv("OMNICAD_PLUGINS", raising=False)
    fuente = tmp_path / "fuente"
    fuente.mkdir()
    (fuente / "pyproject.toml").write_text(PYPROJECT, encoding="utf-8")
    (fuente / "omnicad_plugin_elegido.py").write_text(CODIGO, encoding="utf-8")
    respuesta = api.llamar(api.Sesion(), "pack_plugin", {"folder": str(fuente), "output": str(tmp_path / "dist")})
    assert respuesta["ok"], respuesta
    sdk.instalar_plugin(respuesta["result"]["path"])
    sdk.guardar_autorizados([NOMBRE])
    sdk_aprobaciones.aprobar(NOMBRE, tmp_path / "plugins" / f"{NOMBRE}.whl", ["cambia"])
    sdk._cargar_plugins(registro.herramienta, registro._CATALOGO, operaciones)
    assert sdk.ERRORES_CARGA == {} and NOMBRE in sdk.CARGADOS
    yield
    sdk.CARGADOS[NOMBRE]._anfitrion.cerrar()
    for clave in [c for c in registro._CATALOGO if c.startswith(f"plugin_{NOMBRE}__")]:
        del registro._CATALOGO[clave]


def test_el_plugin_confinado_lee_y_escribe_lo_elegido_y_nada_mas_de_la_carpeta(plugin, tmp_path):
    confinamiento = api.llamar(api.Sesion(), "get_plugin_permissions", {"plugin": NOMBRE})["result"]["confinement"]
    assert confinamiento["backend"] == "appcontainer" and confinamiento["files"] == "enforced"
    carpeta = tmp_path / "mis archivos"
    carpeta.mkdir()
    origen, destino, vecino = carpeta / "entrada.txt", carpeta / "salida.txt", carpeta / "vecino.txt"
    origen.write_text("hola", encoding="utf-8")
    r = api.llamar(api.Sesion(), TIPO, {"values": {"origen": str(origen), "destino": str(destino),
                                                   "vecino": str(vecino)}})
    assert r["ok"], r
    assert destino.read_text(encoding="utf-8") == "hola"                                      # leyó y escribió lo elegido
    assert r["result"]["result"] == {"vecino": "negado", "origen_cambia": "negado"}                    # leer no es escribir
    assert not vecino.exists() and origen.read_text(encoding="utf-8") == "hola"


def test_un_archivo_que_ya_existe_se_pisa_y_uno_que_falla_no_deja_un_vacio(plugin, tmp_path):
    origen, destino = tmp_path / "entrada.txt", tmp_path / "salida.txt"
    origen.write_text("nuevo", encoding="utf-8")
    destino.write_text("viejo", encoding="utf-8")
    valores = {"origen": str(origen), "destino": str(destino), "vecino": str(tmp_path / "v.txt")}
    assert api.llamar(api.Sesion(), TIPO, {"values": valores})["ok"]
    assert destino.read_text(encoding="utf-8") == "nuevo"
    nuevo = tmp_path / "otra.txt"
    fallo = api.llamar(api.Sesion(), TIPO, {"values": {**valores, "destino": str(nuevo), "vecino": "falla"}})
    assert fallo["ok"] is False and not nuevo.exists()           # el destino no quedó creado vacío a medias
