# -*- coding: utf-8 -*-
"""Reparación de Boceto (auditoría de diciembre de 2026, H1, H3, H13, H14 y H15): rechazo al terminar, patrones que se transforman
y cotas que citan a otras.

Los números H son los de `docs/auditorias/reparacion_boceto_2026-12.md`. El boceto de base es el del reporte: un lado
acotado `d1 = 40` y otro acotado `d1/2`."""
import copy
import gc
import math
import re
import sys
import threading

import pytest

from omnicad import api
from omnicad.nucleo import geometria as g
from omnicad.restricciones import Boceto, resolver
from omnicad.restricciones.boceto import Circulo, ErrorBoceto, Linea
from omnicad.timeline.documento import Documento, ErrorDocumento
from omnicad.timeline.parametros import evaluar

PLANO = g.Plano("XY")


@pytest.fixture(scope="module")
def app_qt():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture(scope="module")
def ventana_del_modulo(app_qt, tmp_path_factory):
    """Una sola ventana para todo el archivo: abrir muchas después de los tests de boceto puede disparar B-1057."""
    from PySide6.QtCore import QSettings
    from PySide6.QtTest import QTest

    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    for hilo in threading.enumerate():          # B-1057: que no quede un diagnóstico de otro test corriendo
        if hilo is not threading.current_thread():
            hilo.join(5)
    gc.collect()
    app_qt.processEvents()
    ini = tmp_path_factory.mktemp("prefs") / "prefs.ini"
    v = VentanaPrincipal(prefs=Preferencias(QSettings(str(ini), QSettings.IniFormat)))
    v.resize(1000, 700)
    v.show()
    QTest.qWait(1)
    yield v
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app_qt.processEvents()


@pytest.fixture
def ventana(ventana_del_modulo, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    v = ventana_del_modulo
    v.cuadros = []          # un cuadro modal colgaría la prueba: se anota y se sigue
    monkeypatch.setattr(QMessageBox, "warning", lambda _p, _t, texto, *a: v.cuadros.append(texto))
    v.set_documento(Documento())
    v.area.toast.hide()
    v.area.toast.texto.clear()
    yield v
    if v.modo_boceto.activo:
        v.modo_boceto.cancelar()
    v.doc.modificado = False


def _acotar(lz, curva, texto):
    """Cota nueva como la del usuario: se abre la caja, se escribe y Enter. Devuelve su id."""
    from PySide6.QtCore import QPointF
    antes = set(lz.b.cotas)
    lz._abrir_cota("distancia", [curva], QPointF(300 + 40 * len(antes), 200))
    lz.entrada.aceptado.emit([texto])
    (nueva,) = set(lz.b.cotas) - antes
    return nueva


def _editar(lz, cota, texto):
    from PySide6.QtCore import QPointF
    lz.editar_cota(cota, QPointF(300, 200))
    lz.entrada.aceptado.emit([texto])


def _empezar(v):
    """Boceto nuevo con dos lados en L, `d1 = 40` y `d2 = d1/2`."""
    b = Boceto()
    abajo = b.agregar_linea((0, 0), (40, 0))
    costado = b.agregar_linea((40, 0), (40, 20))
    b.agregar_restriccion("horizontal", [abajo])
    b.agregar_restriccion("vertical", [costado])
    v._iniciar_boceto(b, PLANO, {"op": None, "plano": "XY", "marco": None})
    lz = v.modo_boceto.lienzo
    d1 = _acotar(lz, abajo, "d1=40")
    d2 = _acotar(lz, costado, "d2=d1/2")
    return lz, abajo, costado, d1, d2


def _reabrir(v):
    """Termina el boceto y lo vuelve a abrir desde el timeline."""
    assert v.modo_boceto.terminar() is True
    (op,) = [o for o in v.doc.operaciones if o.TIPO == "boceto"]
    v.editar_operacion(op.id)
    return v.modo_boceto.lienzo, op.id


def _largo(b, curva):
    (x0, y0), (x1, y1) = b.coords(b.curvas[curva].p1), b.coords(b.curvas[curva].p2)
    return ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5


def _foto(doc):
    """Lo que un rechazo no puede tocar (el contador de ids sí avanza: el paso pidió uno)."""
    return {k: x for k, x in doc.a_dict().items() if k != "contador"}, len(doc._deshacer)


def _guardado(v):
    (op,) = [o for o in v.doc.operaciones if o.TIPO == "boceto"]
    return op.boceto


# ------------------------------------------------------------ H1: el documento rechaza el boceto
def _circular(lz, d1):
    # d1 = d2 y d2 = d1/2. La caja lo rechaza (B-1662): acá entra directo, como podría llegar por otro camino
    lz.aplicar_cambio(lambda: setattr(lz.b.cotas[d1], "expresion", "d2"))


@pytest.mark.parametrize("reabierto", [False, True])
def test_h1_cita_circular_el_editor_sigue_con_todo(ventana, reabierto):
    v = ventana
    lz, abajo, costado, d1, d2 = _empezar(v)
    if reabierto:
        lz, _ = _reabrir(v)
    lz.aplicar_cambio(lambda: lz.b.agregar_circulo((20, 10), 4))
    _circular(lz, d1)
    antes = lz.b.a_dict()
    pasos = _foto(v.doc)
    assert v.modo_boceto.terminar() is False
    assert v.modo_boceto.activo and v.modo_boceto.lienzo.b.a_dict() == antes      # curvas y cotas intactas
    assert _foto(v.doc) == pasos                                                    # el documento, sin tocar
    toast = v.area.toast
    assert toast.isVisible() and "circular" in toast.texto.text().lower() and len(toast.texto.text()) <= 60
    assert not v.cuadros
    lz = v.modo_boceto.lienzo
    lz.deshacer()                                                                   # el Deshacer del boceto sigue
    assert lz.b.cotas[d1].expresion == "40"
    assert v.modo_boceto.terminar() is True and not v.modo_boceto.activo
    assert sorted(k.expresion for k in _guardado(v).cotas.values()) == ["40", "d1/2"]
    assert len(_guardado(v).curvas) == len(antes["curvas"])


def test_h1_cancelar_despues_del_rechazo_no_toca_el_documento(ventana):
    v = ventana
    lz, *_, d1, _d2 = _empezar(v)
    lz, _ = _reabrir(v)
    pasos = _foto(v.doc)
    _circular(lz, d1)
    assert v.modo_boceto.terminar() is False
    v.modo_boceto.cancelar()
    assert not v.modo_boceto.activo and _foto(v.doc) == pasos


def _rechazar(monkeypatch, v, que="agregar", error=None):
    def falla(*a, **k):
        raise error or ErrorDocumento("No entra.")
    monkeypatch.setattr(v.doc, que, falla)


@pytest.mark.parametrize("error", [ErrorDocumento("No entra."), RuntimeError("falla rara")])
def test_h1_cualquier_causa_de_rechazo(ventana, monkeypatch, error):
    v = ventana
    lz, *_ = _empezar(v)
    antes = lz.b.a_dict()
    _rechazar(monkeypatch, v, error=error)       # la falla inesperada la informa Qt; el boceto tampoco se pierde
    assert v.modo_boceto.terminar() is False
    assert v.modo_boceto.activo and v.modo_boceto.lienzo.b.a_dict() == antes


def test_h1_rechazo_en_el_camino_con_textos(ventana, monkeypatch):
    """Con textos el boceto entra por una transacción (otro camino, que antes ni avisaba)."""
    v = ventana
    lz, *_ = _empezar(v)
    lz.aplicar_cambio(lambda: lz.b.agregar_texto((5, 5), "AB", 4.0))
    antes = lz.b.a_dict()
    _rechazar(monkeypatch, v)
    assert v.modo_boceto.terminar() is False
    assert v.modo_boceto.activo and v.modo_boceto.lienzo.b.a_dict() == antes
    assert v.doc.operaciones == []


def test_h1_rechazado_no_deja_seguir_al_que_lo_pidio(ventana, monkeypatch):
    from omnicad.ui import acciones_navegador
    v = ventana
    _empezar(v)
    _, op = _reabrir(v)
    _circular(v.modo_boceto.lienzo, next(iter(v.modo_boceto.lienzo.b.cotas)))
    assert v._salir_de_boceto() is False        # otro comando, otra pestaña o cerrar la ventana no avanzan
    with pytest.raises(api.ErrorAPI, match="circular"):
        acciones_navegador.vista_boceto(v, op, "finish")
    assert v.modo_boceto.activo


@pytest.mark.parametrize("cancelar", [False, True])
def test_h1_rechazo_o_esc_en_el_calculo_aparte(ventana, monkeypatch, cancelar):
    """Con un documento pesado el rechazo llega después, desde otro hilo: el editor vuelve igual."""
    import time

    from PySide6.QtTest import QTest

    from omnicad.timeline.documento import CalculoDiferido
    v = ventana
    lz, *_ = _empezar(v)
    antes = lz.b.a_dict()

    def diferir(*a, **k):
        raise CalculoDiferido("prueba", {})

    def calcular(*a):
        if cancelar:
            v._espera.cancelado = True        # Esc en plena espera
            time.sleep(0.2)
        raise ErrorDocumento("No entra.")
    monkeypatch.setattr(v.doc, "agregar", diferir)
    monkeypatch.setattr(v.doc, "calcular_aparte", calcular)
    monkeypatch.setattr("omnicad.nucleo.aislado.cerrar_trabajador", lambda **k: None)
    v.modo_boceto.terminar()
    for _ in range(200):
        if v.modo_boceto.activo:
            break
        QTest.qWait(20)
    assert v.modo_boceto.activo and v.modo_boceto.lienzo.b.a_dict() == antes
    assert ("Cálculo cancelado" if cancelar else "No entra.") in v.area.toast.texto.text()


# ------------------------------------------------------------ H15: reeditando, las expresiones mandan en el momento
def test_h15_al_reabrir_la_cota_con_expresion_se_mueve_en_el_momento(ventana):
    v = ventana
    _, _, costado, d1, d2 = _empezar(v)
    lz, _ = _reabrir(v)
    _editar(lz, d1, "60")
    assert _largo(lz.b, costado) == pytest.approx(30)          # d2 = d1/2, sin esperar a Terminar
    lz.deshacer()
    assert _largo(lz.b, costado) == pytest.approx(20)


def test_h15_despues_de_deshacer_un_renombre_sigue_al_valor_de_ahora(ventana, monkeypatch):
    from PySide6.QtWidgets import QInputDialog
    v = ventana
    _, _, costado, d1, d2 = _empezar(v)
    lz, _ = _reabrir(v)
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("ANCHO", True))
    lz.renombrar_cota(d1)
    lz.deshacer()
    _editar(lz, d1, "60")
    assert _largo(lz.b, costado) == pytest.approx(30)


