"""P-565 · SDK 1.84: el extra «inicial_de» de un campo de tarjeta (con qué valor arranca: una preferencia del plugin).
Validación de la declaración, la tarjeta al crear (preferencia guardada, sin guardar, fuera de rango) y al editar."""
import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from omnicad import sdk
from omnicad.timeline.documento import Documento
from omnicad.ui.comando import ContextoComando
from omnicad.ui.comandos.plugins import crear_comando
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal

TIPO = "plugin_unionp565__corte_v1"


class _Corte(sdk.Operacion):
    TIPO = TIPO
    ETIQUETA = "Corte"
    PARAMS = {"holgura": "0.10 mm", "capas": 3, "con_chaflan": False, "rotulo": "A", "modo": "a", "otro": 0.1}
    EXPRESIONES = ("holgura", "otro")

    def ejecutar(self, estado, ctx):
        estado.nuevo_cuerpo(self.id, sdk.geo.caja(10, 10, 5))


def _campos(**por_clave):
    base = {"holgura": ("longitud", {}), "capas": ("entero", {"minimo": 1, "maximo": 10}), "con_chaflan": ("casilla", {}),
            "rotulo": ("texto", {}), "modo": ("opciones", {"opciones": {"a": "A", "b": "B"}})}
    return [(clave, clave.capitalize(), tipo, {**extras, **por_clave.get(clave, {})}) for clave, (tipo, extras) in base.items()]


def _plugin(campos):
    plugin = sdk.Plugin(2)
    plugin.preferencia("holgura_calibrada", "Holgura calibrada", 0.1)
    plugin.preferencia("capas", "Capas", 3)
    plugin.preferencia("chaflan", "Chaflán", False)
    plugin.preferencia("rotulo", "Nombre", "A")
    plugin.preferencia("modo", "Modo", "a", tipo="lista", opciones=["a", "b"])
    plugin.preferencia("libre", "Libre", "a")
    plugin.preferencia("otra", "Otra", "z")
    plugin.preferencia("grande", "Grande", 50)
    plugin.preferencia("token", "Token", "", tipo="secreto")
    plugin.preferencia("carpeta", "Carpeta", "", tipo="carpeta")
    plugin.operacion(_Corte)
    plugin.comando(_Corte, campos, icono="caja", ayuda="Prueba.")
    plugin.id = "unionp565"
    return plugin


TODOS = _campos(holgura={"inicial_de": "holgura_calibrada"}, capas={"inicial_de": "capas"},
                con_chaflan={"inicial_de": "chaflan"}, rotulo={"inicial_de": "rotulo"}, modo={"inicial_de": "modo"})


@pytest.fixture
def cargado(monkeypatch, tmp_path):
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    plugin = _plugin(TODOS)
    monkeypatch.setattr(sdk, "CARGADOS", {"unionp565": plugin})
    monkeypatch.setitem(_DECL, "d", sdk._validar_comandos(plugin)[TIPO])
    return plugin


_DECL = {}


def _iniciales(ctx=None):
    comando = crear_comando(TIPO, _DECL["d"])()
    return {c.clave: c.defecto for c in comando.campos(ctx or ContextoComando(Documento()))}


def test_la_capacidad_y_la_version():
    assert sdk.ofrece("valor_inicial_de_preferencia") and sdk._version(sdk.VERSION_SDK) >= sdk._version("1.84")


def test_una_declaracion_buena_se_acepta():
    assert sdk._validar_comandos(_plugin(TODOS))[TIPO][1] == tuple(TODOS)


@pytest.mark.parametrize("campo, motivo", [
    (("holgura", "H", "longitud", {"inicial_de": "no_existe"}), "no es una preferencia de este plugin"),
    (("holgura", "H", "longitud", {"inicial_de": "token"}), "no sirve para un campo"),        # un secreto no viaja a la tarjeta
    (("rotulo", "N", "texto", {"inicial_de": "carpeta"}), "no sirve para un campo"),
    (("holgura", "H", "longitud", {"inicial_de": "chaflan"}), "no sirve para un campo"),      # bool en una expresión
    (("capas", "C", "entero", {"inicial_de": "holgura_calibrada"}), "no sirve para un campo"),   # float en un entero
    (("con_chaflan", "C", "casilla", {"inicial_de": "capas"}), "no sirve para un campo"),
    (("holgura", "H", "longitud", {"inicial_de": 3}), "es la clave de una preferencia"),
    (("holgura", "H", "longitud", {"inicial_de": None}), "es la clave de una preferencia"),
])
def test_una_declaracion_mala_se_rechaza(campo, motivo):
    with pytest.raises(ValueError, match=motivo):
        sdk._validar_comandos(_plugin([campo]))


