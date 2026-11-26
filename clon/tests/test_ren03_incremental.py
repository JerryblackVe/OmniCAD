# -*- coding: utf-8 -*-
"""REN-03: al editar un boceto se resuelven solo las partes que cambiaron; las demás reusan el resultado anterior
(`ResultadoSolver.por_grupo`, por firma). El resultado tiene que ser el mismo que resolver todo de nuevo."""
import math
import os
import random

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from omnicad.nucleo import geometria as g  # noqa: E402
from omnicad.restricciones import Boceto, solver  # noqa: E402
from omnicad.timeline.parametros import TablaParametros  # noqa: E402
from omnicad.ui.editor_boceto import Lienzo  # noqa: E402


def _boceto(partes=6):
    """`partes` piezas independientes (rectángulo acotado + círculo tangente con su radio), un patrón de círculos
    (las copias atadas con `mismo_radio`) y una línea suelta."""
    b = Boceto()
    for i in range(partes):
        lados = b.agregar_rectangulo((60 * i, 0), (60 * i + 30, 20))
        b.agregar_cota("distancia", [lados[0]], "30")
        c = b.agregar_circulo((60 * i + 15, 14), 4 + i % 3)
        b.agregar_restriccion("tangente", [lados[2], c])
        b.agregar_cota("radio", [c], str(4 + i % 3))
    k = b.agregar_circulo((0, 80), 3)
    b.agregar_cota("radio", [k], "3")
    b.patron_rectangular([k], 3, 40)
    b.agregar_linea((0, -40), (20, -45))
    return b


def _boceto_completo():
    """`_boceto(3)` más un ejemplo de cada vínculo que entra a la firma: arco, spline con su desfase (B-711:
    `refinar_desfases`), simetría, patrón circular, línea fija, círculo desfasado y cota de ángulo."""
    b = _boceto(3)
    b.agregar_cota("radio", [b.agregar_arco_3_puntos((200, 0), (210, 8), (220, 0))], "9")
    s = b.agregar_spline([(300, 0), (310, 10), (320, 5), (330, 15), (340, 0)])
    extremos = [b.curvas[s].pts[0], b.curvas[s].pts[-1]]
    b.agregar_restriccion("horizontal", extremos)
    b.agregar_cota("distancia", extremos, "40")
    b.desfasar(s, 3, punto_lado=(320, 30))
    eje = b.agregar_linea((400, -20), (400, 20))
    b.agregar_restriccion("vertical", [eje])
    l1 = b.agregar_linea((405, 0), (415, 8))
    b.agregar_restriccion("simetrica", [l1, b.agregar_linea((395, 0), (385, 8)), eje])
    b.agregar_cota("distancia", [l1], "12")
    k = b.agregar_circulo((500, 10), 2)
    b.agregar_cota("radio", [k], "2")
    b.patron_circular([k], (500, 0), 5)
    f = b.agregar_linea((600, 0), (610, 5))
    b.agregar_restriccion("fijo", [f])
    b.agregar_restriccion("perpendicular", [f, b.agregar_linea((610, 5), (625, 9))])
    c = b.agregar_circulo((700, 0), 6)
    b.agregar_cota("radio", [c], "6")
    b.desfasar(c, 2, punto_lado=(710, 0))
    b.agregar_cota("angulo", [b.agregar_linea((800, 0), (820, 4)), b.agregar_linea((800, 10), (820, 12))], "10")
    return b


def _valores(b):
    return {k.id: float(k.expresion) for k in b.cotas.values()}


def _igual(b1, r1, b2, r2):
    assert (r1.estado, r1.gdl, r1.determinadas, r1.mensaje) == (r2.estado, r2.gdl, r2.determinadas, r2.mensaje)
    assert b1.puntos.keys() == b2.puntos.keys() and b1.curvas.keys() == b2.curvas.keys()
    assert max((math.dist(b1.coords(p), b2.coords(p)) for p in b1.puntos), default=0) < 1e-9
    for c, k in b1.curvas.items():
        for a in ("radio", "radio_menor"):
            if hasattr(k, a):
                assert abs(getattr(k, a) - getattr(b2.curvas[c], a)) < 1e-9


def _contar(monkeypatch):
    llamadas, original = [], solver._resolver_grupo
    monkeypatch.setattr(solver, "_resolver_grupo", lambda sis, *a, **kw: (llamadas.append(1), original(sis, *a, **kw))[1])
    return llamadas


