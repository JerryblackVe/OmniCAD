"""P-539 · Campo «repetible» del SDK 1.74: filas que la persona suma y quita, cada una con sus subcampos. Declaración, validación
por MCP y CLI, la tarjeta de la ventana como una persona y lo que recibe la `vista` del plugin."""
import pytest
from PySide6.QtWidgets import QApplication, QCheckBox, QComboBox, QLineEdit, QPushButton, QSpinBox, QToolButton

from omnicad import api, sdk
from omnicad.api.errores import ErrorAPI
from omnicad.sdk import Accion
from omnicad.sdk_acciones import valores_de
from omnicad.timeline.operaciones import Operacion, TIPOS_OPERACION
from test_sdk_campos import _abrir, ventana  # noqa: F401  (fixture)

SUBS = [("n", "Cantidad", "entero", {"minimo": 1, "maximo": 9, "defecto": 2}),
        ("paso", "Paso", "longitud", {"defecto": "10 mm"}),
        ("modo", "Modo", "opciones", {"opciones": {"a": "A", "b": "B"}, "defecto": "a"}),
        ("activa", "Activa", "casilla", {"defecto": True}),
        ("nota", "Nota", "texto", {"defecto": ""})]
EXTRAS = {"campos": SUBS, "minimo": 1, "maximo": 3}
FILA = {"n": 2, "paso": "10 mm", "modo": "a", "activa": True, "nota": ""}
TIPO = "plugin_p539__filas_v1"


class _Filas(Operacion):
    TIPO = "plugin_p539__filas_v1"
    ETIQUETA = "Filas"
    PARAMS = {"filas": [dict(FILA)]}

    def ejecutar(self, estado, ctx):
        filas = sdk.repetible_valido(self.p["filas"], EXTRAS)
        for i, f in enumerate(filas, 1):
            estado.nuevo_cuerpo(self.id, sdk.geo.caja(ctx.evaluar(f["paso"]), 5, f["n"]), k=i)


def _vista(valores, estado):
    return (sdk.Marcas([(f["paso"], 0, 0) for f in valores["filas"]]),)


def test_repetible_valido_copia_y_rechaza_lo_que_no_encaja():
    assert sdk.repetible_valido([FILA], EXTRAS) == [FILA] and sdk.repetible_valido([FILA], EXTRAS)[0] is not FILA
    for mala, falta in (([], "Van de 1 a 3"), ([FILA] * 4, "Van de 1 a 3"), ("x", "Van de"), ([{"n": 2}], "La fila 1 es un objeto"),
                        ([{**FILA, "extra": 1}], "La fila 1 es un objeto"), ([{**FILA, "n": 10}], "Cantidad"),
                        ([{**FILA, "n": True}], "Cantidad"), ([{**FILA, "modo": "z"}], "Modo"),
                        ([{**FILA, "paso": ""}], "Paso"), ([{**FILA, "activa": 1}], "Activa"), ([FILA, {**FILA, "nota": 5}], "La fila 2")):
        with pytest.raises(ValueError, match=falta):
            sdk.repetible_valido(mala, EXTRAS)


@pytest.mark.parametrize("extras, defecto, falta", [
    ({"campos": SUBS, "maximo": 17}, [], "de 0 a 16"),
    ({"campos": SUBS, "minimo": 3, "maximo": 2}, [], "de 0 a 16"),
    ({}, [], "pide «campos»"),
    ({"campos": SUBS * 2}, [], "de 1 a 5 subcampos"),
    ({"campos": [("a", "A", "cuerpo", {"defecto": None})]}, [], "el tipo es uno de"),
    ({"campos": [("a", "A", "texto", {})]}, [], "el tipo es uno de"),                              # sin «defecto»
    ({"campos": [("a", "A", "entero", {"defecto": "x"})]}, [], "no corresponde"),
    ({"campos": [("a", "A", "texto", {"defecto": ""}), ("a", "B", "texto", {"defecto": ""})]}, [], "«clave» única"),
    ({"campos": SUBS, "minimo": 1}, [], "no coincide"),                                            # el defecto tiene menos filas
    ({"campos": SUBS}, [{**FILA, "n": 50}], "no coincide"),
    ({"campos": SUBS}, "nada", "no coincide"),
])
def test_declaraciones_de_repetible_que_se_rechazan(extras, defecto, falta):
    class Clase(Operacion):
        PARAMS = {"filas": defecto}
    with pytest.raises(ValueError, match=falta):
        sdk._validar_campo(Clase, ("filas", "Filas", "repetible", extras))


def test_campos_solo_vale_en_repetible_y_una_declaracion_buena_tiene_su_nota():
    class Clase(Operacion):
        PARAMS = {"x": "1 mm", "filas": [dict(FILA)]}
        EXPRESIONES = ("x",)
    with pytest.raises(ValueError, match="solo vale en un campo «repetible»"):
        sdk._validar_campo(Clase, ("x", "X", "longitud", {"campos": SUBS}))
    assert sdk._validar_campo(Clase, ("filas", "Filas", "repetible", EXTRAS)) == "filas"
    nota = sdk._nota_campo("repetible", EXTRAS)
    assert "de 1 a 3 filas" in nota and "n (entero)" in nota and "modo (opciones: a | b)" in nota