# ------------------------------------------------------------ H13: borrar una cota que otra cita
@pytest.mark.parametrize("reabierto", [False, True])
@pytest.mark.parametrize("que", ["cota", "linea"])          # borrar la línea se lleva su cota: el mismo problema
def test_h13_borrar_la_cota_citada_deja_el_numero(ventana, reabierto, que):
    v = ventana
    lz, abajo, costado, d1, d2 = _empezar(v)
    if reabierto:
        lz, _ = _reabrir(v)
    antes = lz.b.a_dict()
    lz.seleccion = [d1 if que == "cota" else abajo]
    lz.borrar_seleccion()
    assert d1 not in lz.b.cotas and lz.b.cotas[d2].expresion == "20"
    assert lz.resultado.ok and _largo(lz.b, costado) == pytest.approx(20)
    assert lz._texto_cota(lz.b.cotas[d2], 20.0) == "20 mm"             # sin «fx:»: ya no está ligada
    toast = v.area.toast.texto.text()
    assert "número" in toast and len(toast) <= 60
    lz.deshacer()                                                       # un solo Ctrl+Z devuelve todo
    assert lz.b.a_dict() == antes
    lz.seleccion = [d1]
    lz.borrar_seleccion()
    assert v.modo_boceto.terminar() is True
    assert [k.expresion for k in _guardado(v).cotas.values()] == ["20"] and not v.cuadros


def test_h13_conserva_lo_demas_de_la_expresion_y_no_confunde_d1_con_d10(ventana):
    v = ventana
    v.doc.parametros.agregar("ancho", "3 mm")
    lz, _, _, d1, d2 = _empezar(v)
    otra = lz.b.agregar_linea((0, 30), (10, 30))
    d10 = _acotar(lz, otra, "d10=8")
    _editar(lz, d2, "d1/2 + ancho + d10")
    lz.seleccion = [d1]
    lz.borrar_seleccion()
    assert lz.b.cotas[d10].expresion == "8"
    assert lz.b.cotas[d2].expresion == "(40 mm)/2 + ancho + d10"
    assert lz.evaluar(lz.b.cotas[d2].expresion) == pytest.approx(31)


def _sesion_con_boceto():
    """Por API: rectángulo suelto con `d1 = 40` abajo y `d2 = d1/2` al costado. Devuelve (sesión, ids de las cotas)."""
    s = api.Sesion()

    def ok(nombre, **args):
        r = api.llamar(s, nombre, args)
        assert r["ok"], r.get("mensaje")
        return r["result"]
    ok("create_sketch", name="S", plane="XY")
    lineas = [ok("draw_line", sketch="S", start_x=x0, start_y=y0, end_x=x1, end_y=y1)["entities"][0]["id"]
              for x0, y0, x1, y1 in ((0, 0, 40, 0), (40, 0, 40, 20))]
    c1 = ok("add_dimension", sketch="S", type="distance", entities=[lineas[0]], value=40)["dimension"]["id"]
    c2 = ok("add_dimension", sketch="S", type="distance", entities=[lineas[1]], value="d1/2")["dimension"]["id"]
    return s, ok, c1, c2


def test_h13_por_api(ventana):
    s, ok, c1, c2 = _sesion_con_boceto()
    r = api.llamar(s, "delete_sketch_entities", {"sketch": "S", "entities": [c1]})
    assert r["ok"], r.get("mensaje")
    assert any("d2" in a for a in r["avisos"])
    (cota,) = ok("get_sketch", sketch="S")["dimensions"]
    assert cota["expression"] == "20"


# ------------------------------------------------------------ H14: renombrar una cota que otros citan
def _renombrar(monkeypatch, lz, cota, nombre):
    from PySide6.QtWidgets import QInputDialog
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: (nombre, True))
    lz.renombrar_cota(cota)


def _citas(v):
    return {k.nombre: k.expresion for k in _guardado(v).cotas.values()}


@pytest.mark.parametrize("por", ["menu", "caja"])
def test_h14_renombrar_actualiza_las_cotas_que_la_citan(ventana, monkeypatch, por):
    v = ventana
    _, _, costado, d1, d2 = _empezar(v)
    lz, _ = _reabrir(v)
    otra = lz.b.agregar_linea((0, 30), (10, 30))
    d10 = _acotar(lz, otra, "d10=8")
    _editar(lz, d2, "d1/2 + d10")
    if por == "menu":
        _renombrar(monkeypatch, lz, d1, "ANCHO")
    else:
        _editar(lz, d1, "ANCHO=40")                 # como tipearlo en la caja de la cota
    assert lz.b.cotas[d2].expresion == "ANCHO/2 + d10" and lz.b.cotas[d10].expresion == "8"
    _editar(lz, d1, "60")
    assert _largo(lz.b, costado) == pytest.approx(38)
    assert v.modo_boceto.terminar() is True and not v.cuadros
    assert _citas(v) == {"ANCHO": "60", "d2": "ANCHO/2 + d10", "d10": "8"}


def test_h14_renombrar_actualiza_parametros_y_otros_pasos_de_una(ventana, monkeypatch):
    v = ventana
    _, abajo, _, d1, _ = _empezar(v)
    _reabrir(v)
    assert v.modo_boceto.terminar() is True
    v.doc.parametros.agregar("alto", "d1 * 2")
    s = api.Sesion(v.doc)
    r = api.llamar(s, "create_construction_plane", {"plane": "XY", "offset": "d1/4"})
    assert r["ok"], r.get("mensaje")
    (op,) = [o for o in v.doc.operaciones if o.TIPO == "boceto"]
    v.editar_operacion(op.id)
    deshacer = len(v.doc._deshacer)
    _renombrar(monkeypatch, v.modo_boceto.lienzo, d1, "ANCHO")
    assert v.modo_boceto.terminar() is True and not v.cuadros
    plano = v.doc.operaciones[-1]
    assert "ANCHO/4" in plano.expresiones()
    assert v.doc.parametros.obtener("alto").expresion == "ANCHO * 2"
    assert v.doc.parametros.evaluar("alto") == pytest.approx(80)
    assert len(v.doc._deshacer) == deshacer + 1            # un solo Ctrl+Z
    v.doc.deshacer()
    assert v.doc.parametros.obtener("alto").expresion == "d1 * 2" and "d1/4" in v.doc.operaciones[-1].expresiones()


def test_h14_por_api_y_dos_nombres_que_se_cruzan():
    s, ok, c1, c2 = _sesion_con_boceto()
    ok("edit_dimension", sketch="S", dimension=c1, name="ANCHO")
    dims = {d["id"]: d for d in ok("get_sketch", sketch="S")["dimensions"]}
    assert dims[c1]["name"] == "ANCHO" and dims[c2]["expression"] == "ANCHO/2"
    from omnicad.api.herramientas_boceto import renombrar_cotas
    op = s.doc.operaciones[0]
    nueva = op.copia()
    nueva.boceto.cotas[c1].nombre, nueva.boceto.cotas[c2].nombre = "d2", "ANCHO"
    renombrar_cotas(s.doc, op.boceto, nueva.boceto)        # intercambio: ninguno pisa al otro
    assert {k.id: k.nombre for k in s.doc.operaciones[0].boceto.cotas.values()} == {c1: "d2", c2: "ANCHO"}
    assert s.doc.operaciones[0].boceto.cotas[c2].expresion == "d2/2"


@pytest.mark.parametrize("rechazo", [False, True])
def test_h1_terminar_no_deja_ciclos_con_la_ventana(ventana, monkeypatch, rechazo):
    """Un ciclo que retenga la ventana lo suelta el recolector en cualquier hilo (el del diagnóstico): un widget destruido
    fuera del hilo principal tira la app (B-1057)."""
    import gc
    v = ventana
    _empezar(v)
    if rechazo:
        _rechazar(monkeypatch, v)
    gc.collect()
    gc.set_debug(gc.DEBUG_SAVEALL)
    try:
        v.modo_boceto.terminar()
        gc.collect()
        sueltas = {f.__qualname__ for f in gc.garbage
                   if getattr(f, "__module__", "") in ("omnicad.ui.ventana", "omnicad.ui.modo_boceto")
                   and callable(f) and hasattr(f, "__closure__")}
    finally:
        gc.set_debug(0)
        gc.garbage.clear()
    assert not sueltas


def test_h1_el_motivo_no_sale_cortado_con_la_letra_grande(ventana, app_qt):
    from PySide6.QtTest import QTest
    v = ventana
    try:
        v.prefs["interfaz/tamano_pct"] = 150
        v.aplicar_tema()
        v.aviso_flotante("Referencia circular en el parámetro 'd1'.", "error")
        QTest.qWait(50)
        texto = v.area.toast.texto
        assert texto.height() >= texto.heightForWidth(texto.width())
    finally:
        v.prefs["interfaz/tamano_pct"] = 100
        v.aplicar_tema()


def test_h1_falla_al_armar_el_paso_tambien_vuelve_al_editor(ventana, monkeypatch):
    v = ventana
    lz, *_ = _empezar(v)
    antes = lz.b.a_dict()

    def falla(*a, **k):
        raise RuntimeError("falla rara")
    monkeypatch.setattr(v, "_nombre_nuevo", falla)
    assert v.modo_boceto.terminar() is False
    assert v.modo_boceto.activo and v.modo_boceto.lienzo.b.a_dict() == antes
    assert v.doc.operaciones == []


def test_h1_sin_cambios_no_guarda_como_volver(ventana):
    v = ventana
    _empezar(v)
    _reabrir(v)
    assert v.modo_boceto.terminar() is True and v.modo_boceto.reabrir is None


# ------------------------------------------------------------ H3: transformar un patrón completo
def _puntos(b, curvas=None):
    """Coordenadas redondeadas de los centros de los círculos, ordenadas."""
    return sorted((round(x, 4), round(y, 4)) for x, y in
                  (b.coords(c.centro) for c in b.curvas.values() if isinstance(c, Circulo)))


def _resuelto(b):
    r = resolver(b)
    assert r.ok, r.mensaje
    return b


def _patron_rect(dos=False, expresiones=None, linea=None):
    """Círculo en (10, 5) repetido cada 20 mm (3 en x; con `dos`, además 2 en y cada 30)."""
    b = Boceto()
    c = b.agregar_circulo((10, 5), 2)
    b.patron_rectangular([c], 3, 20, 2 if dos else 1, 30 if dos else 0, modo="espaciado", linea1=linea,
                         expresiones=expresiones)
    return b, b.patrones[0]


def _movido(f, puntos):
    return sorted((round(x, 4), round(y, 4)) for x, y in map(f, puntos))


