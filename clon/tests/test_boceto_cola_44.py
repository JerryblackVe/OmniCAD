"""Lote 44 de Boceto: filas de nivel 2 que quedaban abiertas."""
import math
import time

import numpy as np
import pytest
from PySide6.QtCore import Qt

from omnicad.restricciones import Boceto, resolver, boceto_geometria as geometria
from omnicad.restricciones.solver import dominio, evaluar_primitiva
from omnicad.ui.editor_boceto_comun import ANCHO_MOTIVO
import test_boceto_cola_37b as cola
from test_boceto_cola_37b import _seguir_con

app_qt, ventana_del_modulo, ventana = cola.app_qt, cola.ventana_del_modulo, cola.ventana      # las mismas fixtures


# ------------------------------------------------------------ B-2250: ángulo por parámetro al seguir una línea
@pytest.mark.parametrize("inicial", [210, 100, -30, 500])
def test_b2250_el_angulo_por_parametro_vale_para_cualquier_valor(ventana, inicial):
    ventana.doc.parametros.agregar("giro", f"{inicial} deg", "angulo")
    lz, _ = _seguir_con(ventana, "giro", (15, 8))
    (cota,) = [c for c in lz.b.cotas.values() if c.tipo == "angulo"]
    for grados in (100, 210, -30, 400, inicial):
        r = resolver(lz.b, {cota.id: lz.evaluar(cota.expresion.replace("giro", f"({grados} deg)"), "angulo")})
        desvio = math.degrees(math.acos(math.cos(math.radians(grados))))
        assert r.ok, (grados, cota.expresion, r.mensaje)
        assert lz.b.medir_cota("angulo", cota.entidades) == pytest.approx(desvio, abs=1e-4) or \
            lz.b.medir_cota("angulo", cota.entidades) == pytest.approx(180 - desvio, abs=1e-4)


# ------------------------------------------------------------ P-582: el empalme línea-arco conserva la cota de largo
@pytest.mark.parametrize("juntas", ["punto_compartido", "coincidente"])
def test_p582_el_empalme_entre_linea_y_arco_conserva_la_cota_de_largo(juntas):
    b = Boceto()
    lejos, esquina = b.agregar_punto(0, 0), b.agregar_punto(20, 0)
    linea = b.agregar_linea(lejos, esquina)
    inicio = esquina if juntas == "punto_compartido" else b.agregar_punto(20, 0)
    arco = b.agregar_arco_centro((20, 10), inicio, b.agregar_punto(30, 10))
    if inicio != esquina:
        b.agregar_restriccion("coincidente", [esquina, inicio])
    cota = b.agregar_cota("distancia", [linea], "20")
    b.empalme(linea, arco, 3)
    assert cota in b.cotas, "se borró la cota de largo"
    for largo in (20.0, 25.0):
        r = resolver(b, {k: (largo if k == cota else 3.0) for k in b.cotas})
        assert r.ok, r.mensaje
        assert b.medir_cota("distancia", b.cotas[cota].entidades) == pytest.approx(largo, abs=1e-4)
        v = next(p for p in b.cotas[cota].entidades if p != lejos)
        centro = b.coords(b.curvas[arco].centro)
        assert math.dist(b.coords(v), centro) == pytest.approx(b.radio(arco), abs=1e-4)      # la esquina sigue en el arco
        a, z = (b.coords(p) for p in b.curvas[linea].extremos())
        cruz = (z[0] - a[0]) * (b.coords(v)[1] - a[1]) - (z[1] - a[1]) * (b.coords(v)[0] - a[0])
        assert abs(cruz) / math.dist(a, z) < 1e-4                                            # y sobre la recta de la línea