def _edicion(rng, b, v):
    """Una edición al azar elegida sobre `b`; devuelve (nombre, función que la aplica a un boceto y sus valores)."""
    libres = sorted(p for p in b.puntos if p not in b.puntos_fijos())
    curvas = sorted(c for c in b.curvas if c > 0)
    lineas = [c for c in curvas if b.curvas[c].tipo == "linea"]
    circulos = [c for c in curvas if b.curvas[c].tipo in ("circulo", "arco")]
    restricciones = sorted(r for r, x in b.restricciones.items() if x.tipo != "fijo")
    fijos = sorted(r for r, x in b.restricciones.items() if x.tipo == "fijo")
    patrones = sorted(r for r, x in b.restricciones.items() if x.tipo == "patron")
    tipo = rng.choice(["mover", "cota", "parametro", "borrar", "linea", "unir", "igual", "partir", "fijar", "soltar",
                       "patron", "lado", "desfase", "radio"])
    if tipo == "mover" and libres:              # soltar un punto arrastrado
        pid, dx, dy = rng.choice(libres), rng.uniform(-3, 3), rng.uniform(-3, 3)

        def f(bb, vv):
            bb.puntos[pid].x += dx
            bb.puntos[pid].y += dy
    elif tipo in ("cota", "parametro") and len(v) >= 2:     # un parámetro usado por dos cotas de partes distintas
        ks, k = rng.sample(sorted(v), 1 if tipo == "cota" else 2), rng.uniform(0.85, 1.15)

        def f(bb, vv):
            for c in ks:
                vv[c] *= k
    elif tipo == "borrar" and curvas:
        cid = rng.choice(curvas)

        def f(bb, vv):
            bb.eliminar(cid)
            for c in set(vv) - set(bb.cotas):
                del vv[c]
    elif tipo == "linea" and libres:            # una línea nueva, a veces atada a un punto existente (une partes)
        pid, atar = rng.choice(libres), rng.random() < 0.5

        def f(bb, vv):
            x, y = bb.coords(pid)
            lid = bb.agregar_linea((x + 5, y + 5), (x + 12, y + 7))
            bb.agregar_restriccion("horizontal", [lid])
            if atar:
                bb.agregar_restriccion("coincidente", [bb.curvas[lid].p1, pid])
    elif tipo == "unir" and len(lineas) >= 2:   # paralela entre dos líneas (une dos partes en una)
        a, c = rng.sample(lineas, 2)

        def f(bb, vv):
            bb.agregar_restriccion("paralela", [a, c])
    elif tipo == "igual" and len(circulos) >= 2:    # puede quedar en conflicto (radios acotados distintos)
        a, c = rng.sample(circulos, 2)

        def f(bb, vv):
            bb.agregar_restriccion("igual", [a, c])
    elif tipo in ("partir", "soltar") and (restricciones if tipo == "partir" else fijos):  # puede partir una parte
        rid = rng.choice(restricciones if tipo == "partir" else fijos)

        def f(bb, vv):
            bb.eliminar(rid)
            for c in set(vv) - set(bb.cotas):
                del vv[c]
    elif tipo == "fijar" and libres:
        pid = rng.choice(libres)

        def f(bb, vv):
            bb.agregar_restriccion("fijo", [pid])
    elif tipo == "patron" and patrones:         # los `datos` de una copia (paso o ángulo del patrón)
        rid, d = rng.choice(patrones), rng.uniform(-3, 3)

        def f(bb, vv):
            datos = bb.restricciones[rid].datos
            datos["dx" if "dx" in datos else "angulo"] += d if "dx" in datos else d / 100
    elif tipo == "lado" and v:                  # el lado de una cota (desfase incluido)
        kid, lado = rng.choice(sorted(v)), rng.choice([1.0, -1.0])

        def f(bb, vv):
            bb.cotas[kid].datos["lado"] = lado
    elif tipo == "desfase" and any(b.cotas[c].tipo == "desfase" for c in v):    # cambia de lado o de distancia
        kid = rng.choice(sorted(c for c in v if b.cotas[c].tipo == "desfase"))
        k = rng.choice([-1, 1.3])

        def f(bb, vv):
            vv[kid] *= k
    elif tipo == "radio" and (solos := [c for c in circulos if b.curvas[c].tipo == "circulo"]):  # sin cota (REN-02)
        cid, k = rng.choice(solos), rng.uniform(0.5, 2)

        def f(bb, vv):
            bb.curvas[cid].radio *= k
    else:
        return "nada", lambda bb, vv: None
    return tipo, f


