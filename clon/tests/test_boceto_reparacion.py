# -*- coding: utf-8 -*-
"""Reparación de Boceto (auditoría de diciembre de 2026, H1, H13, H14 y H15): rechazo al terminar y cotas que citan a otras.

Los números H son los de `docs/auditorias/reparacion_boceto_2026-12.md`. El boceto de base es el del reporte: un lado
acotado `d1 = 40` y otro acotado `d1/2`."""
import gc
import threading

import pytest

from omnicad import api
from omnicad.nucleo import geometria as g
from omnicad.restricciones import Boceto
from omnicad.timeline.documento import Documento, ErrorDocumento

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
    _editar(lz, d1, "d2")          # d1 = d2 y d2 = d1/2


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
