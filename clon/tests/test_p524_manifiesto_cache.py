"""P-524: el manifiesto de cada plugin .whl se guarda atado al hash de la rueda; con él el plugin se registra sin arrancar su
proceso y este arranca en el primer uso. La caché nunca es una fuente de errores: rota, vieja o de otra rueda, se carga como siempre."""
import json
import sys
import time
from pathlib import Path

import pytest

from omnicad import api, sdk, sdk_aprobaciones, sdk_manifiestos, sdk_proceso
from omnicad.api import catalogo_atajos, catalogo_cinta, registro
from omnicad.nucleo import geometria as geo
from omnicad.timeline import operaciones
from omnicad.ui import comandos as ui_comandos

NOMBRE = "dif"
CODIGO = '''from omnicad.sdk import Operacion, Plugin, geo

plugin = Plugin(2, descripcion="Plugin de la caché.")
LADO = {lado}


@plugin.operacion
class Cubo(Operacion):
    TIPO = "plugin_dif__cubo"
    ETIQUETA, ICONO, PARAMS = "Cubo", "C", {{"veces": 1}}

    def ejecutar(self, estado, ctx):
        estado.nuevo_cuerpo(self.id, geo.caja(LADO, LADO, LADO))


@plugin.operacion
class Eco(Operacion):
    """Una caja de largo igual al volumen que ya hay (en cm³): lee el cuerpo que dejó el paso anterior."""
    TIPO = "plugin_dif__eco"
    ETIQUETA, ICONO, PARAMS = "Eco", "E", {{"veces": 1}}

    def ejecutar(self, estado, ctx):
        v = sum(geo.volumen(c.forma) for c in estado.cuerpos.values())
        estado.nuevo_cuerpo(self.id, geo.caja(v / 100, 1, 1))


@plugin.herramienta("lado", "Lado del cubo.")
def lado(sesion):
    return {{"lado": LADO}}


plugin.comando(Cubo, [("veces", "Veces", "entero")], icono="caja", ayuda="Un cubo.")
{extra}
'''
EVENTO = '''

@plugin.evento("documento_abierto")
def al_abrir(doc, detalle):
    pass
'''


def _escribir(carpeta, lado=10, extra=""):
    carpeta.mkdir(exist_ok=True)
    (carpeta / "pyproject.toml").write_text(
        '[project]\nname = "omnicad-plugin-dif"\nversion = "1.0.0"\n\n[project.entry-points."omnicad.plugins"]\n'
        'dif = "omnicad_plugin_dif:plugin"\n\n[build-system]\nrequires = ["setuptools>=61"]\n'
        'build-backend = "setuptools.build_meta"\n', encoding="utf-8")
    (carpeta / "omnicad_plugin_dif.py").write_text(CODIGO.format(lado=lado, extra=extra), encoding="utf-8")


def _empaquetar(carpeta, salida):
    respuesta = api.llamar(api.Sesion(), "pack_plugin", {"folder": str(carpeta), "output": str(salida)})
    assert respuesta["ok"], respuesta
    return respuesta["result"]["path"]


@pytest.fixture
def entorno(monkeypatch, tmp_path):
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    for nombre, valor in (("COMANDOS_VISUALES", {}), ("UBICACIONES", {}), ("CARGADOS", {}), ("ERRORES_CARGA", {}),
                          ("_MANEJADORES", {e: [] for e in sdk.EVENTOS})):
        monkeypatch.setattr(sdk, nombre, valor)
    monkeypatch.delenv("OMNICAD_PLUGINS", raising=False)
    seccion = "UTILIDADES/COMPLEMENTOS"
    monkeypatch.setitem(catalogo_cinta.SECCIONES, seccion, list(catalogo_cinta.SECCIONES[seccion]))
    carpeta = tmp_path / "fuente"

    def activar(**variante):
        _escribir(carpeta, **variante)
        sdk.instalar_plugin(_empaquetar(carpeta, tmp_path / "dist"))
        sdk.guardar_autorizados([NOMBRE])
        sdk._cargar_plugins(registro.herramienta, registro._CATALOGO, operaciones)
        sdk._publicar_comandos(catalogo_atajos.CATALOGO, catalogo_cinta.SECCIONES)
        assert sdk.ERRORES_CARGA == {} and NOMBRE in sdk.CARGADOS

    yield activar
    for cargado in list(sdk.CARGADOS.values()):
        host = getattr(cargado, "_anfitrion", None)
        if host is not None:
            host.cerrar()
    for registros in (registro._CATALOGO, operaciones.TIPOS_OPERACION, ui_comandos.CATALOGO, ui_comandos.POR_TIPO,
                      catalogo_atajos.CATALOGO):
        for clave in [c for c in registros if c.startswith("plugin_dif__")]:
            del registros[clave]
    sys.modules.pop("omnicad_plugin_dif", None)
    sys.path[:] = [p for p in sys.path if p != str(tmp_path / "plugins" / "dif.whl")]


def _recargar(sesion):
    respuesta = api.llamar(sesion, "reload_plugin", {"plugin": NOMBRE})
    assert respuesta["ok"], respuesta
    return sdk.CARGADOS[NOMBRE]._anfitrion


def _cache(tmp_path):
    return tmp_path / sdk_manifiestos.CARPETA / f"{NOMBRE}.json"


def _lado(sesion):
    return api.llamar(sesion, "plugin_dif__lado", {})


