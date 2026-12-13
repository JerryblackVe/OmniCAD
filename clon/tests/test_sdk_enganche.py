"""P-425 (SDK 1.19): enganches e inferencias para plugins, con el ejemplo 13_enganches instalado de verdad: la función
común `candidatos`, `infer_sketch_snap` (puntos, rejilla, persistente, verlos), `trazo.enganchar` por la API (MCP/CLI) y
por la ventana con el mouse."""
import os
import sys
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF, QSettings, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from omnicad import api, sdk, sdk_vista  # noqa: E402
from omnicad.api import catalogo_atajos, catalogo_cinta, registro  # noqa: E402
from omnicad.api.herramientas_inferencia import dibujos  # noqa: E402
from omnicad.nucleo import geometria as geo  # noqa: E402
from omnicad.restricciones import Boceto  # noqa: E402
from omnicad.restricciones.inferencia import candidatos, uniones  # noqa: E402
from omnicad.timeline import operaciones  # noqa: E402
from omnicad.timeline.documento import Documento  # noqa: E402
from omnicad.ui import comandos as ui_comandos  # noqa: E402
from omnicad.ui import editor_boceto_comun, modo_boceto  # noqa: E402

EJEMPLO = Path(__file__).resolve().parents[2] / "clon" / "tests" / "plugins_prueba" / "13_enganches"
POSTE, VER = "plugin_enganches__poste", "plugin_enganches__ver_enganches"


def _llamar(sesion, nombre, **argumentos):
    respuesta = api.llamar(sesion, nombre, argumentos)
    assert respuesta["ok"], respuesta
    return respuesta["result"]


def _dibujo():
    """Línea (5,5)-(25,5) y círculo de radio 4 en (40,5), lejos del origen."""
    b = Boceto()
    linea = b.agregar_linea((5, 5), (25, 5))
    circulo = b.agregar_circulo((40, 5), 4)
    return b, linea, circulo


# ------------------------------------------------------------ la función común
def test_candidatos_distingue_persistente_de_visual():
    b, linea, circulo = _dibujo()

    def primero(x, y, **opciones):
        return candidatos(b, (x, y), 0.5, **opciones)[0]

    extremo = primero(5.1, 5.1)
    assert (extremo.tipo, extremo.punto, extremo.persistente) == ("extremo", b.curvas[linea].puntos()[0], True)
    assert primero(40, 5).tipo == "centro"
    medio = primero(15.2, 5.1)
    assert (medio.tipo, medio.persistente, medio.punto) == ("punto_medio", True, None)
    assert uniones(medio) == [("punto_medio", linea)]
    origen = primero(0.1, 0.1)
    assert (origen.tipo, origen.persistente, uniones(origen)) == ("origen", True, [])
    guia = primero(5, 30)                                          # alineado con la punta: solo guía
    assert guia.tipo == "alineado_v" and not guia.persistente and uniones(guia) == []
    rejilla = primero(100.2, 99.9, rejilla=1.0)
    assert (rejilla.tipo, rejilla.xy, rejilla.persistente) == ("rejilla", (100.0, 100.0), False)
    assert candidatos(b, (100.2, 99.9), 0.5) == []
    assert candidatos(b, (5, 5), 0.5, excluir=set(b.puntos) | set(b.curvas), tipos=("extremo",)) == []


# ------------------------------------------------------------ MCP/CLI
def test_verlos_con_cientos_de_candidatos_no_pasa_el_tope_de_la_vista():
    b = Boceto()
    for i in range(300):                                           # más que los 200 dibujos que admite la vista
        b.agregar_punto(20 + i * 0.1, 20)
    lista = candidatos(b, (35, 20), 1000)
    assert len(lista) > 200
    plano = type("Plano", (), {"a_3d": staticmethod(lambda x, y: (x, y, 0.0))})
    dibujado = sdk_vista.validar(dibujos(lista, lista[0], plano))
    assert sum(len(d.puntos) for d in dibujado if isinstance(d, sdk_vista.Marcas)) == len(lista)


