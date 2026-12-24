"""P-401 · Campos de tarjeta del SDK 1.12: archivo, color, deslizador, calculado y «mostrar según otro campo».
Se prueban en la declaración, por MCP/CLI y en la tarjeta de la ventana."""
import sys
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog

from omnicad import api, sdk
from omnicad.api.errores import ErrorAPI
from omnicad.sdk_acciones import valores_de
from omnicad.timeline.documento import Documento
from omnicad.timeline.operaciones import TIPOS_OPERACION
from omnicad.ui import preajustes_ui
from omnicad.ui.aspectos_ui import BotonColor
from omnicad.ui.comando import hits_cuerpos
from omnicad.ui.comandos import CATALOGO, POR_TIPO
from omnicad.ui.comandos.plugins import crear_comando
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal

import test_sdk_ejemplos

activar = test_sdk_ejemplos.activar      # fixture: empaqueta, instala y carga el ejemplo

TIPO = "plugin_ficha__exportar"


class _Marca(sdk.Operacion):
    TIPO = "plugin_campos__marca_v1"
    ETIQUETA = "Marca"
    PARAMS = {"hueco": False, "diametro": "3 mm", "alto": 5, "factor": 1.0, "color": "#3b82f6", "origen": ""}
    EXPRESIONES = ("diametro",)

    def ejecutar(self, estado, ctx):
        estado.nuevo_cuerpo(self.id, sdk.geo.caja(10, 10, self.p["alto"]))


def _nota(valores, _estado):
    return f"alto {valores['alto']}, diámetro {valores['diametro']:g}"


_TARJETA = (
    ("hueco", "Hueco", "casilla"),
    ("diametro", "Diámetro", "longitud", {"visible_si": {"hueco": True}, "asa": sdk.CajaValor((0, 0, 0))}),
    ("alto", "Alto", "deslizador", {"minimo": 1, "maximo": 20}),
    ("factor", "Factor", "deslizador", {"minimo": 0.5, "maximo": 3.0, "decimales": 2}),
    ("color", "Color", "color"),
    ("origen", "Origen", "archivo", {"opcional": True, "filtro": "Texto (*.txt)"}),
    ("nota", "Nota", "calculado", {"calcular": _nota}),
)


@pytest.fixture
def marca(monkeypatch):
    plugin = sdk.Plugin(2)
    plugin.operacion(_Marca)
    plugin.comando(_Marca, list(_TARJETA), icono="caja", ayuda="Prueba.")
    monkeypatch.setitem(TIPOS_OPERACION, _Marca.TIPO, _Marca)
    monkeypatch.setitem(sdk.COMANDOS_VISUALES, _Marca.TIPO, sdk._validar_comandos(plugin)[_Marca.TIPO])


@pytest.fixture
def ventana(tmp_path):
    app = QApplication.instance() or QApplication([])
    v = VentanaPrincipal(Documento(), prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1100, 750)
    v.show()
    app.processEvents()
    yield v
    v.doc.modificado = False
    v.close()


def _llamar(sesion, nombre, **argumentos):
    respuesta = api.llamar(sesion, nombre, argumentos)
    assert respuesta["ok"], respuesta
    return respuesta["result"]


def _abrir(v, monkeypatch, tipo):
    clase = crear_comando(tipo, sdk.COMANDOS_VISUALES[tipo])
    monkeypatch.setitem(CATALOGO, tipo, clase)    # se quita al terminar: si no, queda en las claves de comandos
    panel = v.ejecutar_comando(clase())
    QApplication.processEvents()
    return panel


def _poner(panel, clave, valor):
    panel.set_valor(clave, valor)
    QApplication.processEvents()
    panel._calcular_previa_ahora()          # sin esperar al reloj de la vista previa


def _se_ve(panel, clave):
    return not panel.widgets[clave].isHidden()      # aunque «Más opciones» esté plegada


def _caja(sesion):
    _llamar(sesion, "create_box", length=10, width=10, height=10, name="Taco")
    return [c["id"] for c in _llamar(sesion, "get_scene_info")["bodies"]]


# ---------------------------------------------------------------- la declaración