@pytest.mark.parametrize("semilla", [3, 42, 2026])
def test_ediciones_al_azar_dan_lo_mismo_que_resolver_todo(semilla):
    """Cada paso parte del boceto ya editado por los anteriores; incremental y completo arrancan del mismo estado."""
    rng = random.Random(semilla)
    b = _boceto_completo()
    v = _valores(b)
    previo = solver.resolver(b, v)
    hechos = set()
    for _ in range(30):
        nombre, f = _edicion(rng, b, v)
        completo, v_completo = b.copia(), dict(v)
        f(b, v)
        f(completo, v_completo)
        r = solver.resolver(b, v, previo=previo)
        _igual(b, r, completo, solver.resolver(completo, v_completo))
        previo = r
        hechos.add((nombre, r.estado))
    assert len({n for n, _ in hechos}) >= 5         # la semilla recorre casi todos los tipos de edición


def test_desfase_de_spline_rehecho_por_refinar_desfases(monkeypatch):
    """B-711: `refinar_desfases` rehace la copia del desfase después de guardar las firmas: el resultado y el paso
    siguiente (que no puede reusar la firma vieja de esa parte) tienen que dar lo mismo que resolver todo."""
    from omnicad.restricciones import boceto_desfase
    rehechos, original = [], boceto_desfase.refinar_desfases
    monkeypatch.setattr(boceto_desfase, "refinar_desfases", lambda b: (rehechos.append(original(b)), rehechos[-1])[1])
    b = _boceto_completo()
    v = _valores(b)
    r = solver.resolver(b, v)
    kid = next(k.id for k in b.cotas.values() if k.tipo == "desfase" and "lado" in k.datos)     # el de la spline
    for valor in (8, -5):
        rehechos.clear()
        completo, v_completo = b.copia(), dict(v)
        v[kid] = v_completo[kid] = valor
        r = solver.resolver(b, v, previo=r)
        assert rehechos[0]
        _igual(b, r, completo, solver.resolver(completo, v_completo))
        completo = b.copia()
        r = solver.resolver(b, v, previo=r)
        _igual(b, r, completo, solver.resolver(completo, v))


def test_solo_se_resuelven_las_partes_tocadas(monkeypatch):
    b = _boceto()
    v = _valores(b)
    r = solver.resolver(b, v)
    total = r.grupos
    llamadas = _contar(monkeypatch)

    def paso(f, esperadas):
        nonlocal r
        llamadas.clear()
        f()
        r = solver.resolver(b, v, previo=r)
        assert r.ok and len(llamadas) == esperadas, (len(llamadas), esperadas)

    paso(lambda: None, 0)                                       # nada cambió: nada se resuelve
    pid = next(k.p1 for k in b.curvas.values() if k.tipo == "linea")
    paso(lambda: setattr(b.puntos[pid], "x", b.puntos[pid].x + 1), 1)          # soltar un punto
    cotas = sorted(k.id for k in b.cotas.values() if k.tipo == "distancia")
    paso(lambda: v.__setitem__(cotas[0], 32.0), 1)                              # una cota
    paso(lambda: (v.__setitem__(cotas[1], 33.0), v.__setitem__(cotas[2], 33.0)), 2)     # un parámetro en dos partes
    lineas = [c for c, k in b.curvas.items() if c > 0 and k.tipo == "linea"]
    rid = []
    paso(lambda: rid.append(b.agregar_restriccion("paralela", [lineas[0], lineas[4]])), 1)   # une dos partes
    assert r.grupos == total - 1
    paso(lambda: b.eliminar(rid[0]), 2)                                         # las vuelve a partir
    assert r.grupos == total
    circulo = next(c for c, k in b.curvas.items() if k.tipo == "circulo")
    paso(lambda: b.eliminar(circulo), 1)                                        # borrar: su parte se resuelve
    paso(lambda: b.agregar_restriccion("horizontal", [b.agregar_linea((0, -90), (9, -95))]), 1)    # línea nueva


def test_patron_mismo_radio_las_copias_siguen_al_original(monkeypatch):
    b = _boceto()
    assert any(x.tipo == "patron" for x in b.restricciones.values())      # copias derivadas, radio compartido (BOC-61)
    v = _valores(b)
    r = solver.resolver(b, v)
    original = next(k for k in b.cotas.values() if k.tipo == "radio" and float(k.expresion) == 3)
    llamadas = _contar(monkeypatch)
    completo, v_completo = b.copia(), dict(v)
    v[original.id] = v_completo[original.id] = 5.0
    r = solver.resolver(b, v, previo=r)
    assert len(llamadas) == 1
    _igual(b, r, completo, solver.resolver(completo, v_completo))
    copias = [x.entidades[1] for x in b.restricciones.values() if x.tipo == "igual" and x.entidades[0] in original.entidades]
    assert copias and all(b.curvas[c].radio == pytest.approx(5.0, abs=1e-9) for c in copias)


