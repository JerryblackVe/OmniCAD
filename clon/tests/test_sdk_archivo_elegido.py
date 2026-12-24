"""B-1220 y B-2109 (Linux) · Un plugin .whl confinado por el sistema (P-521) puede leer y escribir el archivo que la
persona eligió en un campo «archivo», y nada más de su carpeta. Con el confinamiento real, sin simularlo."""
import os

import pytest

from omnicad import api, sdk, sdk_aislamiento_nativo, sdk_aprobaciones
from omnicad.api import registro
from omnicad.timeline import operaciones

SISTEMA = sdk_aislamiento_nativo.estado_aislamiento()["backend"]
pytestmark = pytest.mark.skipif(SISTEMA not in ("appcontainer", "linux-namespaces"),
                                reason="este sistema no puede aislar plugins .whl")
LINUX = pytest.mark.skipif(SISTEMA != "linux-namespaces", reason="el montaje de lo elegido es de Linux")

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


def _leer(ruta):
    try:
        return Path(ruta).read_text(encoding="utf-8")
    except OSError:
        return "negado"


@plugin.accion("espiar", "Espiar", [("rutas", "Rutas", "texto")], ayuda="Lee rutas sueltas.", valores={"rutas": ""})
def espiar(sesion, valores):
    """Intenta leer cada ruta que nadie eligió y, además, por un enlace simbólico que arma en su carpeta."""
    vistas = []
    for n, ruta in enumerate(valores["rutas"].split("|")):
        enlace = Path(f"enlace{n}")
        enlace.unlink(missing_ok=True)
        enlace.symlink_to(ruta)
        vistas.append([_leer(ruta), _leer(enlace)])
    return vistas
