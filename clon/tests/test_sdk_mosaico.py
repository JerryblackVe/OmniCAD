"""P-502 · «iconos» en un campo «opciones» del SDK 1.41: la tarjeta muestra miniaturas en vez de una lista de texto. Validación,
el ejemplo 23 por MCP y CLI y la tarjeta como una persona (clics, aceptar, editar)."""
import pytest
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QSettings
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication
from test_sdk_ejemplos import _llamar, activar  # noqa: F401 — «activar» es la fixture

from omnicad import api, sdk
from omnicad.timeline.operaciones import Operacion

FORMA = "plugin_mosaico__forma_v1"
OPCIONES = {"a": "Uno", "b": "Dos"}


class _Falsa(Operacion):
    PARAMS = {"forma": "a"}


def _png(lado):
    imagen = QImage(lado, lado, QImage.Format_ARGB32)
    imagen.fill(QColor("tomato"))
    datos = QByteArray()
    caja = QBuffer(datos)
    caja.open(QIODevice.WriteOnly)
    imagen.save(caja, "PNG")
    return bytes(datos)


def _campo(**extras):
    return ("forma", "Forma", "opciones", {"opciones": OPCIONES, **extras})


def test_una_declaracion_con_nombres_y_png_se_acepta():
    QApplication.instance() or QApplication([])
    assert sdk._validar_campo(_Falsa, _campo(iconos={"a": "caja", "b": _png(16)})) == "forma"
    assert sdk._nota_campo("opciones", {"opciones": OPCIONES, "iconos": {}}) == "opciones: a | b"   # el agente sigue usando la clave


@pytest.mark.parametrize("iconos, falta", [
    ({"a": "caja"}, "un ícono"),                                  # falta una opción
    ({"a": "caja", "b": "caja", "c": "caja"}, "un ícono"),        # sobra una
    ({"a": "caja", "b": 3}, "un ícono"),
    ({"a": "caja", "b": b"no es un png"}, "un ícono"),
    ({"a": "caja", "b": "no valido!"}, "un ícono"),
    (["caja", "caja"], "un ícono"),
])
def test_iconos_mal_declarados_se_rechazan(iconos, falta):
    with pytest.raises(ValueError, match=falta):
        sdk._validar_campo(_Falsa, _campo(iconos=iconos))


def test_un_mosaico_tiene_tope_y_solo_vale_en_opciones():
    muchas = {f"o{i}": f"Opción {i}" for i in range(13)}

    class Clase(Operacion):
        PARAMS = {"forma": "o0"}
    with pytest.raises(ValueError, match="hasta 12"):
        sdk._validar_campo(Clase, ("forma", "Forma", "opciones", {"opciones": muchas, "iconos": dict.fromkeys(muchas, "caja")}))

    class Texto(Operacion):
        PARAMS = {"forma": "x"}
    with pytest.raises(ValueError, match="solo vale en un campo «opciones»"):
        sdk._validar_campo(Texto, ("forma", "Forma", "texto", {"iconos": {"x": "caja"}}))


def _forma(sesion, **params):
    return api.llamar(sesion, "run_operation", {"type": FORMA, "params": params})


def test_el_ejemplo_por_mcp_y_cli(activar, tmp_path):  # noqa: F811
    activar("23_mosaico")
    sesion = api.Sesion()
    for forma in ("caja", "cilindro", "esfera"):
        r = _forma(sesion, forma=forma, medida="10 mm")
        assert r["ok"], r
        assert sesion.doc.resultado(sesion.doc.operaciones[-1].id).estado == "ok"
    assert len(sesion.doc.estado_final.cuerpos) == 3
    malo = _forma(api.Sesion(), forma="piramide")
    assert not malo["ok"] and "Forma desconocida" in malo["mensaje"], malo
    assert "caja | cilindro | esfera" in str(_llamar(sesion, "describe_operation", type=FORMA))
    ruta = str(tmp_path / "m.omnicad")
    _llamar(sesion, "save_document", path=ruta)
    otra = api.Sesion()
    _llamar(otra, "open_document", path=ruta)
    assert otra.doc.operaciones[-1].p["forma"] == "esfera"


# ---------------------------------------------------------------- la tarjeta, como una persona
@pytest.fixture
def ventana(activar, monkeypatch, tmp_path):  # noqa: F811
    from omnicad.ui.comandos import CATALOGO, POR_TIPO, registrar
    from omnicad.ui.comandos.plugins import crear_comando
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal

    app = QApplication.instance() or QApplication([])
    activar("23_mosaico")
    clase = crear_comando(FORMA, sdk.COMANDOS_VISUALES[FORMA])
    monkeypatch.setitem(CATALOGO, FORMA, clase)
    monkeypatch.setitem(POR_TIPO, FORMA, clase)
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