GIRAR = (lambda b, ids: b.transformar(ids, angulo=90, centro=(0, 0)), lambda q: (-q[1], q[0]))
ESCALAR2 = (lambda b, ids: b.escalar(ids, (0, 0), 2), lambda q: (2 * q[0], 2 * q[1]))
MOVER = (lambda b, ids: b.transformar(ids, dx=100, dy=7), lambda q: (q[0] + 100, q[1] + 7))
ESPEJAR = (lambda b, ids: b.reflejar(ids, (0, 0)), lambda q: (-q[0], q[1]))


@pytest.mark.parametrize("dos", [False, True])
@pytest.mark.parametrize("accion, f", [GIRAR, ESCALAR2, MOVER, ESPEJAR], ids=["girar", "escalar", "mover", "espejar"])
def test_h3_patron_rectangular_completo_va_junto(dos, accion, f):
    b, reg = _patron_rect(dos)
    antes = _puntos(_resuelto(b))
    accion(b, list(b.curvas))
    esperado = _movido(f, antes)
    assert _puntos(_resuelto(b)) == esperado
    b.editar_patron(reg["id"])                      # regenerar desde los parámetros no lo devuelve a lo viejo
    assert _puntos(_resuelto(b)) == esperado


def test_h3_los_parametros_quedan_con_los_valores_nuevos():
    b, reg = _patron_rect(True, {"distancia1": "20", "distancia2": "30 mm", "angulo1": "0", "angulo2": "(0) + 90 deg"})
    b.transformar(list(b.curvas), angulo=90, centro=(0, 0))
    b.escalar(list(b.curvas), (0, 0), 2)
    p = reg["params"]
    assert (p["distancia1"], p["distancia2"]) == (40, 60)
    assert p["dir1"] == pytest.approx((0, 1), abs=1e-6) and p["dir2"] == pytest.approx((-1, 0), abs=1e-6)
    assert p["expresiones"] == {"distancia1": "40", "distancia2": "60", "angulo1": "90", "angulo2": "180"}


def test_h3_expresion_con_parametro_conserva_el_vinculo():
    """Como `escalar` con las cotas: el parámetro sigue mandando, envuelto en la cuenta."""
    valores = {"sep": 20.0, "giro": 0.0}
    b, reg = _patron_rect(expresiones={"distancia1": "sep", "angulo1": "giro"})
    b.escalar(list(b.curvas), (0, 0), 2)
    b.transformar(list(b.curvas), angulo=90, centro=(0, 0))
    assert reg["params"]["expresiones"] == {"distancia1": "(sep) * 2", "angulo1": "(giro) + 90 deg"}
    assert not b.avisos_patron
    tabla = lambda texto, tipo: evaluar(texto, tipo, valores)  # noqa: E731
    antes = _puntos(_resuelto(b))
    b.evaluar_patrones(tabla)
    assert _puntos(_resuelto(b)) == antes
    valores.update(sep=25.0, giro=90.0)             # el parámetro sigue mandando: 50 mm y hacia -x
    b.evaluar_patrones(tabla)
    assert _puntos(_resuelto(b)) == [(-110.0, 20.0), (-60.0, 20.0), (-10.0, 20.0)]


@pytest.mark.parametrize("con_linea", [True, False])
def test_h3_direccion_tomada_de_una_linea(con_linea):
    b = Boceto()
    linea = b.agregar_linea((0, -10), (5, -10))
    c = b.agregar_circulo((10, 5), 2)
    b.patron_rectangular([c], 3, 20, modo="espaciado", linea1=linea)
    reg = b.patrones[0]
    antes = _puntos(_resuelto(b))
    ids = [i for i in b.curvas if con_linea or i != linea]
    b.transformar(ids, angulo=90, centro=(0, 0))
    esperado = _movido(lambda q: (-q[1], q[0]), antes)
    assert _puntos(_resuelto(b)) == esperado
    assert reg["params"]["linea1"] == (linea if con_linea else None)     # quieta la línea, deja de mandar y se avisa
    assert bool(b.avisos_patron) == (not con_linea)
    b.editar_patron(reg["id"])
    assert _puntos(_resuelto(b)) == esperado


def test_h3_mover_sin_la_linea_no_suelta_la_direccion():
    b = Boceto()
    linea = b.agregar_linea((0, -10), (5, -10))
    c = b.agregar_circulo((10, 5), 2)
    b.patron_rectangular([c], 3, 20, modo="espaciado", linea1=linea)
    b.transformar([i for i in b.curvas if i != linea], dx=100)
    assert b.patrones[0]["params"]["linea1"] == linea and not b.avisos_patron


def _patron_circ(centro):
    """Tres círculos de radio 2 a 10 mm de `centro` (id de punto o coordenadas)."""
    b = Boceto()
    if centro == "punto":
        centro = b.agregar_punto(0, 0)
    c = b.agregar_circulo((10, 0), 2)
    b.patron_circular([c], centro, 3, 180)
    return b, b.patrones[0]


@pytest.mark.parametrize("centro", [(0.0, 0.0), "punto"], ids=["coordenadas", "punto_libre"])
@pytest.mark.parametrize("accion, f", [GIRAR, ESCALAR2, MOVER, ESPEJAR], ids=["girar", "escalar", "mover", "espejar"])
def test_h3_patron_circular_completo_mueve_su_centro(centro, accion, f):
    b, reg = _patron_circ(centro)
    antes = _puntos(_resuelto(b))
    accion(b, list(b.curvas))
    esperado = _movido(f, antes)
    assert _puntos(_resuelto(b)) == esperado
    c = reg["params"]["centro"]
    assert (b.coords(c) if isinstance(c, int) else c) == pytest.approx(f((0.0, 0.0)), abs=1e-6)
    assert not b.avisos_patron
    b.editar_patron(reg["id"])
    assert _puntos(_resuelto(b)) == esperado


def test_h3_centro_de_otra_figura_se_suelta_y_avisa():
    """Agujeros repetidos sobre el centro de un disco: moverlos solos no arrastra el disco."""
    b = Boceto()
    disco = b.agregar_circulo((0, 0), 30)
    centro = b.curvas[disco].centro
    c = b.agregar_circulo((10, 0), 2)
    b.patron_circular([c], centro, 3, 180)
    b.transformar([i for i in b.curvas if i != disco], dx=100)
    assert b.coords(centro) == (0, 0)
    assert _puntos(_resuelto(b)) == [(0.0, 0.0), (90.0, 0.0), (100.0, 10.0), (110.0, 0.0)]
    assert b.patrones[0]["params"]["centro"] == pytest.approx((100, 0), abs=1e-6) and len(b.avisos_patron) == 1


@pytest.mark.parametrize("los_dos", [False, True])
def test_h3_dos_patrones_con_el_mismo_centro(los_dos):
    """Mover uno solo no arrastra el centro del otro; moviendo los dos, los dos lo siguen."""
    b, reg = _patron_circ("punto")
    centro = reg["params"]["centro"]
    otro = b.agregar_circulo((20, 0), 3)
    b.patron_circular([otro], centro, 3, 180)
    antes = _puntos(_resuelto(b))
    primero = [i for i in [*reg["ids"], *(e for l in reg["copias"].values() for e in l)] if i in b.curvas]
    ids = list(b.curvas) if los_dos else primero
    b.transformar(ids, dx=100)
    movidos = {b.curvas[i].centro for i in ids}
    esperado = sorted((x + 100, y) if los_dos else (x, y) for x, y in antes)
    if los_dos:
        assert b.coords(centro) == (100, 0) and reg["params"]["centro"] == centro and not b.avisos_patron
        assert _puntos(_resuelto(b)) == esperado
    else:
        quietos = sorted((round(x, 4), round(y, 4)) for x, y in
                         (b.coords(c.centro) for c in _resuelto(b).curvas.values() if c.centro not in movidos))
        assert b.coords(centro) == (0, 0) and len(b.avisos_patron) == 1
        assert quietos == [(-20.0, 0.0), (0.0, 20.0), (20.0, 0.0)]


@pytest.mark.parametrize("que", ["original", "copias", "una_copia"])
def test_h3_una_parte_del_patron_se_comporta_como_antes(que):
    b, reg = _patron_rect()
    _resuelto(b)
    original, *copias = list(b.curvas)
    params = copy.deepcopy(reg["params"])
    b.transformar({"original": [original], "copias": copias, "una_copia": [original, copias[0]]}[que], angulo=90,
                  centro=(10, 5))
    assert reg["params"] == params and not b.avisos_patron
    x, y = b.coords(b.curvas[original].centro)
    assert _puntos(_resuelto(b)) == [(x, y), (x + 20, y), (x + 40, y)]     # las copias siguen al original


def test_h3_por_api_un_solo_paso_de_deshacer():
    s = api.Sesion()

    def ok(nombre, **args):
        r = api.llamar(s, nombre, args)
        assert r["ok"], r.get("mensaje")
        return r["result"]

    ok("create_sketch", plane="XY", name="S")
    c = ok("draw_circle", sketch="S", center_x=10, center_y=5, radius=2)["entities"][0]["id"]
    pid = ok("sketch_rectangular_pattern", sketch="S", entities=[c], count1=3, distance1=20,
             spacing="spacing")["pattern"]

    def centros():
        return sorted((round(e["center"][0], 3), round(e["center"][1], 3))
                      for e in ok("get_sketch", sketch="S")["entities"] if e["type"] == "circle")

    antes = centros()
    ok("transform_sketch", sketch="S", angle=90, center_x=0, center_y=0)
    assert centros() == sorted((-y, x) for x, y in antes)
    (patron,) = ok("get_sketch", sketch="S")["patterns"]
    assert patron["parameters"]["angle"] == 90
    ok("edit_sketch_pattern", sketch="S", pattern=pid, count1=4)
    assert centros() == [(-5.0, 10.0), (-5.0, 30.0), (-5.0, 50.0), (-5.0, 70.0)]
    ok("undo")
    ok("undo")
    assert centros() == antes


def test_h3_en_la_ventana_con_el_panel_y_un_ctrl_z(ventana):
    v = ventana
    b, _reg = _patron_rect()
    v._iniciar_boceto(b, PLANO, {"op": None, "plano": "XY", "marco": None})
    lz = v.modo_boceto.lienzo
    lz.resolver()
    antes, foto = _puntos(lz.b), lz.b.a_dict()
    lz.seleccion = list(lz.b.curvas)
    lz.set_herramienta("mover")
    lz.transformar.base = (0.0, 0.0)
    lz.transformar.textos["angulo"] = "90"
    assert lz.transformar.aceptar() is True
    assert _puntos(lz.b) == _movido(lambda q: (-q[1], q[0]), antes)
    lz.deshacer()
    assert lz.b.a_dict() == foto


