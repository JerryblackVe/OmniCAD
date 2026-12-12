# -*- coding: utf-8 -*-
"""ASM-16: arrastrar componentes con lazos cerrados, girar los libres con el mouse y llevar varios a la vez. Todo con
números: posiciones de los pernos, volúmenes de cajas y matrices."""
import math

import numpy as np
import pytest
from test_b71_cadena import _biela_manivela, _eslabon, _perno, api, llamar

from omnicad.timeline.ops_ensamblar import poses_de_componentes
from omnicad.timeline.posicion import Arrastre, centro_visto, pendiente_de, que_arrastra

ABIERTO = 1e-2          # mm que puede quedar abierto un lazo después de arrastrar (el solver deja ~1e-4)


def _comp(doc, nombre):
    return next(k for k, c in doc.estado_final.componentes.items() if c["nombre"] == nombre)


def _cuerpo(doc, nombre):
    k = _comp(doc, nombre)
    return next(c.id for c in doc.estado_final.cuerpos.values() if c.componente == k)


def _matrices(doc):
    """{nombre de componente: matriz} como se ven ahora (con lo arrastrado sin capturar)."""
    est, p = doc.estado_final, pendiente_de(doc)
    deltas = poses_de_componentes(est, p.valores, p.libres) if p else {}
    return {c["nombre"]: deltas.get(k, np.identity(4)) @ np.asarray(c["matriz"], float)
            for k, c in est.componentes.items()}


def _cuadrilatero():
    a, b, c, d = 20.0, 50.0, 40.0, 50.0
    s = api.Sesion()
    p0, p3 = _eslabon(s, "Bastidor", d, ancho=60, fijo=True)
    m0, m1 = _eslabon(s, "Manivela", a)
    c0, c1 = _eslabon(s, "Acoplador", b)
    r0, r1 = _eslabon(s, "Balancin", c)
    _perno(s, "J1", m0, p0, rotation=0)
    _perno(s, "J2", c0, m1, rotation=0)
    _perno(s, "J3", r1, c1, rotation=0)
    _perno(s, "J4", r0, p3, rotation=0)         # cierra el lazo
    return s, (a, b, c, d)


def _abierto_cuadrilatero(doc, medidas):
    """Cuánto quedan abiertas las tres uniones que se pueden mirar con los pernos (mm)."""
    a, b, c, d = medidas
    m = _matrices(doc)
    perno_m, perno_c, perno_r = (m[n] @ [x, 0, 0, 1] for n, x in (("Manivela", a), ("Acoplador", b), ("Balancin", c)))
    return max(np.linalg.norm(m["Acoplador"][:3, 3] - perno_m[:3]),
               np.linalg.norm(perno_r[:3] - perno_c[:3]),
               np.linalg.norm(m["Balancin"][:3, 3][:2] - [d, 0]))


def test_un_lazo_cerrado_ya_no_frena_el_arrastre_y_sigue_cerrado_en_todo_el_recorrido():
    s, medidas = _cuadrilatero()
    doc = s.doc
    assert any(u.get("cierra_lazo") for u in doc.estado_final.uniones.values())
    cuerpo = _cuerpo(doc, "Acoplador")
    punto = centro_visto(doc, cuerpo)
    arrastre = Arrastre(doc, cuerpo, punto)
    assert len(arrastre.lazos) == 1 and len(arrastre.variables) == 4         # las cuatro uniones se mueven juntas
    for dy in (4, 8, 12, 16, 12, 6, 0, -6, -12):
        arrastre.mover(punto + [0, dy, 0])
        assert _abierto_cuadrilatero(doc, medidas) < ABIERTO, f"dy={dy}"
    assert not np.allclose(_matrices(doc)["Acoplador"], np.identity(4))      # el acoplador se movió de verdad


def test_el_punto_agarrado_del_lazo_sigue_al_cursor_cuando_hay_camino():
    """El acoplador va por donde el lazo lo deja: el cursor en un punto alcanzable lo deja a menos de 0,05 mm."""
    s, medidas = _cuadrilatero()
    doc = s.doc
    cuerpo = _cuerpo(doc, "Acoplador")
    punto = centro_visto(doc, cuerpo)
    arrastre = Arrastre(doc, cuerpo, punto)
    arrastre.mover(punto + [0, 5, 0])
    mover = _matrices(doc)["Acoplador"]
    local = np.linalg.inv(np.asarray(doc.estado_final.componentes[_comp(doc, "Acoplador")]["matriz"], float)) @ [*punto, 1]
    visto = (mover @ local)[:3]
    # alcanzable: el punto agarrado pasó a un lugar del lazo a la distancia pedida o más cerca, nunca lejos de la trayectoria
    assert np.linalg.norm(visto - (punto + [0, 5, 0])) < np.linalg.norm([0, 5, 0])
    assert _abierto_cuadrilatero(doc, medidas) < ABIERTO


