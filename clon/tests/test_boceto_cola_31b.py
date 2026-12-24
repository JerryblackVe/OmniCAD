"""Lote 31B del carril Pantalla de Boceto."""
import pytest
import test_boceto_rep_l1 as l1
import test_boceto_rep_pantalla as rep

from omnicad.restricciones.boceto import Boceto
from omnicad.restricciones.boceto_desfase import AVISO_CRUCE

T = 0.01
app_qt, ventana_del_modulo, ventana = rep.app_qt, rep.ventana_del_modulo, rep.ventana      # las mismas fixtures


def _limpiar(*figuras):
    b = Boceto()
    for tipo, *datos in figuras:
        if tipo == "linea":
            b.agregar_linea(*(b.agregar_punto(*p) for p in datos))
        else:
            b.agregar_circulo(b.agregar_punto(*datos[0]), datos[1])
    return b.limpiar(T, huecos=False, colineales=False)["duplicadas"]


@pytest.mark.parametrize(("a", "b", "repetidas"), [
    # B-1682: en diagonal, las puntas a 1,39 veces la tolerancia caían en la misma celda y se borraba una
    (("linea", (-0.0049, -0.0049), (9.9951, 9.9951)), ("linea", (0.0049, 0.0049), (10.0049, 10.0049)), 0),
    (("circulo", (-0.0049, -0.0049), 5.0), ("circulo", (0.0049, 0.0049), 5.0), 0),
    # y dos casi iguales a caballo del borde de una celda no se reconocían
    (("linea", (0.00499, 0), (10, 0)), ("linea", (0.00501, 0), (10, 0)), 1),
    (("linea", (0.00499, 0), (10, 0)), ("linea", (10, 0), (0.00501, 0)), 1),
    (("circulo", (0, 0), 5.00499), ("circulo", (0, 0), 5.00501), 1),
    (("circulo", (0, 0), 5.0), ("circulo", (0, 0), 5.02), 0),
])
def test_b1682_las_repetidas_se_comparan_por_distancia(a, b, repetidas):
    assert _limpiar(a, b) == repetidas


MANCUERNA = [(0, -10), (20, -10), (20, -2), (40, -2), (40, -10), (60, -10), (60, 10), (40, 10), (40, 2), (20, 2),
             (20, 10), (0, 10)]                                     # cuello de 4 mm
PUNTA = [(0, 0), (40, 0), (40, 20), (25, 20), (20, 3), (15, 20), (0, 20)]   # una V que baja hasta 3 mm del fondo
U = [(0, 0), (20, 0), (20, 20), (14, 20), (14, 4), (6, 4), (6, 20), (0, 20)]


def _figura(puntos):
    b = Boceto()
    ids = [b.agregar_punto(*p) for p in puntos]
    return b, [b.agregar_linea(a, z) for a, z in zip(ids, ids[1:] + ids[:1], strict=True)]


@pytest.mark.parametrize(("puntos", "distancia", "cruza"), [
    # B-1683: se cruza sin que ningún tramo se anule ni se invierta, y no avisaba
    (MANCUERNA, -3, True), (MANCUERNA, -2, True), (MANCUERNA, -1.9, False), (MANCUERNA, 3, False),
    (U, -2.5, True), (U, -1.9, False), (U, 1, False), (PUNTA, -1, True), (PUNTA, -0.5, False),
])
def test_b1683_el_desfase_avisa_si_la_copia_se_cruza(puntos, distancia, cruza):
    b, lineas = _figura(puntos)
    nuevos, avisos = b.desfasar(lineas[0], distancia)
    assert len(nuevos) == len(lineas) and avisos == ([AVISO_CRUCE] if cruza else [])


@pytest.mark.parametrize(("distancia", "cruza"), [(3, False), (-4.9, False), (-4.999, True)])
def test_b1683_el_cruce_tambien_se_ve_con_arcos(distancia, cruza):
    b = Boceto()
    ids = [b.agregar_punto(*p) for p in [(0, 0), (40, 0), (40, 10), (0, 10)]]
    lineas = [b.agregar_linea(ids[i], ids[(i + 1) % 4]) for i in range(4)]
    for i in range(4):
        b.empalme(lineas[i], lineas[(i + 1) % 4], 4.9995 if distancia < -4.9 else 4.99)
    assert b.desfasar(lineas[0], distancia)[1] == ([AVISO_CRUCE] if cruza else [])


def test_b1683_un_perfil_avisa_si_el_hueco_y_el_borde_se_cruzan():
    b, borde = _figura([(0, 0), (40, 0), (40, 40), (0, 40)])
    ids = [b.agregar_punto(*p) for p in [(30, 10), (37, 10), (37, 30), (30, 30)]]   # pared de 3 mm a la derecha
    hueco = [b.agregar_linea(ids[i], ids[(i + 1) % 4]) for i in range(4)]
    assert b.copia().desfasar_perfil(borde + hueco, -1)[1] == []
    assert b.desfasar_perfil(borde + hueco, -2)[1] == [AVISO_CRUCE]


def _radial(v):
    """{texto: activo} del menú radial de Boceto, y sus filas de abajo."""
    items = {i.texto: i.activo for i in v._items_radial_boceto()}
    filas = {f[0]: (f[3] if len(f) > 3 else True) for f in v._contexto_radial() if f}
    return items, filas


def test_el_menu_radial_pone_en_gris_lo_mismo_que_la_cinta_en_boceto_3d(ventana):
    rep._boceto3d(ventana, "linea")
    items, filas = _radial(ventana)
    assert [t for t, activo in items.items() if not activo] == ["Proyectar", "Desfase", "Cota de boceto"]
    assert filas["Manija de spline"] is False
    ventana.modo_boceto.paleta.checks["boceto3d"].setChecked(False)         # sin Boceto 3D vuelven todas
    items, filas = _radial(ventana)
    assert all(items.values()) and filas["Manija de spline"]
    ventana.modo_boceto.cancelar()
    items = _radial(ventana)[0]
    assert items.pop("Terminar boceto") is False and all(items.values())     # fuera del boceto piden el plano


@pytest.mark.parametrize(("unidad", "mostrado"), [("mm", "25.4"), ("in", "1 in")])
def test_cota_con_la_caja_vacia_no_cambia_el_largo_al_cambiar_de_unidad(ventana, unidad, mostrado):
    ventana.elegir_unidad("longitud", unidad)
    lz = rep._boceto(ventana, "cota", lambda b: b.agregar_linea(b.agregar_punto(0, 0), b.agregar_punto(25.4, 0)))
    lz.centro, lz.escala = (12.0, 3.0), 12.0
    for q in ((12, 0), (12, 8)):
        rep._clic(lz, *q)
    caja = lz.entrada.campos[0]
    assert caja.displayText().replace(",", ".") == mostrado
    caja.clear()
    l1._enter(lz)
    (cota,) = lz.b.cotas.values()
    (linea,) = lz.b.curvas.values()
    assert lz.b.medir(cota) == pytest.approx(25.4, abs=1e-6)
    assert abs(lz.b.coords(linea.p2)[0] - lz.b.coords(linea.p1)[0]) == pytest.approx(25.4, abs=1e-6)