# ------------------------------------------------------------ P-224: al crear un boceto, el nombre del plano lo elige
@pytest.mark.parametrize("nombre", ["XY", "XZ", "YZ"])
def test_p224_el_nombre_del_plano_lo_elige_al_crear_un_boceto(ventana, nombre):
    from PySide6.QtCore import QPointF
    v = ventana.visor
    v.config.visibilidad["planos_origen"] = v.config.visibilidad["nombres_planos_origen"] = True
    v.config.origen.update(xy=True, xz=True, yz=True)
    ventana.crear_boceto()
    ref, texto, pl, (_u0, _v0, u1, v1) = next(f for f in v._planos_con_nombre() if f[0] == nombre)
    s, ok = v._a_pantalla(pl.a_3d(u1, v1), v.matriz_mvp())
    assert ok[0]
    fm = v._nombres_planos.fontMetrics()
    pos = QPointF(round(s[0][0]) + 4 + fm.horizontalAdvance(texto) - 2, round(s[0][1]) - 4 - 2)   # la última letra
    hit = v.elegir(pos)
    assert hit is not None and hit["ref"] == nombre, hit
    ventana._cancelar_eleccion()


# ------------------------------------------------------------ B-2227: el menú radial dice por qué algo está en gris
def test_b2227_el_menu_radial_dice_el_motivo_de_cada_gris(ventana):
    from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    ventana._ultimo_comando = None
    items = ventana._items_radial()
    grises = [i for i in items + ventana._items_radial_boceto() if not i.activo]
    assert grises and all(i.motivo for i in grises), [(i.texto, i.motivo) for i in grises]
    menu = ventana.abrir_menu_radial(QPoint(400, 400))
    try:
        for n, item in [(n, i) for n, i in enumerate(menu.items) if not i.sub]:      # «Boceto» abre su segundo nivel
            pos = menu._rect(n, item).center()
            menu.mouseMoveEvent(QMouseEvent(QEvent.MouseMove, pos, QPointF(pos), Qt.NoButton, Qt.NoButton, Qt.NoModifier))
            assert menu.toolTip() == ("" if item.activo else item.motivo), item.texto
    finally:
        menu.close()


# ------------------------------------------------------------ B-2228: limpiar miles de líneas repetidas
def test_b2228_limpiar_miles_de_lineas_repetidas_no_tarda_medio_minuto():
    b = Boceto()
    for i in range(4000):
        k = i % 400
        b.agregar_linea(b.agregar_punto(0, k), b.agregar_punto(10, k))
    antes = time.process_time()
    hecho = b.limpiar(0.01)
    assert time.process_time() - antes < 5.0                       # borrando de a una eran ~12 s
    assert hecho["duplicadas"] == 3600 and len(b.curvas) == len([c for c in b.curvas if c <= 0]) + 400
    assert {p for c in b.curvas.values() for p in c.puntos()} >= {p for p in b.puntos if p > 0}   # sin puntos sueltos


# ------------------------------------------------------------ B-2138: una cota que no entra dice por qué al lado
@pytest.mark.parametrize("texto", ["0", "-5", "99999999"])
def test_b2138_la_caja_de_la_cota_dice_el_motivo_al_lado(ventana, texto):
    import test_boceto_reparacion as rep
    lz, _abajo, _costado, d1, _d2 = rep._empezar(ventana)
    antes = lz.b.cotas[d1].expresion
    rep._editar(lz, d1, texto)
    assert lz.entrada is not None and lz.b.cotas[d1].expresion == antes
    assert any(c.styleSheet() for c in lz.entrada.campos)
    motivo = lz.entrada.error.text()
    assert lz.entrada.error.isVisibleTo(lz.entrada) and motivo.startswith("⚠ ") and len(motivo) > 4, motivo
    assert not motivo.startswith("⚠ ⚠") and "\n" not in motivo


def test_b2138_un_motivo_largo_se_corta_y_va_en_texto_plano(ventana):
    import test_boceto_reparacion as rep
    lz, _abajo, _costado, d1, _d2 = rep._empezar(ventana)
    rep._editar(lz, d1, "0")
    caja = lz.entrada
    assert caja.error.text().endswith("(vale 0).") and caja.error.textFormat() == Qt.PlainText      # el corriente, entero
    largo = "<b>Para cumplirse</b>, la geometría colapsa: " + "línea 12, " * 40
    caja.marcar_error(motivo=largo)
    visto = caja.error.text()
    assert visto.startswith("⚠ <b>") and visto.endswith("…")
    assert caja.error.sizeHint().width() <= ANCHO_MOTIVO + 4 and caja.width() < ANCHO_MOTIVO + 260
    assert "línea 12" in caja.error.toolTip() and "<b>" not in caja.error.toolTip()      # entero, al pasar el mouse