# ------------------------------------------------------------ H7: editar un patrón no borra lo propio
def _con_linea_propia(cantidad=2):
    """Línea (0,0)-(10,0) repetida cada 25 hacia arriba y otra línea propia que sale de la punta de la última copia."""
    b = Boceto()
    base = b.agregar_linea((0, 0), (10, 0))
    b.patron_rectangular([base], cantidad, 25, dir1=(0.0, 1.0), modo="espaciado")
    reg = b.patrones[0]
    copia = next(i for i in reg["copias"][str(cantidad - 2)] if i in b.curvas)
    punta = b.curvas[copia].p2
    otra = b.agregar_linea((10, 25.0 * (cantidad - 1)), (30, 25.0 * (cantidad - 1) + 10))
    b._fusionar_punto(punta, b.curvas[otra].p1)
    return b, reg, copia, otra


def test_h7_la_linea_propia_sigue_unida_a_la_copia():
    b, reg, copia, otra = _con_linea_propia()
    assert b.editar_patron(reg["id"], distancia1=35) == [] and not b.avisos_patron
    assert b.curvas[otra].p1 == b.curvas[copia].p2                 # la copia conserva sus ids y la línea, su unión
    assert b.coords(b.curvas[otra].p1) == (10, 35) and b.coords(b.curvas[otra].p2) == (30, 35)
    _resuelto(b)
    assert b.coords(b.curvas[otra].p1) == pytest.approx((10, 35))


def test_h7_copia_que_desaparece_deja_la_punta_donde_estaba_y_avisa():
    b, reg, copia, otra = _con_linea_propia(3)
    punta = b.curvas[otra].p1
    largo = b.agregar_cota("distancia", [copia], "10")
    b.editar_patron(reg["id"], cantidad1=2)
    assert copia not in b.curvas and b.curvas[otra].p1 == punta and b.coords(punta) == (10, 50)
    assert len(b.avisos_patron) == 1
    assert largo not in b.cotas                                     # su línea ya no está…
    b2, reg2, copia2, _otra = _con_linea_propia(3)
    b2.agregar_cota("distancia", [copia2], "10")
    (perdida,) = b2.editar_patron(reg2["id"], cantidad1=2)          # …y se dice
    assert perdida.startswith("cota ")
    _resuelto(b2)


def test_h7_texto_sobre_una_copia_que_desaparece_queda_recto_y_se_dice():
    b, reg, copia, _otra = _con_linea_propia(3)
    texto = b.agregar_texto((0, 50), "A", altura=3)
    b.curvas[texto].camino = copia
    assert b.editar_patron(reg["id"], cantidad1=2) == [f"camino del texto {texto}"]
    assert b.curvas[texto].camino is None


def test_h7_original_borrado_antes_de_editar_no_se_lleva_la_linea_propia():
    b = Boceto()
    a = b.agregar_linea((0, 0), (10, 0))
    c = b.agregar_circulo((5, 5), 1)
    b.patron_rectangular([a, c], 2, 25, dir1=(0.0, 1.0), modo="espaciado")
    reg = b.patrones[0]
    copia = next(i for i in reg["copias"]["0"] if i in b.curvas and i != c and not isinstance(b.curvas[i], Circulo))
    otra = b.agregar_linea((10, 25), (30, 35))
    b._fusionar_punto(b.curvas[copia].p2, b.curvas[otra].p1)
    b.eliminar(a)
    b.editar_patron(reg["id"], distancia1=35)
    assert b.coords(b.curvas[otra].p1) == (10, 25) and len(b.avisos_patron) == 1
    _resuelto(b)


def test_h7_circulos_concentricos_conservan_cada_uno_su_id():
    b = Boceto()
    chico = b.agregar_circulo((0, 0), 1)
    grande = b.agregar_circulo((20, 0), 3)
    b._fusionar_punto(b.curvas[chico].centro, b.curvas[grande].centro)
    b.patron_rectangular([chico, grande], 3, 20, dir1=(0.0, 1.0), modo="espaciado")
    reg = b.patrones[0]
    radios = {i: b.curvas[i].radio for lista in reg["copias"].values() for i in lista if i in b.curvas}
    b.editar_patron(reg["id"], distancia1=35)
    assert {i: b.curvas[i].radio for lista in b.patrones[0]["copias"].values() for i in lista if i in b.curvas} == radios


def test_h7_restriccion_y_cota_sobre_una_copia_que_sigue_quedan_iguales():
    b, reg, copia, otra = _con_linea_propia()
    cota = b.agregar_cota("distancia", [b.curvas[copia].p1, b.curvas[otra].p2], "31.6227766")
    antes = copy.deepcopy(b.cotas[cota].entidades)
    assert b.editar_patron(reg["id"], distancia1=35) == []
    assert b.cotas[cota].entidades == antes and b.curvas[copia].p1 in antes


@pytest.mark.parametrize("cortar", ["partir", "recortar"])
def test_h7_los_pedazos_de_una_copia_cortada_se_rehacen_y_la_linea_propia_queda(cortar):
    b, reg, copia, otra = _con_linea_propia()
    for x in (3, 7):                        # dos líneas que cruzan la copia
        b.agregar_linea((x, 20), (x, 30))
    getattr(b, cortar)(copia, (5, 25))
    b.editar_patron(reg["id"], distancia1=35)
    horizontales = [i for i, c in b.curvas.items() if i != otra and isinstance(c, Linea)
                    and b.coords(c.p1)[1] == b.coords(c.p2)[1] == 35]
    assert horizontales == [copia] and _largo(b, copia) == 10 and otra in b.curvas
    assert b.curvas[otra].p1 == b.curvas[copia].p2
    _resuelto(b)


def test_h7_esquina_empalmada_en_una_copia_la_sigue_sin_perder_restricciones():
    b = Boceto()
    h, v = b.agregar_linea((0, 0), (10, 0)), b.agregar_linea((10, 0), (10, 10))
    b._fusionar_punto(b.curvas[h].p2, b.curvas[v].p1)
    b.patron_rectangular([h, v], 2, 25, dir1=(0.0, 1.0), modo="espaciado")
    reg = b.patrones[0]
    copia_h, copia_v = (i for i in reg["copias"]["0"] if i in b.curvas)
    antes_curvas = set(b.curvas)
    b.empalme(copia_h, copia_v, 2, (5, 25), (10, 30))
    (arco,) = set(b.curvas) - antes_curvas
    antes = len(b.restricciones)
    _resuelto(b)
    assert b.editar_patron(reg["id"], distancia1=35) == [] and b.avisos_patron == []    # B-1666: el arco viaja con la copia
    assert {copia_h, copia_v, arco} <= set(b.curvas) and len(b.restricciones) == antes
    for c in (copia_h, copia_v):
        assert set(b.curvas[c].extremos()) & set(b.curvas[arco].extremos())
    _resuelto(b)


def test_h7_texto_sobre_una_copia_sigue_sobre_ella():
    b, reg, copia, _otra = _con_linea_propia()
    texto = b.agregar_texto((0, 25), "A", altura=3)
    b.curvas[texto].camino = copia
    b.editar_patron(reg["id"], distancia1=35)
    assert b.curvas[texto].camino == copia


def test_h7_otra_copia_del_patron_usada_como_centro_conserva_su_id():
    """Un patrón circular centrado en una punta de una copia del primero: editar el primero no lo deja sin centro."""
    b, reg, copia, _otra = _con_linea_propia()
    c = b.agregar_circulo((20, 25), 1)
    centro = b.curvas[copia].p1
    b.patron_circular([c], centro, 3, 180)
    b.editar_patron(reg["id"], distancia1=35)
    assert centro in b.puntos and b.coords(centro) == (0, 35)
    _resuelto(b)


def test_h7_por_api_nada_propio_aparece_borrado():
    s = api.Sesion()

    def ok(nombre, **args):
        r = api.llamar(s, nombre, args)
        assert r["ok"], r.get("mensaje")
        return r

    def lineas():
        return {e["id"]: (tuple(e["start"]), tuple(e["end"]))
                for e in ok("get_sketch", sketch="S")["result"]["entities"] if e["type"] == "line"}

    ok("create_sketch", plane="XY", name="S")
    base = ok("draw_line", sketch="S", start_x=0, start_y=0, end_x=10, end_y=0)["result"]["entities"][0]["id"]
    pid = ok("sketch_rectangular_pattern", sketch="S", entities=[base], count1=3, distance1=25, angle=90,
             spacing="spacing")["result"]["pattern"]
    propia = ok("draw_line", sketch="S", start_x=10, start_y=50, end_x=30, end_y=60)["result"]["entities"][0]["id"]
    assert len(lineas()) == 4
    r = ok("edit_sketch_pattern", sketch="S", pattern=pid, distance1=35)
    assert r["result"]["lost_references"] == [] and lineas()[propia] == ((10.0, 70.0), (30.0, 60.0))
    r = ok("edit_sketch_pattern", sketch="S", pattern=pid, count1=2)
    assert lineas()[propia][0] == (10.0, 70.0)              # la punta queda donde estaba
    assert any("Se soltaron" in a for a in r["avisos"])


def test_h7_en_la_ventana_con_el_panel(ventana):
    v = ventana
    b, reg, copia, otra = _con_linea_propia()
    v._iniciar_boceto(b, PLANO, {"op": None, "plano": "XY", "marco": None})
    lz = v.modo_boceto.lienzo
    lz.resolver()
    foto = lz.b.a_dict()
    lz.editar_patron(reg["id"])
    lz.patron.textos["distancia1"] = "35"
    assert lz.patron.aceptar() is True
    assert lz.b.coords(lz.b.curvas[otra].p1) == pytest.approx((10, 35))
    lz.deshacer()
    assert lz.b.a_dict() == foto


# ------------------------------------------------------------ H5: recortar y partir una spline cerrada
_ROMBO = [(10, 0), (0, 10), (-10, 0), (0, -10)]


def _cerrada(modo, *lineas):
    """Spline cerrada (la de control repite el primer punto) con las líneas que la cruzan. (boceto, id, primitiva)."""
    b = Boceto()
    s = b.agregar_spline(_ROMBO if modo == "ajuste" else _ROMBO + [_ROMBO[0]], modo, cerrada=modo == "ajuste")
    for a, z in lineas:
        b.agregar_linea(a, z)
    return b, s, b.primitivas(s)[0]


def _en(prim, f):
    from omnicad.restricciones.boceto_geometria import dominio, evaluar_primitiva
    t0, t1, _ = dominio(prim)
    return evaluar_primitiva(prim, t0 + f * (t1 - t0))[0]


