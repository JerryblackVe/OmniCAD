"""P-407: probar un plugin sin reiniciar. Se empaqueta, instala y activa uno, se le cambia el código y se recarga por la
herramienta (CLI), por la ventana y por el servidor MCP."""
import asyncio
import json
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QMessageBox, QToolButton

from omnicad import api, sdk, sdk_aprobaciones
from omnicad.api import catalogo_atajos, catalogo_cinta, registro
from omnicad.cli import main
from omnicad.nucleo import geometria as geo
from omnicad.timeline import operaciones
from omnicad.timeline.documento import Documento
from omnicad.ui import comandos as ui_comandos
from omnicad.ui import dialogo_plugins
from omnicad.ui.preferencias import Preferencias

NOMBRE, TIPO = "vivo", "plugin_vivo__cubo"
CODIGO = '''from omnicad.sdk import Operacion, Plugin, geo

plugin = Plugin(2, descripcion="Cubo de prueba.")
LADO = {lado}


@plugin.operacion
class Cubo(Operacion):
    TIPO = "plugin_vivo__cubo"
    ETIQUETA, ICONO, PARAMS = "Cubo vivo", "C", {{"veces": 1}}

    def ejecutar(self, estado, ctx):
        estado.nuevo_cuerpo(self.id, geo.caja(LADO, LADO, LADO))


@plugin.herramienta("lado", "Lado del cubo.")
def lado(sesion):
    return {{"lado": LADO}}


plugin.comando(Cubo, [("veces", "Veces", "entero")], icono="caja", ayuda="{ayuda}")
{extra}
'''
EXTRA = '''

@plugin.herramienta("doble", "El doble del lado.")
def doble(sesion):
    return {"doble": LADO * 2}
'''


def _escribir(carpeta, lado=10, ayuda="Un cubo.", extra=""):
    carpeta.mkdir(exist_ok=True)
    (carpeta / "pyproject.toml").write_text(
        '[project]\nname = "omnicad-plugin-vivo"\nversion = "1.0.0"\n\n[project.entry-points."omnicad.plugins"]\n'
        'vivo = "omnicad_plugin_vivo:plugin"\n\n[build-system]\nrequires = ["setuptools>=61"]\n'
        'build-backend = "setuptools.build_meta"\n', encoding="utf-8")
    (carpeta / "omnicad_plugin_vivo.py").write_text(CODIGO.format(lado=lado, ayuda=ayuda, extra=extra),
                                                    encoding="utf-8")


def _empaquetar(carpeta, salida):
    respuesta = api.llamar(api.Sesion(), "pack_plugin", {"folder": str(carpeta), "output": str(salida)})
    assert respuesta["ok"], respuesta
    return respuesta["result"]["path"]


@pytest.fixture
def entorno(monkeypatch, tmp_path):
    """Registros y carpeta de datos propios; al salir no queda nada del plugin en la sesión de pytest."""
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    for nombre, valor in (("COMANDOS_VISUALES", {}), ("UBICACIONES", {}), ("CARGADOS", {}), ("ERRORES_CARGA", {}),
                          ("_MANEJADORES", {e: [] for e in sdk.EVENTOS})):
        monkeypatch.setattr(sdk, nombre, valor)
    monkeypatch.delenv("OMNICAD_PLUGINS", raising=False)
    seccion = "UTILIDADES/COMPLEMENTOS"
    monkeypatch.setitem(catalogo_cinta.SECCIONES, seccion, list(catalogo_cinta.SECCIONES[seccion]))
    carpeta = tmp_path / "fuente"
    _escribir(carpeta)

    def activar():
        sdk.instalar_plugin(_empaquetar(carpeta, tmp_path / "dist"))
        sdk.guardar_autorizados([NOMBRE])
        sdk._cargar_plugins(registro.herramienta, registro._CATALOGO, operaciones)
        sdk._publicar_comandos(catalogo_atajos.CATALOGO, catalogo_cinta.SECCIONES)
        assert sdk.ERRORES_CARGA == {} and NOMBRE in sdk.CARGADOS

    yield carpeta, activar
    for cargado in list(sdk.CARGADOS.values()):                 # cada plugin vive en su proceso: cerrarlo
        host = getattr(cargado, "_anfitrion", None)
        if host is not None:
            host.cerrar()
    for registros in (registro._CATALOGO, operaciones.TIPOS_OPERACION, ui_comandos.CATALOGO, ui_comandos.POR_TIPO,
                      catalogo_atajos.CATALOGO):
        for clave in [c for c in registros if c.startswith("plugin_vivo__")]:
            del registros[clave]
    sys.modules.pop("omnicad_plugin_vivo", None)
    sys.path[:] = [p for p in sys.path if p != str(tmp_path / "plugins" / "vivo.whl")]