_MALOS = [
    (("alto", "Alto", "deslizador", {"minimo": 1}), "no coincide"),                       # sin máximo
    (("alto", "Alto", "deslizador", {"minimo": 6, "maximo": 20}), "no coincide"),         # el de fábrica queda fuera
    (("alto", "Alto", "deslizador", {"minimo": 0.5, "maximo": 20}), "no coincide"),       # no entero sin «decimales»
    (("factor", "Factor", "deslizador", {"minimo": 0, "maximo": 3, "decimales": 9}), "no coincide"),
    (("diametro", "Diámetro", "color"), "no coincide"),                                   # no es «#rrggbb»
    (("origen", "Origen", "archivo", {"modo": "guardar"}), "solo vale en una acción"),
    (("origen", "Origen", "archivo", {"modo": "carpeta"}), "solo vale en una acción"),       # P-507
    (("origen", "Origen", "archivo", {"modo": "varios"}), "solo vale en una acción"),
    (("color", "Color", "archivo"), "no coincide"),                                       # el de fábrica no es vacío
    (("alto", "Alto", "calculado", {"calcular": _nota}), "no va en PARAMS"),
    (("nota", "Nota", "calculado"), "calcular"),
    (("color", "Color", "color", {"visible_si": {"nada": True}}), "visible_si"),
    (("color", "Color", "color", {"visible_si": {"hueco": "sí"}}), "visible_si"),
    (("color", "Color", "color", {"visible_si": {}}), "visible_si"),
    (("color", "Color", "color", {"invento": 1}), "extras admitidos"),
    (("color", "Color", "color", {"grupo": 3}), "grupo"),
    (("color", "Color", "color", {"etiqueta_si": "x"}), "etiqueta_si"),
    (("color", "Color", "color", {"etiqueta_arriba": "sí"}), "etiqueta_arriba"),
    (("color", "Color", "color", {"al_lado": 1}), "al_lado"),
]


@pytest.mark.parametrize("campo, motivo", _MALOS)
def test_la_declaracion_mala_dice_que_corregir(campo, motivo):
    plugin = sdk.Plugin(2)
    plugin.operacion(_Marca)
    plugin.comando(_Marca, [("hueco", "Hueco", "casilla"), campo], icono="caja", ayuda="Prueba.")
    with pytest.raises(ValueError, match=motivo):
        sdk._validar_comandos(plugin)


def test_la_condicion_solo_mira_un_campo_anterior():
    plugin = sdk.Plugin(2)
    plugin.accion("a", "A", [("color", "Color", "color", {"visible_si": {"hueco": True}}), ("hueco", "Hueco", "casilla")],
                  ayuda="Prueba.", valores={"color": "#000000", "hueco": False})(lambda s, v: None)
    with pytest.raises(ValueError, match="visible_si"):
        sdk._validar_acciones(plugin, "prueba", set())


def test_visible_si_puede_ser_una_funcion():
    """SDK 1.61: `visible_si` como función(valores) -> bool, para condiciones que la igualdad
    no expresa (p. ej. «la Referencia elegida es una cara plana»)."""
    campos = (("a", "A", "casilla"),
              ("b", "B", "texto", {"visible_si": lambda v: bool(v.get("a"))}))
    assert sdk._campos_visibles(campos, {"a": True}) == {"a", "b"}
    assert sdk._campos_visibles(campos, {"a": False}) == {"a"}
    assert sdk._campos_visibles(campos, {}) == {"a"}
    plugin = sdk.Plugin(2)
    plugin.operacion(_Marca)
    plugin.comando(_Marca, [("hueco", "Hueco", "casilla"),
                            ("color", "Color", "color", {"visible_si": lambda v: bool(v.get("hueco"))})],
                   icono="caja", ayuda="Prueba.")
    sdk._validar_comandos(plugin)                       # no debe tirar
    assert sdk.ofrece("visible_si_funcion")
    # una función que falla solo oculta su campo (en `_campos_visibles` y en la tarjeta)
    malo = (("a", "A", "casilla"), ("b", "B", "texto", {"visible_si": lambda v: 1 / 0}))
    assert sdk._campos_visibles(malo, {"a": True}) == {"a"}
    plugin2 = sdk.Plugin(2)
    plugin2.operacion(_Marca)
    plugin2.comando(_Marca, [("hueco", "Hueco", "casilla"),
                             ("color", "Color", "color", {"visible_si": lambda v: 1 / 0})],
                    icono="caja", ayuda="Prueba.")
    from omnicad.ui.comando import ContextoComando

    comando = crear_comando(_Marca.TIPO, sdk._validar_comandos(plugin2)[_Marca.TIPO])()
    color = next(c for c in comando.campos(ContextoComando(Documento())) if c.clave == "color")
    assert color.visible_si({"hueco": True}) is False


