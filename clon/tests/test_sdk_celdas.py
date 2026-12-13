"""P-500 · Campo «celdas» del SDK 1.40: una rejilla donde se prenden y apagan celdas, que se guarda como
[[columna, fila], …]. Validación, acciones, el ejemplo 22 por MCP y CLI y la tarjeta como una persona."""
import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication
from test_sdk_ejemplos import _llamar, activar  # noqa: F401 — «activar» es la fixture

from omnicad import api, sdk
from omnicad.sdk import Accion
from omnicad.sdk_acciones import valores_de
from omnicad.timeline.operaciones import Operacion

LOSAS = "plugin_celdas__losas_v1"
REJILLA = {"columnas": 3, "filas": 2}


class _Falsa(Operacion):
    PARAMS = {"celdas": [[0, 0], [2, 1]]}


def test_celdas_validas_ordena_quita_repetidas_y_rechaza_lo_que_no_es_celda():
    assert sdk.celdas_validas([[2, 1], (0, 0), [2, 1]], 3, 2) == [[0, 0], [2, 1]]
    assert sdk.celdas_validas([], 3, 2) == []
    for mala, falta in (([[3, 0]], "fuera de la rejilla"), ([[0, 2]], "fuera de la rejilla"), ([[-1, 0]], "fuera"),
                        ([[0.5, 0]], "enteros"), ([[True, 0]], "enteros"), ([[0]], "enteros"), ("a1", "lista"),
                        (None, "lista"), ([[0, 0, 0]], "enteros")):
        with pytest.raises(ValueError, match=falta):
            sdk.celdas_validas(mala, 3, 2)


@pytest.mark.parametrize("extras, defecto, falta", [
    ({}, [], "pide «columnas» y «filas»"),
    ({"columnas": 3}, [], "pide «columnas» y «filas»"),
    ({"columnas": 17, "filas": 2}, [], "enteros de 1 a 16"),
    ({"columnas": 3, "filas": 0}, [], "enteros de 1 a 16"),
    ({"columnas": 3, "filas": 2.0}, [], "enteros de 1 a 16"),
    ({"columnas": 3, "filas": 2}, [[3, 0]], "no coincide"),                  # fuera de la rejilla
    ({"columnas": 3, "filas": 2}, [[2, 1], [0, 0]], "no coincide"),          # el defecto tiene que venir ordenado
    ({"columnas": 3, "filas": 2}, "nada", "no coincide"),
    ({"columnas": 3, "filas": 2, "opcional": True}, [], "«opcional»"),
])
def test_declaraciones_de_celdas_que_se_rechazan(extras, defecto, falta):
    class Clase(Operacion):
        PARAMS = {"celdas": defecto}
    with pytest.raises(ValueError, match=falta):
        sdk._validar_campo(Clase, ("celdas", "Celdas", "celdas", extras))


def test_una_declaracion_buena_y_su_nota_para_agentes():
    campo = ("celdas", "Celdas", "celdas", REJILLA)
    assert sdk._validar_campo(_Falsa, campo) == "celdas"
    assert "rejilla de 3 × 2" in sdk._nota_campo("celdas", REJILLA) and "[2, 1]" in sdk._nota_campo("celdas", REJILLA)


def test_una_accion_toma_celdas_ordenadas_y_rechaza_las_de_afuera():
    campos = (("celdas", "Celdas", "celdas", REJILLA),)
    accion = Accion("A", None, campos, {"celdas": []})
    accion.__name__ = "A"
    sdk._validar_campo(accion, campos[0])
    estado = api.Sesion().doc.estado_final
    assert valores_de(accion, {"celdas": [[2, 1], [0, 0], [0, 0]]}, estado)["celdas"] == [[0, 0], [2, 1]]
    assert "rejilla de 3 × 2" in sdk._nota_campo("celdas", REJILLA)
    for pedido in ([[3, 0]], [[0, 0.5]], "x"):
        with pytest.raises(api.errores.ErrorAPI, match="celdas"):
            valores_de(accion, {"celdas": pedido}, estado)


def _losas(sesion, **params):
    return api.llamar(sesion, "run_operation", {"type": LOSAS, "params": params})


