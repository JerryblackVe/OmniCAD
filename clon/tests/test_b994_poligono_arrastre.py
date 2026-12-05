"""B-994: arrastrar un vértice de un polígono circunscrito sin cotas lo achicaba a un punto (radio 0), con Rust y sin
Rust. Las tangencias y los lados iguales repetían lo que ya dice el polígono regular: al linealizar no coincidían y el
primer paso de LM lo pagaba escalando todo alrededor del vértice arrastrado. Ahora el polígono sigue al cursor sin
colapsar, como el inscrito."""
import math

import pytest

from omnicad import nativo
from omnicad.restricciones import Boceto, resolver
from omnicad.restricciones import solver as S
from omnicad.restricciones.boceto_crear import agregar_poligono


@pytest.mark.parametrize("con_rust", [True, False])
@pytest.mark.parametrize("paso, veces", [((0.7, -0.4), 8), ((2, 1), 10), ((-3, 0), 5)])
def test_b994_arrastrar_vertice_no_colapsa(paso, veces, con_rust, monkeypatch):
    if con_rust and not hasattr(nativo.disponible(), "CintaBoceto"):
        pytest.skip("sin el módulo Rust")
    if not con_rust:
        monkeypatch.setenv("OMNICAD_SIN_RUST", "1")
    b = Boceto()
    ls, cid = agregar_poligono(b, (0, 0), 40, 6, 0, circunscrito=True)
    assert (S._Sistema(b, {})._cinta is not None) == con_rust
    previo = resolver(b, {})
    pid = b.curvas[ls[0]].p1
    referencia = S.foto(b)
    x0, y0 = b.coords(pid)
    for i in range(veces):
        cursor = (x0 + paso[0] * (i + 1), y0 + paso[1] * (i + 1))
        b.puntos[pid].x, b.puntos[pid].y = cursor
        previo = resolver(b, {}, arrastrado=pid, previo=previo, referencia=referencia)
        assert previo.ok
        assert b.curvas[cid].radio > 30                      # antes: 16,9 en el primer evento y 0 al tercero
        assert b.coords(pid) == pytest.approx(cursor, abs=1e-3)
    assert resolver(b, {}).ok                                # soltar
    c = b.curvas[cid]
    assert c.radio > 30
    lados = [math.dist(*(b.coords(p) for p in b.curvas[ln].puntos())) for ln in ls]
    assert lados == pytest.approx([2 * c.radio * math.tan(math.pi / 6)] * 6, abs=1e-6)     # regular y tangente
    assert all(math.dist(b.coords(p), b.coords(c.centro)) == pytest.approx(c.radio / math.cos(math.pi / 6), abs=1e-6)
               for ln in ls for p in b.curvas[ln].puntos())


def test_b994_poligono_sin_circulo_sigue_regular():
    # Sin círculo tangente, el centro del polígono es una incógnita auxiliar (la otra rama de `_poligono`).
    b = Boceto()
    ps = [b.agregar_punto(*q) for q in [(0, 0), (30, 2), (35, 30), (8, 36), (-6, 15)]]
    ls = [b.agregar_linea(ps[k], ps[(k + 1) % 5]) for k in range(5)]
    b.agregar_restriccion("poligono", ls)
    assert resolver(b, {}).ok
    lados = [math.dist(*(b.coords(p) for p in b.curvas[ln].puntos())) for ln in ls]
    assert lados == pytest.approx([lados[0]] * 5, abs=1e-6) and lados[0] > 10


@pytest.mark.parametrize("con_rust", [True, False])
@pytest.mark.parametrize("borradas", [(3,), (0,), (1, 4)], ids=["lado3", "lado0", "dos"])
def test_b998_sin_alguna_tangencia_tampoco_colapsa(borradas, con_rust, monkeypatch):
    # B-998: con las tangencias que quedan (3 o más) el círculo sigue siendo el del polígono: arrastrar un vértice no
    # lo achica a un punto, como con todas (B-994)
    if con_rust and not hasattr(nativo.disponible(), "CintaBoceto"):
        pytest.skip("sin el módulo Rust")
    if not con_rust:
        monkeypatch.setenv("OMNICAD_SIN_RUST", "1")
    b = Boceto()
    ls, cid = agregar_poligono(b, (0, 0), 40, 6, 0, circunscrito=True)
    for k in borradas:
        b.eliminar(next(r.id for r in b.restricciones.values() if r.tipo == "tangente" and ls[k] in r.entidades))
    previo = resolver(b, {})
    pid = b.curvas[ls[0]].p1
    referencia = S.foto(b)
    x0, y0 = b.coords(pid)
    for i in range(10):
        cursor = (x0 + 2 * (i + 1), y0 + (i + 1))
        b.puntos[pid].x, b.puntos[pid].y = cursor
        previo = resolver(b, {}, arrastrado=pid, previo=previo, referencia=referencia)
        assert previo.ok
        assert b.curvas[cid].radio > 30                      # antes: radio 0 desde el primer evento
        assert b.coords(pid) == pytest.approx(cursor, abs=1e-3)
    assert resolver(b, {}).ok
    c = b.curvas[cid]
    lados = [math.dist(*(b.coords(p) for p in b.curvas[ln].puntos())) for ln in ls]
    assert lados == pytest.approx([2 * c.radio * math.tan(math.pi / 6)] * 6, abs=1e-6)


def test_b998_circulo_tangente_desde_afuera_no_es_el_del_poligono():
    # Un círculo afuera del cuadrado, tangente a 3 lados (x = 10, y = ±10), no es su círculo (su colapso es B-1049).
    b = Boceto()
    ps = [b.agregar_punto(*q) for q in [(-10, -10), (10, -10), (10, 10), (-10, 10)]]
    ls = [b.agregar_linea(ps[k], ps[(k + 1) % 4]) for k in range(4)]
    b.agregar_restriccion("poligono", ls)
    cid = b.agregar_circulo((20, 0), 10)
    for k in (0, 1, 2):
        b.agregar_restriccion("tangente", [ls[k], cid])
    assert S._Sistema(b, {})._circulo_poligono == {}
