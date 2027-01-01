"""P-603 · La tarjeta «viva» de una acción de plugin: queda abierta, cada cambio y cada botón se aplica al momento como su
propio paso, «Deshacer» deshace solo lo hecho desde que se abrió y abajo hay un solo «Cerrar»."""
import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton
from test_sdk_campos import _abrir, _poner, ventana  # noqa: F401 (ventana es el fixture)

from omnicad import api, sdk, sdk_acciones, sdk_anfitrion, sdk_aprobaciones, sdk_proceso
from omnicad.api import registro
from omnicad.timeline import operaciones

TIPO = "plugin_p603__anotar"
BOTONES = (("deshacer", "Deshacer"), ("borrar", "Borrar"))


def _trazos(doc):
    return doc.datos_de_plugin("p603").get("trazos", [])


@pytest.fixture
def anotar(monkeypatch):
    """Cada llamada: «Borrar» borra; un color nuevo pinta el último trazo. Devuelve la lista de llamadas."""
    llamadas = []
    plugin = sdk.Plugin(2)

    def funcion(sesion, v):
        llamadas.append((v["color"], v["boton"]))
        datos = sesion.doc.datos_de_plugin("p603")
        if v["boton"] == "borrar":
            datos = {**datos, "trazos": []}
        elif v["color"] == "mal":
            raise ValueError("Ese color no existe.")
        elif v["color"] and datos.get("trazos"):
            datos = {**datos, "trazos": [*datos["trazos"][:-1], v["color"]]}
        sesion.doc.fijar_datos_de_plugin("p603", datos)

    plugin.accion("anotar", "Anotar", [("color", "Color", "texto")], valores={"color": ""}, icono="caja",
                  ayuda="Prueba.", viva=True, botones=BOTONES)(funcion)
    for clave, comando in sdk._validar_acciones(plugin, "p603", set()).items():
        monkeypatch.setitem(sdk.COMANDOS_VISUALES, clave, comando)
    return llamadas


def _esperar(ms=60):
    QTest.qWait(ms)


def _trazo(doc, color="negro"):
    doc.fijar_datos_de_plugin("p603", {"trazos": [*_trazos(doc), color]})       # como el soltar de un trazo
    QApplication.processEvents()


def test_la_tarjeta_viva_como_una_persona(ventana, monkeypatch, anotar):  # noqa: F811
    doc = ventana.doc
    _trazo(doc, "de antes")
    panel = _abrir(ventana, monkeypatch, TIPO)
    _esperar()
    assert anotar == [("", "")] and len(doc._deshacer) == 1          # al abrir corre; sin cambios no deja paso
    deshacer, borrar = (panel.findChild(QPushButton, f"boton_viva_{c}") for c, _ in BOTONES)
    assert panel.boton_ok.text() == "Cerrar" and panel.boton_cancelar.isHidden()
    assert deshacer.isEnabled()                                      # B-2573: lo último de antes también se deshace
    for _ in range(3):
        _trazo(doc)
    assert deshacer.isEnabled()
    _poner(panel, "color", "rojo")
    _esperar(600)
    assert _trazos(doc)[-1] == "rojo" and ventana.panel is panel
    ventana.acciones["deshacer"].trigger()                  # Ctrl+Z con la tarjeta abierta: deshace y no la cierra
    _esperar()
    assert ventana.panel is panel and _trazos(doc)[-1] == "negro"
    borrar.click()
    _esperar()
    assert _trazos(doc) == [] and anotar[-1][1] == "borrar"
    deshacer.click()                                        # trae de vuelta todo lo borrado
    _esperar()
    assert _trazos(doc) == ["de antes", "negro", "negro", "negro"]
    for _ in range(3):
        deshacer.click()
        _esperar()
    assert _trazos(doc) == ["de antes"] and deshacer.isEnabled()         # B-2573: también lo de antes de abrir...
    for _ in range(3):
        deshacer.click()
        _esperar()
    assert _trazos(doc) == [] and not deshacer.isEnabled()               # ...y ahí para: nada que no sea del plugin
    _trazo(doc, "de antes")
    antes = len(anotar)
    _poner(panel, "color", "mal")                           # Enter confirma lo tecleado y no cierra
    QTest.keyClick(panel.widgets["color"], Qt.Key_Return)
    _esperar()
    assert ventana.panel is panel and len(anotar) == antes + 1
    assert "Ese color no existe." in (panel.mensaje.toolTip() or panel.mensaje.text()) and panel.boton_ok.isEnabled()
    panel.boton_ok.click()
    _esperar()
    assert ventana.panel is None and len(anotar) == antes + 1 and _trazos(doc) == ["de antes"]   # «Cerrar» no vuelve a correr