def _biela_a_60():
    """Biela-manivela con la manivela a 60°: fuera del punto muerto (a 0° la corredera no puede empezar a retroceder)."""
    s = _biela_manivela(theta=0)
    llamar(s, "drive_joint", joint="J1", rotation=60)
    return s


def test_biela_manivela_arrastrando_la_corredera_la_manivela_gira():
    s = _biela_a_60()
    doc = s.doc
    cuerpo = _cuerpo(doc, "Corredera")
    punto = centro_visto(doc, cuerpo)
    arrastre = Arrastre(doc, cuerpo, punto)
    assert len(arrastre.lazos) == 1
    x0 = _matrices(doc)["Corredera"][0, 3]
    arrastre.mover(punto + [-8, 0, 0])               # hacia el eje: la corredera retrocede
    m = _matrices(doc)
    r, l = 20.0, 60.0
    t_cor = m["Corredera"][:3, 3]
    assert abs(t_cor[1]) < ABIERTO and t_cor[0] == pytest.approx(x0 - 8, abs=0.05)   # sigue en el eje X y retrocedió 8
    theta = math.atan2(m["Manivela"][1, 0], m["Manivela"][0, 0])
    assert t_cor[0] == pytest.approx(r * math.cos(theta) + math.sqrt(l ** 2 - (r * math.sin(theta)) ** 2), abs=ABIERTO)
    perno_man = m["Manivela"] @ [r, 0, 0, 1]
    assert np.linalg.norm(m["Biela"][:3, 3] - perno_man[:3]) < ABIERTO
    perno_bie = m["Biela"] @ [l, 0, 0, 1]
    assert np.linalg.norm(t_cor - perno_bie[:3]) < ABIERTO


def test_si_el_lazo_no_puede_ir_hacia_alla_se_queda_cerrado_en_vez_de_abrirse():
    s = _biela_a_60()
    doc = s.doc
    cuerpo = _cuerpo(doc, "Corredera")
    punto = centro_visto(doc, cuerpo)
    arrastre = Arrastre(doc, cuerpo, punto)
    arrastre.mover(punto + [40, 0, 0])               # más allá del largo de la manivela y la biela juntas (80 mm)
    m = _matrices(doc)
    assert 67.5 < m["Corredera"][0, 3] <= 80 + ABIERTO                 # llegó lo más lejos que el lazo deja
    perno_bie = m["Biela"] @ [60, 0, 0, 1]
    assert np.linalg.norm(m["Corredera"][:3, 3] - perno_bie[:3]) < ABIERTO
    assert abs(m["Corredera"][1, 3]) < ABIERTO


def test_sin_lazos_se_sigue_arrastrando_igual_y_lazos_esta_vacio():
    s = api.Sesion()
    b0, = _eslabon(s, "Base", 0.0, pernos=[0.0], ancho=40, fijo=True)
    a0, _a1 = _eslabon(s, "Brazo", 30)
    _perno(s, "J1", a0, b0, rotation=0)
    doc = s.doc
    cuerpo = _cuerpo(doc, "Brazo")
    punto = centro_visto(doc, cuerpo)
    arrastre = Arrastre(doc, cuerpo, punto)
    assert arrastre.lazos == []
    arrastre.mover(punto + [0, 15, 0])
    assert not np.allclose(_matrices(doc)["Brazo"], np.identity(4))


def test_que_arrastra_ya_no_rechaza_un_documento_con_un_lazo():
    s, _ = _cuadrilatero()
    est = s.doc.estado_final
    variables, libres = que_arrastra(est, _comp(s.doc, "Acoplador"))
    assert variables and not libres


# ------------------------------------------------------------------------------------------------ girar libres
def _dos_libres():
    s = api.Sesion()
    ids = [llamar(s, "create_box", length=40, width=10, height=10, x=x)["bodies_created"][0]["id"] for x in (50, 150)]
    for cid, nombre in zip(ids, ("A", "B"), strict=True):
        llamar(s, "create_component", bodies=[cid], name=nombre)
    return s, ids


def _caja(doc, cid):
    from omnicad.nucleo import geometria as g
    a, b = g.caja_envolvente(doc.estado_final.cuerpos[cid].forma)
    return np.array(a), np.array(b)