def test_grupo_y_etiqueta_si_llegan_a_la_tarjeta():
    """SDK 1.62: «grupo» (subtítulo) y «etiqueta_si» (etiqueta según los valores) pasan a la tarjeta."""
    plugin = sdk.Plugin(2)
    plugin.operacion(_Marca)
    plugin.comando(_Marca, [("hueco", "Hueco", "casilla"),
                            ("color", "Color", "color", {"grupo": lambda v: "Grupo X" if v.get("hueco") else "Grupo Y",
                                                         "grupo_hint": lambda v: "hint" if v.get("hueco") else "",
                                                         "etiqueta_si": lambda v: "Tapado" if v.get("hueco") else "Color"}),
                            ("diametro", "Diámetro", "longitud", {"etiqueta_arriba": True, "al_lado": True})],
                   icono="caja", ayuda="Prueba.")
    from omnicad.ui.comando import ContextoComando

    comando = crear_comando(_Marca.TIPO, sdk._validar_comandos(plugin)[_Marca.TIPO])()
    campos = {c.clave: c for c in comando.campos(ContextoComando(Documento()))}
    assert campos["color"].grupo({"hueco": True}) == "Grupo X"
    assert campos["color"].grupo_hint({"hueco": False}) == ""
    assert campos["color"].etiqueta_si({"hueco": True}) == "Tapado"
    assert campos["color"].etiqueta_si({"hueco": False}) == "Color"
    assert campos["diametro"].etiqueta_arriba and campos["diametro"].al_lado
    assert sdk.ofrece("grupos_de_tarjeta") and sdk.ofrece("campos_al_lado")


def test_en_vista_desplazamiento():
    """SDK 1.64: `desplazamiento` (dx, dy) en píxeles corre la caja flotante desde el ancla."""
    from omnicad import sdk_vista

    bien = [("objetos", "Objetos", "cuerpos", {}),
            ("cantidad", "Cantidad", "entero", {"minimo": 1, "maximo": 9,
                                                "visor": sdk.EnVista("objetos", desplazamiento=(150, 24))})]
    sdk_vista.validar_controles("Prueba", bien, sdk.tipos_seleccion)
    assert sdk.ofrece("control_desplazado")
    mal = [("objetos", "Objetos", "cuerpos", {}),
           ("cantidad", "Cantidad", "entero", {"visor": sdk.EnVista("objetos", desplazamiento=(1, 2, 3))})]
    with pytest.raises(ValueError, match="desplazamiento"):
        sdk_vista.validar_controles("Prueba", mal, sdk.tipos_seleccion)
    # SDK 1.65: «maximo» topa el deslizador flotante aunque el campo admita más (se escribe en la tarjeta)
    con_tope = [("objetos", "Objetos", "cuerpos", {}),
                ("cantidad", "Cantidad", "entero", {"minimo": 1, "maximo": 500,
                                                    "visor": sdk.EnVista("objetos", maximo=50)})]
    sdk_vista.validar_controles("Prueba", con_tope, sdk.tipos_seleccion)
    assert sdk.ofrece("deslizador_con_tope")
    for tope in ("50", True, 0):
        malo = [("objetos", "Objetos", "cuerpos", {}),
                ("cantidad", "Cantidad", "entero", {"minimo": 1, "maximo": 500,
                                                    "visor": sdk.EnVista("objetos", maximo=tope)})]
        with pytest.raises(ValueError, match="maximo"):
            sdk_vista.validar_controles("Prueba", malo, sdk.tipos_seleccion)