def test_cerrar_con_el_calculo_aparte_no_pierde_lo_tecleado(ventana, monkeypatch, anotar):  # noqa: F811
    doc, pendientes = ventana.doc, []
    panel = _abrir(ventana, monkeypatch, TIPO)
    _esperar()
    _trazo(doc)
    with monkeypatch.context() as m:
        m.setattr(ventana, "_cambio_aparte", lambda _funcion, al_terminar=None: pendientes.append(al_terminar))
        _poner(panel, "color", "rojo")
        panel.boton_ok.click()                              # antes de que corra solo: el cálculo va aparte
        assert ventana.panel is panel and len(pendientes) == 1
    pendientes[0]()                                         # termina: aplica y recién ahí cierra
    _esperar()
    assert ventana.panel is None and _trazos(doc) == ["rojo"]


@pytest.mark.parametrize("salida", ["esc", "otro_diseno"])
def test_salir_no_revierte(ventana, monkeypatch, anotar, salida):  # noqa: F811
    doc, avisos = ventana.doc, []
    monkeypatch.setattr(sdk, "emitir", lambda evento, *_a: avisos.append(evento))
    panel = _abrir(ventana, monkeypatch, TIPO)
    _esperar()
    _trazo(doc)
    if salida == "esc":
        QTest.keyClick(panel, Qt.Key_Escape)
    else:
        ventana.nuevo()
    _esperar()
    assert ventana.panel is None and _trazos(doc) == ["negro"]
    assert ("tarjeta_cancelada" if salida == "esc" else "tarjeta_aceptada") in avisos
    for pestana in ventana._pestanas:
        pestana.doc.modificado = False      # al cerrar la ventana del test no pregunta si descarta


def test_por_mcp_y_cli(anotar):
    accion = sdk.COMANDOS_VISUALES[TIPO][0]
    sesion = api.Sesion()
    _trazo(sesion.doc)
    herramienta = sdk_acciones.herramienta_de_accion(accion)
    herramienta(sesion, {"color": "azul"})
    assert _trazos(sesion.doc) == ["azul"]
    herramienta(sesion, {"boton": "borrar"})
    assert _trazos(sesion.doc) == []
    for mal in ("deshacer", "otro"):
        with pytest.raises(Exception, match="Botón desconocido"):
            herramienta(sesion, {"boton": mal})
    assert "boton (borrar" in sdk_acciones.descripcion(accion, "Ayuda")


@pytest.mark.parametrize("extras", [{"botones": BOTONES}, {"viva": True, "botones": (("a b", "A"),)},
                                    {"viva": True, "botones": (("a", "A"), ("a", "B"))}])
def test_declaracion_invalida(extras):
    with pytest.raises(ValueError):
        sdk.Plugin(2).accion("x", "X", ayuda="x", **extras)


# B-2145: el mismo recorrido con el plugin instalado, que corre aislado en su proceso (como todos los instalados)
CODIGO = '''from omnicad.sdk import Plugin

plugin = Plugin(2, descripcion="Tarjeta viva.")


@plugin.accion("anotar", "Anotar", [("color", "Color", "texto")], valores={"color": ""}, icono="caja", ayuda="Prueba.",
               viva=True, botones=(("deshacer", "Deshacer"), ("borrar", "Borrar")))
def anotar(sesion, v):
    trazos = plugin.datos(sesion).get("trazos", [])
    if v["boton"] == "borrar":
        plugin.guardar_datos(sesion, {"trazos": []})
    elif v["color"] and trazos:
        plugin.guardar_datos(sesion, {"trazos": [*trazos[:-1], v["color"]]})
'''
PYPROJECT = ('[project]\nname = "omnicad-plugin-p603"\nversion = "1.0.0"\n\n[project.entry-points."omnicad.plugins"]\n'
             'p603 = "omnicad_plugin_p603:plugin"\n\n[build-system]\nrequires = ["setuptools>=61"]\n'
             'build-backend = "setuptools.build_meta"\n')