def test_infer_sketch_snap_puntos_rejilla_y_verlos():
    sesion = api.Sesion()
    boceto = _llamar(sesion, "create_sketch", plane="XY")["sketch"]["id"]
    _llamar(sesion, "draw_line", sketch=boceto, start_x=5, start_y=5, end_x=25, end_y=5)
    r = _llamar(sesion, "infer_sketch_snap", x=5.1, y=5.0, types=["endpoint"])
    assert r["selected"]["type"] == "endpoint" and r["selected"]["persistent"] and r["selected"]["point"]
    assert "layers" in (capas := _llamar(sesion, "get_plugin_overlays")) and capas["layers"] == []
    r = _llamar(sesion, "infer_sketch_snap", x=15.2, y=5.1, show=True)
    assert r["selected"]["type"] == "midpoint" and r["selected"]["persistent"]
    (capa,) = _llamar(sesion, "get_plugin_overlays")["layers"]
    assert capa["name"] == "snap_candidates"
    assert [d for d in capa["drawings"] if d["tipo"] == "Rotulo"][0]["texto"].endswith("queda unido")
    assert _llamar(sesion, "infer_sketch_snap", x=100.2, y=99.9, show=True)["count"] == 0
    assert _llamar(sesion, "get_plugin_overlays") == {"layers": []}            # sin candidatos, se quita
    r = _llamar(sesion, "infer_sketch_snap", x=100.2, y=99.9, grid=1.0)
    assert r["selected"]["type"] == "grid" and not r["selected"]["persistent"]
    for paso in (0, -1, 1e9, float("nan")):
        assert not api.llamar(sesion, "infer_sketch_snap", {"x": 0, "y": 0, "grid": paso})["ok"], paso


@pytest.fixture
def instalar(monkeypatch, tmp_path):
    """Registros y carpeta de datos propios; `instalar()` deja el ejemplo instalado y, con True, autorizado y cargado."""
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    for nombre, valor in (("COMANDOS_VISUALES", {}), ("UBICACIONES", {}), ("VISTAS", {}), ("BOCETOS", {}),
                          ("CARGADOS", {}), ("ERRORES_CARGA", {}), ("_MANEJADORES", {e: [] for e in sdk.EVENTOS})):
        for modulo in [m for m in list(sys.modules.values()) if getattr(m, nombre, None) is getattr(sdk, nombre)
                       and m is not sdk]:
            monkeypatch.setattr(modulo, nombre, valor)
        monkeypatch.setattr(sdk, nombre, valor)
    monkeypatch.delenv("OMNICAD_PLUGINS", raising=False)
    secciones = {k: list(v) for k, v in catalogo_cinta.SECCIONES.items()}

    def instalar_ejemplo(activar=False):
        paquete = _llamar(api.Sesion(), "pack_plugin", folder=str(EJEMPLO), output=str(tmp_path / "dist"))
        sdk.instalar_plugin(paquete["path"])
        if activar:
            sdk.guardar_autorizados(["enganches"])
            sdk._cargar_plugins(registro.herramienta, registro._CATALOGO, operaciones)
            assert sdk.ERRORES_CARGA == {} and "enganches" in sdk.CARGADOS

    yield instalar_ejemplo
    for tabla in (registro._CATALOGO, ui_comandos.CATALOGO, catalogo_atajos.CATALOGO, editor_boceto_comun.HERRAMIENTAS,
                  modo_boceto.TARJETAS, modo_boceto.NUMEROS_HERRAMIENTA):
        for clave in [c for c in tabla if c.removeprefix("sk_").startswith("plugin_enganches__")]:
            del tabla[clave]
    catalogo_cinta.SECCIONES.clear()
    catalogo_cinta.SECCIONES.update(secciones)
    sys.modules.pop("omnicad_plugin_enganches", None)


def _centro_y_union(b):
    """(centro del poste de radio 5, [(tipo, objetivo) de sus restricciones])."""
    poste = next(c for c, k in b.curvas.items() if b.tipo_de(c) == "circulo" and b.radio(c) == pytest.approx(5.0)
                 and not k.construccion)
    centro = b.curvas[poste].puntos()[0]
    return centro, sorted((r.tipo, next(e for e in r.entidades if e != centro))
                          for r in b.restricciones.values() if centro in r.entidades)


