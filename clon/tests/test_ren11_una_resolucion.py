# -*- coding: utf-8 -*-
"""REN-11: agregar (o cambiar a) Concéntrica, Punto medio o Igual con el comando resuelve el boceto UNA vez. Antes
`acomodar_segunda` copiaba el boceto y lo resolvía con la primera figura fija, y después el editor resolvía otra vez.
Ahora la primera queda quieta dentro de la única resolución (`solver.resolver(quieta=)`), con el mismo resultado."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from omnicad.restricciones import Boceto, solver  # noqa: E402
from omnicad.timeline.parametros import TablaParametros  # noqa: E402


def _lienzo(b):
    from omnicad.ui import editor_boceto
    QApplication.instance() or QApplication([])
    lz = editor_boceto.Lienzo(b, TablaParametros().evaluar)
    lz.resolver()
    return lz


def _piezas(n=5):
    """`n` piezas independientes (rectángulo acotado con un círculo adentro, con su radio) y dos círculos sueltos."""
    b = Boceto()
    for i in range(n):
        lados = b.agregar_rectangulo((60 * i, 0), (60 * i + 30, 20))
        b.agregar_cota("distancia", [lados[0]], "30")
        c = b.agregar_circulo((60 * i + 15, 10), 4)
        b.agregar_cota("radio", [c], "4")
    return b, b.agregar_circulo((0, 80), 10), b.agregar_circulo((40, 85), 6)


def _contar(monkeypatch):
    llamadas, original = [], solver._resolver
    monkeypatch.setattr(solver, "_resolver", lambda *a, **k: (llamadas.append(1), original(*a, **k))[1])
    return llamadas


def _como_antes(b, tipo, ents, valores):
    """El camino de antes de REN-11: agregar, `acomodar_segunda` (copia + resolución) y resolver todo."""
    b.agregar_restriccion(tipo, ents)
    solver.acomodar_segunda(b, ents[0], valores)
    return solver.resolver(b, valores)


def _coords(b):
    return [c for p in sorted(b.puntos) for c in b.coords(p)] + [getattr(k, "radio", 0.0) for _, k in sorted(b.curvas.items())]


@pytest.mark.parametrize("tipo", ["igual", "concentrica"])
def test_una_sola_resolucion_y_el_mismo_resultado(monkeypatch, tipo):
    b, c1, c2 = _piezas()
    lz = _lienzo(b)
    antes = b.copia()
    llamadas = _contar(monkeypatch)
    lz.set_herramienta("r_" + tipo)
    assert lz.aplicar_restriccion(tipo, [c2, c1])
    assert len(llamadas) == 1                         # antes de REN-11: 2
    viejo = _como_antes(antes, tipo, [c2, c1], lz.valores_cotas())
    assert lz.resultado.ok and viejo.ok and lz.resultado.gdl == viejo.gdl
    assert _coords(b) == pytest.approx(_coords(antes), abs=1e-6)
    assert b.coords(b.curvas[c2].centro) == pytest.approx((40, 85))      # B-657: la primera queda quieta


def test_si_la_primera_no_puede_quedar_quieta_reparte_el_solver():
    """La segunda tiene su radio acotado: con la primera fija no se cumple, así que la parte vuelve a como estaba y
    el solver cambia la primera (como antes, cuando la prueba en la copia fallaba)."""
    b, c1, c2 = _piezas(1)
    b.agregar_cota("radio", [c1], "10")
    lz = _lienzo(b)
    lz.set_herramienta("r_igual")
    assert lz.aplicar_restriccion("igual", [c2, c1])
    assert lz.resultado.ok
    assert (b.curvas[c1].radio, b.curvas[c2].radio) == pytest.approx((10, 10))
    assert b.coords(b.curvas[c1].centro) == pytest.approx((0, 80))


def test_la_restriccion_que_deja_el_boceto_en_conflicto_se_sigue_rechazando():
    b, c1, c2 = _piezas(1)
    b.agregar_cota("radio", [c1], "10")
    b.agregar_cota("radio", [c2], "6")
    lz = _lienzo(b)
    foto = _coords(b)
    mensajes = []
    lz.mensaje.connect(mensajes.append)
    lz.set_herramienta("r_igual")
    assert not lz.aplicar_restriccion("igual", [c2, c1])
    assert lz.resultado.ok and _coords(b) == pytest.approx(foto)
    assert not any(r.tipo == "igual" for r in b.restricciones.values())
    assert "conflicto" in mensajes[-1]


def test_cambiar_por_igual_sin_la_resolucion_de_la_copia(monkeypatch):
    """B-663 por el menú «Cambiar por»: mismo camino. La prueba de «sobra» (BOC-53) mira el resultado ya resuelto
    (FL-20; antes, en una copia: 2, y antes de REN-11, 3)."""
    b, c1, c2 = _piezas(2)
    rid = b.agregar_restriccion("concentrica", [c2, c1])
    lz = _lienzo(b)
    llamadas = _contar(monkeypatch)
    assert lz.reemplazar_restriccion(rid, "igual")
    assert len(llamadas) == 1
    assert lz.resultado.ok and b.curvas[c1].radio == pytest.approx(b.curvas[c2].radio)
