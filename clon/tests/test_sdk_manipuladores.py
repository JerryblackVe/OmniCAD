"""P-429 (SDK 1.24): asas propias, arrastre en el boceto, dibujos de pantalla y de plano, fantasmas, siluetas y
controles agrupados, con el ejemplo 16_manipuladores instalado de verdad: por la API (MCP/CLI) y por la ventana."""
import math
import os
from pathlib import Path

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QRect, QSettings, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QAbstractButton, QApplication, QDoubleSpinBox, QFrame, QLabel, QLineEdit  # noqa: E402

from omnicad import api, sdk, sdk_vista  # noqa: E402
from omnicad.nucleo import geometria as geo  # noqa: E402
from omnicad.restricciones import Boceto  # noqa: E402
from omnicad.ui.visor3d import _aristas_soldadas, silueta_de_triangulos  # noqa: E402
from test_manipuladores import _arrastrar, _manip  # noqa: E402
from test_sdk_asas import _previa  # noqa: E402
from test_sdk_vista import _llamar, instalar  # noqa: E402, F401

EJEMPLO = Path(__file__).resolve().parents[2] / "clon" / "tests" / "plugins_prueba" / "16_manipuladores"
TORRE, ESTRELLA = "plugin_torre__torre_v1", "plugin_torre__estrella"


@pytest.fixture
def torre(instalar):  # noqa: F811
    instalar(True, EJEMPLO, "torre")
    return sdk.COMANDOS_VISUALES[TORRE]


def _sesion_con_cuadrado():
    sesion = api.Sesion()
    _llamar(sesion, "create_sketch", plane="XY")
    _llamar(sesion, "draw_rectangle", sketch="Boceto1", x1=-10, y1=-10, x2=10, y2=10)
    return sesion


def test_la_torre_y_su_asa_propia_por_la_api(torre):
    sesion = _sesion_con_cuadrado()
    _llamar(sesion, "run_operation", type=TORRE, params={"perfil": [{"sketch": "Boceto1", "profile": 0}], "alto": "20 mm"})
    (cuerpo,) = sesion.doc.estado_final.cuerpos.values()
    assert geo.volumen(cuerpo.forma) == pytest.approx(20 * 20 * 20)
    esquina = _llamar(sesion, "drag_plugin_handle", operation=TORRE, field="alto", measure=[15 + 30 * math.tan(
        math.radians(10)), 30])["writes"]
    assert esquina == {"alto": "30 mm", "conicidad": "10 deg"}                 # un arrastre, dos campos
    tope = _llamar(sesion, "drag_plugin_handle", operation=TORRE, field="alto", measure=[500, -4])["writes"]
    assert tope == {"alto": "1 mm", "conicidad": "30 deg"}
    asas = _llamar(sesion, "describe_operation", type=TORRE)["handles"]
    assert [(a["field"], a["tipo"]) for a in asas] == [("alto", "Flecha"), ("alto", "AsaPropia"),
                                                       ("conicidad", "AnilloAngulo")]
    for malo in ({"field": "conicidad", "measure": [5]}, {"field": "alto", "measure": [5]},
                 {"field": "alto", "measure": [float("nan"), 1]}, {"field": "alto", "measure": [1, 2], "values": {"z": 1}},
                 {"field": "alto", "measure": [1, 2], "values": {"alto": "pared +"}}):
        r = api.llamar(sesion, "drag_plugin_handle", {"operation": TORRE, **malo})
        assert not r["ok"] and r["error_kind"] == "INVALID_ARGUMENTS", malo


def test_declaraciones_de_asa_que_no_valen():
    for asa in (sdk.AsaPropia((0, 0, 0), guia="curva"), sdk.AsaPropia((0, 0, 0), guia="plano"),
                sdk.AsaPropia((0, 0, 0), agarre=500), sdk.AsaPropia((0, 0, 0), mover="x")):
        with pytest.raises(ValueError):
            sdk._validar_asa("x", asa, "longitud", [])
    with pytest.raises(ValueError, match="dos asas del mismo tipo"):
        plugin = sdk.Plugin(2, sdk_minimo="1.24")
        plugin.id = "x"

        @plugin.operacion
        class Op(sdk.Operacion):
            TIPO, ETIQUETA, ICONO = "plugin_x__op_v1", "X", "x"
            PARAMS = {"a": "1 mm"}
            EXPRESIONES = ("a",)

        plugin.comando(Op, [("a", "A", "longitud", {"asa": (sdk.Flecha((0, 0, 0), direccion=(0, 0, 1)),
                                                            sdk.Flecha((0, 0, 0), direccion=(1, 0, 0)))})],
                       icono="caja", ayuda="x")
        sdk._validar_comandos(plugin)


