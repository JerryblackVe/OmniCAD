# -*- coding: utf-8 -*-
"""REN-03b: lo que quedó de REN-02 y REN-03 al arrastrar en el boceto. Arrastrar una curva o una cota no rehace el
índice de enganches en cada evento; las cachés del lienzo no confunden un resultado nuevo con uno viejo que tuvo su
mismo `id`; al apretar sobre un círculo se prueba su radio resolviendo solo su parte; y un arrastre que resolvió el
boceto entero deja guardadas las partes que no tocó, para que soltar no las vuelva a resolver."""
import math
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from omnicad.nucleo import geometria as g  # noqa: E402
from omnicad.restricciones import Boceto, solver  # noqa: E402
from omnicad.restricciones.solver import ResultadoSolver  # noqa: E402
from omnicad.timeline.parametros import TablaParametros  # noqa: E402
from omnicad.ui import editor_boceto_base  # noqa: E402
from omnicad.ui.editor_boceto import Lienzo  # noqa: E402


def _partes(b, n):
    """`n` rectángulos acotados: `n` partes independientes del boceto."""
    rects = []
    for i in range(n):
        lados = b.agregar_rectangulo((30 * i, 0), (30 * i + 20, 10))
        b.agregar_cota("distancia", [lados[0]], "20")
        rects.append(lados)
    return rects


def _contar_grupos(monkeypatch):
    cuenta = []
    original = solver._resolver_grupo
    monkeypatch.setattr(solver, "_resolver_grupo", lambda *a, **kw: (cuenta.append(1), original(*a, **kw))[1])
    return cuenta


def test_como_usuario_arrastrar_una_linea_o_una_cota_no_rehace_el_indice_de_enganches(monkeypatch):
    app = QApplication.instance() or QApplication([])
    b = Boceto()
    _partes(b, 3)
    suelta = b.agregar_linea((0, 40), (20, 40))
    kid = b.agregar_cota("distancia", [suelta], "20")
    lz = Lienzo(b, TablaParametros().evaluar)
    lz.resize(800, 600)
    lz.ajustar_grilla = False
    lz.show()
    lz.resolver()
    lz.encuadrar()
    app.processEvents()
    armados = []
    original = editor_boceto_base.Indice
    monkeypatch.setattr(editor_boceto_base, "Indice", lambda *a, **kw: (armados.append(1), original(*a, **kw))[1])

    def raton(tipo, pos, boton, botones):
        QApplication.sendEvent(lz, QMouseEvent(tipo, pos, pos, boton, botones, Qt.NoModifier))

    def arrastrar(desde, pasos):
        raton(QEvent.MouseMove, desde, Qt.NoButton, Qt.NoButton)
        raton(QEvent.MouseButtonPress, desde, Qt.LeftButton, Qt.LeftButton)
        assert isinstance(lz._arrastre, tuple)
        armados.clear()
        for dx, dy in pasos:
            raton(QEvent.MouseMove, desde + type(desde)(dx, dy), Qt.NoButton, Qt.LeftButton)
            assert lz.inf_lista == [] and lz.inferencia is None
        assert armados == []                              # antes, uno por evento
        raton(QEvent.MouseButtonRelease, desde + type(desde)(*pasos[-1]), Qt.LeftButton, Qt.NoButton)
        assert lz.resultado.ok

    arrastrar(lz.a_px(10, 40), [(0, -5), (0, -10), (0, -15)])
    assert lz.b.coords(lz.b.curvas[suelta].p1)[1] > 40           # la línea subió con el ratón
    app.processEvents()                                           # pinta: deja la zona del texto de la cota
    arrastrar(lz._zonas_cotas[kid].center(), [(0, 5), (0, 10)])
    assert lz.b.cotas[kid].expresion == "20"
    lz.close()
    lz.deleteLater()
    app.processEvents()


def test_un_resultado_nuevo_con_el_id_de_uno_viejo_rehace_el_indice_de_enganches():
    QApplication.instance() or QApplication([])
    b = Boceto()
    lin = b.agregar_linea((0, 0), (10, 0))
    lz = Lienzo(b, TablaParametros().evaluar, plano=g.Plano("XY"))
    lz.resolver()
    lz._inferir((5, 5), None, set(), None)
    viejo, id_viejo = lz._indice_inf, id(lz.resultado)
    lz.resultado = None                                   # p. ej. otro camino que reemplaza el resultado sin resolver
    lz.b.puntos[lz.b.curvas[lin].p2].x = 30               # la geometría cambió; la cantidad de puntos y curvas, no
    vivos = [ResultadoSolver("ok", 0, 0.0) for _ in range(200)]
    lz.resultado = next((r for r in vivos if id(r) == id_viejo), vivos[-1])
    lz._inferir((5, 5), None, set(), None)
    assert lz._indice_inf is not viejo                    # antes, con el mismo id, quedaba el índice de la línea vieja


