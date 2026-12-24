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
from omnicad.timeline.documento import Documento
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


def test_b2155_la_ventana_no_espera_al_plugin_sin_manifiesto(entorno, monkeypatch, tmp_path):
    """Primer arranque con ventana: el plugin frío queda pendiente, `calentar` deja su manifiesto y recién ahí se registra
    sin arrancar el proceso."""
    entorno(extra=EVENTO)
    sdk_manifiestos.borrar(NOMBRE)
    monkeypatch.setattr(sdk, "DIFERIR_SIN_MANIFIESTO", True)
    monkeypatch.setattr(sdk, "PENDIENTES_CARGA", {})
    sdk.CARGADOS[NOMBRE]._anfitrion.cerrar()
    sdk.CARGADOS.clear()
    for registros in (registro._CATALOGO, operaciones.TIPOS_OPERACION):        # como si recién abriera la app
        for clave in [c for c in registros if c.startswith("plugin_dif__")]:
            del registros[clave]

    sdk._cargar_plugins(registro.herramienta, registro._CATALOGO, operaciones)
    assert NOMBRE not in sdk.CARGADOS and not sdk.ERRORES_CARGA
    ruta = sdk.PENDIENTES_CARGA.pop(NOMBRE)

    sdk.calentar(NOMBRE, ruta)
    assert sdk_manifiestos.leer(NOMBRE, sdk_aprobaciones.huella(ruta)) is not None
    sdk._cargar_plugins(registro.herramienta, registro._CATALOGO, operaciones)
    assert NOMBRE in sdk.CARGADOS and not sdk.PENDIENTES_CARGA


def test_b2155_los_pendientes_aparecen_cuando_no_hay_un_comando_abierto(monkeypatch):
    from PySide6.QtCore import QObject
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from omnicad.ui import recarga_plugins

    QApplication.instance() or QApplication([])

    class Ventana(QObject):
        panel, _eleccion, avisos = object(), None, 0      # empieza con un comando abierto
        modo_boceto = type("M", (), {"activo": False})()
        timeline = type("T", (), {"espera": type("E", (), {"isVisible": lambda self: False})()})()
        doc, _pestanas = type("D", (), {"ruta": "x.omnicad"})(), ()

        def _actualizar(self):
            pass

        def aviso_flotante(self, *a):
            pass

        def avisar_plugins(self):
            self.avisos += 1

    def calentar(nombre, ruta):
        if nombre == "roto":
            raise ValueError("colgado")
        return ()

    recargados = []
    monkeypatch.setattr(sdk, "PENDIENTES_CARGA", {"bien": Path("a"), "roto": Path("b")})
    monkeypatch.setattr(sdk, "ERRORES_CARGA", {})
    monkeypatch.setattr(sdk, "calentar", calentar)
    monkeypatch.setattr(recarga_plugins, "recargar", lambda v, nombre: recargados.append(nombre))
    monkeypatch.setattr(sdk, "autorizados", lambda: ("bien", "roto"))
    monkeypatch.setattr(sdk, "migrar_datos_del_documento", lambda doc, solo: {})
    avisados = []
    monkeypatch.setattr(sdk, "emitir", lambda evento, doc, detalle, solo: avisados.append((evento, detalle, solo)))
    v = Ventana()
    recarga_plugins.cargar_pendientes(v)
    QTest.qWait(1000)
    assert not recargados and v.avisos == 0          # no se toca la ventana con el comando abierto
    v.panel = None
    for _ in range(50):
        if v.avisos:
            break
        QTest.qWait(100)
    assert recargados == ["bien"] and sdk.ERRORES_CARGA == {"roto": "colgado"} and v.avisos == 1
    assert avisados == [("documento_abierto", "x.omnicad", "bien")]


