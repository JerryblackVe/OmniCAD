"""P-395 (SDK 1.14): controles y dibujos de un plugin en la vista, herramientas de boceto y sus avisos, con el ejemplo
10_visor_y_boceto instalado de verdad: por la API (MCP/CLI) y por la ventana, con el mouse y el teclado."""
import math
import os
import sys
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF, QSettings, Qt  # noqa: E402
from PySide6.QtGui import QColor, QMouseEvent, QPixmap  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import (QApplication, QCheckBox, QDoubleSpinBox, QFrame, QLineEdit,  # noqa: E402
                               QPushButton, QSlider)

from omnicad import api, sdk, sdk_vista  # noqa: E402
from omnicad.api import catalogo_atajos, catalogo_cinta, registro  # noqa: E402
from omnicad.nucleo import geometria as geo  # noqa: E402
from omnicad.restricciones import Boceto  # noqa: E402
from omnicad.timeline import operaciones  # noqa: E402
from omnicad.timeline.operaciones import OpPrimitiva  # noqa: E402
from omnicad.timeline.documento import Documento  # noqa: E402
from omnicad.ui import boceto_plugins  # noqa: E402
from omnicad.ui import comandos as ui_comandos  # noqa: E402
from omnicad.ui import editor_boceto_comun, modo_boceto  # noqa: E402

EJEMPLO = Path(__file__).resolve().parents[2] / "clon" / "tests" / "plugins_prueba" / "10_visor_y_boceto"
CRUZ, PILAR, EJE = "plugin_pilar__cruz", "plugin_pilar__pilar_v1", "plugin_pilar__eje"


def _llamar(sesion, nombre, **argumentos):
    respuesta = api.llamar(sesion, nombre, argumentos)
    assert respuesta["ok"], respuesta
    return respuesta["result"]


@pytest.fixture
def instalar(monkeypatch, tmp_path):
    """Registros y carpeta de datos propios. `instalar()` empaqueta e instala el ejemplo; `instalar(True)` además lo
    autoriza y lo carga como al arrancar. Al salir no queda nada en la sesión de pytest."""
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    for nombre, valor in (("COMANDOS_VISUALES", {}), ("UBICACIONES", {}), ("VISTAS", {}), ("BOCETOS", {}),
                          ("CARGADOS", {}), ("ERRORES_CARGA", {}), ("_MANEJADORES", {e: [] for e in sdk.EVENTOS})):
        for modulo in [m for m in list(sys.modules.values()) if getattr(m, nombre, None) is getattr(sdk, nombre)
                       and m is not sdk]:
            monkeypatch.setattr(modulo, nombre, valor)     # quien lo importó por nombre mira el mismo dict
        monkeypatch.setattr(sdk, nombre, valor)
    monkeypatch.delenv("OMNICAD_PLUGINS", raising=False)
    secciones = {k: list(v) for k, v in catalogo_cinta.SECCIONES.items()}

    usados = ["pilar"]

    def instalar_ejemplo(activar=False, carpeta=EJEMPLO, nombre="pilar"):
        usados.append(nombre)
        paquete = _llamar(api.Sesion(), "pack_plugin", folder=str(carpeta), output=str(tmp_path / "dist"))
        sdk.instalar_plugin(paquete["path"])
        if activar:
            sdk.guardar_autorizados([nombre])
            sdk._cargar_plugins(registro.herramienta, registro._CATALOGO, operaciones)
            assert sdk.ERRORES_CARGA == {} and nombre in sdk.CARGADOS

    yield instalar_ejemplo
    for tabla in (registro._CATALOGO, operaciones.TIPOS_OPERACION, ui_comandos.CATALOGO, ui_comandos.POR_TIPO,
                  catalogo_atajos.CATALOGO, editor_boceto_comun.HERRAMIENTAS, modo_boceto.TARJETAS,
                  modo_boceto.OPCIONES_HERRAMIENTA, modo_boceto.NUMEROS_HERRAMIENTA,
                  modo_boceto.ENTEROS_HERRAMIENTA, modo_boceto.CASILLAS_HERRAMIENTA):
        prefijos = tuple(f"plugin_{n}__" for n in usados)
        for clave in [c for c in tabla if c.removeprefix("sk_").startswith(prefijos)]:
            del tabla[clave]
    catalogo_cinta.SECCIONES.clear()
    catalogo_cinta.SECCIONES.update(secciones)
    for n in usados:
        sys.modules.pop(f"omnicad_plugin_{n}", None)