def test_apretar_sobre_un_circulo_prueba_su_radio_resolviendo_solo_su_parte(monkeypatch):
    QApplication.instance() or QApplication([])
    b = Boceto()
    _partes(b, 10)
    k = b.agregar_circulo((10, 5), 3)
    b.agregar_restriccion("concentrica", [k, b.agregar_circulo((10, 5), 2)])
    a = b.agregar_arco_centro((40, 30), (45, 30), (40, 35))
    b.agregar_restriccion("fijo", [b.curvas[a].centro])
    lz = Lienzo(b, TablaParametros().evaluar, plano=g.Plano("XY"))
    lz.resolver()
    cuenta = _contar_grupos(monkeypatch)
    assert lz._modo_arrastre(k) == "radio"
    assert 1 <= len(cuenta) <= 2                          # antes, las 12 partes
    cuenta.clear()
    assert lz._modo_arrastre(a) == "radio"
    assert len(cuenta) <= 2
    lz.b.agregar_cota("radio", [k], "3")
    lz.resolver()
    assert lz._modo_arrastre(k) == "mover"                # con cota, el círculo se mueve entero (como antes)


def test_si_la_parte_sola_no_cumple_prueba_el_boceto_entero(monkeypatch):
    QApplication.instance() or QApplication([])
    b = Boceto()
    k = b.agregar_circulo((0, 0), 5)
    lz = Lienzo(b, TablaParametros().evaluar, plano=g.Plano("XY"))
    lz.resolver()
    original = solver.resolver
    llamadas = []

    def resolver(boceto, valores=None, arrastrado=None, previo=None, **kw):
        llamadas.append(previo is not None)
        if previo is not None:                            # el intento por partes estropea la copia y falla
            boceto.curvas[k].radio = 99
            return ResultadoSolver("inconsistente", 0, 1.0)
        return original(boceto, valores, arrastrado, previo, **kw)
    monkeypatch.setattr("omnicad.ui.editor_boceto_interaccion.resolver", resolver)
    assert lz._modo_arrastre(k) == "radio" and llamadas == [True, False]
    assert lz.b.radio(k) == 5                             # el boceto del editor no se toca: se prueba en una copia


def test_arrastrar_una_linea_entre_dos_partes_y_soltar_no_resuelve_las_demas(monkeypatch):
    QApplication.instance() or QApplication([])

    def armar():
        b = Boceto()
        rects = _partes(b, 10)
        lin = b.agregar_linea((20, 5), (30, 5))           # de un rectángulo al siguiente: sus puntos, en dos partes
        b.agregar_restriccion("coincidente", [b.curvas[lin].p1, rects[0][1]])
        b.agregar_restriccion("coincidente", [b.curvas[lin].p2, rects[1][3]])
        lz = Lienzo(b, TablaParametros().evaluar, plano=g.Plano("XY"))
        lz.resolver()
        return lz, lin

    lz, lin = armar()
    gemelo, _ = armar()
    lz._ultimo = (25, 5)
    for y in (6, 7, 8):
        lz._mover_curva(lin, "mover", (25, y))            # sin vía rápida: el boceto entero en cada evento
    cuenta = _contar_grupos(monkeypatch)
    lz.resolver()                                         # soltar
    assert lz.resultado.ok and len(cuenta) <= 2           # antes, las 10 partes otra vez
    monkeypatch.undo()
    for p in gemelo.b.puntos:                             # el mismo boceto resuelto entero, sin nada guardado
        gemelo.b.puntos[p].x, gemelo.b.puntos[p].y = lz.b.coords(p)
    gemelo.resultado = None
    gemelo.resolver()
    assert gemelo.resultado.gdl == lz.resultado.gdl
    assert all(math.dist(gemelo.b.coords(p), lz.b.coords(p)) < 1e-9 for p in lz.b.puntos)
    assert gemelo.resultado.determinadas == lz.resultado.determinadas


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