def test_seleccion_operacion_resuelve_los_cuerpos_del_paso():
    """SDK 1.66: el tipo «operaciones» resuelve al compuesto de los cuerpos que dejó el paso."""
    from omnicad.timeline import entidades as ent

    assert sdk.tipos_seleccion("operaciones") == (("operacion",), True)
    assert sdk.ofrece("operaciones_en_seleccion")
    sesion = api.Sesion()
    _llamar(sesion, "create_box", length=10, width=10, height=10, name="Taco")
    estado = sesion.doc.estado_final
    op_id = sesion.doc.operaciones[-1].id
    e = ent.resolver({"tipo": "operacion", "id": op_id, "nombre": "Caja"}, estado)
    assert e.tipo == "operacion" and e.forma is not None and e.tipo_cuerpo_op == "solido"
    assert e.nombre_op == "Caja"
    assert sdk.resolver_seleccion([{"tipo": "operacion", "id": op_id}], estado, ("operaciones",))
    assert ent.dependencias({"tipo": "operacion", "id": op_id}) == {op_id}
    # un paso que modifica en sitio (chaflán): no crea cuerpos con su id; valen los referenciados en sus parámetros
    from omnicad.nucleo import geometria as g
    from omnicad.nucleo import referencias as refs

    cid, cuerpo = next(iter(estado.cuerpos.items()))
    forma = cuerpo.forma
    arista = max(refs.subformas(forma, "arista"), key=lambda a: g.centro_masa(a, superficie=True)[2])
    _llamar(sesion, "run_operation", type="chaflan",
            params={"aristas": [refs.referencia(cid, arista, forma)], "distancia": "2 mm"})
    op_ch = sesion.doc.operaciones[-1].id
    e2 = ent.resolver({"tipo": "operacion", "id": op_ch}, sesion.doc.estado_final)
    assert e2.tipo == "operacion" and g.volumen(e2.forma) < 1000          # el cubo ya chaflanado


def test_grupo_hint_y_etiqueta_que_fallan_no_tumban_el_panel(ventana, monkeypatch):
    """Las funciones `grupo`/`grupo_hint`/`etiqueta_si` de un plugin que tiran solo pierden su texto."""
    plugin = sdk.Plugin(2)
    plugin.operacion(_Marca)
    plugin.comando(_Marca, [("hueco", "Hueco", "casilla"),
                            ("color", "Color", "color", {"grupo": lambda v: 1 / 0,
                                                         "grupo_hint": lambda v: 1 / 0,
                                                         "etiqueta_si": lambda v: 1 / 0})],
                   icono="caja", ayuda="Prueba.")
    monkeypatch.setitem(TIPOS_OPERACION, _Marca.TIPO, _Marca)
    monkeypatch.setitem(sdk.COMANDOS_VISUALES, _Marca.TIPO, sdk._validar_comandos(plugin)[_Marca.TIPO])
    panel = _abrir(ventana, monkeypatch, _Marca.TIPO)
    QApplication.processEvents()
    panel.set_valor("hueco", True)                       # refresca rótulos y etiquetas otra vez
    QApplication.processEvents()
    assert ventana.panel is panel                        # el panel sigue abierto y entero
    assert panel.etiquetas["color"].text() == "Color"    # la etiqueta conservó su texto de fábrica


def test_asa_direccion_de_separa_ancla_y_direccion():
    """SDK 1.67: el asa sale de un campo (ancla) y draguea hacia la dirección de otro (direccion_de)."""

    class _OpSel(sdk.Operacion):
        TIPO = "plugin_campos__sel_v1"
        ETIQUETA = "Sel"
        PARAMS = {"cuerpos": [], "ref": None, "alto": "10 mm"}
        EXPRESIONES = ("alto",)

        def ejecutar(self, estado, ctx):
            pass

    def _plugin(direccion_de):
        plugin = sdk.Plugin(2)
        plugin.operacion(_OpSel)
        plugin.comando(_OpSel, [("cuerpos", "Cuerpos", "cuerpos"), ("ref", "Ref", "eje"),
                                ("alto", "Alto", "longitud",
                                 {"asa": sdk.AsaPropia("cuerpos", guia="recta", direccion=(1, 0, 0),
                                                       direccion_de=direccion_de)})],
                       icono="caja", ayuda="Prueba.")
        return plugin

    sdk._validar_comandos(_plugin("ref"))                    # no debe tirar
    assert sdk.ofrece("asa_direccion_de")
    with pytest.raises(ValueError, match="direccion_de"):
        sdk._validar_comandos(_plugin("nope"))