def test_solo_en_tipos_con_un_valor_simple():
    with pytest.raises(ValueError, match="solo vale en un campo"):
        sdk._validar_campo(_Corte, ("holgura", "H", "deslizador", {"inicial_de": "x", "minimo": 0, "maximo": 1}))


def test_sin_guardar_arranca_con_la_preferencia_por_defecto(cargado):
    assert _iniciales() == {"holgura": 0.1, "capas": 3, "con_chaflan": False, "rotulo": "A", "modo": "a"}


def test_con_lo_guardado_arranca_con_lo_guardado(cargado):
    sdk.guardar_preferencias("unionp565", {"holgura_calibrada": 0.15, "capas": 5, "chaflan": True, "rotulo": "Z", "modo": "b"})
    assert _iniciales() == {"holgura": 0.15, "capas": 5, "con_chaflan": True, "rotulo": "Z", "modo": "b"}


def test_un_valor_que_el_campo_no_admite_deja_el_de_params(monkeypatch, tmp_path):
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    plugin = _plugin(_campos(capas={"inicial_de": "capas", "maximo": 4}, modo={"inicial_de": "libre"}))
    monkeypatch.setattr(sdk, "CARGADOS", {"unionp565": plugin})
    monkeypatch.setitem(_DECL, "d", sdk._validar_comandos(plugin)[TIPO])
    sdk.guardar_preferencias("unionp565", {"capas": 8, "libre": "c"})     # 8 pasa el máximo y «c» no es una opción
    assert _iniciales() == {"holgura": "0.10 mm", "capas": 3, "con_chaflan": False, "rotulo": "A", "modo": "a"}


def test_al_editar_manda_el_paso_y_sin_plugin_activo_queda_params(cargado, monkeypatch):
    sdk.guardar_preferencias("unionp565", {"holgura_calibrada": 0.15})
    ctx = ContextoComando(Documento())
    ctx.op = _Corte(None, "Corte", False)
    assert _iniciales(ctx)["holgura"] == "0.10 mm"
    monkeypatch.setattr(sdk, "CARGADOS", {})
    assert _iniciales()["holgura"] == "0.10 mm"


