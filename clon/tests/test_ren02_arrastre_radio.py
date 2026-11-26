# -*- coding: utf-8 -*-
"""REN-02: arrastrar el radio de un círculo o un arco resuelve solo su parte del boceto (como arrastrar un punto); al
soltar se resuelve todo. Antes resolvía el boceto entero en cada evento del ratón (64 ms con 10 partes)."""
import math
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from omnicad.nucleo import geometria as g  # noqa: E402
from omnicad.restricciones import Boceto, solver  # noqa: E402
from omnicad.timeline.parametros import TablaParametros  # noqa: E402
from omnicad.ui.editor_boceto import Lienzo  # noqa: E402


def _lienzo(b):
    QApplication.instance() or QApplication([])
    lz = Lienzo(b, TablaParametros().evaluar, plano=g.Plano("XY"))
    lz.resolver()
    llamadas = []
    original = lz.resolver
    lz.resolver = lambda arrastrado=None, rapido=False, **kw: (llamadas.append(rapido), original(arrastrado, rapido, **kw))[1]
    return lz, llamadas


def _arrastrar_radio(lz, cid, radios):
    """Arrastra el borde de `cid` a la derecha de su centro (el de ese momento), un evento por radio de la lista."""
    assert lz._modo_arrastre(cid) == "radio"
    for r in radios:
        cx, cy = lz.b.coords(lz.b.curvas[cid].centro)
        lz._mover_curva(cid, "radio", (cx + r, cy))


def _soltar(lz):
    lz.resolver()
    assert lz.resultado.ok and lz.resultado.residuo_max < 1e-7


def test_igual_con_un_circulo_de_otra_parte_lo_acompana_y_lo_demas_no_se_toca():
    b = Boceto()
    lados = b.agregar_rectangulo((20, -5), (40, 5))
    b.agregar_cota("distancia", [lados[0]], "20")
    a = b.agregar_circulo((0, 0), 5)
    k = b.agregar_circulo((30, 0), 4)                     # adentro del rectángulo, tangente a su lado de arriba
    b.agregar_restriccion("tangente", [lados[2], k])
    b.agregar_restriccion("igual", [a, k])
    otra = b.agregar_rectangulo((60, 0), (70, 10))        # otra parte: no se toca
    lz, llamadas = _lienzo(b)
    antes = {p: lz.b.coords(p) for c in otra for p in lz.b.curvas[c].puntos()}
    _arrastrar_radio(lz, a, [5.5, 6, 6.5, 7])
    assert llamadas == [True] * 4
    assert lz.b.radio(a) == pytest.approx(7, abs=1e-3)        # el radio sigue al cursor
    assert lz.b.radio(k) == pytest.approx(lz.b.radio(a), abs=1e-3)
    assert {p: lz.b.coords(p) for c in otra for p in lz.b.curvas[c].puntos()} == antes
    _soltar(lz)
    assert lz.b.radio(k) == pytest.approx(lz.b.radio(a), abs=1e-7)


def test_tangente_a_una_linea_fija_mueve_el_centro_y_no_achica_el_radio():
    b = Boceto()
    piso = b.agregar_linea((-20, 0), (20, 0))
    b.agregar_restriccion("fijo", [piso])
    k = b.agregar_circulo((0, 5), 5)
    b.agregar_restriccion("tangente", [piso, k])
    lz, llamadas = _lienzo(b)
    _arrastrar_radio(lz, k, [6, 7, 8])
    assert llamadas == [True] * 3
    assert lz.b.radio(k) == pytest.approx(8, abs=1e-3)
    assert lz.b.coords(lz.b.curvas[k].centro)[1] == pytest.approx(8, abs=1e-3)
    _soltar(lz)
    assert lz.b.coords(lz.b.curvas[k].centro)[1] == pytest.approx(lz.b.radio(k), abs=1e-7)


def test_arco_concentrico_con_cota_de_diametro_en_un_boceto_ya_editado():
    b = Boceto()
    c = b.agregar_circulo((0, 0), 10)
    b.agregar_cota("diametro", [c], "20")
    arco = b.agregar_arco_centro((0, 0), (15, 0), (0, 15))
    b.agregar_restriccion("concentrica", [arco, c])
    lz, llamadas = _lienzo(b)
    lz._mover_punto(b.curvas[c].centro, (3, 2))           # una edición antes: mover el centro y soltar
    lz.resolver()
    llamadas.clear()
    _arrastrar_radio(lz, arco, [16, 17, 18])
    assert llamadas == [True] * 3
    assert lz.b.radio(arco) == pytest.approx(18, abs=1e-3)
    assert lz.b.radio(c) == pytest.approx(10, abs=1e-6)       # la cota de diámetro no se mueve
    _soltar(lz)
    assert lz.b.radio(c) == pytest.approx(10, abs=1e-9)
    assert lz.b.coords(lz.b.curvas[arco].centro) == pytest.approx(lz.b.coords(lz.b.curvas[c].centro), abs=1e-7)