def _llamar(sesion, nombre, **argumentos):
    respuesta = api.llamar(sesion, nombre, argumentos)
    assert respuesta["ok"], respuesta
    return respuesta["result"]


def _volumen(sesion):
    return sum(geo.volumen(c.forma) for c in sesion.doc.estado_final.cuerpos.values())


def _instalado(tmp_path):
    return tmp_path / "plugins" / "vivo.whl"


def test_recargar_toma_el_codigo_nuevo_y_recalcula_los_pasos(entorno, tmp_path):
    carpeta, activar = entorno
    activar()
    sesion = api.Sesion()
    sesion.doc.agregar(operaciones.TIPOS_OPERACION[TIPO](sesion.doc.nuevo_id()))
    assert _volumen(sesion) == pytest.approx(1000)
    _escribir(carpeta, lado=200, extra=EXTRA)
    _instalado(tmp_path).write_bytes(Path(_empaquetar(carpeta, tmp_path / "dist")).read_bytes())
    sdk_aprobaciones.aprobar(NOMBRE, _instalado(tmp_path))      # rueda cambiada a mano: hay que aprobarla de nuevo
    for _ in range(2):                                          # dos veces seguidas: nada duplicado
        resultado = _llamar(sesion, "reload_plugin", plugin=NOMBRE)
    assert resultado["tools"] == ["plugin_vivo__doble", "plugin_vivo__lado"] and resultado["operations"] == [TIPO]
    assert _llamar(sesion, "plugin_vivo__doble") == {"doble": 400}
    assert _volumen(sesion) == pytest.approx(200 ** 3)
    assert catalogo_cinta.SECCIONES["UTILIDADES/COMPLEMENTOS"].count(TIPO) == 1
    assert list(sdk.COMANDOS_VISUALES) == [TIPO]
    _llamar(sesion, "undo")
    assert _volumen(sesion) == 0


@pytest.mark.parametrize("roto", ["def (:\n", "raise RuntimeError('se rompió')\n"])
def test_si_el_codigo_nuevo_falla_queda_el_de_antes(entorno, tmp_path, roto):
    carpeta, activar = entorno
    activar()
    sesion = api.Sesion()
    sesion.doc.agregar(operaciones.TIPOS_OPERACION[TIPO](sesion.doc.nuevo_id()))
    _escribir(carpeta, extra=roto)
    _instalado(tmp_path).write_bytes(Path(_empaquetar(carpeta, tmp_path / "dist")).read_bytes())
    sdk_aprobaciones.aprobar(NOMBRE, _instalado(tmp_path))      # rueda cambiada a mano: hay que aprobarla de nuevo
    respuesta = api.llamar(sesion, "reload_plugin", {"plugin": NOMBRE})
    assert respuesta["error_kind"] == "PLUGIN_RELOAD_FAILED" and "sigue como antes" in respuesta["mensaje"]
    assert _llamar(sesion, "plugin_vivo__lado") == {"lado": 10}
    assert sdk.ERRORES_CARGA == {} and NOMBRE in sdk.CARGADOS and _volumen(sesion) == pytest.approx(1000)


