# -*- coding: utf-8 -*-
"""Un arrastre nunca deja en conflicto un boceto que estaba bien: cuando el solver no llega, vuelve al último evento que
cumplía. Antes quedaban escritas las coordenadas sin solución y ni soltar las arreglaba."""
import math
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from omnicad.nucleo import geometria as g  # noqa: E402
from omnicad.restricciones import Boceto  # noqa: E402
from omnicad.restricciones.solver import ResultadoSolver, foto, resolver  # noqa: E402
from omnicad.timeline.parametros import TablaParametros  # noqa: E402
from omnicad.ui import editor_boceto_base  # noqa: E402
from omnicad.ui.editor_boceto import Lienzo  # noqa: E402


def _lienzo(b):
    QApplication.instance() or QApplication([])
    lz = Lienzo(b, TablaParametros().evaluar, plano=g.Plano("XY"))
    assert lz.resolver().ok
    return lz


def _figuras():
    b = Boceto()
    linea, circulo = b.agregar_linea((0, 0), (10, 2)), b.agregar_circulo((30, 0), 5)
    arco = b.agregar_arco_centro((50, 0), (55, 0), (50, 5))
    return _lienzo(b), linea, circulo, arco


def _solver_que_no_llega(monkeypatch):
    """Como un solver que no converge: escribe cualquier cosa y avisa conflicto."""
    def falla(b, *_a, **_k):
        for p in b.puntos.values():
            p.x, p.y = p.x + 1.0, p.y + 1.0
        for c in b.curvas.values():
            if hasattr(c, "radio"):
                c.radio += 1.0
        return ResultadoSolver("inconsistente", 0, 1.0)

    monkeypatch.setattr(editor_boceto_base, "resolver", falla)


GESTOS = {
    "punto": lambda lz, linea, circulo, arco: lz._mover_punto(lz.b.curvas[linea].p2, (20.0, 9.0)),
    "centro_de_arco": lambda lz, linea, circulo, arco: lz._mover_punto(lz.b.curvas[arco].centro, (60.0, 9.0)),
    "curva": lambda lz, linea, circulo, arco: lz._mover_curva(linea, "mover", (8.0, 9.0)),
    "radio": lambda lz, linea, circulo, arco: lz._mover_curva(circulo, "radio", (39.0, 0.0)),
}


@pytest.mark.parametrize("gesto", GESTOS)
def test_lo_que_no_se_puede_vuelve_a_como_estaba(monkeypatch, gesto):
    lz, *curvas = _figuras()
    lz._ultimo, antes, previo, referencia = (5.0, 1.0), lz.b.a_dict(), lz.resultado, foto(lz.b)
    _solver_que_no_llega(monkeypatch)
    for _ in range(2):
        GESTOS[gesto](lz, *curvas)
        assert lz.b.a_dict() == antes and lz.resultado is previo and lz._conflictos == []
        assert lz._ultimo == (5.0, 1.0)          # la curva alcanza al cursor cuando se pueda de nuevo
        assert getattr(lz, "_foto_arrastre", None) in (None, referencia)


def test_la_referencia_del_arrastre_no_se_corre_con_los_eventos_fallidos(monkeypatch):
    """Al arrastrar el centro de un arco, sus extremos corren también en la referencia del arrastre."""
    lz, _linea, _circulo, arco = _figuras()
    centro = lz.b.curvas[arco].centro
    lz._mover_punto(centro, (52.0, 1.0))
    assert lz.resultado.ok
    referencia = dict(lz._foto_arrastre[0])
    _solver_que_no_llega(monkeypatch)
    lz._mover_punto(centro, (60.0, 9.0))
    assert lz._foto_arrastre[0] == referencia


def test_con_el_boceto_ya_en_conflicto_el_arrastre_sigue_al_cursor(monkeypatch):
    lz, linea, *_ = _figuras()
    lz.resultado = ResultadoSolver("inconsistente", 0, 1.0)
    antes = lz.b.a_dict()
    _solver_que_no_llega(monkeypatch)
    lz._mover_punto(lz.b.curvas[linea].p2, (20.0, 9.0))
    assert lz.b.a_dict() != antes


