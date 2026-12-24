"""Lote 33B del carril Pantalla."""

import test_boceto_rep_pantalla as rep
from test_boceto_cola_32b import _con_spline_cortada
from omnicad.restricciones import Boceto, auto_restringir, sugerir_auto_restricciones
from omnicad.ui.dialogo_autorestringir import DialogoAutoRestringir
from omnicad.ui.editor_boceto_comun import gdl_a_la_vista, maneras
from omnicad.ui.navegador import estado_boceto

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