def _apartar(monkeypatch):
    """Lo que deja un arranque con ventana antes de preparar el plugin: instalado, sin manifiesto y sin registrar."""
    sdk_manifiestos.borrar(NOMBRE)
    sdk.CARGADOS[NOMBRE]._anfitrion.cerrar()
    sdk.CARGADOS.clear()
    for registros in (registro._CATALOGO, operaciones.TIPOS_OPERACION, sdk.COMANDOS_VISUALES):
        for clave in [c for c in registros if c.startswith("plugin_dif__")]:
            del registros[clave]
    monkeypatch.setattr(sdk, "DIFERIR_SIN_MANIFIESTO", True)
    monkeypatch.setattr(sdk, "PENDIENTES_CARGA", {})
    sdk._cargar_plugins(registro.herramienta, registro._CATALOGO, operaciones)
    return sdk.PENDIENTES_CARGA[NOMBRE]


def test_b2155_un_diseno_que_usa_el_plugin_pendiente_no_dice_que_falta_ni_pierde_el_paso(entorno, monkeypatch):
    entorno()
    sesion = api.Sesion()
    respuesta = api.llamar(sesion, "apply_recipe", {"recipe": {"operaciones": [
        {"id": "op1", "tipo": "plugin_dif__cubo", "params": {"veces": 1}}]}})
    assert respuesta["ok"], respuesta
    receta = sesion.doc.a_dict()
    sesion.doc.anotar_congelados(receta)
    _apartar(monkeypatch)

    doc = Documento.desde_dict(receta)
    assert doc.plugins_faltantes() == [] and doc.aviso_congelados() == ""
    assert "se está preparando" in doc.operaciones[0].motivo and len(doc.estado_final.cuerpos) == 1
    guardada = doc.a_dict()
    doc.anotar_congelados(guardada)
    assert guardada["operaciones"] == receta["operaciones"]          # guardar a mitad no pierde nada

    sdk.calentar(NOMBRE, sdk.PENDIENTES_CARGA.pop(NOMBRE))
    assert NOMBRE not in sdk.CARGADOS                               # calentar no registra
    sdk._cargar_plugins(registro.herramienta, registro._CATALOGO, operaciones)
    doc.recargar_plugin(NOMBRE)
    assert type(doc.operaciones[0]).__name__ != "OpCongelada" and doc.resultados[0].estado == "ok"


def test_b2155_cerrar_a_mitad_no_deja_manifiesto_y_el_colgado_se_corta(entorno, monkeypatch):
    entorno()
    ruta = _apartar(monkeypatch)
    arrancar = sdk_proceso.Anfitrion._pedir

    def cerrar_en_el_medio(host, op, tope, **datos):
        if op == "iniciar":
            sdk_proceso.cerrar_todos()      # la persona cierra la app mientras se prepara
        return arrancar(host, op, tope, **datos)

    monkeypatch.setattr(sdk_proceso.Anfitrion, "_pedir", cerrar_en_el_medio)
    with pytest.raises(Exception, match="."):
        sdk.calentar(NOMBRE, ruta)
    huella = sdk_aprobaciones.huella(ruta)
    assert sdk_manifiestos.leer(NOMBRE, huella) is None            # el arranque siguiente lo vuelve a apartar
    monkeypatch.setattr(sdk_proceso.Anfitrion, "_pedir", arrancar)
    monkeypatch.setattr(sdk, "TOPE_PRIMER_ARRANQUE", 0.05)         # como colgado: no llega a contestar
    monkeypatch.setattr(sdk_proceso, "TOPE_VISTA", 0.01)
    with pytest.raises(sdk_proceso.ErrorPlugin, match="no respondió"):
        sdk.calentar(NOMBRE, ruta)
    assert sdk_manifiestos.leer(NOMBRE, huella) is None