# ------------------------------------------------------------ sin ventana (MCP y CLI)
def test_la_herramienta_de_boceto_dibuja_por_la_api(instalar):
    instalar(True)
    sesion = api.Sesion()
    boceto = _llamar(sesion, "create_sketch", plane="XY")["sketch"]["id"]
    sesion.doc.parametros.agregar("r", "6 mm")
    _llamar(sesion, CRUZ, sketch=boceto, points=[[10, 0]], values={"radio": "r/2"})
    datos = _llamar(sesion, "get_sketch", sketch=boceto)
    b = sesion.paso(boceto).boceto
    assert sorted(b.tipo_de(c) for c in b.curvas) == ["circulo", "linea", "linea"], datos
    (circulo,) = [c for c in b.curvas if b.tipo_de(c) == "circulo"]
    assert b.radio(circulo) == pytest.approx(3.0)
    assert sorted(r.tipo for r in b.restricciones.values() if r.tipo in ("horizontal", "vertical")) == [
        "horizontal", "vertical"]
    antes = b.a_dict()
    for argumentos, texto in (({"points": []}, "pide 1 punto"), ({"points": [[0, 0]], "values": {"radio": 0}}, "(radio): 0"),
                              ({"points": [[0, 0]], "values": {"nada": 1}}, "No hay campo")):
        respuesta = api.llamar(sesion, CRUZ, {"sketch": boceto, **argumentos})
        assert not respuesta["ok"] and texto in respuesta["mensaje"], respuesta
    assert sesion.paso(boceto).boceto.a_dict() == antes
    assert _llamar(sesion, "undo")


def test_operacion_capas_y_lista_por_la_api(instalar):
    instalar(True)
    sesion = api.Sesion()
    _llamar(sesion, "run_operation", type=PILAR, params={"alto": "10 mm", "radio": "2 mm"})
    (cuerpo,) = sesion.doc.estado_final.cuerpos.values()
    assert geo.es_valida(cuerpo.forma) and geo.volumen(cuerpo.forma) == pytest.approx(40 * math.pi)
    assert _llamar(sesion, EJE, values={"alto": "12 mm"}) == {"result": {"height_mm": 12}}
    (capa,) = _llamar(sesion, "get_plugin_overlays")["layers"]
    assert capa["name"] == EJE and [d["tipo"] for d in capa["drawings"]] == ["Polilinea", "Rotulo"]
    assert capa["drawings"][0]["puntos"][1] == [0, 0, 12]
    (plugin,) = _llamar(sesion, "list_plugins")["plugins"]
    assert plugin["sketch_tools"] == [CRUZ]
    assert _llamar(sesion, "clear_plugin_overlays", plugin="otro") == {"removed": 0}
    assert _llamar(sesion, "clear_plugin_overlays", plugin="pilar") == {"removed": 1}
    assert _llamar(sesion, "get_plugin_overlays") == {"layers": []}