def _desvio(puntos, primitivas):
    """La mayor distancia de `puntos` al conjunto de `primitivas`."""
    from omnicad.restricciones.boceto_geometria import mas_cercano
    return max(min(mas_cercano(q, x)[1] for q in primitivas) for x in puntos)


def _piezas(b):
    return [b.primitivas(k.id)[0] for k in b.curvas.values() if k.tipo == "spline"]


@pytest.mark.parametrize("modo", ["ajuste", "control"])
@pytest.mark.parametrize("lineas", [[((-20, 3), (20, 3))], [((-20, 0), (20, 0))], [((-20, 3), (20, 3)), ((-20, -3), (20, -3))]],
                         ids=["dos cortes", "corte en la costura", "cuatro cortes"])
@pytest.mark.parametrize("donde", [0.0, 0.0005, 0.2, 0.5, 0.9995])
def test_h5_cortar_una_spline_cerrada_une_por_la_costura(modo, lineas, donde):
    for op, cuantas in (("recortar", 1), ("partir", 2)):
        b, s, original = _cerrada(modo, *lineas)
        clic = _en(original, donde)
        getattr(b, op)(s, clic)
        piezas = _piezas(b)
        assert len(piezas) == cuantas, op
        muestras = [_en(q, k / 60) for q in piezas for k in range(61)]
        assert _desvio(muestras, [original]) < 1e-9                       # lo que queda es la curva de antes
        if op == "partir":
            assert _desvio([_en(original, k / 120) for k in range(121)], piezas) < 1e-6      # y no falta nada
        else:
            assert _desvio([_en(original, k / 120) for k in range(121)], piezas) > 0.5     # se fue un tramo
        assert resolver(b, {}).estado == "ok"
        assert _desvio([_en(b.primitivas(k.id)[0], 0.5) for k in b.curvas.values() if k.tipo == "spline"], [original]) < 1e-6


@pytest.mark.parametrize("modo", ["ajuste", "control"])
def test_h5_con_un_solo_cruce_recortar_la_quita_y_partir_avisa(modo):
    b, s, original = _cerrada(modo)
    b.agregar_linea(_en(original, 0.3), (30, 30))
    foto = b.a_dict()
    with pytest.raises(ErrorBoceto, match="hacen falta dos cortes"):
        b.partir(s, _en(original, 0.6))
    assert b.a_dict() == foto
    b.recortar(s, _en(original, 0.6))
    assert s not in b.curvas


@pytest.mark.parametrize("modo", ["ajuste", "control"])
@pytest.mark.parametrize("herramienta", ["recortar", "partir"])
def test_h5_en_la_ventana_con_un_ctrl_z(ventana, modo, herramienta):
    b, s, original = _cerrada(modo, ((-20, 3), (20, 3)))
    ventana._iniciar_boceto(b, PLANO, {"op": None, "plano": "XY", "marco": None})
    lz = ventana.modo_boceto.lienzo
    lz.resolver()
    foto = lz.b.a_dict()
    lz.set_herramienta(herramienta)
    lz.agregar_pick(s, _en(original, 0.9995))
    assert len(_piezas(lz.b)) == (1 if herramienta == "recortar" else 2) and lz.resultado.ok
    lz.deshacer()
    assert lz.b.a_dict() == foto


@pytest.mark.parametrize("modo", ["ajuste", "control"])
@pytest.mark.parametrize("herramienta", ["trim_sketch_curve", "split_sketch_curve"])
def test_h5_por_api_un_solo_paso_de_deshacer(modo, herramienta):
    s = api.Sesion()

    def ok(nombre, **args):
        r = api.llamar(s, nombre, args)
        assert r["ok"], r.get("mensaje")
        return r["result"]

    ok("create_sketch", plane="XY", name="S")
    puntos = [list(q) for q in _ROMBO + ([] if modo == "ajuste" else [_ROMBO[0]])]
    cid = ok("draw_spline", sketch="S", points=puntos, spline_type="fit_points" if modo == "ajuste" else "control_points",
             degree=3, closed=modo == "ajuste")["entities"][0]["id"]
    ok("draw_line", sketch="S", start_x=-20, start_y=3, end_x=20, end_y=3)
    original = _cerrada(modo)[2]
    clic = _en(original, 0.9995)                  # apenas antes de la costura: el punto sigue siendo «sobre la curva»
    args = {"entity": cid, "x": clic[0], "y": clic[1]} if herramienta == "trim_sketch_curve" else {"curve": cid, "point": list(clic)}
    antes = ok("get_sketch", sketch="S")["entities"]
    ok(herramienta, sketch="S", **args)
    splines = [e for e in ok("get_sketch", sketch="S")["entities"] if e["type"] == "spline"]
    assert len(splines) == (1 if herramienta == "trim_sketch_curve" else 2)
    ok("undo")
    assert ok("get_sketch", sketch="S")["entities"] == antes


def test_h5_un_error_inesperado_deja_el_boceto_como_estaba(ventana, monkeypatch):
    b, s, original = _cerrada("ajuste", ((-20, 3), (20, 3)))
    ventana._iniciar_boceto(b, PLANO, {"op": None, "plano": "XY", "marco": None})
    lz = ventana.modo_boceto.lienzo
    lz.resolver()
    foto, pasos = lz.b.a_dict(), len(lz.historial)
    registrados, dichos = [], []
    monkeypatch.setattr(sys, "excepthook", lambda _t, valor, _tr: registrados.append(valor))
    lz.mensaje.connect(dichos.append)

    def a_medias(cid, _punto):
        del lz.b.curvas[cid]
        raise KeyError(None)

    monkeypatch.setattr(lz.b, "recortar", a_medias)
    lz.set_herramienta("recortar")
    try:
        lz.agregar_pick(s, _en(original, 0.2))
    finally:
        lz.mensaje.disconnect(dichos.append)
        del lz.b.__dict__["recortar"]
    assert lz.b.a_dict() == foto and len(lz.historial) == pasos
    assert [type(e) for e in registrados] == [KeyError]
    assert any("Error inesperado" in m for m in dichos)


# ------------------------------------------------------------ H17: al cortar, lo apoyado en la curva pasa a su pedazo
def _abierta():
    """Spline de tres puntos y su primitiva."""
    b = Boceto()
    s = b.agregar_spline([(0, 0), (30, 20), (60, 0)])
    return b, s, b.primitivas(s)[0]


def _sobre(b, punto):
    """Curvas en las que `punto` tiene una coincidencia."""
    return [r.entidades[1] for r in b.restricciones.values() if r.tipo == "coincidente" and r.entidades[0] == punto]


def _quieto_en(b, punto, donde):
    """El solver no mueve `punto` de `donde` y la curva en la que se apoya pasa por ahí."""
    r = resolver(b, {})
    assert r.estado == "ok" and b.coords(punto) == pytest.approx(donde, abs=1e-6)
    for cid in _sobre(b, punto):
        assert _desvio([donde], [b.primitivas(cid)[0]]) < 1e-6


@pytest.mark.parametrize("donde", [0.1, 0.8], ids=["primer pedazo", "segundo pedazo"])
def test_h17_partir_una_spline_deja_el_punto_donde_estaba(donde):
    b, s, original = _abierta()
    q = _en(original, donde)
    p = b.agregar_punto(*q)
    b.agregar_restriccion("coincidente", [p, s])
    b.agregar_linea((30, -10), (30, 40))
    b.partir(s, _en(original, 0.2))
    assert len(_sobre(b, p)) == 1
    _quieto_en(b, p, q)


@pytest.mark.parametrize("donde, queda", [(0.1, True), (0.5, False), (0.9, True)])
def test_h17_recortar_el_medio_reparte_los_puntos_y_suelta_el_del_tramo_quitado(donde, queda):
    b, s, original = _abierta()
    q = _en(original, donde)
    p = b.agregar_punto(*q)
    b.agregar_restriccion("coincidente", [p, s])
    b.agregar_linea((15, -10), (15, 40))
    b.agregar_linea((45, -10), (45, 40))
    b.recortar(s, _en(original, 0.5))
    assert len(_sobre(b, p)) == queda
    _quieto_en(b, p, q)
    assert _desvio([_en(x, k / 40) for x in _piezas(b) for k in range(41)], [original]) < 1e-6


@pytest.mark.parametrize("herramienta", ["partir", "recortar"])
def test_h17_una_linea_unida_a_un_punto_de_ajuste_sigue_unida_una_sola_vez(herramienta):
    b = Boceto()
    s = b.agregar_spline([(0, 0), (15, 10), (30, 20), (45, 10), (60, 0)])
    ajuste = b.curvas[s].pts[3]
    b.agregar_linea(ajuste, (50, 40))
    b.agregar_linea((30, -10), (30, 40))
    original = b.primitivas(s)[0]
    getattr(b, herramienta)(s, _en(original, 0.1))
    assert len(_sobre(b, ajuste)) == 1
    _quieto_en(b, ajuste, (45, 10))


@pytest.mark.parametrize("donde", [0.1, 0.9])
def test_h17_la_cota_punto_spline_mide_al_pedazo_de_al_lado(donde):
    b, s, original = _abierta()
    x, y = _en(original, donde)
    p = b.agregar_punto(x, y + 8)
    cota = b.agregar_cota("distancia", [p, s], "d")
    largo = b.medir(b.cotas[cota])
    b.agregar_linea((30, -10), (30, 40))
    b.partir(s, _en(original, 0.2))
    assert b.medir(b.cotas[cota]) == pytest.approx(largo)
    assert resolver(b, {cota: largo}).estado == "ok" and b.coords(p) == pytest.approx((x, y + 8), abs=1e-6)


def test_h17_en_un_arco_la_coincidencia_pasa_al_tramo_que_tiene_el_punto():
    b = Boceto()
    arco = b.agregar_arco_centro((0, 0), (10, 0), (-10, 0))
    p = b.agregar_punto(-6, 8)
    b.agregar_restriccion("coincidente", [p, arco])
    b.agregar_linea((0, -20), (0, 20))
    b.partir(arco, (6, 8))
    (cid,) = _sobre(b, p)
    assert cid != arco
    _quieto_en(b, p, (-6, 8))