def test_un_previo_ajeno_viejo_o_en_conflicto_cae_al_camino_completo(monkeypatch):
    b = _boceto()
    v = _valores(b)
    r = solver.resolver(b, v)
    ajeno = solver.resolver(_boceto(partes=2), _valores(_boceto(partes=2)))
    viejo = solver.ResultadoSolver("ok", r.gdl, 0.0)
    del viejo.por_grupo                                         # un resultado de antes de REN-03
    conflicto = solver.ResultadoSolver("inconsistente", 0, 1.0)
    llamadas = _contar(monkeypatch)
    for previo in (None, ajeno, viejo, conflicto):
        llamadas.clear()
        b.puntos[min(set(b.puntos) - b.puntos_fijos())].x += 0.5
        completo, v_completo = b.copia(), dict(v)
        rr = solver.resolver(b, v, previo=previo)
        assert len(llamadas) >= r.grupos - (1 if previo is ajeno else 0)    # el ajeno puede compartir una parte idéntica
        _igual(b, rr, completo, solver.resolver(completo, v_completo))
    llamadas.clear()
    lineas = [c for c, k in b.curvas.items() if c > 0 and k.tipo == "linea"]
    b.agregar_restriccion("vertical", [lineas[0]])               # conflicto: una línea horizontal, ahora vertical
    malo = solver.resolver(b, v, previo=solver.resolver(b.copia(), v))
    assert not malo.ok and malo.por_grupo == {}
    b.eliminar(max(b.restricciones))
    llamadas.clear()
    completo = b.copia()
    bien = solver.resolver(b, v, previo=malo)                    # tras un conflicto se resuelve todo
    assert len(llamadas) >= bien.grupos
    _igual(b, bien, completo, solver.resolver(completo, v))


def test_grados_de_libertad_y_acomodar_usan_lo_ya_resuelto(monkeypatch):
    b = _boceto()
    v = _valores(b)
    r = solver.resolver(b, v)
    assert solver.grados_de_libertad(b, v, r) == solver.grados_de_libertad(b, v) == r.gdl
    circulos = [c for c, k in b.curvas.items() if k.tipo == "circulo"]
    completo = b.copia()
    llamadas = _contar(monkeypatch)
    b.agregar_restriccion("concentrica", [circulos[0], circulos[-1]])
    completo.agregar_restriccion("concentrica", [circulos[0], circulos[-1]])
    solver.acomodar_segunda(b, circulos[0], v, r)
    assert len(llamadas) == 1                                    # solo la parte nueva (las dos piezas unidas)
    solver.acomodar_segunda(completo, circulos[0], v)
    _igual(b, solver.resolver(b, v), completo, solver.resolver(completo, v))


def test_si_la_firma_falla_todo_se_resuelve_por_el_camino_normal(monkeypatch):
    """La vía rápida cae sola: si `_firma` lanza, cada parte se resuelve como sin `previo`, sin error a la vista. Un
    arrastre con un resultado de antes de REN-03 (sin `por_grupo`) tampoco falla."""
    b = _boceto_completo()
    v = _valores(b)
    r = solver.resolver(b, v)
    pid = min(set(b.puntos) - b.puntos_fijos())
    b.puntos[pid].x += 0.5
    completo = b.copia()
    monkeypatch.setattr(solver, "_firma", lambda *a: 1 / 0)
    llamadas = _contar(monkeypatch)
    rr = solver.resolver(b, v, previo=r)
    assert len(llamadas) >= r.grupos and rr.por_grupo == {}
    _igual(b, rr, completo, solver.resolver(completo, v))
    assert solver.grados_de_libertad(b, v, r) == solver.grados_de_libertad(b, v) == rr.gdl
    viejo = solver.ResultadoSolver("ok", rr.gdl, 0.0)
    del viejo.por_grupo
    assert solver.resolver(b, v, arrastrado=pid, previo=viejo).por_grupo == {}


# ------------------------------------------------------------------ en el editor: deshacer, Esc, arrastres, borrar