def test_el_ejemplo_engancha_por_la_api(instalar):
    instalar(True)
    sesion = api.Sesion()
    boceto = _llamar(sesion, "create_sketch", plane="XY")["sketch"]["id"]
    _llamar(sesion, "draw_line", sketch=boceto, start_x=5, start_y=5, end_x=25, end_y=5)
    b = sesion.paso(boceto).boceto
    (linea,) = b.curvas
    punta = b.curvas[linea].puntos()[0]

    informe = _llamar(sesion, POSTE, sketch=boceto, points=[[15.2, 5.1]], snap=0.5)
    assert informe["snaps"][0]["type"] == "midpoint" and informe["snaps"][0]["persistent"]
    b = sesion.paso(boceto).boceto
    centro, union = _centro_y_union(b)
    assert union == [("punto_medio", linea)] and b.coords(centro) == pytest.approx((15, 5))
    assert sum(1 for c in b.curvas.values() if c.construccion) == 1               # el aro: quedó unido
    _llamar(sesion, "undo")

    informe = _llamar(sesion, POSTE, sketch=boceto, points=[[5.2, 5.1]], snap=0.5)
    assert informe["snaps"][0]["type"] == "endpoint"
    assert _centro_y_union(sesion.paso(boceto).boceto)[0] == punta                # comparte el punto que ya estaba
    _llamar(sesion, "undo")

    informe = _llamar(sesion, POSTE, sketch=boceto, points=[[60.3, 40.2]], snap=0.5)
    assert informe["snaps"] == [None]                                             # nada cerca: queda libre
    b = sesion.paso(boceto).boceto
    centro, union = _centro_y_union(b)
    assert union == [] and b.coords(centro) == pytest.approx((60.3, 40.2))
    assert not any(c.construccion for c in b.curvas.values())
    _llamar(sesion, "undo")

    informe = _llamar(sesion, POSTE, sketch=boceto, points=[[15.2, 5.1]])          # sin snap, el punto es literal
    assert "snaps" not in informe
    b = sesion.paso(boceto).boceto
    centro, union = _centro_y_union(b)
    assert union == [] and b.coords(centro) == pytest.approx((15.2, 5.1))
    _llamar(sesion, "undo")

    respuesta = api.llamar(sesion, POSTE, {"sketch": boceto, "points": [[0, 0]], "snap": 0})
    assert not respuesta["ok"] and "snap" in respuesta["mensaje"]

    resultado = _llamar(sesion, VER, values={"x": "15 mm", "y": "5 mm", "radio": "1 mm"})["result"]
    assert resultado["selected"]["type"] == "midpoint"
    assert [c["name"] for c in _llamar(sesion, "get_plugin_overlays")["layers"]] == ["snap_candidates"]


def test_el_plugin_engancha_en_lo_resuelto_no_en_lo_guardado(instalar):
    instalar(True)
    sesion = api.Sesion()
    _llamar(sesion, "create_parameter", name="largo", expression="20 mm")
    boceto = _llamar(sesion, "create_sketch", plane="XY")["sketch"]["id"]
    _llamar(sesion, "draw_line", sketch=boceto, start_x=5, start_y=5, end_x=25, end_y=5)
    (linea,) = sesion.paso(boceto).boceto.curvas
    p0, p1 = sesion.paso(boceto).boceto.curvas[linea].puntos()
    _llamar(sesion, "add_dimension", sketch=boceto, type="distance", entities=[p0, p1], value="largo")
    _llamar(sesion, "set_parameter", name="largo", expression="40 mm")    # la punta pasa de x=25 a x=45
    informe = _llamar(sesion, POSTE, sketch=boceto, points=[[45.2, 5.1]], snap=0.5)
    assert informe["snaps"][0] is not None and informe["snaps"][0]["type"] == "endpoint"
    assert _centro_y_union(sesion.paso(boceto).boceto)[0] == p1


# ------------------------------------------------------------ en la ventana
@pytest.fixture
def ventana(instalar, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QMessageBox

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
    v.set_documento(Documento())
    instalar()
    monkeypatch.setattr(QMessageBox, "information", lambda *a: None)
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: None)
    monkeypatch.setattr(dialogo_plugins.DialogoPlugins, "exec",
                        lambda dlg: sdk.guardar_autorizados(["enganches"]) or 1)
    v.gestionar_plugins()
    yield v
    if v.modo_boceto.activo:
        v.modo_boceto.cancelar()
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()


def _mover(widget, punto):
    """Movimiento simulado: no mueve el cursor real."""
    p = QPointF(punto)
    QApplication.sendEvent(widget, QMouseEvent(QMouseEvent.MouseMove, p, widget.mapToGlobal(p), Qt.NoButton,
                                               Qt.NoButton, Qt.NoModifier))