def test_la_tarjeta_muestra_miniaturas_con_nombre_y_se_elige_con_un_clic(ventana):
    from omnicad.ui.comandos import CATALOGO
    v = ventana
    panel = v.ejecutar_comando(CATALOGO[FORMA]())
    QApplication.processEvents()
    fila = panel.widgets["forma"]
    assert fila.count() == 3 and fila.currentData() == "caja"
    assert [fila.itemText(i) for i in range(3)] == ["Caja", "Cilindro", "Esfera"]
    boton = fila.boton("esfera")
    assert boton.toolTip() == "Esfera" and not boton.icon().isNull() and boton.iconSize().width() == 32
    boton.click()
    assert panel.valores["forma"] == "esfera"
    panel.aceptar()
    QApplication.processEvents()
    assert v.panel is None, panel.mensaje.text()
    op = v.doc.operaciones[-1]
    assert op.p["forma"] == "esfera" and v.doc.resultado(op.id).estado == "ok"
    v.editar_operacion(op.id)                                     # al editar, vuelve la que se dejó
    QApplication.processEvents()
    assert v.panel.widgets["forma"].currentData() == "esfera"


def test_un_png_propio_se_ve_como_miniatura(ventana):
    from omnicad.ui.comando import Botones
    from omnicad.ui.comandos.plugins import _icono_comando
    nombre = _icono_comando("t:forma:a", _png(24))
    assert nombre == "t:forma:a" and isinstance(Botones("x", "X", {"a": ("A", nombre)}), Botones)
    from omnicad.ui.comando import _FilaBotones
    assert not _FilaBotones({"a": ("A", nombre)}, lado=32).boton("a").icon().isNull()


# ---------------------------------------------------------------- P-568 · «por_fila» (SDK 1.80)
@pytest.mark.parametrize("por_fila", [2, 4, 12])
def test_por_fila_valido_se_acepta(por_fila):
    assert sdk.ofrece("mosaico_por_fila")
    assert sdk._validar_campo(_Falsa, _campo(iconos=dict.fromkeys(OPCIONES, "caja"), por_fila=por_fila)) == "forma"


@pytest.mark.parametrize("por_fila", [1, 13, "4", True, 4.0, None])
def test_por_fila_mal_dado_se_rechaza(por_fila):
    with pytest.raises(ValueError, match="«por_fila» es un entero de 2 a 12"):
        sdk._validar_campo(_Falsa, _campo(iconos=dict.fromkeys(OPCIONES, "caja"), por_fila=por_fila))


def test_por_fila_sin_iconos_son_botones_con_nombre():
    assert sdk._validar_campo(_Falsa, _campo(por_fila=4)) == "forma"      # SDK 1.85
    for mal in (0, 13, "4"):
        with pytest.raises(ValueError, match="«por_fila» es un entero de 2 a 12"):
            sdk._validar_campo(_Falsa, _campo(por_fila=mal))


def _tarjeta_con(ventana, monkeypatch, **extras):
    """Abre la tarjeta de FORMA con 10 íconos y los extras dados; devuelve (ventana, panel)."""
    from omnicad.ui.comandos import CATALOGO, POR_TIPO, registrar
    from omnicad.ui.comandos.plugins import crear_comando
    opciones = {f"o{i}": f"Tipo {i + 1}" for i in range(10)}
    campos = [("forma", "Forma", "opciones", {"opciones": opciones, "iconos": dict.fromkeys(opciones, "caja"), **extras})]
    clase = crear_comando(FORMA, (sdk.COMANDOS_VISUALES[FORMA][0], campos, *sdk.COMANDOS_VISUALES[FORMA][2:]))
    monkeypatch.setitem(CATALOGO, FORMA, clase)
    monkeypatch.setitem(POR_TIPO, FORMA, clase)
    registrar(clase)
    panel = ventana.ejecutar_comando(clase())
    QApplication.processEvents()
    return panel


def _columnas(fila):
    """Cuántos botones caen en la primera fila de la grilla y cuántas filas hay."""
    grilla = fila.layout()
    while not hasattr(grilla, "getItemPosition"):
        grilla = next(grilla.itemAt(i).layout() for i in range(grilla.count()) if grilla.itemAt(i).layout())
    pos = [grilla.getItemPosition(i) for i in range(grilla.count())]
    return sum(1 for p in pos if p[0] == 0 and grilla.itemAt(pos.index(p)).widget() is not None), max(p[0] for p in pos) + 1


def test_la_tarjeta_usa_por_fila_y_seis_por_defecto(ventana, monkeypatch):
    panel = _tarjeta_con(ventana, monkeypatch)
    assert _columnas(panel.widgets["forma"]) == (6, 2)             # defecto: seis por fila
    panel.cancelar()
    panel = _tarjeta_con(ventana, monkeypatch, por_fila=4)
    assert _columnas(panel.widgets["forma"]) == (4, 3)