def test_actualizar_activo_deja_el_archivo_anterior_si_el_nuevo_no_carga(entorno, tmp_path):
    from omnicad import sdk_recarga
    carpeta, activar = entorno
    activar()
    antes = _instalado(tmp_path).read_bytes()
    _escribir(carpeta, extra="raise RuntimeError('se rompió')\n")
    with pytest.raises(ValueError, match="se rompió"):
        sdk_recarga.actualizar_activo(NOMBRE, _empaquetar(carpeta, tmp_path / "dist"))
    assert _instalado(tmp_path).read_bytes() == antes
    _escribir(carpeta, lado=30)
    sdk_recarga.actualizar_activo(NOMBRE, _empaquetar(carpeta, tmp_path / "dist"))
    assert _llamar(api.Sesion(), "plugin_vivo__lado") == {"lado": 30}


def test_recargar_un_plugin_instalado_desde_su_carpeta(entorno, tmp_path, monkeypatch):
    """El ciclo de la guía: `pip install -e` + OMNICAD_PLUGINS (acá, una carpeta en sys.path con su .dist-info)."""
    carpeta, _ = entorno
    info = carpeta / "omnicad_plugin_vivo-1.0.0.dist-info"
    info.mkdir()
    (info / "METADATA").write_text("Name: omnicad-plugin-vivo\nVersion: 1.0.0\n", encoding="utf-8")
    (info / "entry_points.txt").write_text("[omnicad.plugins]\nvivo = omnicad_plugin_vivo:plugin\n", encoding="utf-8")
    monkeypatch.syspath_prepend(str(carpeta))
    monkeypatch.setenv("OMNICAD_PLUGINS", NOMBRE)
    sesion = api.Sesion()
    _llamar(sesion, "reload_plugin", plugin=NOMBRE)
    assert _llamar(sesion, "plugin_vivo__lado") == {"lado": 10}
    _escribir(carpeta, lado=2500)
    _llamar(sesion, "reload_plugin", plugin=NOMBRE)
    assert _llamar(sesion, "plugin_vivo__lado") == {"lado": 2500}


def test_solo_se_recarga_lo_que_la_persona_activo(entorno):
    sesion = api.Sesion()
    respuesta = api.llamar(sesion, "reload_plugin", {"plugin": NOMBRE})
    assert respuesta["error_kind"] == "PLUGIN_RELOAD_FAILED" and NOMBRE not in sdk.CARGADOS
    assert "omnicad_plugin_vivo" not in sys.modules