@pytest.mark.parametrize("cuantas", [1, 5])
def test_b2234_sin_la_simetria_deformar_la_original_no_mueve_la_ex_gemela(cuantas):
    b = Boceto()
    s = b.agregar_spline([(10, 10), (20, 28), (34, 16), (50, 30)])
    eje = b.agregar_linea((-10, -5), (60, 12))
    b.activar_manija(s, b.curvas[s].pts[1], angulo=40, largo=9)
    b.simetria([s], eje)
    gemela = next(k for k, c in b.curvas.items() if c.tipo == "spline" and k != s)
    assert resolver(b).ok

    def muestras():
        prim = b.primitivas(gemela)[0]
        t0, t1, _ = dominio(prim)
        return [evaluar_primitiva(prim, t0 + (t1 - t0) * i / 40)[0] for i in range(41)]
    antes = muestras()
    simetrias = [r.id for r in b.restricciones.values() if r.tipo == "simetrica"]
    for rid in simetrias[:cuantas]:
        if rid in b.restricciones:          # las de las puntas se van con la primera
            b.eliminar(rid)
    assert resolver(b).ok
    assert max(map(math.dist, antes, muestras())) < 1e-6       # quitarla no cambia la forma
    assert not b.curvas[gemela].caja_de
    pid = b.curvas[s].pts[0]                                  # quitando solo la del primer punto, ese queda libre
    b.puntos[pid].x += 1.0
    assert resolver(b, arrastrado=pid).ok and resolver(b).ok
    assert max(map(math.dist, antes, muestras())) < 1e-6


@pytest.mark.parametrize("m,cerrada", [(1, False), (3, False), (3, True), (16, False), (16, True)])
def test_b2071_la_spline_chica_resuelta_en_denso_es_la_misma_curva(m, cerrada, monkeypatch):
    Q = [(7.0 * i, 5.0 * math.sin(1.7 * i)) for i in range(m + 1)]
    Q += [Q[0]] * cerrada
    manijas = None if cerrada else {1: ((10.0, 3.0), (0.5, 0.1))}
    densa = geometria._quintica_fusion(Q, cerrada, manijas)
    monkeypatch.setattr(geometria, "_MAX_DENSA", 0)
    dispersa = geometria._quintica_fusion(Q, cerrada, manijas)
    assert densa[1:] == dispersa[1:]
    assert np.abs(np.array(densa[0]) - np.array(dispersa[0])).max() < 1e-8


def test_b2234_la_simetria_entre_dos_splines_tambien_corta_el_enlace():
    b = Boceto()
    puntos = [(10, 10), (20, 28), (34, 16), (50, 30)]
    a = b.agregar_spline(puntos)
    otra = b.agregar_spline([(x, -y) for x, y in puntos])
    eje = b.agregar_linea((-10, 0), (60, 0))
    b.activar_manija(a, b.curvas[a].pts[1], angulo=40, largo=9)
    rid = b.agregar_restriccion("simetrica", [a, otra, eje])
    assert resolver(b).ok and (b.curvas[otra].caja_de or b.curvas[a].caja_de)
    b.eliminar(rid)
    assert not b.curvas[otra].caja_de and not b.curvas[a].caja_de


def test_b2379_mover_del_radial_abre_el_mover_del_boceto(ventana):
    import test_boceto_reparacion as rep
    rep._empezar(ventana)
    mover = ventana._items_radial()[5]
    assert mover.texto == "Mover/copiar" and mover.activo, mover.motivo
    mover.funcion()
    assert ventana.modo_boceto.lienzo.herramienta == "mover"