def test_una_accion_toma_filas_por_mcp_y_cli_y_dice_cual_esta_mal():
    campos = (("filas", "Filas", "repetible", EXTRAS),)
    accion = Accion("A", None, campos, {"filas": [dict(FILA)]})
    accion.__name__ = "A"
    sdk._validar_campo(accion, campos[0])
    estado = api.Sesion().doc.estado_final
    assert valores_de(accion, {"filas": [FILA, {**FILA, "n": 5}]}, estado)["filas"][1]["n"] == 5
    for pedido, falta in (([], "Van de 1 a 3"), ([{**FILA, "n": 0}], "La fila 1: valor inválido en «Cantidad»")):
        with pytest.raises(ErrorAPI, match=falta):
            valores_de(accion, {"filas": pedido}, estado)


@pytest.fixture
def filas(monkeypatch):
    plugin = sdk.Plugin(2)
    plugin.operacion(_Filas)
    plugin.comando(_Filas, [("filas", "Filas", "repetible", EXTRAS)], icono="caja", ayuda="Prueba.", vista=_vista)
    monkeypatch.setitem(TIPOS_OPERACION, TIPO, _Filas)
    monkeypatch.setitem(sdk.COMANDOS_VISUALES, TIPO, sdk._validar_comandos(plugin)[TIPO])
    monkeypatch.setitem(sdk.VISTAS, TIPO, _vista)


def test_la_tarjeta_suma_y_quita_filas_con_sus_topes_y_acepta(ventana, monkeypatch, filas):  # noqa: F811
    panel = _abrir(ventana, monkeypatch, TIPO)
    campo = panel.widgets["filas"]
    botones = {b.text(): b for b in campo.findChildren(QPushButton)}
    assert len(panel.valores["filas"]) == 1 and botones["＋ Agregar"].toolTip()
    quitar = lambda: [b for b in campo.findChildren(QToolButton) if b.text() == "✕"]            # noqa: E731
    assert not quitar()[0].isEnabled()                                  # el mínimo es 1: la única fila no se quita
    for _ in range(2):
        botones["＋ Agregar"].click()
    QApplication.processEvents()
    assert len(panel.valores["filas"]) == 3 and not botones["＋ Agregar"].isEnabled()           # tope: 3
    assert all(b.toolTip() == "Quitar esta fila" for b in quitar())
    entero = campo.findChildren(QSpinBox)[1]
    entero.setValue(7)
    assert panel.valores["filas"][1]["n"] == 7
    campo.findChildren(QComboBox)[0].setCurrentIndex(1)
    campo.findChildren(QCheckBox)[2].setChecked(False)
    linea = next(e for e in campo.findChildren(QLineEdit) if e.text() == "10 mm")
    linea.setText("2 * 5 mm")
    linea.editingFinished.emit()
    assert panel.valores["filas"][0] == {**FILA, "modo": "b", "paso": "2 * 5 mm"} and panel.valores["filas"][2]["activa"] is False
    quitar()[1].click()
    QApplication.processEvents()
    assert len(panel.valores["filas"]) == 2 and panel.valores["filas"][1]["activa"] is False and botones["＋ Agregar"].isEnabled()
    panel.aceptar()
    QApplication.processEvents()
    op = ventana.doc.operaciones[-1]
    assert op.TIPO == TIPO and [f["n"] for f in op.p["filas"]] == [2, 2] and len(ventana.doc.estado_final.cuerpos) == 2


def test_la_vista_recibe_las_filas_con_las_expresiones_en_mm_tambien_por_mcp(ventana, monkeypatch, filas):  # noqa: F811
    panel = _abrir(ventana, monkeypatch, TIPO)
    panel.set_valor("filas", [{**FILA, "paso": "2 * 5 mm"}])
    assert panel.comando._valores_vivos(panel.valores, panel.ctx)["filas"] == [{**FILA, "paso": 10.0}]
    sesion = api.Sesion()
    r = api.llamar(sesion, "send_plugin_input", {"events": [{"tecla": "A"}], "card": {
        "command": TIPO, "values": {"filas": [{**FILA, "paso": "3 mm * 2"}, {**FILA, "paso": "5 mm"}]}}})
    assert r["ok"], r
    assert r["result"]["card"]["preview"]["error"] is None, r["result"]["card"]["preview"]
    dibujos = r["result"]["card"]["preview"]["drawings"]
    assert [list(p) for p in dibujos[0]["puntos"]] == [[6.0, 0, 0], [5.0, 0, 0]]
    rota = api.llamar(sesion, "send_plugin_input", {"events": [{"tecla": "A"}], "card": {
        "command": TIPO, "values": {"filas": [{**FILA, "paso": "bad("}]}}})
    assert rota["result"]["card"]["preview"]["drawings"] == [] and "La vista del plugin falló" in rota["result"]["card"]["preview"]["error"]
    mala = api.llamar(sesion, "send_plugin_input", {"events": [{"tecla": "A"}], "card": {"command": TIPO, "values": {"filas": []}}})
    assert not mala["ok"] and "Van de 1 a 3" in mala["mensaje"]