def test_dibujos_de_pantalla_plano_fantasma_y_silueta():
    caja = geo.caja(10, 20, 30)
    mirada = np.array((0.3, 0.4, 0.866))
    triangulos = sdk.silueta(caja).triangulos
    v = np.asarray(triangulos, float).reshape(-1, 3, 3)
    assert len(silueta_de_triangulos(_aristas_soldadas(v), v.mean(axis=1), mirada)) // 2 == 6    # el hexágono
    (circulo,) = sdk.en_plano("XZ", sdk.Circunferencia((3, 4), 2))
    assert np.allclose(circulo.centro, geo.Plano("XZ").a_3d(3, 4))
    capas, rotulos = sdk_vista.primitivas((sdk.Rotulo((16, -16), "a", pantalla=True),
                                           sdk.Polilinea(((0, 0), (50, 0)), pantalla=True)), pantalla=True)
    assert len(capas) == 1 and len(rotulos) == 1
    with pytest.raises(ValueError):
        sdk_vista.primitivas((sdk.Fantasma(triangulos, alfa=0),))


# ------------------------------------------------------------ en la ventana
@pytest.fixture
def ventana(instalar, monkeypatch, tmp_path):  # noqa: F811
    from omnicad.ui import dialogo_plugins
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "datos"))
    monkeypatch.setenv("OMNICAD_PREAJUSTES", str(tmp_path / "preajustes.json"))
    monkeypatch.setattr(dialogo_plugins, "QSettings",
                        lambda *_: QSettings(str(tmp_path / "d.ini"), QSettings.IniFormat))
    app = QApplication.instance() or QApplication([])
    v = VentanaPrincipal(prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1300, 900)
    v.show()
    v.set_documento(_sesion_con_cuadrado().doc)
    instalar(False, EJEMPLO, "torre")
    monkeypatch.setattr(dialogo_plugins.DialogoPlugins, "exec", lambda dlg: sdk.guardar_autorizados(["torre"]) or 1)
    v.gestionar_plugins()
    QTest.qWait(200)
    yield v
    v.doc.modificado = False
    v.close()
    app.processEvents()


def _numero(v, panel, clave):
    return v.doc.parametros.evaluar(panel.valores[clave], "angulo" if clave == "conicidad" else "longitud")


def _abrir_torre(v):
    """La tarjeta abierta con el cuadrado elegido con un clic, en isométrica."""
    v.visor.vista("arriba")
    QTest.qWait(10)
    v.acciones[TORRE].trigger()
    QTest.qWait(50)
    QTest.mouseClick(v.visor, Qt.LeftButton, Qt.NoModifier, v.visor.proyectar((3, 2, 0)).toPoint())
    QApplication.processEvents()
    v.visor.vista("iso")
    QTest.qWait(10)
    panel = v.panel
    _previa(panel)
    return panel


def _arrastrar_asa(v, panel, hacia):
    g = panel.manipuladores
    desde = _manip(panel, "propia:alto")._donde(g)[2]
    s, ok = g.pantalla([desde, hacia])
    assert ok.all()
    _arrastrar(v.visor, s[0], s[1])
    QApplication.processEvents()


def _capas(v):
    return [tipo for tipo, *_ in v.visor._capas.get("plugin_tarjeta", ())]


def test_la_tarjeta_con_asa_propia_controles_y_dibujos(ventana):
    v = ventana
    v.visor.config.incremental = False      # P-707: de fábrica el ángulo salta de a 15 grados
    pasos = len(v.doc.operaciones)
    panel = _abrir_torre(v)
    g = panel.manipuladores
    assert {m.ident for m in g.manips} >= {"propia:alto"} and len(g.manips) == 3
    assert _manip(panel, "propia:alto")._donde(g)[2] == pytest.approx((15, 0, 20))
    lado = 20 + 2 * 30 * math.tan(math.radians(10))
    _arrastrar_asa(v, panel, (15 + 30 * math.tan(math.radians(10)), 0, 30))
    assert _numero(v, panel, "alto") == pytest.approx(30, abs=0.6)          # un arrastre, los dos campos
    assert _numero(v, panel, "conicidad") == pytest.approx(10, abs=1.0)
    h, c = _numero(v, panel, "alto"), math.tan(math.radians(_numero(v, panel, "conicidad")))
    lado = 20 + 2 * h * c
    assert _previa(panel) == pytest.approx(h / 3 * (400 + 20 * lado + lado * lado), rel=1e-3)
    # el cartel de pantalla no se mueve con la cámara ni con la ventana
    cartel = v.visor._vidrio_plugins.findChildren(QLabel)[0]
    def margen():                                           # abajo a la derecha, a 16 px de los dos bordes
        return v.visor.width() - cartel.x() - cartel.width(), v.visor.height() - cartel.y() - cartel.height()

    assert cartel.text() == "Tirá de la flecha o del rombo" and margen() == (16, 16)
    v.visor.vista("frente")
    v.resize(1200, 800)
    QTest.qWait(50)
    assert margen() == (16, 16)
    assert {"tris", "lineas"} <= set(_capas(v))                              # fantasma, silueta y la guía
    # los botones flotantes van juntos en un panel, adentro de la vista, y escriben en la tarjeta
    vista = panel.comando._en_vista
    (caja,) = {item[5] for item in vista.items}
    assert caja.isVisible() and v.visor.rect().contains(caja.geometry())
    v.prefs["interfaz/tamano_pct"] = 150; v.aplicar_tema()               # chica y letra grande: sube sobre la barra
    v.resize(1024, 700)
    QTest.qWait(100)
    barra = v.barra_nav
    abajo = QRect(v.visor.mapFromGlobal(barra.mapToGlobal(QPoint(0, 0))), barra.size())
    assert v.visor.rect().contains(caja.geometry()) and not caja.geometry().intersects(abajo)
    nav, g = v.navegador, caja.geometry()                                # y el Navegador, que va encima, no la tapa
    nav.move(nav.parentWidget().mapFromGlobal(v.visor.mapToGlobal(QPoint(g.left() + 40 - nav.width(), g.top()))))
    v.visor.camara_cambiada.emit()                                       # que los controles se vuelvan a ubicar
    assert not caja.geometry().intersects(QRect(v.visor.mapFromGlobal(nav.mapToGlobal(QPoint(0, 0))), nav.size()))
    v.prefs["interfaz/tamano_pct"] = 100; v.aplicar_tema()               # el tamaño es de toda la app
    QTest.qWait(100)
    botones = {b.text(): b for b in caja.findChildren(QAbstractButton)}     # acciones, no campos repetidos
    assert set(botones) == {"Recta", "Inclinada"} and not caja.findChildren(QLineEdit)
    antes = _capas(v).count("tris")
    for texto, angulo in (("Recta", "0 deg"), ("Inclinada", "-12 deg")):
        QTest.mouseClick(botones[texto], Qt.LeftButton)
        QApplication.processEvents()
        assert panel.valores["conicidad"] == angulo == panel.widgets["conicidad"].text()
        assert (_capas(v).count("tris") < antes) is (texto == "Recta")      # sin inclinación no hay fantasma
    QTest.keyClick(v.visor, Qt.Key_Escape)
    QApplication.processEvents()
    assert v.panel is None and len(v.doc.operaciones) == pasos
    assert not _capas(v) and not v.visor._vidrio_plugins.findChildren(QLabel, options=Qt.FindDirectChildrenOnly)
    assert not [f for f in v.visor.findChildren(QFrame, "controles_vista") if f.isVisible()]


