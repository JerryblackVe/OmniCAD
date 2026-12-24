"""B-2092: el número entero de una tarjeta queda como la persona lo teclea; si no vale, lo dice en 1 renglón y no se
acepta. Cubre el campo «entero», el «deslizador», el subcampo de un «repetible» y la tarjeta de una acción."""
import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from test_sdk_campos import _abrir, ventana  # noqa: F401 (ventana es el fixture)

from omnicad import sdk
from omnicad.timeline.operaciones import TIPOS_OPERACION
from omnicad.ui.formulario import NumeroEntero


class _Poli(sdk.Operacion):
    TIPO = "plugin_b2092__poli_v1"
    ETIQUETA = "Poli"
    PARAMS = {"lados": 6, "copias": 2, "filas": [{"n": 4}]}

    def ejecutar(self, estado, ctx):
        estado.nuevo_cuerpo(self.id, sdk.geo.caja(10, 10, self.p["lados"]))


_CAMPOS = [("lados", "Lados", "entero", {"minimo": 3, "maximo": 20}),
           ("copias", "Copias", "deslizador", {"minimo": 1, "maximo": 9}),
           ("filas", "Filas", "repetible", {"campos": [("n", "Cuenta", "entero", {"minimo": 2, "maximo": 8,
                                                                                  "defecto": 4})]})]


@pytest.fixture
def poli(monkeypatch):
    plugin = sdk.Plugin(2)
    plugin.operacion(_Poli)
    plugin.comando(_Poli, list(_CAMPOS), icono="caja", ayuda="Prueba.")
    plugin.accion("contar", "Contar", [_CAMPOS[0]], valores={"lados": 6}, icono="caja", ayuda="Prueba.")(lambda _s, _v: None)
    comandos = {**sdk._validar_comandos(plugin), **sdk._validar_acciones(plugin, "b2092", set())}
    monkeypatch.setitem(TIPOS_OPERACION, _Poli.TIPO, _Poli)
    for clave, declaracion in comandos.items():
        monkeypatch.setitem(sdk.COMANDOS_VISUALES, clave, declaracion)
    return comandos


def _teclear(spin, texto):
    spin.setFocus()
    spin.selectAll()
    QTest.keyClick(spin, Qt.Key_Delete)
    QTest.keyClicks(spin, texto)
    spin.clearFocus()
    QApplication.processEvents()


def _ver(panel):
    panel._calcular_previa_ahora()
    return panel.boton_ok.isEnabled(), panel.mensaje.text()


@pytest.mark.parametrize("texto", ["50", "2", "-4", "abc", ""])
def test_lo_que_no_vale_queda_escrito_y_se_explica(ventana, monkeypatch, poli, texto):  # noqa: F811
    panel = _abrir(ventana, monkeypatch, _Poli.TIPO)
    lados = panel.widgets["lados"]
    _teclear(lados, texto)
    aceptable, mensaje = _ver(panel)
    assert lados.text() == texto
    assert not aceptable and "Lados: un entero de 3 a 20" in mensaje
    QTest.keyClick(lados, Qt.Key_Return)
    assert ventana.panel is panel and lados.text() == texto and not ventana.doc.operaciones


def test_al_corregir_o_usar_las_flechas_se_va_el_error(ventana, monkeypatch, poli):  # noqa: F811
    panel = _abrir(ventana, monkeypatch, _Poli.TIPO)
    lados = panel.widgets["lados"]
    _teclear(lados, "12")
    assert panel.valores["lados"] == 12 and _ver(panel)[0]
    _teclear(lados, "50")
    lados.stepBy(1)
    assert lados.text() == str(panel.valores["lados"]) and _ver(panel)[0]
    _teclear(lados, "50")
    panel.set_valor("lados", 6)
    assert lados.text() == "6" and _ver(panel)[0]


def test_vale_tambien_para_el_deslizador_y_las_filas_repetibles(ventana, monkeypatch, poli):  # noqa: F811
    panel = _abrir(ventana, monkeypatch, _Poli.TIPO)
    copias = panel.widgets["copias"].numero
    _teclear(copias, "70")
    aceptable, mensaje = _ver(panel)
    assert copias.text() == "70" and not aceptable and "Copias: un entero de 1 a 9" in mensaje
    _teclear(copias, "3")
    assert _ver(panel)[0]
    cuenta = panel.widgets["filas"].findChildren(NumeroEntero)[0]
    _teclear(cuenta, "90")
    assert cuenta.text() == "90"
    aceptable, mensaje = _ver(panel)
    assert not aceptable and "Filas: un entero de 2 a 8" in mensaje


def test_en_la_tarjeta_de_una_accion_el_motivo_no_se_borra(ventana, monkeypatch, poli):  # noqa: F811
    panel = _abrir(ventana, monkeypatch, "plugin_b2092__contar")
    _teclear(panel.widgets["lados"], "50")
    aceptable, mensaje = _ver(panel)
    assert not aceptable and "Lados: un entero de 3 a 20" in mensaje