def _lienzo(b=None):
    QApplication.instance() or QApplication([])
    lz = Lienzo(b or _boceto(), TablaParametros().evaluar, plano=g.Plano("XY"))
    lz.resize(900, 600)
    lz.resolver()
    lz.encuadrar()
    lz.set_herramienta("seleccionar")
    return lz


def _como_completo(lz):
    """El resultado del editor es el mismo que resolver todo de nuevo (y resolver de nuevo no mueve nada)."""
    copia = lz.b.copia()
    _igual(lz.b, lz.resultado, copia, solver.resolver(copia, lz.valores_cotas()))


def test_editor_deshacer_rehacer_esc_y_borrar_dan_lo_mismo_que_resolver_todo():
    lz = _lienzo()
    esquina = lz.b.curvas[next(c for c, k in lz.b.curvas.items() if k.tipo == "linea")].p1
    lz.b.puntos[esquina].x += 2                                        # un punto movido sin arrastre (API) y soltar
    lz.resolver()
    _como_completo(lz)
    circulos = [c for c, k in lz.b.curvas.items() if k.tipo == "circulo"]
    lz.aplicar_restriccion("igual", [circulos[0], circulos[3]])        # radios acotados distintos: no entra
    _como_completo(lz)
    cota = next(k for k in lz.b.cotas.values() if k.tipo == "distancia")
    lz.aplicar_cambio(lambda: setattr(cota, "expresion", "34"))
    _como_completo(lz)
    lz.deshacer()
    _como_completo(lz)
    lz.rehacer()
    _como_completo(lz)
    lz.seleccion = [circulos[1]]
    lz.borrar_seleccion()
    _como_completo(lz)
    lz.deshacer()
    _como_completo(lz)
    pid = next(p for p in lz.b.puntos if p not in lz.b.puntos_fijos() and not lz._determinada(p))
    p0 = lz.a_px(*lz.b.coords(pid)).toPoint()
    QTest.mousePress(lz, Qt.LeftButton, Qt.NoModifier, p0)
    for i in range(1, 5):
        QTest.mouseMove(lz, p0 + QPoint(3 * i, -2 * i))
    QTest.keyClick(lz, Qt.Key_Escape)                                  # Esc en pleno arrastre
    lz.aplicar_cambio(lambda: setattr(cota, "expresion", "35"))        # y la edición siguiente
    _como_completo(lz)
    QTest.mousePress(lz, Qt.LeftButton, Qt.NoModifier, p0)
    for i in range(1, 5):
        QTest.mouseMove(lz, p0 + QPoint(3 * i, -2 * i))
    QTest.mouseRelease(lz, Qt.LeftButton, Qt.NoModifier, p0 + QPoint(12, -8))    # soltar
    _como_completo(lz)


def test_editor_arrastrar_un_radio_ren02_y_soltar():
    b = _boceto()
    cid = next(c for c, k in b.curvas.items() if k.tipo == "circulo")
    b.eliminar(next(k.id for k in b.cotas.values() if k.entidades == [cid]))     # radio libre: se arrastra el borde
    lz = _lienzo(b)
    assert lz._modo_arrastre(cid) == "radio"
    for r in (5.5, 6, 6.5):
        cx, cy = lz.b.coords(lz.b.curvas[cid].centro)
        lz._mover_curva(cid, "radio", (cx + r, cy))
    lz.resolver()                                                      # soltar
    _como_completo(lz)


def test_como_usuario_dibujar_restringir_borrar_y_deshacer():
    """Con eventos de ratón y teclado: una línea de dos clics, Horizontal desde la cinta, Supr y deshacer."""
    lz = _lienzo()
    lz.set_herramienta("linea")
    a, b = lz.a_px(-30, -60).toPoint(), lz.a_px(-10, -52).toPoint()
    for p in (a, b):
        QTest.mouseMove(lz, p)
        QTest.mouseClick(lz, Qt.LeftButton, Qt.NoModifier, p)
    QTest.keyClick(lz, Qt.Key_Escape)
    nueva = max(c for c in lz.b.curvas if lz.b.curvas[c].tipo == "linea")
    _como_completo(lz)
    lz.set_herramienta("seleccionar")
    lz.aplicar_restriccion("horizontal", [nueva])
    _como_completo(lz)
    lz.seleccion = [nueva]
    QTest.keyClick(lz, Qt.Key_Delete)
    assert nueva not in lz.b.curvas
    _como_completo(lz)
    lz.deshacer()
    assert nueva in lz.b.curvas
    _como_completo(lz)