@pytest.mark.lento
def test_tangente_en_la_copia_de_un_desfase_con_100_puntos():
    """El caso reportado: tirando la spline ~10 mm el solver deja de converger."""
    b = Boceto()
    madre = b.agregar_spline([(i * 2.0, 10 * math.sin(i * 0.15)) for i in range(100)])
    b.desfase(madre, 3)
    copia = next(i for i in b.curvas if i != madre)
    cima = max(b.coords(p)[1] for p in b.curvas[copia].pts[:20])
    b.agregar_restriccion("tangente", [b.agregar_linea((12.0, cima + 0.3), (30.0, cima + 0.2)), copia])
    lz = _lienzo(b)
    pid = lz.b.curvas[madre].pts[12]
    x, y = lz.b.coords(pid)
    lz._empezar_arrastre(pid, QPointF(0, 0))
    for i in range(1, 13):
        lz._mover_punto(pid, (x, y + i))
        lz._movio = True
        assert lz.resultado.ok, f"evento {i}"
    lz._terminar_arrastre()
    assert lz.resultado.ok and resolver(lz.b.copia(), lz.valores_cotas()).ok


@pytest.mark.parametrize("gesto", GESTOS)
def test_imposible_desde_el_primer_evento_no_guarda_un_deshacer_vacio(monkeypatch, gesto):
    lz, *curvas = _figuras()
    linea, circulo, arco = curvas
    agarrado = {"punto": lz.b.curvas[linea].p2, "centro_de_arco": lz.b.curvas[arco].centro, "curva": linea,
                "radio": circulo}[gesto]
    antes, pasos, lz.pila_rehacer = lz.b.a_dict(), len(lz.historial), [lz.b.a_dict()]
    lz._empezar_arrastre(agarrado, QPointF(0, 0))
    assert lz._arrastre is not None
    with monkeypatch.context() as m:
        _solver_que_no_llega(m)
        GESTOS[gesto](lz, *curvas)
    lz._movio = True
    lz._terminar_arrastre()
    assert lz.b.a_dict() == antes
    assert len(lz.historial) == pasos and len(lz.pila_rehacer) == 1


@pytest.mark.parametrize("dx,dy,sigue", [(2, 0, True), (9, 0, False), (20, 20, False), (22, 22, False)])
def test_ranura_de_arco_el_arrastre_no_la_colapsa_ni_la_da_vuelta(dx, dy, sigue):
    """B-2262: pasado el medio ancho igual al radio del eje el evento se rechaza; soltar no puede quedar en conflicto."""
    b = Boceto()
    b.agregar_ranura("arco_centro", [(40, 0), (50, 0), (40, 10)], 3)
    lz = _lienzo(b)
    eje = next(c for c in lz.b.curvas.values() if c.construccion)
    afuera = next(c for c in lz.b.curvas.values() if c.tipo == "arco" and c.centro == eje.centro and not c.construccion)
    punta = afuera.inicio                               # la esquina de afuera, en (51,5; 0)
    x, y = lz.b.coords(punta)
    lz._empezar_arrastre(punta, QPointF(0, 0))
    for i in range(1, 9):
        lz._mover_punto(punta, (x + dx * i / 8, y + dy * i / 8))
        lz._movio = True
    lz._terminar_arrastre()
    assert lz.resolver().ok
    radio = lz.b.radio(eje.id)
    assert radio >= abs(lz.b.radio(afuera.id) - radio) - 1e-3      # medio ancho ≤ radio del eje: no está dada vuelta
    if sigue:
        assert math.dist(lz.b.coords(punta), (x + dx, y + dy)) < 1e-3     # lo que se puede sigue al cursor


def test_un_tramo_microscopico_que_ya_estaba_no_frena_el_arrastre():
    b = Boceto()
    b.agregar_linea((0.0, 0.0), (0.0005, 0.0))
    otra = b.agregar_linea((10.0, 0.0), (20.0, 0.0))
    b.agregar_restriccion("horizontal", [otra])
    lz = _lienzo(b)
    pid = lz.b.curvas[otra].p2
    lz._empezar_arrastre(pid, QPointF(0, 0))
    lz._mover_punto(pid, (25.0, 3.0))
    assert lz.resultado.ok and math.dist(lz.b.coords(pid), (25.0, 3.0)) < 1e-3