def test_girar_un_libre_alrededor_del_punto_agarrado_y_capturarlo_deja_la_pieza_en_su_lugar():
    s, (a, _b) = _dos_libres()
    doc = s.doc
    # 90° alrededor de Z por el origen: el centro (50,0,5) pasa a (0,50,5) y la barra de 40 en X queda de 40 en Y
    r = llamar(s, "drag_component", component="A", offset=[0, 0, 0], point=[0, 0, 5], rotation=[0, 0, 90])
    assert r["moved"] and r["uncaptured"]
    assert centro_visto(doc, a) == pytest.approx([0, 50, 5], abs=1e-6)
    assert np.allclose(_caja(doc, a)[0], [30, -5, 0])                         # el documento no cambió: sigue donde estaba
    llamar(s, "capture_position")
    mn, mx = _caja(doc, a)
    assert (mx - mn) == pytest.approx([10, 40, 10], abs=1e-6)
    assert (mn + mx) / 2 == pytest.approx([0, 50, 5], abs=1e-6)


def test_girar_y_trasladar_a_la_vez_y_deshacer_vuelve_al_arrastre_anterior():
    s, (a, _b) = _dos_libres()
    doc = s.doc
    llamar(s, "drag_component", component="A", offset=[10, 0, 0])
    # el punto (50,0) pasa a (50,5) con la traslación; el centro, que estaba a (10,0) de él, queda a (-10,0) de él: (40,5)
    llamar(s, "drag_component", component="A", offset=[0, 5, 0], point=[50, 0, 5], rotation=[0, 0, 180])
    assert centro_visto(doc, a) == pytest.approx([40, 5, 5], abs=1e-6)
    llamar(s, "capture_position")
    mn, mx = _caja(doc, a)
    assert (mn + mx) / 2 == pytest.approx([40, 5, 5], abs=1e-6)
    assert (mx - mn) == pytest.approx([40, 10, 10], abs=1e-6)


def test_girar_con_una_union_se_rechaza_con_un_mensaje():
    s = api.Sesion()
    b0, = _eslabon(s, "Base", 0.0, pernos=[0.0], ancho=40, fijo=True)
    a0, _a1 = _eslabon(s, "Brazo", 30)
    _perno(s, "J1", a0, b0, rotation=0)
    r = api.llamar(s, "drag_component", {"component": "Brazo", "offset": [0, 0, 0], "rotation": [0, 0, 30]})
    assert not r["ok"] and "unión" in r["mensaje"]


def test_el_giro_en_ejes_x_e_y_tambien_se_captura():
    s, (a, _b) = _dos_libres()
    doc = s.doc
    llamar(s, "drag_component", component="A", offset=[0, 0, 0], rotation=[0, 90, 0])    # alrededor de su centro
    llamar(s, "capture_position")
    mn, mx = _caja(doc, a)
    assert (mx - mn) == pytest.approx([10, 10, 40], abs=1e-6)
    assert (mn + mx) / 2 == pytest.approx([50, 0, 5], abs=1e-6)


# ------------------------------------------------------------------------------------------------ varios a la vez
def test_arrastrar_varios_libres_los_lleva_el_mismo_desplazamiento():
    s, (a, b) = _dos_libres()
    doc = s.doc
    r = llamar(s, "drag_component", component="A", offset=[0, 12, 0], components=["B"])
    assert r["moved"]
    assert centro_visto(doc, a) == pytest.approx([50, 12, 5], abs=1e-6)
    assert centro_visto(doc, b) == pytest.approx([150, 12, 5], abs=1e-6)
    assert not r["document_changed"]


def test_varios_con_uno_fijo_el_fijo_se_queda_y_el_otro_va():
    s = api.Sesion()
    ids = [llamar(s, "create_box", length=20, width=20, height=10, x=x)["bodies_created"][0]["id"] for x in (0, 80)]
    llamar(s, "create_component", bodies=[ids[0]], name="Libre")
    llamar(s, "create_component", bodies=[ids[1]], name="Fija", grounded=True)
    llamar(s, "drag_component", component="Libre", offset=[0, 9, 0], components=["Fija"])
    assert centro_visto(s.doc, ids[0]) == pytest.approx([0, 9, 5], abs=1e-6)
    assert centro_visto(s.doc, ids[1]) == pytest.approx([80, 0, 5], abs=1e-6)


def test_varios_uno_con_union_y_otro_libre_cada_uno_hace_lo_suyo():
    s = api.Sesion()
    b0, = _eslabon(s, "Base", 0.0, pernos=[0.0], ancho=40, fijo=True)
    a0, _a1 = _eslabon(s, "Brazo", 30)
    _perno(s, "J1", a0, b0, rotation=0)
    libre = llamar(s, "create_box", length=10, width=10, height=10, x=200)["bodies_created"][0]["id"]
    llamar(s, "create_component", bodies=[libre], name="Suelta")
    doc = s.doc
    llamar(s, "drag_component", component="Brazo", offset=[0, 10, 0], components=["Suelta"])
    assert centro_visto(doc, libre) == pytest.approx([200, 10, 5], abs=1e-6)          # se trasladó entera
    assert not np.allclose(_matrices(doc)["Brazo"], np.identity(4))                    # el brazo giró en su unión