def test_declaraciones_que_no_valen():
    def f(trazo, puntos, valores):
        pass

    for argumentos in ({"puntos": 21}, {"puntos": True}):
        with pytest.raises(ValueError, match="puntos"):
            sdk.Plugin(2).boceto("x", "X", ayuda="X.", **argumentos)(f)
    plugin = sdk.Plugin(2)
    plugin.boceto("x", "X", [("c", "Color", "color")], ayuda="X.", valores={"c": "#000000"})(f)
    with pytest.raises(ValueError, match="tipos"):
        sdk._validar_bocetos(plugin, "demo", set())
    campos = [("a", "A", "longitud", {"visor": sdk.BotonVista((0, 0, 0), "Poner", {"zz": 1})})]
    with pytest.raises(ValueError, match="poner"):
        sdk_vista.validar_controles("Tarjeta", campos, sdk.tipos_seleccion)
    for control, texto in ((sdk.MiniaturaVista((0, 0, 0), None), "imagen"),
                           (sdk.MiniaturaVista((0, 0, 0), len, lado=500), "lado"),
                           (sdk.ProgresoVista((0, 0, 0), "no"), "avance")):
        with pytest.raises(ValueError, match=texto):
            sdk_vista.validar_controles("Tarjeta", [("a", "A", "longitud", {"visor": control})], sdk.tipos_seleccion)
    with pytest.raises(ValueError):
        sdk_vista.validar([sdk.Polilinea(((0, 0, 0),))])
    doc = Documento()
    with pytest.raises(ValueError, match="cargado"):
        sdk.Plugin(2).mostrar(doc, "x", ())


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
    avisos = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a: avisos.append(a[2]))
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: avisos.append(a[2]))
    monkeypatch.setattr(dialogo_plugins.DialogoPlugins, "exec", lambda dlg: sdk.guardar_autorizados(["pilar"]) or 1)
    v.gestionar_plugins()                       # activar: anda ya, sin reiniciar
    assert avisos == [] and f"sk_{CRUZ}" in v.acciones
    eventos = []
    for nombre in sdk.EVENTOS:
        sdk._MANEJADORES[nombre].append(("test", lambda doc, detalle, n=nombre: eventos.append((n, detalle))))
    v.eventos = eventos
    yield v
    if v.modo_boceto.activo:
        v.modo_boceto.cancelar()
    if v.panel is not None:
        v.panel.cancelar()
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()


def _mover(widget, punto):
    """Movimiento simulado: no mueve el cursor real."""
    p = QPointF(punto)
    QApplication.sendEvent(widget, QMouseEvent(QMouseEvent.MouseMove, p, widget.mapToGlobal(p), Qt.NoButton,
                                               Qt.NoButton, Qt.NoModifier))


def _eventos(v, prefijo):
    return [(n, d) for n, d in v.eventos if n.startswith(prefijo)]


def test_herramienta_de_boceto_con_mouse_y_teclado(ventana, monkeypatch):
    v = ventana
    accion = v.acciones[f"sk_{CRUZ}"]
    assert not accion.isEnabled() and "círculo" in accion.toolTip()
    v._iniciar_boceto(Boceto(), geo.Plano("XY"), {"op": None, "plano": "XY", "marco": None})
    QTest.qWait(300)
    lienzo, tarjeta = v.modo_boceto.lienzo, v.modo_boceto.tarjeta
    assert accion.isEnabled() and _eventos(v, "boceto")[0] == ("boceto_abierto", {"boceto": None})
    accion.trigger()
    assert lienzo.herramienta == CRUZ and accion.isChecked() and tarjeta.isVisible()
    assert tarjeta.titulo.text() == "CRUZ DE CENTRO"
    (campo,) = [w for w in tarjeta.findChildren(QDoubleSpinBox) if w.isVisible()]
    assert campo.value() == 5 and campo.minimum() == 0.5
    campo.setFocus()
    campo.selectAll()
    QTest.keyClicks(campo, "8")
    QTest.keyClick(campo, Qt.Key_Return)
    previa = []
    original = lienzo._dibujar_polilinea
    monkeypatch.setattr(lienzo, "_dibujar_polilinea", lambda p, pts: previa.append(len(pts)) or original(p, pts))
    centro = lienzo.a_px(15, 10).toPoint()
    _mover(lienzo, centro)
    lienzo.grab()
    assert len(previa) >= 3 and not lienzo.b.curvas                       # círculo y dos líneas, sin crear nada
    QTest.mouseClick(lienzo, Qt.LeftButton, pos=centro)
    QTest.qWait(300)
    b = lienzo.b
    (circulo,) = [c for c in b.curvas if b.tipo_de(c) == "circulo"]
    assert len(b.curvas) == 3 and b.radio(circulo) == pytest.approx(8)
    assert _eventos(v, "boceto_cambiado") == [("boceto_cambiado", {"boceto": None})]
    assert not lienzo.clics and lienzo.herramienta == CRUZ                 # sigue activa, como las nativas
    lienzo.deshacer()
    QTest.qWait(300)
    assert not b.curvas and len(_eventos(v, "boceto_cambiado")) == 2
    QTest.mouseClick(lienzo, Qt.LeftButton, pos=centro)
    QTest.keyClick(lienzo, Qt.Key_Escape)
    assert lienzo.herramienta == "seleccionar"
    assert v.modo_boceto.terminar()
    assert _eventos(v, "boceto_cerrado") == [("boceto_cerrado", {"boceto": None, "resultado": "aceptado"})]
    (op,) = v.doc.operaciones
    assert len(op.boceto.curvas) == 3