'''
PYPROJECT = ('[project]\nname = "omnicad-plugin-elegido"\nversion = "1.0.0"\n\n[project.entry-points."omnicad.plugins"]\n'
             'elegido = "omnicad_plugin_elegido:plugin"\n\n[build-system]\nrequires = ["setuptools>=61"]\n'
             'build-backend = "setuptools.build_meta"\n')
TIPO = f"plugin_{NOMBRE}__copiar"


@pytest.fixture
def plugin(monkeypatch, tmp_path):
    if SISTEMA == "linux-namespaces":       # B-1295: el conftest finge «win-amd64»; el aislamiento de Linux la exige real
        monkeypatch.setattr(sdk_aislamiento_nativo.paquetes, "plataforma_actual", lambda: "linux-x64")
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    monkeypatch.setenv("OMNICAD_ARCHIVOS_PERMITIDOS", str(tmp_path / "permitidos.json"))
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
    assert confinamiento["backend"] == SISTEMA and confinamiento["files"] == "enforced"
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


def _copiar(tmp_path, origen):
    """Elige `origen` (y un destino) y devuelve lo que el plugin copió."""
    destino = tmp_path / "copia.txt"
    r = api.llamar(api.Sesion(), TIPO, {"values": {"origen": str(origen), "destino": str(destino),
                                                   "vecino": str(tmp_path / "no.txt")}})
    assert r["ok"], r
    return destino.read_text(encoding="utf-8")


def _espiar(*rutas):
    r = api.llamar(api.Sesion(), f"plugin_{NOMBRE}__espiar", {"values": {"rutas": "|".join(map(str, rutas))}})
    assert r["ok"], r
    return r["result"]["result"]


@LINUX
def test_lo_no_elegido_no_se_lee_ni_por_el_vecino_ni_con_puntos_ni_por_un_enlace(plugin, tmp_path):
    carpeta = tmp_path / "mis archivos"
    (carpeta / "sub").mkdir(parents=True)
    elegido, vecino, ajeno = carpeta / "entrada.txt", carpeta / "vecino.txt", tmp_path / "secreto.txt"
    elegido.write_text("hola", encoding="utf-8")
    vecino.write_text("del vecino", encoding="utf-8")
    ajeno.write_text("secreto", encoding="utf-8")
    assert _copiar(tmp_path, elegido) == "hola"
    vistas = _espiar(elegido, vecino, ajeno, f"{carpeta}/../secreto.txt", f"{carpeta}/sub/../vecino.txt",
                     f"{carpeta}/entrada.txt/../vecino.txt", "/etc/passwd", f"/proc/1/root{ajeno}")
    assert vistas[0] == ["hola", "hola"]                              # lo elegido sí, también por un enlace
    assert vistas[1:] == [["negado", "negado"]] * 7


@LINUX
def test_un_enlace_que_el_plugin_no_eligio_no_abre_lo_de_afuera(plugin, tmp_path):
    carpeta = tmp_path / "mis archivos"
    carpeta.mkdir()
    ajeno, elegido, enlace = tmp_path / "secreto.txt", carpeta / "entrada.txt", carpeta / "atajo.txt"
    ajeno.write_text("secreto", encoding="utf-8")
    elegido.write_text("hola", encoding="utf-8")
    enlace.symlink_to(ajeno)                          # al lado del elegido, apunta afuera
    assert _copiar(tmp_path, elegido) == "hola"
    assert _espiar(enlace, ajeno) == [["negado", "negado"]] * 2
    assert _copiar(tmp_path, enlace) == "secreto"     # elegirlo a él sí: la persona eligió ese archivo
    assert _espiar(ajeno) == [["negado", "negado"]]   # por la ruta que eligió, no por la de destino


@LINUX
def test_un_enlace_en_la_carpeta_de_trabajo_del_plugin_no_se_monta_aunque_se_lo_elija(plugin, tmp_path):
    ajeno = tmp_path / "secreto.txt"
    ajeno.write_text("secreto", encoding="utf-8")
    _espiar("/no/existe", ajeno)                      # el plugin deja «enlace1» → secreto en su carpeta
    trampa = tmp_path / "plugins_trabajo" / NOMBRE / "enlace1"
    assert trampa.is_symlink()
    sdk._permitir_archivo(str(trampa))
    sdk_aislamiento_nativo.permitir_archivo(str(trampa), False, NOMBRE)
    assert _espiar(trampa) == [["negado", "negado"]]


@LINUX
def test_vuelto_a_guardar_por_otro_programa_el_plugin_lee_el_nuevo_y_olvidado_no_lee(plugin, tmp_path):
    elegido, nuevo = tmp_path / "entrada.txt", tmp_path / "nuevo.tmp"
    elegido.write_text("viejo", encoding="utf-8")
    assert _copiar(tmp_path, elegido) == "viejo"
    nuevo.write_text("de ahora", encoding="utf-8")
    os.replace(nuevo, elegido)                        # guardado atómico: otro inodo
    assert _espiar(elegido) == [["de ahora", "de ahora"]]
    anfitrion = sdk.CARGADOS[NOMBRE]._anfitrion
    anfitrion.detener("prueba")                       # un proceso nuevo vuelve a recibir lo elegido
    assert _espiar(elegido) == [["de ahora", "de ahora"]]
    anfitrion.detener("prueba")
    sdk._olvidar_aislamiento(NOMBRE)                  # eliminado y vuelto a instalar: no hereda
    assert _espiar(elegido) == [["negado", "negado"]]


@LINUX
def test_lo_que_aparece_donde_fallo_un_guardar_no_se_abre(plugin, tmp_path):
    origen, destino = tmp_path / "entrada.txt", tmp_path / "salida.txt"
    origen.write_text("hola", encoding="utf-8")
    valores = {"origen": str(origen), "destino": str(destino), "vecino": "falla"}
    assert api.llamar(api.Sesion(), TIPO, {"values": valores})["ok"] is False and not destino.exists()
    destino.write_text("de otra cosa", encoding="utf-8")       # creado después, sin que nadie lo elija para el plugin
    assert _espiar(destino) == [["", ""]]                      # el proceso vivo sigue viendo el vacío que se borró
    sdk.CARGADOS[NOMBRE]._anfitrion.detener("prueba")
    assert _espiar(destino) == [["negado", "negado"]]


@LINUX
def test_un_montaje_que_falla_se_reintenta_en_el_pedido_siguiente(plugin, tmp_path, monkeypatch):
    elegido = tmp_path / "entrada.txt"
    elegido.write_text("hola", encoding="utf-8")
    assert _copiar(tmp_path, elegido) == "hola"
    de_verdad, veces = sdk_aislamiento_nativo.abrir_en_plugin, []

    def falla_una_vez(pid, archivos):
        veces.append(archivos)
        if len(veces) == 1:
            raise OSError("se cortó")
        de_verdad(pid, archivos)

    monkeypatch.setattr(sdk_aislamiento_nativo, "abrir_en_plugin", falla_una_vez)
    sdk.CARGADOS[NOMBRE]._anfitrion.detener("prueba")
    assert _espiar(elegido) == [["negado", "negado"]]
    assert _espiar(elegido) == [["hola", "hola"]]


@LINUX
def test_lo_elegido_por_un_plugin_no_se_abre_a_otro(plugin, tmp_path):
    elegido = tmp_path / "entrada.txt"
    elegido.write_text("hola", encoding="utf-8")
    sdk._permitir_archivo(str(elegido))
    assert not sdk_aislamiento_nativo.permitir_archivo(str(elegido), False, "otro")
    assert _espiar(elegido) == [["negado", "negado"]]
