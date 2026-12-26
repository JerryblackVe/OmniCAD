"""Lote 32B del carril Pantalla."""

import test_boceto_rep_pantalla as rep
from PySide6.QtTest import QTest
from omnicad.nucleo import geometria as geo
from omnicad.restricciones import Boceto
from omnicad.restricciones.boceto_desfase import AVISO_CRUCE

app_qt, ventana_del_modulo, ventana = rep.app_qt, rep.ventana_del_modulo, rep.ventana      # las mismas fixtures


def _con_spline_cortada(ventana):
    """Una spline de ajuste recortada contra una línea: a la vista quedan 4 puntos."""
    b = Boceto()
    spline = b.agregar_spline([(0, 0), (10, 8), (20, 0), (30, 8), (40, 0)], "ajuste")
    b.agregar_linea((25, -10), (25, 20))
    b.recortar(spline, (35, 3))
    ventana._iniciar_boceto(b, geo.Plano("XY"), {"op": None, "plano": "XY", "marco": None})
    QTest.qWait(100)
    return ventana.modo_boceto.lienzo, ventana.modo_boceto.paleta


def test_la_cuenta_de_maneras_no_suma_los_polos_ocultos_de_una_spline_cortada(ventana):
    lz, paleta = _con_spline_cortada(ventana)
    polos = lz.b.polos_ocultos()
    visibles = [p for p in lz.b.puntos if p not in polos and p != Boceto.ORIGEN]
    assert polos and len(visibles) == 4
    assert lz.resultado.gdl > 8                                        # el solver los sigue contando (la API no cambia)
    assert paleta.estado.text() == "Todavía se puede mover de 7 maneras."   # 4 puntos (8) menos «sobre la línea» (1)
    assert not polos & {i for i, _texto in lz.subrestringidas()}


def test_con_todo_lo_visible_fijo_la_spline_cortada_todavia_cambia_de_forma(ventana):
    lz, paleta = _con_spline_cortada(ventana)
    visibles = [p for p in lz.b.puntos if p not in lz.b.polos_ocultos() and p != Boceto.ORIGEN]
    lz.aplicar_cambio(lambda: [lz.b.agregar_restriccion("fijo", [p]) for p in visibles])
    ventana.modo_boceto._cambio()
    assert paleta.estado.text() == "Todavía se puede mover de 1 manera."


def test_con_algo_atado_a_la_spline_cortada_la_cuenta_la_hace_el_solver(ventana):
    """Un punto sobre la spline: los polos ya no van todos libres. El punto se arrastra a donde sea (2 maneras)."""
    lz, paleta = _con_spline_cortada(ventana)
    spline = next(c.id for c in lz.b.curvas.values() if c.tipo == "spline")
    lz.aplicar_cambio(lambda: lz.b.agregar_restriccion("coincidente", [lz.b.agregar_punto(8, 12), spline]))
    ventana.modo_boceto._cambio()
    assert lz.resultado.ok and lz.resultado.gdl > 9
    assert paleta.estado.text() == "Todavía se puede mover de 9 maneras."
    lz.aplicar_cambio(lambda: setattr(lz.b.cotas[lz.b.agregar_cota("distancia", [lz.b.agregar_linea((0, 20), (10, 20))], 10)],
                                      "expresion", "nada/2"))
    ventana.modo_boceto._cambio()                                    # con una fórmula rota no revienta
    assert "maneras" in paleta.estado.text() or paleta.estado.text().startswith("⚠")


def test_un_aviso_largo_usa_el_lugar_vacio_de_la_lista_y_uno_corto_se_lo_devuelve(ventana):
    rep._boceto(ventana, "seleccionar")
    QTest.qWait(100)
    barra, largo = ventana.timeline, "Hacia adentro · El desfase se cruza: probá menos distancia."
    ventana.mensaje(largo)
    assert barra.estado.text() == largo
    ventana.mensaje("Elegí dos líneas.")
    QTest.qWait(20)
    assert barra.lista.width() > 3 * barra.estado.width()         # B-2340: los pasos usan todo el lugar libre


def test_el_desfase_que_se_cruza_dice_primero_el_aviso(ventana, monkeypatch):
    lz = rep._boceto(ventana, "seleccionar")
    circulo = lz.b.agregar_circulo((0, 0), 30)
    lz.resolver()
    lz.set_herramienta("desfase")
    original = lz._desfasar_en
    monkeypatch.setattr(lz, "_desfasar_en", lambda *a, **k: (original(*a, **k)[0], [AVISO_CRUCE]))
    lz.picks = [circulo]
    assert lz._calcular_previa_desfase(["5"])[1] == f"{AVISO_CRUCE} · Hacia afuera"


def test_con_un_aviso_largo_a_la_vista_los_pasos_nuevos_no_quedan_escondidos(ventana):
    from omnicad import api
    s = api.Sesion()
    for _ in range(7):                              # más pasos de los que entran con el aviso puesto, menos de media barra
        assert api.llamar(s, "create_box", {"length": 10, "width": 10, "height": 10})["ok"]
    barra, largo = ventana.timeline, "No se puede: la cota choca con otra que ya estaba puesta."
    ventana.mensaje(largo, 30000)
    QTest.qWait(20)
    ventana.set_documento(s.doc)
    QTest.qWait(50)
    assert barra.lista.count() > 6 and barra.lista.horizontalScrollBar().maximum() == 0