def test_en_la_ventana_cambian_comandos_cinta_y_pestanas(entorno, tmp_path, monkeypatch):
    from omnicad.ui.ventana import VentanaPrincipal
    carpeta, activar = entorno
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "datos"))
    monkeypatch.setenv("OMNICAD_PREAJUSTES", str(tmp_path / "preajustes.json"))
    app = QApplication.instance() or QApplication([])
    v = VentanaPrincipal(prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    try:
        v.show()
        assert TIPO not in v.acciones
        sdk.instalar_plugin(_empaquetar(carpeta, tmp_path / "dist"))
        avisos = []
        monkeypatch.setattr(QMessageBox, "information", lambda *a: avisos.append(a[2]))
        monkeypatch.setattr(QMessageBox, "warning", lambda *a: avisos.append(a[2]))

        def tildar(dlg):
            sdk.guardar_autorizados([NOMBRE])
            return 1

        monkeypatch.setattr(dialogo_plugins.DialogoPlugins, "exec", tildar)
        v.gestionar_plugins()                                    # activar: anda ya, sin cartel de reinicio
        assert avisos == [] and v.acciones[TIPO].toolTip().count("Un cubo.") == 1

        def en_cinta():
            pagina = next(p for i in range(v.cinta.pila.count()) if (p := v.cinta.pila.widget(i)).findChild(
                QToolButton, "titulo_grupo") and any(b.property("seccion_cinta") == "UTILIDADES/COMPLEMENTOS"
                                                     for b in p.findChildren(QToolButton, "titulo_grupo")))
            grupo = next(b for b in pagina.findChildren(QToolButton, "titulo_grupo")
                         if b.property("seccion_cinta") == "UTILIDADES/COMPLEMENTOS")
            return [a for a in grupo.menu().actions() if a.text() == "Cubo vivo"]

        assert en_cinta() == [v.acciones[TIPO]]
        v.doc.agregar(operaciones.TIPOS_OPERACION[TIPO](v.doc.nuevo_id()))
        v.abrir_en_pestana(Documento(), reemplazar_vacio=False)
        v.doc.agregar(operaciones.TIPOS_OPERACION[TIPO](v.doc.nuevo_id()))
        _escribir(carpeta, lado=200, ayuda="Un cubo grande.")
        nueva = _empaquetar(carpeta, tmp_path / "dist")
        vieja = v.acciones[TIPO]
        puente = api.Sesion(v.doc)
        puente.recargar_plugin = v.recargar_plugin
        _instalado(tmp_path).write_bytes(Path(nueva).read_bytes())
        sdk_aprobaciones.aprobar(NOMBRE, _instalado(tmp_path))
        _llamar(puente, "reload_plugin", plugin=NOMBRE)
        app.processEvents()
        assert v.acciones[TIPO] is not vieja and "Un cubo grande." in v.acciones[TIPO].toolTip()
        assert [a for a in v.actions() if a.text() == "Cubo vivo"] == [v.acciones[TIPO]]
        assert en_cinta() == [v.acciones[TIPO]]
        for doc in {id(d): d for d in (v.doc, *(p.doc for p in v._pestanas))}.values():
            assert sum(geo.volumen(c.forma) for c in doc.estado_final.cuerpos.values()) == pytest.approx(200 ** 3)
        v.panel = object()
        with pytest.raises(ValueError, match="Cerrá"):
            v.recargar_plugin(NOMBRE)
        v.panel = None
        v.timeline.espera.show()                    # un cálculo de fondo en curso
        with pytest.raises(ValueError, match="cálculo"):
            v.recargar_plugin(NOMBRE)
        v.timeline.espera.hide()
    finally:
        for p in v._pestanas:
            p.doc.modificado = False
        v.doc.modificado = False
        v.close()
        v.deleteLater()
        app.processEvents()


def test_el_dialogo_actualiza_un_plugin_activo_y_lo_recarga(entorno, tmp_path, monkeypatch):
    carpeta, activar = entorno
    activar()
    app = QApplication.instance() or QApplication([])
    dlg = dialogo_plugins.DialogoPlugins()
    dlg.lista.setCurrentRow(0)
    assert dlg.actualizar.isEnabled() and dlg.recargar.isEnabled() and not dlg._tarjetas[dlg._nombre_elegido()].eliminar.isEnabled()
    assert dlg._tarjetas[dlg._nombre_elegido()].eliminar.toolTip() == "No disponible: destildalo y reiniciá"
    _escribir(carpeta, lado=40)
    nueva = _empaquetar(carpeta, tmp_path / "dist")
    monkeypatch.setattr(dlg, "_elegir_paquete", lambda titulo: nueva)
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)
    dlg.actualizar.click()
    assert dlg.estado.text() == "✓ Actualizado", dlg.estado.toolTip()
    assert _llamar(api.Sesion(), "plugin_vivo__lado") == {"lado": 40}
    assert sdk.autorizados() == (NOMBRE,) and dlg.lista.item(0).checkState().value == 2
    dlg.recargar.click()
    assert dlg.estado.text() == "✓ Recargado" and not dlg.recargar.isHidden()
    dlg.lista.setCurrentItem(None)
    assert dlg.estado.text() == "" and dlg.recargar.isHidden()    # el aviso era del plugin de antes
    dlg.deleteLater()
    app.processEvents()


