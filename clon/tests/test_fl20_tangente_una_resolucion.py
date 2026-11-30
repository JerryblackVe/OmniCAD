# -*- coding: utf-8 -*-
"""FL-20: agregar (o cambiar a) Tangente o Curvatura con el comando resuelve el boceto UNA vez. Antes
`acomodar_tangente` copiaba el boceto y lo resolvía (más veces si probaba otra semilla) y después el editor resolvía
otra vez; «Cambiar por» además probaba «sobra» (BOC-53) en otra copia. La API (`acomodar_tangente`,
`acomodar_segunda`) cumple solo la parte nueva, sin copia ni resolución entera. Mismo resultado geométrico."""
import math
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


def _contar(monkeypatch):
    llamadas, original = [], solver._resolver
    monkeypatch.setattr(solver, "_resolver", lambda *a, **k: (llamadas.append(1), original(*a, **k))[1])
    return llamadas


def _coords(b):
    return [c for p in sorted(b.puntos) for c in b.coords(p)] + [getattr(k, "radio", 0.0) for _, k in sorted(b.curvas.items())]


def _boceto(otra="circulo", piezas=4):
    """Un arco suelto, otra curva al lado (como en BOC-83) y `piezas` rectángulos acotados que no se tocan."""
    b = Boceto()
    for i in range(piezas):
        lados = b.agregar_rectangulo((60 * i, 50), (60 * i + 30, 70))
        b.agregar_cota("distancia", [lados[0]], "30")
    if otra == "union":         # B-512: arco chico y spline con un extremo común (Curvatura con semilla)
        j = b.agregar_punto(0, 0)
        sp = b.agregar_spline([(-5, 2), (-2, -1), j])
        return b, b.agregar_arco_centro((0, 0.5), j, (0.5, 0.5)), sp
    k = b.agregar_arco_centro((0, 0), (10, 0), (0, 10))
    o = {"circulo": lambda: b.agregar_circulo((24, 3), 8),
         "spline": lambda: b.agregar_spline([(14, -5), (18, 5), (14, 15)])}[otra]()
    return b, k, o


@pytest.mark.parametrize("tipo, otra", [("tangente", "circulo"), ("tangente", "spline"), ("curvatura", "union")])
def test_una_sola_resolucion_y_el_mismo_resultado(monkeypatch, tipo, otra):
    b, k, o = _boceto(otra)
    lz = _lienzo(b)
    antes = b.copia()
    arco = [b.coords(p) for p in b.curvas[k].puntos()]
    llamadas = _contar(monkeypatch)
    lz.set_herramienta("r_" + tipo)
    assert lz.aplicar_restriccion(tipo, [k, o])
    assert len(llamadas) == 1                                       # antes de FL-20: 2 o más
    antes.agregar_restriccion(tipo, [k, o])                         # el camino de la API: acomodar y resolver
    solver.acomodar_tangente(antes, [k, o], lz.valores_cotas())
    assert solver.resolver(antes, lz.valores_cotas()).ok and lz.resultado.ok
    assert _coords(b) == pytest.approx(_coords(antes), abs=1e-6)
    plano = [v for p in b.curvas[k].puntos() for v in b.coords(p)]     # approx no compara bien tuplas anidadas
    assert plano == pytest.approx([v for q in arco for v in q], abs=1e-6)   # el arco queda quieto
    if otra == "circulo":
        assert b.radio(o) == pytest.approx(8, abs=1e-6)             # BOC-83: no cambia el radio
        assert math.dist(b.coords(b.curvas[k].centro), b.coords(b.curvas[o].centro)) == pytest.approx(18, abs=1e-6)


def test_cambiar_por_tangente_una_sola_resolucion(monkeypatch):
    b, k, o = _boceto()
    b.curvas[o].radio = 10
    rid = b.agregar_restriccion("igual", [k, o])                    # ya se cumple: nada se mueve al abrir
    lz = _lienzo(b)
    llamadas = _contar(monkeypatch)
    assert lz.reemplazar_restriccion(rid, "tangente")
    assert len(llamadas) == 1                                       # antes: 3 (sobra en una copia, acomodar y editor)
    assert lz.resultado.ok and b.radio(o) == pytest.approx(10, abs=1e-6)
    assert b.coords(b.curvas[k].centro) == pytest.approx((0, 0))
    assert math.dist((0, 0), b.coords(b.curvas[o].centro)) == pytest.approx(20, abs=1e-6)


def test_cambiar_por_una_que_sobra_se_sigue_rechazando():
    """BOC-53, ahora mirando el resultado ya resuelto: el boceto vuelve a como estaba."""
    b = Boceto()
    l1, l2 = b.agregar_linea((0, 0), (30, 0)), b.agregar_linea((0, 10), (30, 10))
    b.agregar_restriccion("horizontal", [l1])
    b.agregar_restriccion("horizontal", [l2])
    rid = b.agregar_restriccion("igual", [l1, l2])
    lz = _lienzo(b)
    foto, tipos = _coords(b), {r: x.tipo for r, x in b.restricciones.items()}
    mensajes = []
    lz.mensaje.connect(mensajes.append)
    assert not lz.reemplazar_restriccion(rid, "paralela")
    assert lz.resultado.ok and _coords(b) == pytest.approx(foto)
    assert {r: x.tipo for r, x in b.restricciones.items()} == tipos
    assert "no quita ningún grado" in mensajes[-1]


@pytest.mark.parametrize("acomodar", ["tangente", "segunda"])
def test_la_api_acomoda_sin_copiar_ni_resolver_todo(monkeypatch, acomodar):
    b, k, o = _boceto()
    tipo = "tangente" if acomodar == "tangente" else "concentrica"
    b.agregar_restriccion(tipo, [k, o])
    llamadas = _contar(monkeypatch)
    monkeypatch.setattr(Boceto, "copia", lambda self: pytest.fail("no copia el boceto"))
    if acomodar == "tangente":
        solver.acomodar_tangente(b, [k, o], {})
    else:
        solver.acomodar_segunda(b, k, {})
    assert not llamadas                                             # antes: una resolución entera de la copia
    assert b.coords(b.curvas[k].centro) == pytest.approx((0, 0))    # el primero queda quieto
    d = math.dist(b.coords(b.curvas[k].centro), b.coords(b.curvas[o].centro))
    assert d == pytest.approx(18 if acomodar == "tangente" else 0, abs=1e-6)