def test_h17_en_la_ventana_con_un_ctrl_z(ventana):
    b, s, original = _abierta()
    q = _en(original, 0.8)
    p = b.agregar_punto(*q)
    b.agregar_restriccion("coincidente", [p, s])
    b.agregar_linea((30, -10), (30, 40))
    ventana._iniciar_boceto(b, PLANO, {"op": None, "plano": "XY", "marco": None})
    lz = ventana.modo_boceto.lienzo
    lz.resolver()
    foto = lz.b.a_dict()
    lz.set_herramienta("partir")
    lz.agregar_pick(s, _en(original, 0.2))
    assert lz.b.coords(p) == pytest.approx(q, abs=1e-6) and _sobre(lz.b, p) != [s]
    lz.deshacer()
    ahora = lz.b.a_dict()                     # deshacer vuelve a resolver: las coordenadas, con su ruido de 1e-12
    assert all(ahora[k] == foto[k] for k in ("curvas", "restricciones", "cotas"))
    assert [(d["x"], d["y"]) for d in ahora["puntos"]] == [pytest.approx((d["x"], d["y"]), abs=1e-6)
                                                       for d in foto["puntos"]]


@pytest.mark.parametrize("herramienta", ["split_sketch_curve", "trim_sketch_curve"])
def test_h17_por_api_informa_lo_que_quita(herramienta):
    s = api.Sesion()

    def ok(nombre, **args):
        r = api.llamar(s, nombre, args)
        assert r["ok"], r.get("mensaje")
        return r["result"]

    original = _abierta()[2]
    q = _en(original, 0.1)                    # sobre el primer tramo, el que Recortar quita
    ok("create_sketch", plane="XY", name="S")
    cid = ok("draw_spline", sketch="S", points=[[0, 0], [30, 20], [60, 0]])["entities"][0]["id"]
    punto = ok("draw_point", sketch="S", x=q[0], y=q[1])["points"][0]
    union = ok("add_constraint", sketch="S", type="coincident", entities=[punto, cid])["constraint"]["id"]
    ok("draw_line", sketch="S", start_x=30, start_y=-10, end_x=30, end_y=40)
    clic = _en(original, 0.2)
    if herramienta == "split_sketch_curve":
        assert "constraints_deleted" not in ok(herramienta, sketch="S", curve=cid, point=list(clic))
    else:
        assert union in ok(herramienta, sketch="S", entity=cid, x=clic[0], y=clic[1])["constraints_deleted"]
    (ahora,) = [(e["x"], e["y"]) for e in ok("get_sketch", sketch="S")["points"] if e["id"] == punto]
    assert ahora == pytest.approx(q, abs=1e-3)          # get_sketch redondea a 4 decimales


# ------------------------------------------------------------ H18: cortar una curva simétrica quita la Simetría
def _simetricas(x_corte=20):
    """Dos líneas de 35 mm simétricas respecto del eje Y y una que cruza la de la derecha en `x_corte`."""
    b = Boceto()
    eje = b.agregar_linea((0, -50), (0, 50), True)
    derecha = b.agregar_linea((5, 10), (40, 10))
    izquierda = b.agregar_linea((-5, 10), (-40, 10))
    simetria = b.agregar_restriccion("simetrica", [derecha, izquierda, eje])
    b.agregar_linea((x_corte, 0), (x_corte, 20))
    return b, derecha, izquierda, simetria


@pytest.mark.parametrize("operacion, x_corte, largos", [("recortar", 20, (15, 35)), ("partir", 20, (15, 35)),
                                                        ("alargar", 55, (50, 35))])
def test_h18_cortar_o_alargar_quita_la_simetria_y_deja_la_otra_como_estaba(operacion, x_corte, largos):
    b, derecha, izquierda, simetria = _simetricas(x_corte)
    getattr(b, operacion)(derecha, (35, 10))
    assert simetria not in b.restricciones
    assert resolver(b, {}).estado == "ok"
    assert (_largo(b, derecha), _largo(b, izquierda)) == pytest.approx(largos, abs=1e-6)


def test_h18_entre_arcos_tambien_se_quita_y_entre_circulos_sigue():
    b = Boceto()
    eje = b.agregar_linea((0, -50), (0, 50), True)
    a = b.agregar_arco_centro((20, 0), (30, 0), (10, 0))
    c = b.agregar_arco_centro((-20, 0), (-10, 0), (-30, 0))
    simetria = b.agregar_restriccion("simetrica", [a, c, eje])
    b.agregar_linea((20, -20), (20, 20))
    b.recortar(a, (13, 7))
    puntas = [b.coords(p) for p in b.curvas[a].extremos()]
    assert simetria not in b.restricciones and resolver(b, {}).estado == "ok"
    assert [b.coords(p) for p in b.curvas[a].extremos()] == [pytest.approx(q, abs=1e-6) for q in puntas]

    b = Boceto()
    eje = b.agregar_linea((0, -50), (0, 50), True)
    a, c = b.agregar_circulo((20, 0), 10), b.agregar_circulo((-20, 0), 10)
    simetria = b.agregar_restriccion("simetrica", [a, c, eje])
    b.agregar_linea((0, 3), (40, 3))
    b.recortar(a, (20, 10))
    assert b.tipo_de(a) == "arco" and simetria in b.restricciones and resolver(b, {}).estado == "ok"


def test_h18_en_la_ventana_con_aviso_y_un_ctrl_z(ventana):
    b, derecha, izquierda, simetria = _simetricas()
    ventana._iniciar_boceto(b, PLANO, {"op": None, "plano": "XY", "marco": None})
    lz = ventana.modo_boceto.lienzo
    lz.resolver()
    antes, avisos = (_largo(lz.b, derecha), _largo(lz.b, izquierda)), []
    lz.set_herramienta("recortar")
    lz.aviso.connect(avisos.append)
    try:
        lz.agregar_pick(derecha, (35, 10))
    finally:
        lz.aviso.disconnect(avisos.append)
    assert (_largo(lz.b, derecha), _largo(lz.b, izquierda)) == pytest.approx((15, 35), abs=1e-6)
    assert simetria not in lz.b.restricciones and any("eliminado" in m for m in avisos)
    lz.deshacer()
    assert simetria in lz.b.restricciones
    assert (_largo(lz.b, derecha), _largo(lz.b, izquierda)) == pytest.approx(antes)


@pytest.mark.parametrize("herramienta", ["trim_sketch_curve", "split_sketch_curve", "extend_sketch_curve"])
def test_h18_por_api_dice_que_quito_la_simetria(herramienta):
    s = api.Sesion()

    def ok(nombre, **args):
        r = api.llamar(s, nombre, args)
        assert r["ok"], r.get("mensaje")
        return r["result"]

    def linea(x0, x1, y=10, y1=10, **extra):
        return ok("draw_line", sketch="S", start_x=x0, start_y=y, end_x=x1, end_y=y1, **extra)["entities"][0]["id"]

    def largos():
        entidades = {e["id"]: e for e in ok("get_sketch", sketch="S")["entities"]}
        return [abs(entidades[i]["end"][0] - entidades[i]["start"][0]) for i in (derecha, izquierda)]

    ok("create_sketch", plane="XY", name="S")
    eje = linea(0, 0, -50, 50, construction=True)
    derecha, izquierda = linea(5, 40), linea(-5, -40)
    simetria = ok("add_constraint", sketch="S", type="symmetry", entities=[derecha, izquierda, eje])["constraint"]["id"]
    linea(20, 20, 0, 20) if herramienta != "extend_sketch_curve" else linea(55, 55, 0, 20)
    args = {"trim_sketch_curve": {"entity": derecha, "x": 35, "y": 10}, "split_sketch_curve": {"curve": derecha, "point": [35, 10]},
            "extend_sketch_curve": {"curve": derecha, "point": [35, 10]}}[herramienta]
    assert simetria in ok(herramienta, sketch="S", **args)["constraints_deleted"]
    assert largos() == pytest.approx([50 if herramienta == "extend_sketch_curve" else 15, 35])
    ok("undo")
    assert largos() == pytest.approx([35, 35])


@pytest.mark.parametrize("modo", ["ajuste", "control"])
@pytest.mark.parametrize("donde", [0.02, 0.98], ids=["tras la costura", "antes de la costura"])
def test_h5_la_vista_previa_resalta_justo_lo_que_se_va_a_quitar(ventana, modo, donde):
    b, s, original = _cerrada(modo, ((-20, 3), (20, 3)) if donde > 0.5 else ((-20, -3), (20, -3)))
    ventana._iniciar_boceto(b, PLANO, {"op": None, "plano": "XY", "marco": None})
    lz = ventana.modo_boceto.lienzo
    lz.resolver()
    lz.set_herramienta("recortar")
    clic = _en(original, donde)
    previa = lz._tramo_a_recortar(lz.a_px(*clic))
    lz.agregar_pick(s, clic)
    (queda,) = _piezas(lz.b)
    puntas = [_en(queda, 0.0), _en(queda, 1.0)]
    assert _desvio(previa, [original]) < 1e-9                                       # sobre la curva, sin extrapolar
    assert sorted(previa[::len(previa) - 1]) == [pytest.approx(q, abs=1e-6) for q in sorted(puntas)]     # de corte a corte
    assert all(_desvio([q], [queda]) > 1e-6 for q in previa[1:-1])                  # y nada de lo que queda


@pytest.mark.parametrize("herramienta", ["recortar", "partir"])
def test_h5_cortar_una_spline_cerrada_con_desfase_no_deforma_la_copia(herramienta):
    b, s, original = _cerrada("ajuste", ((-30, 3), (30, 3)))
    copia = b.desfase(s, 2)[0]
    cota = max(b.cotas)
    desfasada = b.primitivas(copia)[0]
    getattr(b, herramienta)(s, _en(original, 0.1))
    assert cota not in b.cotas and not any(r.tipo == "desfase" for r in b.restricciones.values())
    assert resolver(b, {cota: 2}).estado == "ok"
    assert _desvio([_en(b.primitivas(copia)[0], k / 40) for k in range(41)], [desfasada]) < 1e-6


def test_h17_en_una_elipse_el_punto_propio_se_muda_y_el_de_sus_ejes_no():
    b = Boceto()
    elipse = b.agregar_elipse((0, 0), (30, 0), 12)
    (eje,) = [r.entidades for r in b.restricciones.values() if r.tipo == "coincidente"]
    propio = b.agregar_punto(-18, 9.6)
    union = b.agregar_restriccion("coincidente", [propio, elipse])
    b.agregar_linea((-40, 2), (40, 2))
    b.partir(elipse, (0, 12))
    assert [r.entidades for r in b.restricciones.values() if r.tipo == "coincidente" and r.entidades[0] == eje[0]] == [eje]
    assert b.restricciones[union].entidades[1] != elipse
    _quieto_en(b, propio, (-18, 9.6))