def test_comandos_de_puntos_libres_y_sobre_lo_elegido(ventana):
    v = ventana

    def poli(trazo, puntos, valores):
        for a, b in zip(puntos, puntos[1:], strict=False):
            trazo.linea(a, b)

    def construir(trazo, puntos, valores):
        for curva in trazo.elegidos:
            x, y = trazo.coords(trazo.puntos(curva)[0])
            trazo.circulo((x, y), 1)

    for nombre, funcion, puntos in (("plugin_pilar__poli", poli, None), ("plugin_pilar__marcar", construir, 0)):
        sdk.BOCETOS[nombre] = sdk.sdk_boceto.ComandoBoceto(nombre, funcion, (), {}, puntos, "caja", "Prueba")
    boceto_plugins.sincronizar(v.modo_boceto)
    v._iniciar_boceto(Boceto(), geo.Plano("XY"), {"op": None, "plano": "XY", "marco": None})
    QTest.qWait(300)
    lienzo = v.modo_boceto.lienzo
    clic = lambda x, y: QTest.mouseClick(lienzo, Qt.LeftButton, pos=lienzo.a_px(x, y).toPoint())  # noqa: E731
    v.modo_boceto.herramienta("plugin_pilar__poli")
    for x, y in ((-30, 0), (0, 20), (30, 0)):
        clic(x, y)
    assert not lienzo.b.curvas and len(lienzo.clics) == 3
    QTest.keyClick(lienzo, Qt.Key_Return)
    assert len(lienzo.b.curvas) == 2 and not lienzo.clics
    clic(-30, -20)
    clic(30, -20)
    QTest.mouseDClick(lienzo, Qt.LeftButton, pos=lienzo.a_px(30, -20).toPoint())
    assert len(lienzo.b.curvas) == 3 and not lienzo.clics
    v.modo_boceto.herramienta("plugin_pilar__marcar")           # sin nada elegido: no hace nada y lo dice
    assert lienzo.herramienta == "seleccionar" and len(lienzo.b.curvas) == 3
    lienzo.seleccion = [next(iter(lienzo.b.curvas))]
    v.modo_boceto.herramienta("plugin_pilar__marcar")
    assert lienzo.herramienta == "seleccionar" and len(lienzo.b.curvas) == 4
    antes = set(lienzo.b.restricciones)
    v.modo_boceto.herramienta(CRUZ)
    clic(0, 20)                                    # sobre un extremo: engancha como las nativas
    assert "coincidente" in {r.tipo for k, r in lienzo.b.restricciones.items() if k not in antes}


def test_dibujos_mal_armados_no_llegan_al_visor():
    p = (0, 0, 0)
    for dibujo in (sdk.Rotulo(p, None), sdk.Polilinea((p, p), ancho="2"), sdk.Marcas((p,), tamano=-1),
                   sdk.Relleno((p, p, p), alfa=float("nan")), sdk.Polilinea(x for x in (p, p))):
        with pytest.raises(ValueError):
            sdk_vista.validar((dibujo,))