def test_la_tarjeta_se_acepta_y_se_deshace(ventana):
    v = ventana
    pasos = len(v.doc.operaciones)
    panel = _abrir_torre(v)
    for malo in ("", "-5", "0"):
        panel.widgets["alto"].setFocus()
        panel.widgets["alto"].selectAll()
        QTest.keyClick(panel.widgets["alto"], Qt.Key_Delete)
        QTest.keyClicks(panel.widgets["alto"], malo)
        QApplication.processEvents()
        _previa(panel)                                      # un valor que no vale no rompe el asa ni la vista
    panel.widgets["alto"].selectAll()
    QTest.keyClicks(panel.widgets["alto"], "12")
    QApplication.processEvents()
    _previa(panel)
    panel.aceptar()
    QApplication.processEvents()
    assert len(v.doc.operaciones) == pasos + 1
    (cuerpo,) = v.doc.estado_final.cuerpos.values()
    assert geo.volumen(cuerpo.forma) == pytest.approx(400 * 12)
    v.acciones["deshacer"].trigger()
    QApplication.processEvents()
    assert len(v.doc.operaciones) == pasos


def test_la_estrella_se_arrastra_en_el_boceto(ventana):
    v = ventana
    v._iniciar_boceto(Boceto(), geo.Plano("XY"), {"op": None, "plano": "XY", "marco": None})
    QTest.qWait(300)
    lienzo, tarjeta = v.modo_boceto.lienzo, v.modo_boceto.tarjeta

    def px(x, y):
        return lienzo.a_px(x, y)

    def clic(x, y):
        QTest.mouseClick(lienzo, Qt.LeftButton, pos=px(x, y).toPoint())

    def tirar(a, b):
        pa, pb = px(*a), px(*b)
        _arrastrar(lienzo, np.array((pa.x(), pa.y())), np.array((pb.x(), pb.y())))
        QApplication.processEvents()

    v.acciones[f"sk_{ESTRELLA}"].trigger()
    radio = tarjeta.findChild(QDoubleSpinBox, f"{ESTRELLA}:radio")
    clic(0, 0)
    assert len(lienzo.clics) == 1 and not lienzo.b.curvas            # todavía no dibuja: quedan las asas
    tirar((10, 0), (16, 0))
    assert radio.value() == pytest.approx(16, abs=0.5)
    tirar((0, 0), (4, 6))                                            # el centro también se arrastra
    lienzo.grab()
    QTest.keyClick(lienzo, Qt.Key_Return)
    QApplication.processEvents()
    b, r = lienzo.b, radio.value()
    assert len(b.curvas) == 10 and not lienzo.clics
    assert max(p.x for p in b.puntos.values()) == pytest.approx(4 + r, abs=0.6)   # la punta 0, a la derecha del centro
    clic(30, 30)
    QTest.keyClick(lienzo, Qt.Key_Escape)
    assert not lienzo.clics and len(b.curvas) == 10
    lienzo.deshacer()
    QTest.qWait(100)
    assert not b.curvas
    v.modo_boceto.cancelar()
