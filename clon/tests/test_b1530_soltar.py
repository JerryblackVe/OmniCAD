# -*- coding: utf-8 -*-
"""B-1530: al soltar un arrastre que movía la madre de un desfase de spline, la forma quedaba donde el último evento cortó
(a 0,6 mm con 150 puntos): `resolver` no la movía. Ahora termina de acomodarse de a tandas, sin trabar la ventana."""
import math
import os

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from omnicad.nucleo import geometria as g  # noqa: E402
from omnicad.restricciones import Boceto  # noqa: E402
from omnicad.restricciones import solver as S  # noqa: E402
from omnicad.restricciones import solver_desfase as SD  # noqa: E402
from omnicad.timeline.parametros import TablaParametros  # noqa: E402
from omnicad.ui.editor_boceto import Lienzo  # noqa: E402


@pytest.fixture(autouse=True)
def _copia_que_tira(monkeypatch):
    """Las tandas quedan cuando la copia tira de su madre y el evento corta. La suelta ya no tira (B-2063): acá se la
    trata como sujeta para seguir probando el mecanismo (lo usan las sujetas de bocetos grandes)."""
    monkeypatch.setattr(S, "_copias_sueltas", lambda *a: [])


def _arrastrado(n=40, soltar=True, tiron=8.0):
    """Boceto ya modificado (cambio de cota) y un tirón del punto medio de la madre en 8 eventos."""
    app = QApplication.instance() or QApplication([])
    b = Boceto()
    madre = b.agregar_spline([(i * 2.0, 10 * math.sin(i * 0.15)) for i in range(n)])
    b.desfase(madre, 3)
    lz = Lienzo(b, TablaParametros().evaluar, plano=g.Plano("XY"))
    next(c for c in b.cotas.values() if c.tipo == "desfase").expresion = "3.5"
    assert lz.resolver().ok
    pid = b.curvas[madre].pts[n // 2]
    antes = b.a_dict()
    x, y = b.coords(pid)
    lz._empezar_arrastre(pid, QPointF(0, 0))
    for i in range(1, 9):
        lz._mover_punto(pid, (x, y + tiron * i / 8))
        lz._movio = True
    if soltar:
        lz._terminar_arrastre()
    return app, lz, madre, pid, antes, (x, y + tiron)


def _esperar(app, lz):
    for vueltas in range(2000):
        if getattr(lz, "_soltando", None) is None:
            return vueltas
        app.processEvents()
    raise AssertionError("no terminó de acomodarse")


def _madre(lz, madre):
    return np.array([lz.b.coords(p) for p in lz.b.curvas[madre].pts])


def _quieto_hasta_el_final(lz, pid, cursor):
    """La referencia: con el botón apretado y el ratón quieto, eventos hasta que ya no falta nada; después soltar."""
    for _ in range(100):
        lz._mover_punto(pid, cursor)
        if "sigue" not in lz.resultado.hess_desfase:
            break
    lz._terminar_arrastre()


def test_al_soltar_la_forma_queda_convergida():
    app, lz, madre, pid, antes, cursor = _arrastrado(150, soltar=False)
    _quieto_hasta_el_final(lz, pid, cursor)
    referencia = _madre(lz, madre)

    app, lz, madre, pid, antes, cursor = _arrastrado(150, soltar=False)
    al_soltar, pasos = _madre(lz, madre), len(lz.historial)
    xy_antes = {p["id"]: (p["x"], p["y"]) for p in antes["puntos"]}
    antes_madre = np.array([xy_antes[p] for p in lz.b.curvas[madre].pts])
    lz._terminar_arrastre()
    vueltas = _esperar(app, lz)
    assert np.abs(al_soltar - referencia).max() > 0.1               # sin las tandas quedaba acá
    assert np.abs(_madre(lz, madre) - referencia).max() < 1e-3
    assert vueltas > 1                                              # de a tandas, no de un saque
    assert lz.resultado.ok and len(lz.historial) == pasos           # sigue siendo un solo paso
    assert lz.historial[-1] == antes
    lz.deshacer()                                                   # la copia la remuestrea el `resolver`, como siempre
    assert np.abs(_madre(lz, madre) - antes_madre).max() < 1e-6


def test_si_converge_en_el_arrastre_soltar_resuelve_como_siempre():
    app, lz, madre, pid, antes, cursor = _arrastrado(12, tiron=0.1)
    assert lz._soltando is None and lz.resultado.ok and lz.resultado.gdl > 0


def _clic(lz, _madre_, _pid):
    lz.mousePressEvent(QMouseEvent(QEvent.MouseButtonPress, QPointF(5, 5), QPointF(5, 5), Qt.LeftButton, Qt.LeftButton,
                                   Qt.NoModifier))


CAMBIOS = {
    "otro arrastre o clic": _clic,
    "otra herramienta": lambda lz, m, p: lz.set_herramienta("linea"),
    "terminar boceto": lambda lz, m, p: lz.confirmar_texto_pendiente(),
    "dibujar": lambda lz, m, p: lz.aplicar_cambio(lambda: lz.b.agregar_linea((0, 40), (10, 40))),
    "editar la cota": lambda lz, m, p: lz.aplicar_cambio(
        lambda: setattr(next(c for c in lz.b.cotas.values() if c.tipo == "desfase"), "expresion", "4")),
    "sin pasar por resolver": lambda lz, m, p: setattr(lz.b.puntos[p], "y", 20.0),
}


@pytest.mark.parametrize("cambio", CAMBIOS)
def test_un_cambio_antes_de_que_termine_corta_las_tandas(monkeypatch, cambio):
    monkeypatch.setattr(SD, "MAX_PASOS_ARRASTRE", 3)
    app, lz, madre, pid, antes, cursor = _arrastrado()
    assert lz._soltando is not None
    CAMBIOS[cambio](lz, madre, pid)
    if cambio == "sin pasar por resolver":
        app.processEvents()
        assert lz.b.coords(pid)[1] == pytest.approx(20.0, abs=1e-3)     # la tanda pendiente no pisa lo cambiado
    assert lz._soltando is None
    quedo = lz.b.a_dict()
    for _ in range(5):
        app.processEvents()
    assert lz.b.a_dict() == quedo and lz.resultado.ok


def test_deshacer_y_rehacer_en_plena_tanda(monkeypatch):
    monkeypatch.setattr(SD, "MAX_PASOS_ARRASTRE", 3)
    # tirón chico: con 8 mm, Rehacer cae al sistema entero y no termina (pasa igual sin las tandas; fila aparte)
    app, lz, madre, pid, antes, cursor = _arrastrado(tiron=1.0)
    assert lz._soltando is not None
    app.processEvents()                               # con una tanda ya corrida
    lz.deshacer()
    assert lz._soltando is None and lz.b.a_dict() == antes
    app.processEvents()
    assert lz.b.a_dict() == antes
    lz.rehacer()
    assert lz.resultado.ok and lz.b.coords(pid)[1] == pytest.approx(cursor[1], abs=0.1)


def test_esc_y_cerrar_no_dejan_la_forma_a_medias(monkeypatch):
    monkeypatch.setattr(SD, "MAX_PASOS_ARRASTRE", 3)
    app, lz, madre, pid, antes, cursor = _arrastrado()
    lz.cancelar()                                     # Esc: no toca la geometría y las tandas siguen
    assert lz._soltando is not None
    _esperar(app, lz)
    assert lz.resultado.ok

    app, lz, madre, pid, antes, cursor = _arrastrado()
    lz.show()
    assert lz._soltando is not None
    lz.hide()                                         # salir del boceto: ni una tanda más sobre lo ya entregado
    assert lz._soltando is None


def test_si_no_converge_para_en_el_tope_y_si_falla_no_avisa(monkeypatch):
    monkeypatch.setattr(SD, "MAX_PASOS_ARRASTRE", 3)
    monkeypatch.setattr(SD, "MAX_PASOS_SOLTAR", 2)
    app, lz, madre, pid, antes, cursor = _arrastrado()
    mensajes = []
    lz.mensaje.connect(mensajes.append)
    assert _esperar(app, lz) <= 3 and lz.resultado.ok

    app, lz, madre, pid, antes, cursor = _arrastrado()
    lz.mensaje.connect(mensajes.append)

    def romper(_plazo):
        raise ValueError("falla la vía")

    lz._soltando[0] = romper
    _esperar(app, lz)
    assert lz.resultado.ok and not mensajes