def test_lo_que_depende_de_un_campo_oculto_tambien_se_oculta():
    campos = (("a", "A", "casilla"),
              ("b", "B", "opciones", {"opciones": {"x": "X", "y": "Y"}, "visible_si": {"a": True}}),
              ("c", "C", "texto", {"visible_si": {"b": ("x",)}}))
    assert sdk._campos_visibles(campos, {"a": True, "b": "x"}) == {"a", "b", "c"}
    assert sdk._campos_visibles(campos, {"a": True, "b": "y"}) == {"a", "b"}
    assert sdk._campos_visibles(campos, {"a": False, "b": "x"}) == {"a"}


# ---------------------------------------------------------------- MCP / CLI

def test_un_archivo_opcional_va_vacio_o_como_ruta_nunca_otra_cosa():
    accion = SimpleNamespace(campos=[("origen", "Origen", "archivo", {"opcional": True})], PARAMS={"origen": ""})
    assert valores_de(accion, {}, None) == {"origen": ""}
    for malo in (None, 0, False):
        with pytest.raises(ErrorAPI, match="origen"):
            valores_de(accion, {"origen": malo}, None)


def test_el_ejemplo_exporta_al_archivo_elegido(activar, tmp_path):
    activar("09_exportar")
    sesion = api.Sesion()
    cuerpos = _caja(sesion)
    pasos = len(sesion.doc._deshacer)
    destino = tmp_path / "medidas.csv"
    hecho = _llamar(sesion, TIPO, values={"cuerpos": cuerpos, "archivo": str(destino), "pintar": True,
                                          "color": "#22c55e"})
    assert hecho["result"] == {"file": str(destino), "bodies": 1}
    assert destino.read_text(encoding="utf-8").splitlines() == ["pieza;volumen_mm3", "Taco;1000.0"]
    assert len(sesion.doc._deshacer) == pasos + 1                      # pintar: un solo deshacer
    texto = tmp_path / "medidas.txt"
    _llamar(sesion, TIPO, values={"cuerpos": cuerpos, "archivo": str(texto), "formato": "txt", "decimales": 0})
    assert texto.read_text(encoding="utf-8") == "Taco: 1000 mm³\n"


@pytest.mark.parametrize("cambio, motivo", [
    ({"archivo": ""}, "values.archivo|Archivo"),
    ({"archivo": "medidas.csv"}, "ruta completa"),
    ({"archivo": "{tmp}/no/existe.csv"}, "esa carpeta no existe"),
    ({"archivo": "{tmp}"}, "esa carpeta no existe"),                              # una carpeta no es un archivo
    ({"formato": "txt", "separador": ","}, "no se usa"),                          # campo oculto
    ({"color": "#22c55e"}, "no se usa"),                                          # sin «Pintar»
    ({"pintar": True, "color": "verde"}, "color"),
    ({"decimales": 9}, "decimales"),
    ({"decimales": 1.5}, "decimales"),
    ({"resumen": "x"}, "no tiene el campo"),
])
def test_los_valores_malos_no_tocan_nada(activar, tmp_path, cambio, motivo):
    activar("09_exportar")
    sesion = api.Sesion()
    cuerpos = _caja(sesion)
    pasos = len(sesion.doc._deshacer)
    cambio = {k: v.format(tmp=tmp_path) if k == "archivo" else v for k, v in cambio.items()}
    values = {"cuerpos": cuerpos, "archivo": str(tmp_path / "m.csv"), **cambio}
    respuesta = api.llamar(sesion, TIPO, {"values": values})
    assert not respuesta["ok"] and respuesta["error_kind"] == "INVALID_ARGUMENTS", respuesta
    assert any(parte in respuesta["mensaje"] for parte in motivo.split("|")), respuesta
    assert len(sesion.doc._deshacer) == pasos and not (tmp_path / "m.csv").exists()