# ------------------------------------------------------------ H6: una cota de ángulo gira las líneas, no las achica
def _abanico(ang, variante, largo=30.0):
    """Dos líneas de 30 mm desde el mismo punto, a `ang` grados, como las dibuja la ventana."""
    b = Boceto()
    l1 = b.agregar_linea((0, 0), (largo, 0))
    r = math.radians(ang)
    l2 = b.agregar_linea(b.curvas[l1].p1, (largo * math.cos(r), largo * math.sin(r)))
    if variante == "l2 fija":
        b.agregar_restriccion("fijo", [l2])
    else:
        b.agregar_restriccion("horizontal", [l1])
        b.anclar_al_origen(set(b.puntos))
    k = b.agregar_cota("angulo", [l1, l2], str(ang))
    assert resolver(b, {k: ang}).ok
    return b, l1, l2, k


def _lado(b, l1, l2):
    (ax, ay), (bx, by) = (tuple(q - p for p, q in zip(b.coords(b.curvas[i].p1), b.coords(b.curvas[i].p2), strict=True))
                          for i in (l1, l2))
    return math.copysign(1.0, ax * by - ay * bx)


@pytest.mark.parametrize("variante", ["l1 horizontal", "l2 fija"])
@pytest.mark.parametrize("desde", [1, 31, 90, 170])       # 90: una línea vertical (x = 0)
def test_h6_la_cota_de_angulo_gira_y_conserva_los_largos(variante, desde):
    for hasta in (1, 5, 90, 150, 179, 179.9):
        if hasta == desde:
            continue
        b, l1, l2, k = _abanico(desde, variante)
        lado = _lado(b, l1, l2)
        assert resolver(b, {k: hasta}).ok, hasta
        assert b.medir_cota("angulo", [l1, l2]) == pytest.approx(hasta, abs=1e-4)
        assert (_largo(b, l1), _largo(b, l2)) == pytest.approx((30, 30), abs=0.01), hasta
        if 0.5 < hasta < 179.5:
            assert _lado(b, l1, l2) == lado, f"a {hasta}° la línea pasó al otro lado"


def test_h6_una_linea_enganchada_y_restringida_conserva_su_largo():
    b, l1, l2, k = _abanico(31, "l1 horizontal")
    x, y = b.coords(b.curvas[l2].p2)
    l3 = b.agregar_linea(b.curvas[l2].p2, (x + 20, y))
    b.agregar_restriccion("horizontal", [l3])
    for hasta in (150, 5):
        assert resolver(b, {k: hasta}).ok
        assert (_largo(b, l1), _largo(b, l2), _largo(b, l3)) == pytest.approx((30, 30, 20), abs=0.01)


@pytest.mark.parametrize("antes,despues", [((20, 10), (179, 100)), ((30, 10), (150, 200)), ((150, 50), (1, 5))])
def test_h6_si_cambian_el_angulo_y_un_largo_a_la_vez_no_se_invierte_ninguna_linea(antes, despues):
    b, l1, l2, k = _abanico(antes[0], "l1 horizontal")
    kd = b.agregar_cota("distancia", [l2], str(antes[1]))
    assert resolver(b, {k: antes[0], kd: antes[1]}).ok
    assert resolver(b, {k: despues[0], kd: despues[1]}).ok
    assert b.coords(b.curvas[l1].p2) == pytest.approx((30, 0), abs=0.01)
    assert _largo(b, l2) == pytest.approx(despues[1], abs=1e-4)


def test_h6_si_una_restriccion_obliga_el_largo_cambia():
    """La punta está sobre una vertical fija en x = 20: a 60° la línea tiene que medir 40."""
    b, l1, l2, k = _abanico(31, "l1 horizontal", largo=20 / math.cos(math.radians(31)))
    v = b.agregar_linea((20, -5), (20, 60))
    b.agregar_restriccion("fijo", [v])
    b.agregar_restriccion("coincidente", [b.curvas[l2].p2, v])
    base = _largo(b, l1)
    assert resolver(b, {k: 60}).ok
    assert (_largo(b, l1), _largo(b, l2)) == pytest.approx((base, 40), abs=0.01)


@pytest.mark.parametrize("editar", [False, True], ids=["cota nueva", "cota que ya existe"])
def test_h6_por_api(editar):
    s = api.Sesion()

    def ok(nombre, **kw):
        r = api.llamar(s, nombre, kw)
        assert r["ok"], r
        return r["result"]
    ok("create_sketch", plane="XY", name="S")
    l1 = ok("draw_line", sketch="S", start_x=0, start_y=0, end_x=30, end_y=0)["entities"][0]["id"]
    l2 = ok("draw_line", sketch="S", start_x=0, start_y=0, end_x=25.66, end_y=15.4)["entities"][0]["id"]
    ok("add_constraint", sketch="S", type="horizontal", entities=[l1])
    if editar:
        cota = ok("add_dimension", sketch="S", type="angle", entities=[l1, l2])["dimension"]["id"]
        ok("edit_dimension", sketch="S", dimension=cota, value=150)
    else:
        ok("add_dimension", sketch="S", type="angle", entities=[l1, l2], value=150)
    lineas = {e["id"]: e for e in ok("get_sketch", sketch="S")["entities"]}
    assert [lineas[i]["length"] for i in (l1, l2)] == pytest.approx([30, 29.93], abs=0.01)


def test_h6_en_la_ventana(ventana):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    b = Boceto()
    l1 = b.agregar_linea((0, 0), (30, 0))
    l2 = b.agregar_linea(b.curvas[l1].p1, (25.66, 15.4))
    b.agregar_restriccion("horizontal", [l1])
    b.anclar_al_origen(set(b.puntos))
    ventana._iniciar_boceto(b, PLANO, {"op": None, "plano": "XY", "marco": None})
    lz = ventana.modo_boceto.lienzo
    lz.resolver()
    lz._abrir_cota("angulo", [l1, l2], lz.a_px(20, 6))      # el clic entre las dos líneas
    campo = lz.entrada.campos[0]
    campo.selectAll()
    QTest.keyClicks(campo, "150")
    QTest.keyClick(campo, Qt.Key_Return)
    (cota,) = lz.b.cotas.values()
    assert lz.b.medir(cota) == pytest.approx(150, abs=1e-4)
    assert (_largo(lz.b, l1), _largo(lz.b, l2)) == pytest.approx((30, 29.93), abs=0.01)
    lz.deshacer()
    assert not lz.b.cotas and lz.b.coords(lz.b.curvas[l2].p2) == pytest.approx((25.66, 15.4), abs=1e-6)


# ------------------------------------------------------------ H16: Tangente entre círculos iguales que se pisan
def _redondo(b, tipo, centro, radio):
    if tipo == "circulo":
        return b.agregar_circulo(centro, radio)
    x, y = centro
    return b.agregar_arco_centro(centro, (x + radio, y), (x + radio * math.cos(3.5), y + radio * math.sin(3.5)))


def _entre_centros(b, a, c):
    return math.dist(b.coords(b.curvas[a].centro), b.coords(b.curvas[c].centro))


@pytest.mark.parametrize("centro", [(8, 0), (0, 0)], ids=["se pisan", "mismo centro"])
@pytest.mark.parametrize("tipos", [("circulo", "circulo"), ("circulo", "arco"), ("arco", "arco")], ids="-".join)
def test_h16_dos_iguales_se_separan_hasta_tocarse_por_fuera(tipos, centro):
    b = Boceto()
    a, c = _redondo(b, tipos[0], (0, 0), 10), _redondo(b, tipos[1], centro, 10)
    b.agregar_restriccion("tangente", [a, c])
    assert resolver(b, {}, tangentes=([a, c],)).ok
    assert b.coords(b.curvas[a].centro) == pytest.approx((0, 0), abs=1e-5)      # el primero se queda
    assert (b.radio(a), b.radio(c), _entre_centros(b, a, c)) == pytest.approx((10, 10, 20), abs=1e-5)
    if centro != (0, 0) and tipos == ("circulo", "circulo"):
        assert b.coords(b.curvas[c].centro) == pytest.approx((20, 0), abs=1e-2)     # por la línea de los centros


def test_h16_radios_distintos_con_uno_adentro_siguen_por_dentro_y_con_igual_por_fuera():
    b = Boceto()
    a, c = b.agregar_circulo((0, 0), 10), b.agregar_circulo((3, 1), 4)
    b.agregar_restriccion("tangente", [a, c])
    assert resolver(b, {}).ok and _entre_centros(b, a, c) == pytest.approx(6, abs=1e-5)
    b.agregar_restriccion("igual", [a, c])      # ahora son iguales: adentro sería quedar uno encima del otro
    assert resolver(b, {}).ok
    assert _entre_centros(b, a, c) == pytest.approx(b.radio(a) + b.radio(c), abs=1e-5) and b.radio(a) > 1


@pytest.mark.parametrize("nuevo,entre", [(10, 20), (12, 2)], ids=["quedan iguales", "el chico pasa a ser el grande"])
def test_h16_al_acotar_los_radios_de_una_tangencia_interior(nuevo, entre):
    b = Boceto()
    a, c = b.agregar_circulo((0, 0), 10), b.agregar_circulo((3, 1), 4)
    ka, kc = b.agregar_cota("radio", [a], "10"), b.agregar_cota("diametro", [c], "8")
    b.agregar_restriccion("tangente", [a, c])
    assert resolver(b, {ka: 10, kc: 8}).ok and _entre_centros(b, a, c) == pytest.approx(6, abs=1e-5)
    assert resolver(b, {ka: 10, kc: 2 * nuevo}).ok
    assert (b.radio(c), _entre_centros(b, a, c)) == pytest.approx((nuevo, entre), abs=1e-5)


def test_h16_por_api():
    s = api.Sesion()

    def ok(nombre, **kw):
        r = api.llamar(s, nombre, kw)
        assert r["ok"], r
        return r["result"]
    ok("create_sketch", plane="XY", name="S")
    a = ok("draw_circle", sketch="S", radius=10, center_x=0, center_y=0)["entities"][0]["id"]
    c = ok("draw_circle", sketch="S", radius=10, center_x=8, center_y=0)["entities"][0]["id"]
    ok("add_constraint", sketch="S", type="tangent", entities=[a, c])
    circulos = {e["id"]: e for e in ok("get_sketch", sketch="S")["entities"]}
    assert math.dist(circulos[a]["center"], circulos[c]["center"]) == pytest.approx(20, abs=1e-5)


def test_h16_en_la_ventana(ventana):
    b = Boceto()
    a, c = b.agregar_circulo((0, 0), 10), b.agregar_circulo((8, 0), 10)
    ventana._iniciar_boceto(b, PLANO, {"op": None, "plano": "XY", "marco": None})
    lz = ventana.modo_boceto.lienzo
    lz.resolver()
    lz.aplicar_restriccion("tangente", [a, c])
    assert _entre_centros(lz.b, a, c) == pytest.approx(20, abs=1e-5)
    lz.deshacer()
    assert _entre_centros(lz.b, a, c) == pytest.approx(8, abs=1e-6)


