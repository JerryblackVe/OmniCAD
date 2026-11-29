"""B-906: `bench_fluidez._responde` no espera un tic del reloj (`QTest.qWait`) cuando el bucle de eventos ya respondió.
En Windows ese tic son 15,6 ms que se sumaban a cada evento medido de los escenarios de arrastre."""
import importlib.util
import types
from pathlib import Path

import pytest

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

RAIZ = Path(__file__).resolve().parents[2]


def _banco():
    spec = importlib.util.spec_from_file_location("bench_fluidez_b906", RAIZ / "scripts" / "bench_fluidez.py")
    banco = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(banco)
    return banco


def test_responde_no_espera_un_tic_si_el_bucle_esta_libre():
    QApplication.instance() or QApplication([])
    banco = _banco()
    esperas = []
    # Lo que `_cargar_ui` pone en el módulo, sin abrir la ventana del arnés.
    banco.QTimer, banco.QApplication = QTimer, QApplication
    banco.QTest = types.SimpleNamespace(qWait=lambda ms: esperas.append(ms) or QApplication.processEvents())
    banco.A = types.SimpleNamespace(ERRORES=[])
    banco.sonda = types.SimpleNamespace(BLOQUEOS=[])
    for _ in range(5):
        banco._responde()
    assert esperas == []
    banco.A.ERRORES.append("excepción en un slot")    # el camino corto sigue avisando los errores de la ventana
    with pytest.raises(RuntimeError, match="excepción en un slot"):
        banco._responde()