def test_un_agente_ve_que_pide_cada_campo(activar, marca):
    activar("09_exportar")
    ficha = next(h for h in api.catalogo() if h["nombre"] == TIPO)["descripcion"]
    assert "ruta completa donde guardar" in ficha and "solo si formato = 'csv'" in ficha
    assert "entero de 0 a 4" in ficha and "color «#rrggbb»; solo si pintar = True" in ficha
    assert "resumen" not in ficha.split("Campos de values:")[1]
    descrita = _llamar(api.Sesion(), "describe_operation", type=_Marca.TIPO)
    formatos = {p["name"]: p.get("format") for p in descrita["params"]}
    assert formatos["factor"] == "deslizador: número de 0.5 a 3.0"
    assert formatos["color"] == "color «#rrggbb»" and "ruta completa de un archivo" in formatos["origen"]
    assert formatos["diametro"].endswith("solo si hueco = True")


# ---------------------------------------------------------------- la tarjeta

def test_la_tarjeta_del_ejemplo_muestra_segun_lo_elegido_y_exporta(activar, ventana, monkeypatch, tmp_path):
    activar("09_exportar")
    cuerpos = _caja(api.Sesion(ventana.doc))
    pasos = len(ventana.doc._deshacer)
    panel = _abrir(ventana, monkeypatch, TIPO)
    assert _se_ve(panel, "separador") and not _se_ve(panel, "color")
    _poner(panel, "cuerpos", hits_cuerpos(cuerpos, panel.ctx.estado))
    assert panel.widgets["resumen"].text() == "1 pieza en formato CSV"
    assert not panel.boton_ok.isEnabled() and "Elegí un archivo" in panel.mensaje.text()      # UX-7
    _poner(panel, "formato", "txt")
    assert not _se_ve(panel, "separador") and panel.widgets["resumen"].text() == "1 pieza en formato TXT"
    destino = tmp_path / "medidas & más.txt"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_a, **_k: (str(destino), ""))
    panel.widgets["archivo"].click()
    QApplication.processEvents()
    panel._calcular_previa_ahora()
    assert panel.widgets["archivo"].text() == "medidas && más.txt" and panel.widgets["archivo"].toolTip() == str(destino)
    assert panel.boton_ok.isEnabled() and not destino.exists()                  # elegir no escribe nada
    _poner(panel, "pintar", True)
    assert _se_ve(panel, "color")
    monkeypatch.setattr(BotonColor, "_elegir", lambda boton: boton.cambiado.emit((1.0, 0.0, 0.0)))
    panel.widgets["color"].click()
    assert panel.valores["color"] == "#ff0000"
    panel.widgets["formato"].setCurrentIndex(0)       # a mano: el texto lo rehace el reloj de la tarjeta
    QTest.qWait(600)
    assert panel.widgets["resumen"].text() == "1 pieza en formato CSV"
    _poner(panel, "formato", "txt")
    panel.aceptar()
    QApplication.processEvents()
    assert ventana.panel is None and destino.read_text(encoding="utf-8") == "Taco: 1000.0 mm³\n"
    assert len(ventana.doc._deshacer) == pasos + 1


def test_cancelar_el_dialogo_del_sistema_no_cambia_el_archivo(activar, ventana, monkeypatch):
    activar("09_exportar")
    panel = _abrir(ventana, monkeypatch, TIPO)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_a, **_k: ("", ""))
    panel.widgets["archivo"].click()
    assert panel.valores["archivo"] == "" and panel.widgets["archivo"].text() == "Elegir archivo…"
    panel.cancelar()


def test_la_tarjeta_de_una_operacion_guarda_lo_que_se_ve(marca, ventana, monkeypatch, tmp_path):
    panel = _abrir(ventana, monkeypatch, _Marca.TIPO)
    assert not _se_ve(panel, "diametro") and panel.comando.manipuladores(panel.ctx, panel.valores) == []
    _poner(panel, "hueco", True)
    assert _se_ve(panel, "diametro") and len(panel.comando.manipuladores(panel.ctx, panel.valores)) == 1
    _poner(panel, "diametro", "2 mm + 2 mm")
    assert panel.widgets["nota"].text() == "alto 5, diámetro 4"                  # la expresión llega ya en mm
    _poner(panel, "diametro", "no sé")
    assert "No disponible" in panel.widgets["nota"].text() and len(panel.widgets["nota"].text()) <= 60
    _poner(panel, "hueco", False)
    assert panel.widgets["nota"].text() == "alto 5, diámetro 3"                  # oculto: el de fábrica
    _poner(panel, "alto", 7)
    _poner(panel, "factor", 2.5)
    panel.aceptar()
    QApplication.processEvents()
    assert ventana.panel is None
    p = ventana.doc.operaciones[-1].p
    assert p == {"hueco": False, "diametro": "3 mm", "alto": 7, "factor": 2.5, "color": "#3b82f6", "origen": ""}
    assert type(p["alto"]) is int

    origen = tmp_path / "datos.txt"
    origen.write_text("x", encoding="utf-8")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_a, **_k: (str(origen), ""))
    monkeypatch.setitem(POR_TIPO, _Marca.TIPO, CATALOGO[_Marca.TIPO])      # lo que hace la ventana al cargar plugins
    ventana.editar_operacion(ventana.doc.operaciones[-1].id)
    QApplication.processEvents()
    panel = ventana.panel
    assert panel.widgets["factor"].numero.value() == 2.5
    panel.widgets["origen"].click()
    panel.aceptar()
    QApplication.processEvents()
    assert ventana.doc.operaciones[-1].p["origen"] == str(origen)