def test_un_evento_hace_a_lo_sumo_dos_least_squares_con_diez_partes(monkeypatch):
    from scipy import optimize
    b = Boceto()
    for i in range(10):
        lados = b.agregar_rectangulo((30 * i, 0), (30 * i + 20, 10))
        b.agregar_cota("distancia", [lados[0]], "20")
        k = b.agregar_circulo((30 * i + 10, 5), 3)
        b.agregar_restriccion("concentrica", [k, b.agregar_circulo((30 * i + 10, 5), 2)])
    lz, _ = _lienzo(b)
    assert lz._modo_arrastre(k) == "radio"                # al apretar (una vez por arrastre, no por evento)
    cuenta = []
    original = optimize.least_squares
    monkeypatch.setattr(optimize, "least_squares", lambda *a, **kw: (cuenta.append(1), original(*a, **kw))[1])
    lz._mover_curva(k, "radio", (30 * 9 + 13.5, 5))
    assert 1 <= len(cuenta) <= 2 and lz.resultado.ok


def test_si_la_via_rapida_no_cumple_cae_al_camino_completo_sin_aviso(monkeypatch):
    b = Boceto()
    a = b.agregar_circulo((0, 0), 5)
    k = b.agregar_circulo((20, 0), 5)
    b.agregar_restriccion("igual", [a, k])
    lz, llamadas = _lienzo(b)
    gemelo, _ = _lienzo(Boceto.desde_dict(b.a_dict()))
    avisos = []
    lz.mensaje.connect(avisos.append)

    def falla(boceto, *a, **kw):                           # un intento fallido que deja el boceto estropeado
        for p in boceto.puntos.values():
            p.x += 3
        for c in boceto.curvas.values():
            c.radio = 99
        return solver.ResultadoSolver("inconsistente", 0, 1.0)
    monkeypatch.setattr(solver, "_resolver_arrastre", falla)
    _arrastrar_radio(lz, a, [7])
    assert llamadas == [True, False]
    assert lz.resultado.ok and lz.b.radio(k) == pytest.approx(lz.b.radio(a), abs=1e-7)
    assert not avisos
    gemelo._cambiar_radio(gemelo.b, a, 7)                 # el camino de antes: radio del cursor y resolución completa
    gemelo.resolver()
    assert _foto(lz) == pytest.approx(_foto(gemelo), abs=1e-9)


def _foto(lz):
    """Posiciones y radios de todo el boceto, en orden, para comparar dos lienzos gemelos."""
    return ([c for p in sorted(lz.b.puntos) for c in lz.b.coords(p)]
            + [getattr(lz.b.curvas[c], "radio", 0.0) for c in sorted(lz.b.curvas)])


def _acotado():
    """Círculo de centro fijo con un punto sobre él que cuelga de una línea de 10 mm desde (20, 0): radio de 10 a 30."""
    b = Boceto()
    k = b.agregar_circulo((0, 0), 15)
    b.agregar_restriccion("fijo", [b.curvas[k].centro])
    l = b.agregar_linea((20, 0), (13.125, math.sqrt(15 ** 2 - 13.125 ** 2)))
    b.agregar_restriccion("fijo", [b.curvas[l].p1])
    b.agregar_cota("distancia", [l], "10")
    b.agregar_restriccion("coincidente", [b.curvas[l].p2, k])
    return b, k


def _cadena():
    """Una parte de 45 puntos (más que `UMBRAL_VENTANA`): 21 líneas paralelas y un arco tangente a la primera."""
    b = Boceto()
    lineas = [b.agregar_linea((0, 3 * i), (10, 3 * i)) for i in range(21)]
    for a, c in zip(lineas, lineas[1:], strict=False):
        b.agregar_restriccion("paralela", [a, c])
    arco = b.agregar_arco_centro((5, -10), (15, -10), (5, 0))
    b.agregar_restriccion("tangente", [lineas[0], arco])
    return b, lineas, arco


def test_circulo_suelto_sin_restricciones():
    b = Boceto()
    k = b.agregar_circulo((0, 0), 5)
    lz, llamadas = _lienzo(b)
    _arrastrar_radio(lz, k, [6, 8])
    assert llamadas == [True, True] and lz.b.radio(k) == pytest.approx(8, abs=1e-3)
    _soltar(lz)
    assert lz.b.coords(b.curvas[k].centro) == pytest.approx((0, 0), abs=1e-9)