def test_la_primera_carga_guarda_el_manifiesto_y_la_segunda_no_arranca_el_proceso(entorno, tmp_path):
    entorno()
    sesion = api.Sesion()
    assert sdk.CARGADOS[NOMBRE]._anfitrion.vivo() and _cache(tmp_path).exists()
    host = _recargar(sesion)
    assert host.proceso is None and host.de_cache and host.arranques == 0         # registrado, sin proceso
    r = _lado(sesion)
    assert r["ok"] and r["result"] == {"lado": 10}
    assert host.vivo() and not host.de_cache and host.arranques == 1              # el primer uso lo arrancó


def test_operaciones_con_arranque_diferido_sobre_un_cuerpo_ya_hecho(entorno):
    entorno()
    sesion = api.Sesion()
    host = _recargar(sesion)
    assert host.proceso is None
    sesion.doc.agregar(operaciones.TIPOS_OPERACION["plugin_dif__cubo"](sesion.doc.nuevo_id()))
    assert host.vivo()
    sesion.doc.agregar(operaciones.TIPOS_OPERACION["plugin_dif__eco"](sesion.doc.nuevo_id()))   # lee el cuerpo del paso 1
    volumenes = sorted(geo.volumen(c.forma) for c in sesion.doc.estado_final.cuerpos.values())
    assert volumenes == pytest.approx([10, 1000])        # 10×1×1 de la caja de 1000 mm³ / 100


def test_un_manifiesto_alterado_no_se_ejecuta_y_la_proxima_carga_vuelve_a_lo_normal(entorno, tmp_path):
    entorno()
    sesion = api.Sesion()
    datos = json.loads(_cache(tmp_path).read_text(encoding="utf-8"))
    datos["manifiesto"]["herr"]["lado"] += 7                       # un índice de función que no es el del plugin
    _cache(tmp_path).write_text(json.dumps(datos), encoding="utf-8")
    host = _recargar(sesion)
    assert host.proceso is None                                     # la clave coincide: se registra desde la caché
    r = _lado(sesion)
    assert not r["ok"] and "cambió desde que OmniCAD lo cargó" in json.dumps(r, ensure_ascii=False)
    assert not host.vivo() and not _cache(tmp_path).exists()        # no ejecutó nada y la entrada se borró
    host = _recargar(sesion)                                        # el camino normal
    assert host.vivo() and _lado(sesion)["ok"] and _cache(tmp_path).exists()


@pytest.mark.parametrize("contenido", ["{no es json", '{"clave": "otra", "manifiesto": {}}', "[]", '{"clave": 1}'])
def test_una_cache_rota_o_de_otra_rueda_carga_como_siempre(entorno, tmp_path, contenido):
    entorno()
    _cache(tmp_path).write_text(contenido, encoding="utf-8")
    host = _recargar(api.Sesion())
    assert sdk.ERRORES_CARGA == {} and host.vivo() and not host.de_cache
    assert json.loads(_cache(tmp_path).read_text(encoding="utf-8"))["clave"]    # y la volvió a guardar


def test_una_cache_que_no_arma_el_plugin_cae_al_camino_normal_sin_error(entorno, tmp_path):
    entorno()
    datos = json.loads(_cache(tmp_path).read_text(encoding="utf-8"))
    datos["manifiesto"]["clases"] = [{"base": ["os", "system"], "nombre": "X", "doc": None, "metodos": [], "datos": {}}] * 2
    _cache(tmp_path).write_text(json.dumps(datos), encoding="utf-8")
    host = _recargar(api.Sesion())                                  # «Base de operación no permitida» al construirlo
    assert sdk.ERRORES_CARGA == {} and host.vivo() and _lado(api.Sesion())["ok"]


def test_otra_rueda_no_usa_la_cache_de_la_anterior(entorno, tmp_path):
    entorno()
    sesion = api.Sesion()
    ruta = tmp_path / "plugins" / "dif.whl"
    _escribir(tmp_path / "fuente", lado=200)
    ruta.write_bytes(Path(_empaquetar(tmp_path / "fuente", tmp_path / "dist2")).read_bytes())
    sdk_aprobaciones.aprobar(NOMBRE, ruta)
    host = _recargar(sesion)
    assert host.vivo() and not host.de_cache                        # la rueda cambió: se arrancó para declararla de nuevo
    assert _lado(sesion)["result"] == {"lado": 200}


def test_un_plugin_con_eventos_arranca_al_cargar(entorno):
    entorno(extra=EVENTO)
    host = _recargar(api.Sesion())                                  # con caché, pero escucha avisos: no espera al primer uso
    limite = time.monotonic() + 60
    while host.de_cache and time.monotonic() < limite:              # arranca aparte, sin demorar la carga de los demás
        time.sleep(0.05)
    assert host.vivo() and not host.de_cache and host.arranques == 1


def test_el_primer_uso_desde_una_vista_no_frena_la_ventana(entorno):
    entorno()
    host = _recargar(api.Sesion())
    assert host.proceso is None
    t0 = time.monotonic()
    with pytest.raises(sdk_proceso.ErrorPlugin):
        host.llamar("preferencias", sdk_proceso.TOPE_VISTA, prefs=host._enc({}))
    assert time.monotonic() - t0 < 0.2                              # vuelve al instante: el proceso arranca aparte
    limite = time.monotonic() + 60
    while host.de_cache and time.monotonic() < limite:
        time.sleep(0.05)
    assert host.vivo() and host.arranques == 1
    assert host.llamar("preferencias", sdk_proceso.TOPE_VISTA, prefs=host._enc({})) is None   # y la vista siguiente sí