@pytest.mark.parametrize("respuesta", [QMessageBox.No, QMessageBox.Yes], ids=["no", "si"])
def test_actualizar_un_activo_que_pide_un_permiso_mas_lo_nombra_y_deja_decir_que_no(entorno, tmp_path, monkeypatch,
                                                                                    respuesta):
    """B-2125."""
    carpeta, activar = entorno
    activar()
    antes = _instalado(tmp_path).read_bytes()
    app = QApplication.instance() or QApplication([])
    dlg = dialogo_plugins.DialogoPlugins()
    dlg.lista.setCurrentRow(0)
    _escribir(carpeta, lado=40, extra="import socket\n")
    nueva = _empaquetar(carpeta, tmp_path / "dist")
    preguntas = []
    monkeypatch.setattr(dlg, "_elegir_paquete", lambda titulo: nueva)
    monkeypatch.setattr(QMessageBox, "question", lambda _p, _t, texto, *a: preguntas.append(texto) or respuesta)
    dlg.actualizar.click()
    acepto = respuesta == QMessageBox.Yes
    assert len(preguntas) == 1 and "• Usa internet" in preguntas[0]
    assert _llamar(api.Sesion(), "plugin_vivo__lado") == {"lado": 40 if acepto else 10}
    assert (_instalado(tmp_path).read_bytes() == antes) != acepto
    assert ("red" in sdk_aprobaciones.registro(NOMBRE)["permisos"]) == acepto
    assert sdk_aprobaciones.estado(NOMBRE, _instalado(tmp_path))["vigente"]
    assert dlg.estado.text() == ("✓ Actualizado" if acepto else "")
    dlg.deleteLater()
    app.processEvents()


def test_el_servidor_mcp_ofrece_la_herramienta_que_agrego_el_cambio(entorno, tmp_path, monkeypatch):
    pytest.importorskip("mcp")
    from omnicad.servidor_mcp import servidor
    carpeta, activar = entorno
    activar()

    async def probar():
        s = servidor.crear_servidor()
        corto = servidor.crear_servidor(herramientas=["new_document"], meta=True)    # el del chat
        assert "plugin_vivo__doble" not in {t.name for t in await s.list_tools()}
        _escribir(carpeta, extra=EXTRA)
        _instalado(tmp_path).write_bytes(Path(_empaquetar(carpeta, tmp_path / "dist")).read_bytes())
        sdk_aprobaciones.aprobar(NOMBRE, _instalado(tmp_path))      # rueda cambiada a mano: hay que aprobarla de nuevo
        avisos = []

        class Contexto:
            class session:
                async def send_tool_list_changed():
                    avisos.append("viejo")

            async def notify_tools_changed(self):
                avisos.append("nuevo")

        await s.call_tool("reload_plugin", {"plugin": NOMBRE}, context=Contexto())
        assert avisos == ["nuevo", "viejo"]
        assert "plugin_vivo__doble" in {t.name for t in await s.list_tools()}
        respuesta = await s.call_tool("plugin_vivo__doble", {})
        assert json.loads(respuesta.content[0].text)["result"] == {"doble": 20}
        assert set(s.nombres) == set(servidor.crear_servidor().nombres)
        await corto.call_tool("call_tool", {"name": "reload_plugin", "args": {"plugin": NOMBRE}})
        assert set(corto.nombres) == set(servidor.crear_servidor(herramientas=["new_document"], meta=True).nombres)
        opciones = s._lowlevel_server.create_initialization_options()
        assert opciones.capabilities.tools.list_changed

    asyncio.run(probar())


def test_la_cli_recarga_en_un_batch(entorno, tmp_path, capsys):
    carpeta, activar = entorno
    activar()
    _escribir(carpeta, extra=EXTRA)
    _instalado(tmp_path).write_bytes(Path(_empaquetar(carpeta, tmp_path / "dist")).read_bytes())
    sdk_aprobaciones.aprobar(NOMBRE, _instalado(tmp_path))      # rueda cambiada a mano: hay que aprobarla de nuevo
    pasos = tmp_path / "pasos.jsonl"
    pasos.write_text(json.dumps({"tool": "reload_plugin", "args": {"plugin": NOMBRE}}), encoding="utf-8")
    assert main(["batch", str(pasos), "--json"]) == 0
    assert "plugin_vivo__doble" in json.loads(capsys.readouterr().out)[0]["result"]["tools"]
    assert main(["call", "plugin_vivo__doble", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["result"] == {"doble": 20}