def test_controles_en_la_vista_y_avisos_de_la_tarjeta(ventana):
    v = ventana
    v.acciones[PILAR].trigger()
    QTest.qWait(100)
    panel = v.panel
    vista = panel.comando._en_vista
    cajas = [caja for *_, caja in vista.items]
    assert [c.isVisible() for c in cajas] == [True] * 3
    assert len({c.geometry().top() for c in cajas}) == 3                   # apiladas, no encimadas
    valor = cajas[0].geometry()
    v.visor.cajas_etiquetas = lambda: [valor]                              # como si ahí estuviera el valor de una flecha
    vista.ubicar()
    assert not any(c.geometry().intersects(valor) for c in cajas)
    del v.visor.cajas_etiquetas
    assert v.visor._capas["plugin_tarjeta"]
    (alto,) = cajas[0].findChildren(QLineEdit)
    alto.setFocus()
    alto.selectAll()
    QTest.keyClicks(alto, "35")
    alto.editingFinished.emit()      # lo que hace Tab con la ventana activa; en la prueba no hay foco real
    QTest.qWait(100)
    assert panel.valores["alto"].startswith("35") and not cajas[0].findChildren(QSlider)
    (boton,) = cajas[1].findChildren(QPushButton)
    QTest.mouseClick(boton, Qt.LeftButton)
    assert panel.valores["alto"] == "20 mm" and alto.text() == "20 mm"
    (guias,) = cajas[2].findChildren(QPushButton) + cajas[2].findChildren(QCheckBox)
    QTest.mouseClick(guias, Qt.LeftButton)
    assert panel.valores["guias"] is False and "plugin_tarjeta" not in v.visor._capas
    assert _eventos(v, "tarjeta")[0] == ("tarjeta_abierta", {"comando": PILAR})
    assert ("tarjeta_cambiada", {"comando": PILAR, "campo": "guias", "valor": False}) in v.eventos
    panel.aceptar()
    QTest.qWait(100)
    assert _eventos(v, "tarjeta_aceptada") and len(v.doc.operaciones) == 1
    assert "plugin_tarjeta" not in v.visor._capas
    assert not [c for c in v.visor.findChildren(QFrame, "controles_vista") if c.isVisible()]
    v.acciones[PILAR].trigger()
    v.panel.cancelar()
    assert _eventos(v, "tarjeta_cancelada") == [("tarjeta_cancelada", {"comando": PILAR})]
    v.acciones[PILAR].trigger()                         # Enter en la casilla de la vista acepta, con lo escrito
    QTest.qWait(100)
    (alto,) = v.panel.comando._en_vista.items[0][5].findChildren(QLineEdit)
    alto.selectAll()
    QTest.keyClicks(alto, "7")
    QTest.keyClick(alto, Qt.Key_Return)
    QTest.qWait(100)
    assert v.panel is None and v.doc.operaciones[-1].p["alto"].startswith("7")


def test_miniatura_y_barra_de_avance_en_la_vista(ventana, monkeypatch, tmp_path):
    """P-432: la imagen se ve a su tamaño, la barra sigue el avance sola y un error del plugin no rompe la tarjeta."""
    v = ventana
    png = tmp_path / "m.png"
    pix = QPixmap(100, 40)
    pix.fill(QColor("#f08020"))
    assert pix.save(str(png))
    avance = {"valor": 0.25}
    extras = {"visor": (sdk.MiniaturaVista((0, 0, 0), lambda valores, estado: str(png), lado=48),
                        sdk.ProgresoVista((0, 0, 0), lambda valores, estado: avance["valor"], "Avance"))}
    comando = ui_comandos.CATALOGO[PILAR]
    campos = [("guias", "Ver guías", "casilla", extras) if c[0] == "guias" else c for c in comando.CAMPOS_SDK]
    monkeypatch.setattr(comando, "CAMPOS_SDK", campos)
    v.acciones[PILAR].trigger()
    QTest.qWait(100)
    vista = v.panel.comando._en_vista
    (imagen,) = [w for _c, _t, _e, ctl, w, *_ in vista.items if isinstance(ctl, sdk.MiniaturaVista)]
    (barra,) = [w for _c, _t, _e, ctl, w, *_ in vista.items if isinstance(ctl, sdk.ProgresoVista)]
    assert imagen.pixmap().width() == 48 and imagen.pixmap().height() == 19       # entra en 48 sin deformarse
    assert barra.value() == 25 and imagen.isVisible() and barra.isVisible()
    avance["valor"] = 0.8
    QTest.qWait(900)                                                              # se relee sola, sin tocar la tarjeta
    assert barra.value() == 80
    avance["valor"] = None
    QTest.qWait(900)
    assert (barra.minimum(), barra.maximum()) == (0, 0)                            # ocupada, sin porcentaje
    avance["valor"] = "mal"
    QTest.qWait(900)
    assert barra.toolTip().startswith("⚠ No disponible") and v.panel is not None
    png.write_bytes(b"no es una imagen")
    vista.actualizar()
    assert imagen.text() == "⚠" and imagen.toolTip()
    v.panel.cancelar()
    assert not vista._reloj.isActive()