def test_un_preajuste_repone_un_deslizador_con_decimales(marca, ventana, monkeypatch):
    panel = _abrir(ventana, monkeypatch, _Marca.TIPO)
    preajustes_ui.aplicar_valores(panel, {"factor": 1.25, "alto": 8.0})
    assert panel.valores["factor"] == 1.25 and panel.valores["alto"] == 8 and type(panel.valores["alto"]) is int
    panel.cancelar()


def test_con_letra_grande_y_nombre_largo_la_tarjeta_no_se_corta(activar, ventana, monkeypatch, tmp_path):
    activar("09_exportar")
    ventana.prefs["interfaz/tamano_pct"] = 150
    ventana.aplicar_tema()
    try:
        panel = _abrir(ventana, monkeypatch, TIPO)
        largo = str(tmp_path / "medidas de todas las piezas del soporte grande.csv")
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_a, **_k: (largo, ""))
        panel.widgets["archivo"].click()
        panel.seccion.boton.setChecked(True)
        _poner(panel, "pintar", True)
        assert panel.desplazador.horizontalScrollBar().maximum() == 0
        panel.cancelar()
    finally:
        ventana.prefs["interfaz/tamano_pct"] = 100       # la letra es de toda la aplicación
        ventana.aplicar_tema()


@pytest.mark.skipif(sys.platform != "win32", reason="el confinamiento por AppContainer es de Windows")
def test_al_plugin_confinado_solo_se_le_abre_lo_que_la_persona_eligio(monkeypatch, tmp_path):
    """B-1220: lo elegido se abre (leer o escribir según el modo) y una ruta que vino con el diseño sigue cerrada."""
    from omnicad import sdk_aislamiento_nativo, sdk_contenedor_windows as contenedor
    abiertos = []
    monkeypatch.setattr(sdk_aislamiento_nativo, "usa_appcontainer", lambda: True)
    monkeypatch.setattr(contenedor, "permitir_archivo", lambda ruta, escribir, plugin=None: abiertos.append((ruta, escribir)))
    elegido, ajeno = str(tmp_path / "elegido.csv"), str(tmp_path / "ajeno.csv")
    sdk._permitir_archivo(elegido)
    campos = [("destino", "Destino", "archivo", {"modo": "guardar"}), ("origen", "Origen", "archivo", {}),
              ("varios", "Varios", "archivo", {"modo": "varios"}), ("carpeta", "Carpeta", "archivo", {"modo": "carpeta"})]
    sdk._abrir_elegidos(campos, {"destino": elegido, "origen": ajeno, "varios": [ajeno, elegido], "carpeta": elegido})
    assert abiertos == [(elegido, True), (elegido, False)]


def test_un_archivo_nuevo_se_crea_vacio_y_uno_existente_no_se_pisa(monkeypatch, tmp_path):
    if sys.platform != "win32":
        pytest.skip("el confinamiento por AppContainer es de Windows")
    from omnicad import sdk_contenedor_windows as contenedor
    monkeypatch.setattr(contenedor, "_dar_permiso", lambda ruta, permisos, plugin=None: None)
    nuevo, viejo = tmp_path / "nuevo.txt", tmp_path / "viejo.txt"
    viejo.write_text("datos", encoding="utf-8")
    assert contenedor.permitir_archivo(nuevo, True) is True
    assert contenedor.permitir_archivo(viejo, True) is False
    assert nuevo.read_bytes() == b"" and viejo.read_text(encoding="utf-8") == "datos"


