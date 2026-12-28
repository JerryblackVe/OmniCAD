"""B-2415 · Tecleo en una tarjeta viva y clic en la vista sin esperar: el plugin recibe el clic con lo recién tecleado."""
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from test_sdk_campos import _abrir, ventana  # noqa: F401 (ventana es el fixture)

from omnicad import sdk

TIPO = "plugin_b2415__escribir"


@pytest.fixture
def escribir(monkeypatch):
    """Una tarjeta viva que se acuerda de lo último aplicado y un plugin que anota qué tenía en cada evento del mouse."""
    aplicado, eventos = {}, []
    plugin = sdk.Plugin(2)
    plugin.accion("escribir", "Escribir", [("texto", "Texto", "texto"), ("grosor", "Grosor", "entero")],
                  valores={"texto": "Primero", "grosor": 3}, icono="caja", ayuda="Prueba.", viva=True,
                  )(lambda _sesion, v: aplicado.update(texto=v["texto"], grosor=v["grosor"]))
    for clave, comando in sdk._validar_acciones(plugin, "b2415", set()).items():
        monkeypatch.setitem(sdk.COMANDOS_VISUALES, clave, comando)

    def puntero(_doc, detalle):
        if detalle["tipo"] == "mover":
            return False
        eventos.append((detalle["tipo"], detalle["pixel"][0], aplicado["texto"], aplicado["grosor"]))
        return True

    monkeypatch.setitem(sdk._MANEJADORES, "puntero", [("b2415", puntero)])
    return aplicado, eventos


def _teclear(panel):
    for clave, texto in (("texto", "Segundo"), ("grosor", "12")):
        campo = panel.widgets[clave]
        campo.setFocus()
        campo.selectAll()
        QTest.keyClicks(campo, texto)


def _listo(ventana, monkeypatch):  # noqa: F811
    panel = _abrir(ventana, monkeypatch, TIPO)
    QTest.qWait(60)                                     # corre al abrir
    return panel


def test_teclear_y_clic_sin_esperar(ventana, monkeypatch, escribir):  # noqa: F811
    _aplicado, eventos = escribir
    panel = _listo(ventana, monkeypatch)
    _teclear(panel)
    QTest.mouseClick(ventana.visor, Qt.LeftButton, pos=QPoint(50, 60))
    assert eventos == [("presionar", 50, "Segundo", 12), ("soltar", 50, "Segundo", 12)]


def test_clic_con_el_calculo_en_segundo_plano(ventana, monkeypatch, escribir):  # noqa: F811
    """El clic y el arrastre esperan a que termine: llegan una vez, en orden y con el primer punto."""
    _aplicado, eventos = escribir
    panel = _listo(ventana, monkeypatch)
    app, pendientes = QApplication.instance(), []

    def aparte(_funcion, al_terminar=None):
        app.installEventFilter(ventana._espera)         # como `_cambio_aparte` de verdad
        pendientes.append(al_terminar)

    with monkeypatch.context() as m:
        m.setattr(ventana, "_cambio_aparte", aparte)
        _teclear(panel)
        QTest.mousePress(ventana.visor, Qt.LeftButton, pos=QPoint(50, 60))
        QTest.mouseMove(ventana.visor, QPoint(90, 60))
        QTest.mouseRelease(ventana.visor, Qt.LeftButton, pos=QPoint(90, 60))
        assert eventos == [] and len(pendientes) == 1
    app.removeEventFilter(ventana._espera)
    pendientes[0]()
    assert [(t, x) for t, x, *_ in eventos][0] == ("presionar", 50)
    assert [t for t, *_ in eventos] == ["presionar", "arrastrar", "soltar"]
    assert all(e[2:] == ("Segundo", 12) for e in eventos)