def test_la_tarjeta_real_arranca_con_la_preferencia_y_el_paso_guarda_lo_aceptado(cargado, monkeypatch, tmp_path):
    from omnicad.ui.comandos import CATALOGO, POR_TIPO, registrar
    from omnicad.timeline.operaciones import TIPOS_OPERACION
    sdk.guardar_preferencias("unionp565", {"holgura_calibrada": 0.15})
    monkeypatch.setitem(TIPOS_OPERACION, TIPO, _Corte)
    monkeypatch.setitem(sdk.COMANDOS_VISUALES, TIPO, sdk._validar_comandos(cargado)[TIPO])
    clase = crear_comando(TIPO, sdk.COMANDOS_VISUALES[TIPO])
    monkeypatch.setitem(CATALOGO, TIPO, clase)
    monkeypatch.setitem(POR_TIPO, TIPO, clase)
    registrar(clase)
    app = QApplication.instance() or QApplication([])
    v = VentanaPrincipal(Documento(), prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    app.processEvents()
    try:
        panel = v.ejecutar_comando(clase())
        app.processEvents()
        assert panel.valores["holgura"] == 0.15 and panel.widgets["holgura"].text() == "0.15"
        panel.aceptar()                               # sin tocar nada: el paso guarda lo que mostraba la tarjeta
        app.processEvents()
        assert float(v.doc.operaciones[-1].p["holgura"]) == 0.15 and v.doc.resultado(v.doc.operaciones[-1].id).estado == "ok"
        v.editar_operacion(v.doc.operaciones[-1].id)
        app.processEvents()
        panel = v.panel
        panel.set_valor("holgura", "0.2")
        app.processEvents()
        panel.aceptar()
        app.processEvents()
        op = v.doc.operaciones[-1]
        assert op.p["holgura"] == "0.2" and len(v.doc.operaciones) == 1
        v.editar_operacion(op.id)                    # al editar vuelve lo aceptado, no la preferencia
        app.processEvents()
        assert v.panel.widgets["holgura"].text() == "0.2"
    finally:
        if v.panel is not None:
            v.panel.cancelar()
        v.doc.modificado = False
        v.close()


# ---------------------------------------------------------------- lo que revisó Opus: acciones, valores imposibles, describe, una lectura
def _con_accion(campos, valores):
    plugin = sdk.Plugin(2)
    plugin.preferencia("token", "Token", "", tipo="secreto")
    plugin.preferencia("holgura_calibrada", "Holgura", 0.1)
    plugin.preferencia("capas", "Capas", 3)

    @plugin.accion("marcar", "Marcar", campos, ayuda="Prueba.", valores=valores)
    def _marcar(sesion, valores):
        return None
    plugin.id = "unionp565"
    return plugin


def test_una_accion_tambien_se_valida():
    """Sacar `_validar_inicial_de` de `_validar_acciones` deja pasar un secreto en la tarjeta: este test lo ve."""
    secreto = [("clave", "Clave", "texto", {"inicial_de": "token"})]
    with pytest.raises(ValueError, match="no sirve para un campo"):
        sdk._validar_acciones(_con_accion(secreto, {"clave": ""}), "unionp565", set())
    with pytest.raises(ValueError, match="no es una preferencia de este plugin"):
        sdk._validar_acciones(_con_accion([("h", "H", "longitud", {"inicial_de": "otra"})], {"h": "0.1"}), "unionp565", set())


def test_la_tarjeta_de_una_accion_arranca_con_la_preferencia(monkeypatch, tmp_path):
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    plugin = _con_accion([("holgura", "Holgura", "longitud", {"inicial_de": "holgura_calibrada"})], {"holgura": "0.10 mm"})
    monkeypatch.setattr(sdk, "CARGADOS", {"unionp565": plugin})
    sdk.guardar_preferencias("unionp565", {"holgura_calibrada": 0.15})
    tipo = "plugin_unionp565__marcar"
    comando = crear_comando(tipo, sdk._validar_acciones(plugin, "unionp565", set())[tipo])()
    assert {c.clave: c.defecto for c in comando.campos(ContextoComando(Documento()))}["holgura"] == 0.15


@pytest.mark.parametrize("campo, motivo", [
    (("modo", "M", "opciones", {"opciones": {"a": "A", "b": "B"}, "inicial_de": "otra"}), "da valores que el campo no tiene"),   # defecto «z»
    (("modo", "M", "opciones", {"opciones": {"a": "A"}, "inicial_de": "modo"}), "da valores que el campo no tiene"),             # la lista admite «b»
    (("capas", "C", "entero", {"maximo": 10, "inicial_de": "grande"}), "fuera de «minimo» y «maximo»"),                         # defecto 50
])
def test_un_inicial_de_que_nunca_se_aplica_se_rechaza(campo, motivo):
    with pytest.raises(ValueError, match=motivo):
        sdk._validar_comandos(_plugin([campo]))


def test_describe_plugin_card_dice_con_que_arranca_cada_campo(cargado, monkeypatch):
    from omnicad import api
    monkeypatch.setitem(sdk.COMANDOS_VISUALES, TIPO, _DECL["d"])
    r = api.llamar(api.Sesion(), "describe_plugin_card", {"command": TIPO})
    assert r["ok"], r
    assert {f["key"]: f["initial_from"] for f in r["result"]["fields"]} == {
        "holgura": "holgura_calibrada", "capas": "capas", "con_chaflan": "chaflan", "rotulo": "rotulo", "modo": "modo"}


def test_las_preferencias_se_leen_una_sola_vez_por_tarjeta(cargado, monkeypatch):
    llamadas = []
    original = sdk.preferencias_de
    monkeypatch.setattr(sdk, "preferencias_de", lambda nombre: llamadas.append(nombre) or original(nombre))
    assert len(_iniciales()) == 5          # cinco campos con `inicial_de`
    assert llamadas == ["unionp565"]