def test_la_capa_queda_hasta_cambiar_de_documento(ventana):
    v = ventana
    v.acciones[EJE].trigger()
    v.panel.aceptar()
    QTest.qWait(100)
    assert [p[0] for p in v.visor._capas[EJE]] == ["lineas"] and not v.doc.operaciones
    doc = v.doc
    v.set_documento(Documento())
    assert EJE not in v.visor._capas
    boton = v.visor._quitar_dibujos
    assert boton.isHidden()                     # el documento nuevo no tiene dibujos
    v.set_documento(doc)
    assert EJE in v.visor._capas and boton.isVisible()
    assert abs(boton.geometry().center().x() - v.visor.width() // 2) <= 1 and boton.y() == 8
    QTest.mouseClick(boton.findChild(QPushButton), Qt.LeftButton)     # P-431: la ventana se entera sola
    assert EJE not in v.visor._capas and not sdk_vista.capas(doc) and boton.isHidden()


def test_la_capa_se_quita_sola_si_cambia_el_diseno(ventana):
    """P-431: los dibujos son del diseño de cuando se pusieron; con otro paso ya no dicen la verdad."""
    v = ventana
    v.set_documento(Documento())
    v.acciones[EJE].trigger()
    v.panel.aceptar()
    QTest.qWait(100)
    assert EJE in v.visor._capas and v.visor._quitar_dibujos.isVisible()
    v.doc.agregar(OpPrimitiva(v.doc.nuevo_id(), forma="caja", ancho="5 mm", largo="5 mm", alto="5 mm"))
    QTest.qWait(100)
    assert EJE not in v.visor._capas and not sdk_vista.capas(v.doc) and v.visor._quitar_dibujos.isHidden()


def test_los_carteles_no_se_pisan(ventana):
    """Regla 20: dos plugins (o un rótulo y una medida) sobre el mismo punto se leen los dos."""
    visor = ventana.visor
    visor.set_etiquetas("a", [((0, 0, 0), "Eje del pilar")])
    visor.set_etiquetas("b", [((0, 0, 0), "20 mm"), ((0, 0, 0), "Otro cartel")])

    def libres(rects):
        return not any(a.intersects(b) for i, a in enumerate(rects) for b in rects[i + 1:])

    rects = visor.cajas_etiquetas()
    assert len(rects) == 3 and libres(rects) and all(visor.rect().contains(r) for r in rects)
    visor.set_etiquetas("a", [((0, 0, 0), f"{n}") for n in range(60)])     # zoom lejos: los que sobran se ocultan
    rects = visor.cajas_etiquetas()
    assert 3 <= len(rects) < 25 and libres(rects) and len(visor.textos_etiquetas("a")) == 60


def test_al_recargar_cambian_la_herramienta_y_sus_dibujos(ventana):
    v = ventana
    vieja = v.acciones[f"sk_{CRUZ}"]
    v.acciones[EJE].trigger()
    v.panel.aceptar()
    v.recargar_plugin("pilar")
    assert v.acciones[f"sk_{CRUZ}"] is not vieja and EJE not in v.visor._capas
    assert [a.text() for a in v.actions() if a.property("clave") == f"sk_{CRUZ}"] == ["Cruz de centro"]
    v._iniciar_boceto(Boceto(), geo.Plano("XY"), {"op": None, "plano": "XY", "marco": None})
    v.acciones[f"sk_{CRUZ}"].trigger()
    assert v.modo_boceto.lienzo.herramienta == CRUZ


def test_b2153_quitar_dibujos_no_toca_las_fijas_y_desactivar_si(ventana, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from omnicad.ui import ventana as modulo

    doc, dibujos = ventana.doc, (sdk_vista.Marcas(((0, 0, 0),)),)
    sdk_vista.poner_capa(doc, "plugin_notas__trazos", dibujos, fija=True)
    ventana.pintar_capas_de_plugin()
    boton = getattr(ventana.visor, "_quitar_dibujos", None)
    assert boton is None or boton.isHidden()                                   # solo fijas: no hay botón
    sdk_vista.poner_capa(doc, "plugin_notas__guia", dibujos)
    ventana.pintar_capas_de_plugin()
    ventana.visor._quitar_dibujos.findChild(QPushButton, "quitar_dibujos").click()
    assert set(sdk_vista.capas(doc)) == {"plugin_notas__trazos"}
    monkeypatch.setattr(modulo, "_plugins_activados", set)
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    ventana._aplicar_activados({"notas"})
    assert not sdk_vista.capas(doc)
