"""B-1057: el diagnóstico de lo que choca y de lo que sobra corre en un hilo aparte. Su cierre no puede guardar el editor
(un QWidget): si el hilo es el último en soltarlo, el editor se destruye en ese hilo y Qt se cae con «Segmentation fault»
(la pila del 22/12: `temas.aplicar_a_app` en el hilo principal y `restricciones_redundantes` en el del diagnóstico)."""
import os
import threading

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from omnicad.nucleo import geometria as geo  # noqa: E402
from omnicad.restricciones import Boceto  # noqa: E402
from omnicad.timeline.parametros import TablaParametros  # noqa: E402
from omnicad.ui import editor_boceto  # noqa: E402


def _cerrar(lz):
    lz._t_redundantes.stop()
    lz._t_diagnostico.stop()
    lz.close()
    lz.deleteLater()
    QApplication.instance().processEvents()


def _lienzo():
    QApplication.instance() or QApplication([])
    b = Boceto()
    a = b.agregar_linea((0, 0), (10, 1))
    c = b.agregar_linea((0, 5), (10, 6))
    b.agregar_restriccion("horizontal", [a])
    b.agregar_restriccion("paralela", [a, c])
    b.agregar_restriccion("horizontal", [c])        # sobra: ya son paralelas
    lz = editor_boceto.Lienzo(b, TablaParametros().evaluar, plano=geo.Plano("XY"))
    lz.resize(400, 300)
    return lz


@pytest.mark.parametrize("diagnostico", ["redundantes", "conflictos"])
def test_el_hilo_del_diagnostico_no_retiene_el_editor(diagnostico, monkeypatch):
    lz = _lienzo()
    lz._redundantes = lz._conflictos = lz._diag_red = lz._diagnostico = None      # que el pedido arranque un hilo nuevo
    lz._arrastre = None
    hilos = []

    class _Hilo:        # no arranca: solo anota la función que correría en el hilo
        def __init__(self, target, daemon):
            hilos.append(target)

        def start(self):
            pass
    monkeypatch.setattr(threading, "Thread", _Hilo)
    (lz.redundantes_sin_esperar if diagnostico == "redundantes" else lz.conflictos_sin_esperar)()
    assert len(hilos) == 1, "no arrancó su hilo"
    correr = hilos[0]
    assert "self" not in correr.__code__.co_freevars         # tampoco la lambda de «cancelar», que comparte sus variables
    assert all(c.cell_contents is not lz for c in correr.__closure__)
    _cerrar(lz)


def test_la_generacion_sigue_contando_con_la_celda():
    lz = _lienzo()
    n = lz._generacion
    lz._generacion += 1
    assert lz._generacion == n + 1 == lz._gen_celda[0]
    _cerrar(lz)