# ------------------------------------------------------------ H8: el ancho escrito de una ranura de arco es el que sale
# clics, dónde queda el ratón y un ancho casi máximo (menor que el doble del radio del recorrido)
_RANURAS_ARCO = {"ranura_arco_centro": (((3, 3), (20, 5), (5, 20)), (25, 6), "33.5"),
                 "ranura_arco_3p": (((-20, 0), (20, 0), (0, 20)), (0, 24), "39")}


def _teclear_ancho(lz, ancho):
    """Como una persona: el primer dígito va al lienzo, el resto a la caja que se abre, y Enter."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    QTest.keyClick(lz, ancho[0])
    campo = lz.entrada.campos[0]
    QTest.keyClicks(campo, ancho[1:])
    QTest.keyClick(campo, Qt.Key_Return)


def _ranura_en_la_ventana(v, herramienta, ancho, avisos=None):
    """Los tres clics de la ranura de arco y el ancho tecleado con Enter."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    v._iniciar_boceto(Boceto(), PLANO, {"op": None, "plano": "XY", "marco": None})
    lz = v.modo_boceto.lienzo
    if avisos is not None:
        lz.mensaje.connect(avisos.append)
    lz.set_herramienta(herramienta)
    puntos, raton, _ = _RANURAS_ARCO[herramienta]
    for p in puntos:
        QTest.mouseClick(lz, Qt.LeftButton, Qt.NoModifier, lz.a_px(*p).toPoint())
    lz.cursor = raton
    _teclear_ancho(lz, ancho)
    return lz


def _ancho_real(b):
    """(diámetro de las tapas, separación entre los dos arcos del recorrido): las dos tienen que dar el ancho."""
    arcos = [c for c in b.curvas.values() if type(c).__name__ == "Arco" and not c.construccion]
    centros = [c.centro for c in arcos]
    tapas = [b.radio(c.id) for c in arcos if centros.count(c.centro) == 1]
    lados = [b.radio(c.id) for c in arcos if centros.count(c.centro) == 2]
    assert len(tapas) == len(lados) == 2 and tapas[0] == pytest.approx(tapas[1], abs=1e-6)
    return 2 * tapas[0], max(lados) - min(lados)


def _radio_recorrido(b):
    (eje,) = [c.id for c in b.curvas.values() if c.construccion and type(c).__name__ == "Arco"]
    return b.radio(eje)


@pytest.mark.parametrize("herramienta", sorted(_RANURAS_ARCO))
@pytest.mark.parametrize("ancho", ["10", "20", "25.4", "maximo"])
def test_h8_el_ancho_escrito_es_el_que_sale(ventana, herramienta, ancho):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    ancho = _RANURAS_ARCO[herramienta][2] if ancho == "maximo" else ancho
    lz = _ranura_en_la_ventana(ventana, herramienta, ancho)
    w = float(ancho)
    recorrido = _radio_recorrido(lz.b)
    (cota,) = lz.b.cotas.values()
    assert _ancho_real(lz.b) == pytest.approx((w, w), abs=1e-6)
    assert cota.tipo == "diametro" and lz.b.medir(cota) == pytest.approx(w, abs=1e-6)
    lz.editar_cota(cota.id, lz.a_px(0, 0))                        # y editando la cota después
    campo = lz.entrada.campos[0]
    campo.selectAll()
    QTest.keyClicks(campo, "12")
    QTest.keyClick(campo, Qt.Key_Return)
    assert _ancho_real(lz.b) == pytest.approx((12, 12), abs=1e-6)
    assert _radio_recorrido(lz.b) == pytest.approx(recorrido, abs=1e-6)          # B-1674: el ancho no lo mueve


@pytest.mark.parametrize("herramienta", sorted(_RANURAS_ARCO))
def test_h8_si_el_ancho_no_entra_lo_dice_en_un_renglon(ventana, herramienta):
    avisos = []
    lz = _ranura_en_la_ventana(ventana, herramienta, "90", avisos)
    assert not lz.b.curvas
    assert re.fullmatch(r"El ancho tiene que ser menor que [\d.]+ mm\.", avisos[-1])
    _teclear_ancho(lz, "10")                                      # se escribe otro sin empezar de nuevo
    assert _ancho_real(lz.b) == pytest.approx((10, 10), abs=1e-6)


# ------------------------------------------------------------ H9: a mitad de una figura, una letra no saca del boceto
_H9_PUNTOS = ((-30, -10), (20, -10), (5, 20))


def _dibujando(v, herramienta, clics):
    """Boceto nuevo en la ventana (activa, para que los atajos disparen) con `clics` puestos y el ratón movido."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    v._iniciar_boceto(Boceto(), PLANO, {"op": None, "plano": "XY", "marco": None})
    v.activateWindow()
    assert QTest.qWaitForWindowActive(v)
    lz = v.modo_boceto.lienzo
    lz.setFocus()
    lz.set_herramienta(herramienta)
    for p in _H9_PUNTOS[:clics]:
        QTest.mouseClick(lz, Qt.LeftButton, Qt.NoModifier, lz.a_px(*p).toPoint())
    lz.cursor = (25, 5)
    return lz


def _teclado(v, texto):
    """Como el teclado de verdad: a la ventana, y Qt decide qué control recibe cada tecla."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    escapados = []                  # un atajo de la ventana que se escape se anota: ejecutado, colgaba la prueba
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(v, "ejecutar_comando", escapados.append)
        for letra in texto:                                    # QTest no pone Mayús solo: «L» contaría como el atajo L
            QTest.keyClick(v.windowHandle(), letra, Qt.ShiftModifier if letra.isupper() else Qt.NoModifier)
    assert not escapados


def _sigue_dibujando(v, lz, herramienta):
    assert v.modo_boceto.activo and v.modo_boceto.lienzo is lz and lz.herramienta == herramienta


@pytest.mark.parametrize("herramienta,clics", [
    ("linea", 1), ("linea_medio", 1), ("rectangulo", 1), ("rectangulo_3p", 2), ("rectangulo_centro", 1), ("circulo", 1),
    ("circulo_2p", 1), ("arco", 2), ("arco_centro", 1), ("poligono_inscrito", 1), ("poligono_circunscrito", 1),
    ("poligono_arista", 1), ("estrella", 1), ("elipse", 1), ("ranura_centro", 2), ("ranura_total", 1),
    ("ranura_punto", 2), ("ranura_arco_3p", 3), ("ranura_arco_centro", 3)])
def test_h9_con_una_medida_en_curso_las_letras_van_a_la_caja(ventana, herramienta, clics):
    lz = _dibujando(ventana, herramienta, clics)
    _teclado(ventana, "abefhijq")                              # las que cerraban el boceto (atajos de la ventana)
    _sigue_dibujando(ventana, lz, herramienta)
    assert lz.entrada.campos[0].text() == "abefhijq" and len(lz.clics) == clics


@pytest.mark.parametrize("herramienta,clics", [("circulo_3p", 2), ("spline_ajuste", 2), ("spline_control", 1),
                                               ("conica", 2), ("ranura_arco_centro", 2), ("texto", 1)])
def test_h9_en_un_paso_sin_caja_la_letra_no_hace_nada(ventana, herramienta, clics):
    lz = _dibujando(ventana, herramienta, clics)
    _teclado(ventana, "aeq")
    _sigue_dibujando(ventana, lz, herramienta)
    assert lz.entrada is None and len(lz.clics) == clics


@pytest.mark.parametrize("escrito,mide", [("ancho/2", 20), ("(lado)/2", 15), ("Radio2/3", 10)])
def test_h9_se_escribe_un_parametro_y_queda_como_cota(ventana, escrito, mide):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    for nombre, valor in (("ancho", "40 mm"), ("lado", "30 mm"), ("Radio2", "30 mm")):
        if nombre not in ventana.doc.parametros.valores():
            ventana.doc.parametros.agregar(nombre, valor)
    lz = _dibujando(ventana, "linea", 1)
    _teclado(ventana, escrito)                                 # empieza con «(» o mayúscula si la inicial es un atajo
    QTest.keyClick(lz.entrada.campos[0], Qt.Key_Return)
    (cota,) = lz.b.cotas.values()
    assert cota.expresion == escrito and lz.b.medir(cota) == pytest.approx(mide, abs=1e-6)


@pytest.mark.parametrize("letra,queda", [("r", "rectangulo"), ("c", "circulo"), ("t", "recortar")])
def test_h9_los_atajos_del_boceto_cambian_de_herramienta_despues_de_esc(ventana, letra, queda):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    lz = _dibujando(ventana, "linea", 1)
    QTest.keyClick(lz, Qt.Key_Escape)                          # con la caja a la vista la letra es de la medida
    _teclado(ventana, letra)
    _sigue_dibujando(ventana, lz, queda)


def test_h9_sin_una_figura_a_medias_los_atajos_siguen_como_antes(ventana):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QKeyEvent
    lz = _dibujando(ventana, "linea", 0)
    evento = QKeyEvent(QKeyEvent.Type.ShortcutOverride, Qt.Key_E, Qt.NoModifier, "e")
    evento.ignore()
    lz.event(evento)
    assert not evento.isAccepted()                             # el lienzo no la reclama: E sigue siendo Extruir


def test_h9_con_el_foco_en_la_paleta_la_letra_va_a_la_caja(ventana):
    lz = _dibujando(ventana, "linea", 1)
    casilla = ventana.modo_boceto.paleta.checks["rejilla"]
    casilla.setFocus()
    _teclado(ventana, "e")
    _sigue_dibujando(ventana, lz, "linea")
    assert lz.entrada.campos[0].text() == "e"


def test_h9_con_la_caja_abierta_y_el_foco_en_el_lienzo_la_letra_entra(ventana):
    lz = _dibujando(ventana, "espiral", 2)                    # su caja queda abierta y el foco puede estar en el lienzo
    lz.setFocus()
    _teclado(ventana, "ancho")
    _sigue_dibujando(ventana, lz, "espiral")
    assert lz.entrada.campos[0].text() == "ancho"


def test_h9_en_boceto_3d_tampoco_sale(ventana):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    lz = _dibujando(ventana, "seleccionar", 0)
    modo = ventana.modo_boceto
    modo.paleta.checks["boceto3d"].setChecked(True)
    modo.paleta.h3d.setCurrentIndex(modo.paleta.h3d.findData("linea"))
    lz.setFocus()
    QTest.mouseClick(lz, Qt.LeftButton, Qt.NoModifier, lz.a_px(0, 0).toPoint())
    assert len(modo.interaccion3d.picks) == 1
    _teclado(ventana, "aeq")
    assert modo.activo and len(modo.interaccion3d.picks) == 1
