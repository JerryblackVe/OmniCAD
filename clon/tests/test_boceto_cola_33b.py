"""Lote 33B del carril Pantalla."""

import pytest
import test_boceto_rep_pantalla as rep
from PySide6.QtCore import QPointF, QRectF
from test_boceto_cola_32b import _con_spline_cortada
from omnicad.restricciones import Boceto, auto_restringir, sugerir_auto_restricciones
from omnicad.ui.dialogo_autorestringir import DialogoAutoRestringir
from omnicad.ui.editor_boceto_comun import gdl_a_la_vista, maneras
from omnicad.ui.navegador import estado_boceto
from omnicad.ui.panel_transformar import PanelTransformar

app_qt, ventana_del_modulo, ventana = rep.app_qt, rep.ventana_del_modulo, rep.ventana      # las mismas fixtures


def _cortada():
    b = Boceto()
    spline = b.agregar_spline([(0, 0), (10, 8), (20, 0), (30, 8), (40, 0)], "ajuste")
    b.agregar_linea((25, -10), (25, 20))
    b.recortar(spline, (35, 3))
    return b


def test_restringir_solo_no_toca_los_polos_ocultos_de_una_spline_cortada():
    b = _cortada()
    ocultos = b.polos_ocultos()
    assert ocultos
    for r in sugerir_auto_restricciones(b, resultados=12):      # incluye las «Desde el punto N»
        assert r.opciones["datum"] not in ocultos
        assert not [s.descripcion for s in r.sugerencias if ocultos & set(s.entidades)]
    agregado = auto_restringir(b)
    assert agregado and not [s.descripcion for s in agregado if ocultos & set(s.entidades)]


