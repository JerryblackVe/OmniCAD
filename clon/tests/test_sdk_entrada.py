"""P-427 (SDK 1.22): puntero y teclado de la vista y del boceto para plugins, con el ejemplo 15_arrastre instalado de
verdad: el reparto, la herramienta `send_plugin_input` y la ventana con eventos simulados (nunca el cursor real)."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QPointF, QSettings, Qt  # noqa: E402
from PySide6.QtGui import QKeyEvent, QMouseEvent, QWheelEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from omnicad import api, sdk, sdk_entrada, sdk_recarga, sdk_vista  # noqa: E402
from omnicad.nucleo import geometria as geo  # noqa: E402
from omnicad.restricciones import Boceto  # noqa: E402
from omnicad.timeline.documento import Documento  # noqa: E402
from test_sdk_ejemplos import _llamar, activar  # noqa: E402, F401 (activar es el fixture)

MARCA = "plugin_arrastre__marca"
ABAJO = [0.0, 0.0, -1.0]


def _marca(doc):
    capa = sdk_vista.capas(doc)[MARCA]
    return [round(c, 3) for c in capa[0].puntos[0]]


def _rayo(x, y):
    return [[x, y, 100.0], ABAJO]


# ------------------------------------------------------------ sin ventana
def test_el_reparto_de_gestos_y_un_manejador_que_falla(monkeypatch):
    vistos = []
    monkeypatch.setattr(sdk, "_MANEJADORES", {e: [] for e in sdk.EVENTOS})

    def anota(plugin, respuesta):
        def manejador(doc, detalle):
            vistos.append((plugin, detalle["tipo"]))
            if respuesta == "falla":
                raise RuntimeError("roto")
            return respuesta
        sdk._MANEJADORES["puntero"].append((plugin, manejador))

    reparto = sdk_entrada.Entrada()
    assert not reparto.hay_oyentes()
    anota("roto", "falla")
    anota("mira", "sí")           # solo True se queda con el evento
    assert not reparto.puntero(None, {"tipo": "presionar"}) and reparto.duenio is None
    assert vistos == [("roto", "presionar"), ("mira", "presionar")]
    anota("toma", True)
    anota("despues", True)
    vistos.clear()
    assert reparto.puntero(None, {"tipo": "presionar"}) and reparto.duenio == "toma"
    assert [p for p, _ in vistos] == ["roto", "mira", "toma"]      # «despues» ya no lo ve
    vistos.clear()
    assert reparto.puntero(None, {"tipo": "arrastrar"}) and reparto.puntero(None, {"tipo": "soltar"})
    assert vistos == [("toma", "arrastrar"), ("toma", "soltar")] and reparto.duenio is None
    vistos.clear()
    assert not reparto.puntero(None, {"tipo": "arrastrar"})         # de un gesto ajeno solo se mira
    assert len(vistos) == 4


def test_el_ejemplo_se_arrastra_y_esc_lo_devuelve_por_la_api(activar):  # noqa: F811
    activar("15_arrastre")
    sesion = api.Sesion()
    assert tuple(map(int, sdk.VERSION_SDK.split("."))) >= (1, 22) and {"puntero", "tecla"} <= set(sdk.EVENTOS)
    _llamar(sesion, MARCA)
    r = _llamar(sesion, "send_plugin_input", events=[
        {"tipo": "presionar", "rayo": _rayo(0, 0)}, {"tipo": "arrastrar", "rayo": _rayo(10, 5)},
        {"tipo": "soltar", "rayo": _rayo(10, 5)}])
    assert [e["claimed"] for e in r["events"]] == [True, True, True] and r["events"][0]["captured_by"] == "arrastre"
    assert _marca(sesion.doc) == [10, 5, 0] and r["cancelled_at_end"] is False and MARCA in r["layers"]
    r = _llamar(sesion, "send_plugin_input", events=[
        {"tipo": "presionar", "rayo": _rayo(10, 5)}, {"tipo": "arrastrar", "rayo": _rayo(40, 40)}, {"tecla": "Esc"},
        {"tecla": "Esc"}])
    assert [e["claimed"] for e in r["events"]] == [True, True, True, False] and _marca(sesion.doc) == [10, 5, 0]
    r = _llamar(sesion, "send_plugin_input", events=[{"tipo": "presionar", "rayo": _rayo(80, 80)}])
    assert r["events"][0]["claimed"] is False      # lejos de la marca no es de nadie
    r = _llamar(sesion, "send_plugin_input", events=[                 # sin «soltar»: se cancela solo
        {"tipo": "presionar", "rayo": _rayo(10, 5)}, {"tipo": "arrastrar", "rayo": _rayo(20, 20)}])
    assert r["cancelled_at_end"] is True and _marca(sesion.doc) == [10, 5, 0]


@pytest.mark.parametrize("evento", [
    {"tipo": "cancelar"}, {"tipo": "mover", "otra": 1}, {"tipo": "mover", "rayo": [[0, 0, 0]]},
    {"tipo": "mover", "xy": [0, float("nan")]}, {"tipo": "mover", "donde": "x"}, {"tecla": 3}, {"tipo": "presionar",
                                                                                              "boton": "x"}])
def test_la_herramienta_rechaza_eventos_mal_armados(evento):
    respuesta = api.llamar(api.Sesion(), "send_plugin_input", {"events": [evento]})
    assert not respuesta["ok"] and respuesta["error_kind"] == "INVALID_ARGUMENTS", respuesta


def test_recargar_o_quitar_el_plugin_suelta_el_gesto(activar):  # noqa: F811
    activar("15_arrastre")
    sesion, reparto = api.Sesion(), sdk_entrada.Entrada()
    _llamar(sesion, MARCA)
    assert reparto.puntero(sesion.doc, {"tipo": "presionar", "boton": "izquierdo", "rayo": _rayo(0, 0),
                                        "mm_por_pixel": 1.0})
    sdk_recarga._quitar("arrastre")
    assert reparto.duenio is None and not reparto.hay_oyentes() and not reparto.cancelar(sesion.doc)


# ------------------------------------------------------------ en la ventana
@pytest.fixture
def ventana(activar, monkeypatch, tmp_path):  # noqa: F811
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    activar("15_arrastre")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "datos"))
    monkeypatch.setenv("OMNICAD_PREAJUSTES", str(tmp_path / "preajustes.json"))
    app = QApplication.instance() or QApplication([])
    v = VentanaPrincipal(prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1300, 900)
    v.show()
    v.set_documento(Documento())
    _llamar(api.Sesion(v.doc), MARCA)                 # el plugin corre en otro proceso (P-516): se lo pide por la API
    QTest.qWait(100)
    yield v
    if v.modo_boceto.activo:
        v.modo_boceto.cancelar()
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()


def _raton(widget, tipo, punto, boton=Qt.LeftButton, apretados=Qt.LeftButton):
    """Evento simulado al widget: no mueve el cursor real."""
    p = QPointF(punto)
    QApplication.sendEvent(widget, QMouseEvent(tipo, p, widget.mapToGlobal(p), boton, apretados, Qt.NoModifier))


def _apretar(w, p):
    _raton(w, QMouseEvent.MouseButtonPress, p)


def _arrastrar(w, p):
    _raton(w, QMouseEvent.MouseMove, p, Qt.NoButton)


def _soltar(w, p):
    _raton(w, QMouseEvent.MouseButtonRelease, p, apretados=Qt.NoButton)


def _esc(w):
    for tipo in (QKeyEvent.ShortcutOverride, QKeyEvent.KeyPress, QKeyEvent.KeyRelease):
        QApplication.sendEvent(w, QKeyEvent(tipo, Qt.Key_Escape, Qt.NoModifier))


def _rueda(w):
    p = QPointF(w.rect().center())
    QApplication.sendEvent(w, QWheelEvent(p, w.mapToGlobal(p), QPoint(), QPoint(0, 240), Qt.NoButton, Qt.NoModifier,
                                          Qt.NoScrollPhase, False))


def test_en_la_vista_el_gesto_es_del_plugin_y_esc_lo_cancela(ventana):
    v, visor = ventana, ventana.visor
    en_la_marca = visor.proyectar([0, 0, 0]).toPoint()
    camara = visor.matriz_mvp().copy()
    _apretar(visor, en_la_marca)
    _arrastrar(visor, en_la_marca + QPoint(80, 30))
    assert _marca(v.doc) != [0, 0, 0] and visor._banda is None     # no empezó la selección por recuadro
    _esc(visor)
    assert _marca(v.doc) == [0, 0, 0]
    _arrastrar(visor, en_la_marca + QPoint(120, 60))                       # el botón sigue apretado: de nadie
    _soltar(visor, en_la_marca + QPoint(120, 60))
    assert _marca(v.doc) == [0, 0, 0] and visor._banda is None
    _apretar(visor, en_la_marca)                                           # y ahora sí, se queda donde se suelta
    _arrastrar(visor, en_la_marca + QPoint(80, 0))
    _soltar(visor, en_la_marca + QPoint(80, 0))
    assert visor.proyectar(_marca(v.doc)).toPoint().x() == pytest.approx(en_la_marca.x() + 80, abs=3)
    assert (visor.matriz_mvp() == camara).all()


def test_lo_que_el_plugin_no_toma_sigue_como_siempre(ventana):
    v, visor = ventana, ventana.visor
    lejos = visor.proyectar([0, 0, 0]).toPoint() + QPoint(200, 150)
    _apretar(visor, lejos)
    _arrastrar(visor, lejos + QPoint(60, 40))
    assert visor._banda.isVisible() and _marca(v.doc) == [0, 0, 0]
    _soltar(visor, lejos + QPoint(60, 40))
    antes = visor.matriz_mvp().copy()
    _rueda(visor)
    assert (visor.matriz_mvp() != antes).any()                              # la rueda acerca
    sdk._MANEJADORES["puntero"].append(("rueda", lambda doc, d: d["tipo"] == "rueda" and d["pasos"] == 2))
    antes = visor.matriz_mvp().copy()
    _rueda(visor)
    assert (visor.matriz_mvp() == antes).all()                              # ahora es del plugin


def test_en_el_boceto_se_arrastra_esc_no_cierra_nada_y_dibujar_sigue_igual(ventana):
    v = ventana
    v._iniciar_boceto(Boceto(), geo.Plano("XY"), {"op": None, "plano": "XY", "marco": None})
    QTest.qWait(300)
    lienzo = v.modo_boceto.lienzo
    v.modo_boceto.acciones["sk_linea"].trigger()
    assert lienzo.herramienta == "linea"
    vistos = []
    sdk._MANEJADORES["puntero"].insert(0, ("mira", lambda doc, d: vistos.append(d)))
    en_la_marca = lienzo.a_px(0, 0).toPoint()
    _apretar(lienzo, en_la_marca)
    _arrastrar(lienzo, en_la_marca + QPoint(90, 40))
    assert _marca(v.doc) != [0, 0, 0] and not lienzo.clics                  # la línea no se enteró del clic
    d = vistos[0]
    assert d["donde"] == "boceto" and d["xy"] == pytest.approx([0, 0], abs=0.5) and len(d["punto"]) == 3
    _esc(lienzo)
    assert _marca(v.doc) == [0, 0, 0] and v.modo_boceto.activo and lienzo.herramienta == "linea"
    _soltar(lienzo, en_la_marca + QPoint(90, 40))
    lejos = en_la_marca + QPoint(150, 120)
    _apretar(lienzo, lejos)
    _soltar(lienzo, lejos)
    assert len(lienzo.clics) == 1                                           # un clic fuera de la marca dibuja
    teclas = []
    sdk._MANEJADORES["tecla"].append(("mira", lambda doc, d: teclas.append((d["tecla"], d["donde"]))))
    _esc(lienzo)                                    # Qt ofrece dos veces el ShortcutOverride: el plugin la oye una
    assert teclas == [("Esc", "boceto")]


def test_la_tarjeta_entrega_referencias_no_los_clics_de_la_ventana():
    """B-2547: en la ventana lo elegido son hits con la forma del núcleo, que no se copia; el plugin ve la referencia."""
    import threading

    from omnicad.sdk_tarjeta import Tarjeta
    ref = {"tipo": "cuerpo", "cuerpo": "op1.c1"}
    hit = {"tipo": "cuerpo", "ref": ref, "dibujo": [], "forma": threading.Lock()}        # como TopoDS: no se copia
    tarjeta = Tarjeta("x", [], {}, {"objetos": [hit], "filas": [{"cara": hit, "n": 2}]}, None, lambda c: None)
    assert tarjeta.valores == {"objetos": [ref], "filas": [{"cara": ref, "n": 2}]}