def test_radio_acotado_nunca_llega_a_cero_y_al_soltar_queda_resuelto():
    lz, llamadas = _lienzo(_acotado()[0])
    k = next(c for c in lz.b.curvas if hasattr(lz.b.curvas[c], "radio"))
    for r in (12, 8, 3, 0.5, 35):                         # por debajo del mínimo (10) y por encima del máximo (30)
        _arrastrar_radio(lz, k, [r])
        assert 9.999 < lz.b.radio(k) < 30.001
    assert llamadas == [True] * 5
    tras_arrastre = _foto(lz)
    _soltar(lz)
    assert _foto(lz) == pytest.approx(tras_arrastre, abs=1e-6)  # el camino completo no tiene nada que corregir


def test_arco_en_una_parte_de_mas_de_40_puntos(monkeypatch):
    from scipy import optimize
    b, lineas, arco = _cadena()
    lz, llamadas = _lienzo(b)
    assert len(b.puntos) > solver.UMBRAL_VENTANA
    _arrastrar_radio(lz, arco, [11, 12])
    cuenta = []
    original = optimize.least_squares
    monkeypatch.setattr(optimize, "least_squares", lambda *a, **kw: (cuenta.append(1), original(*a, **kw))[1])
    cx, cy = lz.b.coords(lz.b.curvas[arco].centro)
    lz._mover_curva(arco, "radio", (cx + 13, cy))         # un evento (sin `_modo_arrastre`, que es de al apretar)
    assert llamadas == [True] * 3 and 1 <= len(cuenta) <= 2
    assert 12.5 < lz.b.radio(arco) < 13.001                # crece hacia el cursor; la tangente corre el centro
    _soltar(lz)


def test_esc_en_pleno_arrastre_deja_el_boceto_y_el_arrastre_de_punto_siguiente_como_antes():
    b, lineas, arco = _cadena()
    lz, _ = _lienzo(b)
    gemelo, _ = _lienzo(_cadena()[0])
    antes = lz.b.a_dict()
    lz._empezar_arrastre(arco, lz.a_px(15, -10))
    assert lz._arrastre[2] == "radio"
    _arrastrar_radio(lz, arco, [11, 12, 13])
    lz.cancelar()                                         # Esc
    assert lz.b.a_dict() == antes
    for lienzo in (lz, gemelo):
        pid = lienzo.b.curvas[lineas[20]].p2
        for i in range(1, 4):
            lienzo._mover_punto(pid, (10 + i, 60 + 2 * i))
    assert _foto(lz) == pytest.approx(_foto(gemelo), abs=1e-9)


def test_como_usuario_arrastrar_el_borde_soltar_y_deshacer():
    app = QApplication.instance() or QApplication([])
    b = Boceto()
    a = b.agregar_circulo((0, 0), 10)
    k = b.agregar_circulo((40, 0), 10)
    b.agregar_restriccion("igual", [a, k])
    lz = Lienzo(b, TablaParametros().evaluar)
    lz.resize(800, 600)
    lz.ajustar_grilla = False
    lz.show()
    lz.resolver()
    lz.encuadrar()
    app.processEvents()
    antes = lz.b.a_dict()

    def raton(tipo, x, y, boton, botones):
        pos = lz.a_px(x, y)
        QApplication.sendEvent(lz, QMouseEvent(tipo, pos, pos, boton, botones, Qt.NoModifier))

    raton(QEvent.MouseMove, 10, 0, Qt.NoButton, Qt.NoButton)
    raton(QEvent.MouseButtonPress, 10, 0, Qt.LeftButton, Qt.LeftButton)
    assert lz._arrastre is not None and lz._arrastre[1] == a and lz._arrastre[2] == "radio"
    for x in (11, 12, 13, 14):
        raton(QEvent.MouseMove, x, 0, Qt.NoButton, Qt.LeftButton)
        assert lz.b.radio(k) == pytest.approx(x, abs=1e-2)      # el «igual» lo sigue mientras arrastra
        assert lz.inf_lista == [] and lz.inferencia is None     # sin ayudas de enganche: no rehace su índice
    raton(QEvent.MouseButtonRelease, 14, 0, Qt.LeftButton, Qt.NoButton)
    assert lz.resultado.ok and lz.b.radio(a) == pytest.approx(14, abs=1e-2)
    assert lz.b.radio(k) == pytest.approx(lz.b.radio(a), abs=1e-7)
    assert math.dist(lz.b.coords(lz.b.curvas[a].centro), (0, 0)) < 1e-6
    lz.deshacer()
    assert lz.b.a_dict() == antes
    lz.close()
    lz.deleteLater()
    app.processEvents()