def test_el_poste_engancha_con_el_mouse_igual_que_por_la_api(ventana, monkeypatch):
    v = ventana
    b, linea, _circulo = _dibujo()
    v._iniciar_boceto(b, geo.Plano("XY"), {"op": None, "plano": "XY", "marco": None})
    QTest.qWait(300)
    lienzo = v.modo_boceto.lienzo
    v.acciones[f"sk_{POSTE}"].trigger()
    assert lienzo.herramienta == POSTE

    # la función de los plugins elige lo mismo que el lienzo bajo el cursor
    rejilla = lienzo.paso_grilla() if lienzo.ajustar_grilla else None
    for mm in ((5, 5), (15, 5), (40, 5), (44, 5), (33, 21)):
        pos = lienzo.a_px(*mm) + QPointF(2, 1)
        pid, xy = lienzo._ajustar(pos)
        suyo = candidatos(lienzo.b, lienzo.a_mm(pos), 8 / lienzo.escala, rejilla=rejilla)
        assert (suyo[0].xy if suyo else lienzo.a_mm(pos)) == pytest.approx(xy), (mm, xy, suyo[:2])   # sin nada, libre
        assert pid is None or suyo[0].punto == pid, (mm, pid)
        if pid is None and lienzo.inf_actual is not None:
            assert suyo[0].tipo == lienzo.inf_actual.tipo, mm

    dibujadas = []
    original = lienzo._dibujar_polilinea
    monkeypatch.setattr(lienzo, "_dibujar_polilinea", lambda p, pts: dibujadas.append(1) or original(p, pts))
    libre = (lienzo.a_px(60, 40)).toPoint()
    _mover(lienzo, libre)
    dibujadas.clear()
    lienzo.grab()
    sin_aro = len(dibujadas)
    medio = (lienzo.a_px(15, 5) + QPointF(2, 1)).toPoint()
    _mover(lienzo, medio)
    dibujadas.clear()
    lienzo.grab()
    assert lienzo.inf_actual.tipo == "punto_medio" and len(dibujadas) == sin_aro + 1     # la previa ya lo muestra
    assert len(lienzo.b.curvas) == 2                                                     # sin crear nada

    QTest.mouseClick(lienzo, Qt.LeftButton, pos=medio)
    QTest.qWait(300)
    centro, union = _centro_y_union(lienzo.b)
    assert union == [("punto_medio", linea)] and lienzo.b.coords(centro) == pytest.approx((15, 5))
    assert len(lienzo.b.curvas) == 4
    lienzo.deshacer()
    QTest.qWait(100)
    assert len(lienzo.b.curvas) == 2

    punta = lienzo.b.curvas[linea].puntos()[0]
    QTest.mouseClick(lienzo, Qt.LeftButton, pos=(lienzo.a_px(5, 5) + QPointF(2, 1)).toPoint())
    QTest.qWait(300)
    assert _centro_y_union(lienzo.b)[0] == punta
    lienzo.deshacer()
    QTest.qWait(100)

    lienzo.ajustes_inf["restricciones_auto"] = False                  # apagadas: se ubica ahí pero no se ata
    QTest.mouseClick(lienzo, Qt.LeftButton, pos=medio)
    QTest.qWait(300)
    centro, union = _centro_y_union(lienzo.b)
    assert union == [] and lienzo.b.coords(centro) == pytest.approx((15, 5), abs=0.6)
    assert len(lienzo.b.curvas) == 3                                  # sin aro: no promete una unión que no va a haber
    lienzo.deshacer()
    QTest.qWait(100)

    lienzo.ajustes_inf.update(restricciones_auto=True, inferencias=False)    # sin ayudas, el lienzo tampoco ata
    _mover(lienzo, medio)
    dibujadas.clear()
    lienzo.grab()
    assert len(dibujadas) == sin_aro
    QTest.mouseClick(lienzo, Qt.LeftButton, pos=medio)
    QTest.qWait(300)
    assert _centro_y_union(lienzo.b)[1] == [] and len(lienzo.b.curvas) == 3
    assert sdk_vista.capas(v.doc) == {} or "snap_candidates" not in sdk_vista.capas(v.doc)