def test_b2155_los_botones_estan_en_gris_en_su_lugar_y_despues_andan(entorno, monkeypatch, tmp_path):
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication

    from omnicad.ui import recarga_plugins
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal

    QApplication.instance() or QApplication([])
    entorno()
    sesion = api.Sesion()
    monkeypatch.setattr(sdk, "DIFERIR_SIN_MANIFIESTO", True)
    _recargar(sesion)                                               # cargado una vez con ventana: quedan sus botones
    ruta = _apartar(monkeypatch)
    v = VentanaPrincipal(Documento(), prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    try:
        grises = recarga_plugins._botones_en_espera(v, {NOMBRE: ruta})[NOMBRE]
        accion = v.acciones[grises[0]]
        antes = list(sdk.COMANDOS_VISUALES)
        assert not accion.isEnabled() and accion.toolTip() == "Preparando…" and accion.text() == "Cubo"
        sdk.calentar(NOMBRE, sdk.PENDIENTES_CARGA.pop(NOMBRE))
        recarga_plugins.recargar(v, NOMBRE)
        assert v.acciones[grises[0]].isEnabled() and list(sdk.COMANDOS_VISUALES) == antes
    finally:
        v.close()


BASE = '''from omnicad.sdk import Plugin

plugin = Plugin(2, descripcion="El que dif necesita.")


@plugin.herramienta("dato", "Un dato.")
def dato(sesion):
    return {"dato": 1}
'''


def _activar_con_dependencia(entorno, tmp_path):
    """`dif` requiere `zed`, que en la lista (alfabética) va después."""
    carpeta = tmp_path / "zed"
    carpeta.mkdir()
    (carpeta / "pyproject.toml").write_text(
        '[project]\nname = "omnicad-plugin-zed"\nversion = "1.0.0"\n\n[project.entry-points."omnicad.plugins"]\n'
        'zed = "omnicad_plugin_zed:plugin"\n\n[build-system]\nrequires = ["setuptools>=61"]\n'
        'build-backend = "setuptools.build_meta"\n', encoding="utf-8")
    (carpeta / "omnicad_plugin_zed.py").write_text(BASE, encoding="utf-8")
    sdk.instalar_plugin(_empaquetar(carpeta, tmp_path / "dist_zed"))
    _escribir(tmp_path / "fuente", extra='\nplugin.requiere("zed", ["dato"])')
    sdk.instalar_plugin(_empaquetar(tmp_path / "fuente", tmp_path / "dist_dos"))
    sdk.guardar_autorizados([NOMBRE, "zed"])
    sdk._cargar_plugins(registro.herramienta, registro._CATALOGO, operaciones)
    assert sdk.ERRORES_CARGA == {} and {NOMBRE, "zed"} <= set(sdk.CARGADOS)


@pytest.mark.parametrize("sin_manifiesto", [(NOMBRE, "zed"), ("zed",)], ids=["los_dos", "solo_el_requerido"])
def test_b2155_el_que_requiere_a_otro_pendiente_se_registra_despues(entorno, monkeypatch, tmp_path, sin_manifiesto):
    from PySide6.QtCore import QSettings
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from omnicad.ui import recarga_plugins
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal

    QApplication.instance() or QApplication([])
    _activar_con_dependencia(entorno, tmp_path)
    for nombre in sin_manifiesto:
        sdk_manifiestos.borrar(nombre)
    for cargado in list(sdk.CARGADOS.values()):
        cargado._anfitrion.cerrar()
    sdk.CARGADOS.clear()
    for registros in (registro._CATALOGO, operaciones.TIPOS_OPERACION, sdk.COMANDOS_VISUALES):
        for clave in [c for c in registros if c.startswith(("plugin_dif__", "plugin_zed__"))]:
            del registros[clave]
    monkeypatch.setattr(sdk, "DIFERIR_SIN_MANIFIESTO", True)
    monkeypatch.setattr(sdk, "PENDIENTES_CARGA", {})
    sdk._cargar_plugins(registro.herramienta, registro._CATALOGO, operaciones)
    v = VentanaPrincipal(Documento(), prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    try:
        assert sdk.ERRORES_CARGA == {} and set(sdk.PENDIENTES_CARGA) == {NOMBRE, "zed"}
        recarga_plugins.cargar_pendientes(v)
        for _ in range(300):
            if not sdk.PENDIENTES_CARGA:
                break
            QTest.qWait(100)
        assert sdk.ERRORES_CARGA == {} and {NOMBRE, "zed"} <= set(sdk.CARGADOS)
    finally:
        v.close()
        for registros in (registro._CATALOGO,):
            for clave in [c for c in registros if c.startswith("plugin_zed__")]:
                del registros[clave]
        sys.modules.pop("omnicad_plugin_zed", None)