def test_el_dialogo_cuenta_las_maneras_que_se_ven(ventana):
    lz, _paleta = _con_spline_cortada(ventana)
    a = lz.b.agregar_linea((0, 20), (10, 20))                       # con un ángulo: su cota se rearma distinto
    lz.b.agregar_linea(lz.b.curvas[a].puntos()[0], (8, 30))
    lz.resolver()
    dialogo = DialogoAutoRestringir(lz.b, lz.valores_cotas(), None, lz)
    assert any(s.tipo == "angulo" for s in dialogo.resultado().sugerencias)
    ocultos = lz.b.polos_ocultos()
    assert not ocultos & {dialogo.datum.itemData(i) for i in range(dialogo.datum.count())}
    r = dialogo.resultado()
    for k in (0, len(r.sugerencias) // 2, len(r.sugerencias)):
        dialogo.cantidad.setValue(k)
        copia = lz.b.copia()
        if k:
            auto_restringir(copia, lz.valores_cotas(), **{**r.opciones, "limite": k})
        crudo = r.sugerencias[k - 1].gdl if k else r.gdl_inicial
        visto = gdl_a_la_vista(copia, dict, crudo)
        assert visto < crudo                                    # sin los polos ocultos
        assert dialogo.estado.text() == f"Todavía se podrá mover de {maneras(visto)}."
    dialogo.deleteLater()


def test_el_globo_del_navegador_no_suma_los_polos_ocultos(ventana):
    lz, _paleta = _con_spline_cortada(ventana)
    assert "se puede mover de 7 maneras" in estado_boceto(lz.resultado, lz.b)[1]
    assert lz.resultado.gdl > 8


# ------------------------------------------------------------ B-1909: la tarjeta que no entra al costado
def _placa(b):        # ancha: con la vista encuadrada llega hasta donde caen las tarjetas
    for a, c in (((-35, -25), (35, -25)), ((35, -25), (35, 25)), ((35, 25), (-35, 25)), ((-35, 25), (-35, -25))):
        b.agregar_linea(a, c)
    b.agregar_circulo((0, 0), 10)


def _con_tarjeta(v, ancho=1024, herramienta="perfil_giratorio"):
    v.resize(ancho, 700)
    lz = rep._boceto(v, "seleccionar", _placa)
    rep._procesar()
    lz.encuadrar()                                       # con la ventana ya asentada: el mismo encuadre siempre
    rep._procesar()
    lz.set_herramienta(herramienta)
    v.modo_boceto._cambio()
    rep._procesar()
    return lz, v.modo_boceto.paleta, v.modo_boceto.tarjeta


def test_si_la_tarjeta_no_entra_al_costado_la_paleta_se_pliega_y_la_tarjeta_va_a_la_derecha(ventana):
    lz, paleta, tarjeta = _con_tarjeta(ventana)
    assert tarjeta.isVisible() and paleta.cuerpo.isHidden() and paleta.b_plegar.text() == "+"
    g = ventana.area.visor.geometry()
    assert tarjeta.geometry().right() >= g.right() - 12 and tarjeta.y() >= paleta.geometry().bottom()
    assert tarjeta.geometry().bottom() <= g.bottom()
    lz.set_herramienta("seleccionar")                    # al cerrarla vuelve sola
    rep._procesar()
    assert not tarjeta.isVisible() and not paleta.cuerpo.isHidden() and paleta.b_plegar.text() == "–"


def test_en_una_ventana_ancha_la_tarjeta_entra_y_nada_cambia(ventana):
    _lz, paleta, tarjeta = _con_tarjeta(ventana, ancho=1600)
    assert tarjeta.isVisible() and not paleta.cuerpo.isHidden()
    assert tarjeta.geometry().right() < paleta.x()


def test_la_paleta_que_plego_la_persona_queda_plegada(ventana):
    ventana.resize(1024, 700)
    lz = rep._boceto(ventana, "seleccionar", _placa)
    paleta = ventana.modo_boceto.paleta
    paleta.b_plegar.click()
    lz.set_herramienta("perfil_giratorio")
    ventana.modo_boceto._cambio()
    rep._procesar()
    lz.set_herramienta("seleccionar")
    rep._procesar()
    assert paleta.cuerpo.isHidden()


def test_la_paleta_que_abre_la_persona_con_la_tarjeta_puesta_queda_abierta(ventana):
    lz, paleta, tarjeta = _con_tarjeta(ventana)
    paleta.b_plegar.click()
    ventana.area.reubicar()
    rep._procesar()
    assert not paleta.cuerpo.isHidden() and tarjeta.geometry().right() < paleta.x()
    lz.set_herramienta("seleccionar")
    rep._procesar()
    assert not paleta.cuerpo.isHidden()


def test_con_el_boceto_vacio_la_tarjeta_no_pliega_la_paleta(ventana):
    ventana.resize(1024, 700)
    lz = rep._boceto(ventana, "seleccionar")
    lz.set_herramienta("linea")
    rep._procesar()
    assert not ventana.modo_boceto.paleta.cuerpo.isHidden()


# ------------------------------------------------------------ B-2186: Mover y Escala en ventana chica
@pytest.mark.parametrize("herramienta", ["mover", "escala"])
def test_a_1024_la_tarjeta_de_mover_y_escala_no_tapa_el_dibujo(ventana, herramienta):
    ventana.resize(1024, 700)
    lz = rep._boceto(ventana, "seleccionar", _placa)
    rep._procesar()
    lz.encuadrar()
    rep._procesar()
    lz.set_herramienta(herramienta)
    ventana.modo_boceto._cambio()
    rep._procesar()
    tarjeta = next(t for t in ventana.findChildren(PanelTransformar) if t.isVisible())
    puntos = [p + QPointF(lz.pos()) for p in lz.puntos_a_no_tapar()]
    xs, ys = [p.x() for p in puntos], [p.y() for p in puntos]
    dibujo = QRectF(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))
    assert not QRectF(tarjeta.geometry()).intersects(dibujo)
    ventana.resize(1600, 700)                            # al agrandar vuelve a su ancho de siempre
    rep._procesar()
    assert tarjeta.width() == 360