@pytest.fixture
def aislado(monkeypatch, tmp_path):
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path / "datos")
    monkeypatch.setattr(sdk, "entry_points", lambda **_: [])
    for nombre, valor in (("COMANDOS_VISUALES", {}), ("UBICACIONES", {}), ("SIGUIENTES", {}), ("CARGADOS", {}),
                          ("ERRORES_CARGA", {}), ("_MANEJADORES", {e: [] for e in sdk.EVENTOS})):
        monkeypatch.setattr(sdk, nombre, valor)
    monkeypatch.delenv("OMNICAD_PLUGINS", raising=False)
    fuente = tmp_path / "fuente"
    fuente.mkdir()
    (fuente / "pyproject.toml").write_text(PYPROJECT, encoding="utf-8")
    (fuente / "omnicad_plugin_p603.py").write_text(CODIGO, encoding="utf-8")
    paquete = api.llamar(api.Sesion(), "pack_plugin", {"folder": str(fuente), "output": str(tmp_path / "dist")})
    assert paquete["ok"], paquete
    sdk.instalar_plugin(paquete["result"]["path"])
    sdk.guardar_autorizados(["p603"])
    sdk_aprobaciones.aprobar("p603", tmp_path / "datos" / "plugins" / "p603.whl", ("lee", "cambia", "datos"))
    sdk._cargar_plugins(registro.herramienta, registro._CATALOGO, operaciones)
    try:
        assert sdk.ERRORES_CARGA == {} and getattr(sdk.CARGADOS["p603"], "_anfitrion", None) is not None
        yield
    finally:
        for cargado in sdk.CARGADOS.values():
            cargado._anfitrion.cerrar()
        for clave in [c for c in registro._CATALOGO if c.startswith("plugin_p603__")]:
            del registro._CATALOGO[clave]


def test_la_tarjeta_viva_de_un_plugin_aislado(ventana, monkeypatch, aislado):  # noqa: F811
    doc = ventana.doc
    _trazo(doc, "de antes")
    panel = _abrir(ventana, monkeypatch, TIPO)
    _esperar(600)
    deshacer, borrar = (panel.findChild(QPushButton, f"boton_viva_{c}") for c, _ in BOTONES)
    assert panel.boton_ok.text() == "Cerrar" and panel.boton_cancelar.isHidden()
    _trazo(doc)
    _poner(panel, "color", "rojo")
    _esperar(1500)
    assert ventana.panel is panel and _trazos(doc) == ["de antes", "rojo"]
    borrar.click()
    _esperar(600)
    assert _trazos(doc) == []
    deshacer.click()                                        # trae lo borrado; otro, quita el color
    _esperar(600)
    assert _trazos(doc) == ["de antes", "rojo"]
    deshacer.click()
    _esperar(600)
    assert _trazos(doc) == ["de antes", "negro"]
    panel.boton_ok.click()
    _esperar(600)
    assert ventana.panel is None and _trazos(doc) == ["de antes", "negro"]


def test_lo_que_declara_un_plugin_viaja_completo_al_anfitrion():
    """B-2145: un atributo nuevo de `Plugin` que falte en alguna de las dos listas se pierde en un plugin aislado."""
    propios = {"_operaciones", "descripcion", "id", "sdk_minimo", "version", "version_api"}   # viajan aparte o no viajan
    declarado = set(vars(sdk.Plugin(2))) - propios
    assert declarado == set(sdk_anfitrion._ATRIBUTOS) == set(sdk_proceso.ATRIBUTOS_PLUGIN)


def test_los_botones_que_manda_un_plugin_aislado_se_revisan():
    plugin = sdk.Plugin(2)
    plugin.accion("x", "X", ayuda="x", viva=True)(lambda sesion, v: None)
    plugin._vivas["x"] = (("a", 1),)                       # lo que la declaración no deja, mandado por el hijo
    with pytest.raises(ValueError, match="botones"):
        sdk._validar_acciones(plugin, "p603", set())