def test_el_ejemplo_por_mcp_y_cli(activar, tmp_path):  # noqa: F811
    activar("22_celdas")
    sesion = api.Sesion()
    r = _losas(sesion, celdas=[[2, 0], [0, 0], [5, 3]])
    assert r["ok"], r
    op = sesion.doc.operaciones[-1]
    assert op.p["celdas"] == [[2, 0], [0, 0], [5, 3]] and sesion.doc.resultado(op.id).estado == "ok"
    assert len(sesion.doc.estado_final.cuerpos) == 3                  # una losa por celda, y no una lista de referencias
    for mala, falta in (([[6, 0]], "fuera de la rejilla"), ([], "al menos una celda"), ([[0, 0.5]], "enteros")):
        malo = _losas(api.Sesion(), celdas=mala)
        assert not malo["ok"] and falta in malo["mensaje"], malo
    ficha = str(_llamar(sesion, "describe_operation", type=LOSAS))
    assert "rejilla de 6 × 4" in ficha
    ruta = str(tmp_path / "c.omnicad")
    _llamar(sesion, "save_document", path=ruta)
    otra = api.Sesion()
    _llamar(otra, "open_document", path=ruta)
    assert otra.doc.operaciones[-1].p["celdas"] == [[2, 0], [0, 0], [5, 3]]


# ---------------------------------------------------------------- la tarjeta, como una persona
@pytest.fixture
def ventana(activar, monkeypatch, tmp_path):  # noqa: F811
    from omnicad.ui.comandos import CATALOGO, POR_TIPO, registrar
    from omnicad.ui.comandos.plugins import crear_comando
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal

    app = QApplication.instance() or QApplication([])
    activar("22_celdas")
    clase = crear_comando(LOSAS, sdk.COMANDOS_VISUALES[LOSAS])
    monkeypatch.setitem(CATALOGO, LOSAS, clase)
    monkeypatch.setitem(POR_TIPO, LOSAS, clase)
    registrar(clase)
    v = VentanaPrincipal(api.Sesion().doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1500, 900)
    v.show()
    app.processEvents()
    yield v
    if v.panel is not None:
        v.panel.cancelar()
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()


def _boton(panel, texto):
    from PySide6.QtWidgets import QPushButton
    return next(b for b in panel.widgets["celdas"].findChildren(QPushButton) if b.text() == texto)


def test_la_rejilla_se_prende_con_clics_y_se_guarda_ordenada(ventana):
    from omnicad.ui.comandos import CATALOGO
    v = ventana
    panel = v.ejecutar_comando(CATALOGO[LOSAS]())
    QApplication.processEvents()
    rejilla = panel.widgets["celdas"].botones
    assert len(rejilla) == 24 and sorted(c for c, b in rejilla.items() if b.isChecked()) == [(0, 0), (1, 0), (1, 1)]
    assert rejilla[(2, 3)].toolTip() == "Columna 3, fila 4"
    rejilla[(5, 3)].click()
    rejilla[(1, 0)].click()                                            # apagar una de las del defecto
    assert panel.valores["celdas"] == [[0, 0], [1, 1], [5, 3]]
    _boton(panel, "Ninguna").click()
    assert panel.valores["celdas"] == [] and not any(b.isChecked() for b in rejilla.values())
    _boton(panel, "Todas").click()
    assert len(panel.valores["celdas"]) == 24
    rejilla[(0, 0)].click()
    rejilla[(5, 3)].click()
    _boton(panel, "Ninguna").click()
    rejilla[(2, 1)].click()
    rejilla[(0, 3)].click()
    panel.aceptar()
    QApplication.processEvents()
    assert v.panel is None, panel.mensaje.text()
    op = v.doc.operaciones[-1]
    assert op.p["celdas"] == [[0, 3], [2, 1]] and v.doc.resultado(op.id).estado == "ok"
    assert len(v.doc.estado_final.cuerpos) == 2
    v.editar_operacion(op.id)                                          # al editar, la rejilla vuelve como se dejó
    QApplication.processEvents()
    editada = v.panel.widgets["celdas"].botones
    assert sorted(c for c, b in editada.items() if b.isChecked()) == [(0, 3), (2, 1)]


def test_sin_celdas_la_tarjeta_avisa_en_un_renglon(ventana):
    from omnicad.ui.comandos import CATALOGO
    panel = ventana.ejecutar_comando(CATALOGO[LOSAS]())
    QApplication.processEvents()
    _boton(panel, "Ninguna").click()
    panel.aceptar()
    QApplication.processEvents()
    assert ventana.panel is panel and "al menos una celda" in panel.mensaje.text()