def test_b2148_cada_muestra_dice_su_color_y_la_blanca_tiene_borde(ventana):
    from types import SimpleNamespace

    from PySide6.QtWidgets import QToolButton

    from omnicad.ui.comandos.plugins import _color

    colores = ["#E53935", "#FFD60A", "#30D158", "#0A84FF", "#FFFFFF"]     # las de Anotaciones
    fila = _color(SimpleNamespace(valores={"color": "#FFFFFF"}), "color", "Color", colores)
    botones = fila.findChildren(QToolButton)
    assert [b.toolTip() for b in botones] == ["Rojo", "Amarillo", "Verde", "Azul", "Blanco"]
    imagen = botones[-1].icon().pixmap(16, 16).toImage()
    assert imagen.pixelColor(0, 0) != imagen.pixelColor(imagen.width() // 2, imagen.height() // 2)
    fila.deleteLater()


def test_b2102_el_motivo_largo_del_plugin_queda_entero_en_el_tooltip(ventana, monkeypatch):
    motivo = "No se pudo leer esa imagen porque el formato no sirve: usá PNG, JPG, BMP, GIF o WEBP."
    plugin = sdk.Plugin(2)

    def falla(_sesion, _valores):
        raise ValueError(motivo)

    plugin.accion("b2102", "Falla", [("alto", "Alto", "entero")], ayuda="Prueba.", valores={"alto": 1})(falla)
    tipo, visual = next(iter(sdk._validar_acciones(plugin, "prueba", set()).items()))
    monkeypatch.setitem(sdk.COMANDOS_VISUALES, tipo, visual)
    panel = _abrir(ventana, monkeypatch, tipo)
    panel.aceptar()
    QApplication.processEvents()
    assert motivo in panel.mensaje.toolTip() + panel.mensaje.text()
    panel.cancelar()


def test_b2113_la_guia_nombra_el_campo_activo_y_no_el_primero(ventana, monkeypatch):
    plugin = sdk.Plugin(2)
    plugin.accion("b2113", "Dos", [("base", "Pieza", "cuerpos"), ("otra", "Herramienta", "cuerpos")], ayuda="Prueba.",
                  valores={"base": [], "otra": []})(lambda s, v: None)
    tipo, visual = next(iter(sdk._validar_acciones(plugin, "prueba", set()).items()))
    monkeypatch.setitem(sdk.COMANDOS_VISUALES, tipo, visual)
    panel = _abrir(ventana, monkeypatch, tipo)
    panel._calcular_previa_ahora()
    assert "Pieza" in panel.mensaje.text(), panel.mensaje.text()
    panel._activar(next(c for c in panel.campos if c.clave == "otra"))
    panel._calcular_previa_ahora()
    assert "Herramienta" in panel.mensaje.text() and "Pieza" not in panel.mensaje.text(), panel.mensaje.text()
    panel.cancelar()


def test_b2134_un_clic_en_una_cara_curva_dice_por_que_no_se_elige(ventana, monkeypatch):
    from PySide6.QtCore import QPointF

    plugin = sdk.Plugin(2)
    plugin.accion("b2134", "Cara", [("base", "Cara", "caras_planas")], ayuda="Prueba.", valores={"base": []})(lambda s, v: None)
    tipo, visual = next(iter(sdk._validar_acciones(plugin, "prueba", set()).items()))
    monkeypatch.setitem(sdk.COMANDOS_VISUALES, tipo, visual)
    panel = _abrir(ventana, monkeypatch, tipo)
    panel._pos_clic = QPointF(5, 5)
    # bajo el cursor hay una cara curva: el filtro «cara_plana» no la toma, «cara» sí
    monkeypatch.setattr(panel.visor, "elegir_entidad", lambda pos, filtros=None, a_traves=False: {} if "cara" in filtros else None)
    panel._clic_de_otro_rol()
    assert "curva" in panel.mensaje.text() + panel.mensaje.toolTip(), panel.mensaje.text()
    panel.cancelar()
