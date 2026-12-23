# -*- coding: utf-8 -*-
"""B-2081: tras tirar de la madre de un desfase de spline, Ctrl+Z y Ctrl+Y dejaban la app colgada: al rehacer la copia del desfase
(B-711) se reescribía en el lugar un diccionario compartido con las fotos de Deshacer, la forma restaurada ya no se
reconocía y caía al sistema entero, que no termina."""
import copy
import math
import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from omnicad.io_archivos import proyecto  # noqa: E402
from omnicad.nucleo import geometria as g  # noqa: E402
from omnicad.restricciones import Boceto  # noqa: E402
from omnicad.restricciones import solver as S  # noqa: E402
from omnicad.timeline.documento import Documento  # noqa: E402
from omnicad.timeline.operaciones import OpBoceto  # noqa: E402
from omnicad.timeline.parametros import TablaParametros  # noqa: E402
from omnicad.ui.editor_boceto import Lienzo  # noqa: E402


def _boceto(n, desfase=True):
    b = Boceto()
    madre = b.agregar_spline([(i * 2.0, 10 * math.sin(i * 0.15)) for i in range(n)])
    if desfase:
        b.desfase(madre, 3)
    return b, madre


def _forma(b):
    return {p: b.coords(p) for p in b.puntos}


def _igual(a, z):
    return a.keys() == z.keys() and all(math.dist(a[p], z[p]) < 1e-3 for p in a)


@pytest.fixture
def sin_sistema_entero(monkeypatch):
    """El tope de tiempo (también en Windows): la vía que se colgaba falla en el acto en vez de trabar la suite."""
    original = S._afinar_parte

    def afinar(boceto, valores, parte, arrastrado, menor_cambio, fijos, desfases=None):
        assert desfases or arrastrado is not None or not any(r.tipo == "desfase" for r in parte["restricciones"]), \
            "la copia del desfase no se reconoció: cae al sistema entero, que no termina"
        return original(boceto, valores, parte, arrastrado, menor_cambio, fijos, desfases=desfases)

    monkeypatch.setattr(S, "_afinar_parte", afinar)


def test_rehacer_la_copia_no_cambia_una_foto_ya_tomada():
    b, madre = _boceto(40)
    cota = next(k for k, c in b.cotas.items() if c.tipo == "desfase")
    assert S.resolver(b, {cota: 3.0}).ok
    foto = b.a_dict()
    antes, puntos = copy.deepcopy(foto), len(b.puntos)
    b.puntos[b.curvas[madre].pts[20]].y += 8          # como el arrastre: la copia queda lejos de la desfasada exacta
    assert S.resolver(b, {cota: 3.0}).ok
    assert len(b.puntos) != puntos, "tenía que rehacer la copia (B-711)"
    assert foto == antes


@pytest.mark.parametrize("n, desfase", [(40, True), (150, True), (40, False)])
def test_tirar_deshacer_rehacer_y_abrir(sin_sistema_entero, tmp_path, n, desfase):
    app = QApplication.instance() or QApplication([])
    b, madre = _boceto(n, desfase)
    lz = Lienzo(b, TablaParametros().evaluar, plano=g.Plano("XY"))
    assert lz.resolver().ok
    pid = b.curvas[madre].pts[n // 2]
    x, y = b.coords(pid)
    antes = _forma(b)
    lz._empezar_arrastre(pid, QPointF(0, 0))
    for i in range(1, 9):
        lz._mover_punto(pid, (x, y + i))
        lz._movio = True
    lz._terminar_arrastre()
    while lz._soltando is not None:
        app.processEvents()
    soltada = _forma(lz.b)
    assert not _igual(antes, soltada)
    for _vez in range(3):
        for paso, esperada in ((lz.deshacer, antes), (lz.rehacer, soltada)):
            t = time.perf_counter()
            paso()
            assert time.perf_counter() - t < 2.0 and lz.resultado.ok       # medido: 8 a 81 ms
            assert _igual(esperada, _forma(lz.b))

    doc, ruta = Documento(), tmp_path / "soltada.omnicad"
    doc.agregar(OpBoceto("o1", "Boceto1", boceto=lz.b))
    proyecto.guardar(doc, ruta)
    leido = proyecto.abrir(ruta)
    leido = leido[0] if isinstance(leido, tuple) else leido
    assert _igual(soltada, _forma(next(iter(leido.estado_final.bocetos.values())).boceto))
