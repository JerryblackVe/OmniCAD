"""Lote 28C del carril Reparar: B-1915, B-1928, B-1665 y B-1684."""

import math

import numpy as np
import pytest
import test_boceto_rep_pantalla as rep
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.restricciones import Boceto, objetos, resolver
from omnicad.ui import dialogos_boceto

app_qt, ventana_del_modulo, ventana = rep.app_qt, rep.ventana_del_modulo, rep.ventana      # las mismas fixtures


def _pedir(s, herramienta, **a):
    r = api.llamar(s, herramienta, a)
    assert r["ok"], r
    return r


def _clic_mm(v, x, y, z):
    """Clic del mouse (evento al lienzo) donde se ve el punto del modelo."""
    lz = v.modo_boceto.lienzo
    p = v.visor.proyectar(np.array([x, y, z], float))
    pos = lz.mapFromGlobal(v.visor.mapToGlobal(QPoint(round(p.x()), round(p.y()))))
    assert lz.rect().contains(pos), (x, y, z, pos)
    QTest.mouseClick(lz, Qt.LeftButton, Qt.NoModifier, pos)


# ------------------------------------------------------------ B-1915: re-vincular la proyección de un eje a un círculo
def _eje_perdido(v, s):
    """Boceto «S» con la proyección de un eje de trabajo que después se suprimió, abierto y con «Re-vincular» pulsado."""
    eje = _pedir(s, "create_construction_axis", type="dos_planos", references=["XY", "XZ"])["result"]["axis"]["id"]
    _pedir(s, "create_sketch", plane="XY", name="S")
    _pedir(s, "project_to_sketch", sketch="S", references=[eje])
    caja = _pedir(s, "create_box", length=4, width=4, height=4, x=40, y=40)["result"]["feature"]["id"]
    _pedir(s, "suppress_feature", feature=[eje, caja])          # con dos pasos, lo que dependía queda perdido
    v._actualizar()
    v.editar_operacion(next(o for o in v.doc.operaciones if o.nombre == "S").id)
    QTest.qWait(400)
    v.visor.encuadrar()
    QTest.qWait(400)
    lz = v.modo_boceto.lienzo
    assert lz.perdidas, "el eje suprimido deja la proyección perdida"
    d = dialogos_boceto.DialogoPerdidas(lz)
    d.lista.setCurrentRow(0)
    d.b_revincular.click()
    d.deleteLater()
    mensajes = []
    lz.mensaje.connect(mensajes.append)
    return lz, mensajes


def test_b1915_revincular_un_eje_a_una_arista_circular_avisa_en_vez_de_romperse(ventana):
    v = ventana
    v.resize(1400, 900)
    s = api.Sesion(v.doc)
    _pedir(s, "create_cylinder", radius=10, height=5)
    lz, mensajes = _eje_perdido(v, s)
    antes = lz.b.a_dict()
    _clic_mm(v, 0, -10, 5)
    assert mensajes and mensajes[-1] == "La proyección cambió: rompé el vínculo.", (mensajes, v.cuadros)
    assert lz.b.a_dict() == antes


def test_b1915_revincular_un_eje_a_una_arista_recta_no_la_alarga_como_al_eje(ventana):
    v = ventana
    v.resize(1400, 900)
    s = api.Sesion(v.doc)
    _pedir(s, "create_box", length=30, width=20, height=5)
    lz, mensajes = _eje_perdido(v, s)
    _clic_mm(v, 0, -10, 5)                      # la arista de 30 mm del lado -Y
    assert not lz.perdidas, (mensajes, v.cuadros)
    registro = lz.b.proyecciones[0]
    a, b = lz.b.curvas[registro["ids"][0]].puntos()
    assert abs(float(np.linalg.norm(np.subtract(lz.b.coords(a), lz.b.coords(b)))) - 30) < 1e-6
    assert not registro.get("infinitas")


# ------------------------------------------------------------ B-1928: el origen no se mueve con lo que está acotado a él
def _circulos_acotados_al_origen():
    b = Boceto()
    b.asegurar_referencias([b.ORIGEN])
    ids = [b.agregar_circulo((20, 0), 3), b.agregar_circulo((0, 20), 3)]
    for c in ids:
        b.agregar_cota("distancia", [b.ORIGEN, b.curvas[c].centro], 20)
    return b, ids


@pytest.mark.parametrize("accion", [
    lambda b, ids: b.transformar(ids, dx=5, dy=7), lambda b, ids: b.transformar(ids, angulo=30, centro=(20, 0)),
    lambda b, ids: b.escalar(ids, (20, 0), 2.0), lambda b, ids: b.transformar(ids, dx=50, copiar=True)],
    ids=["mover", "girar", "escalar", "copiar"])
def test_b1928_el_origen_no_viaja_con_los_circulos_acotados_a_el(accion):
    b, ids = _circulos_acotados_al_origen()
    accion(b, ids)
    assert b.coords(b.ORIGEN) == (0.0, 0.0)
    assert all(any(p in c.puntos() for c in b.curvas.values()) for p in b.puntos if p != b.ORIGEN), "punto suelto de más"


def test_b1928_arrastrar_el_marco_en_la_ventana_no_corre_el_origen(ventana):
    v = ventana
    b, ids = _circulos_acotados_al_origen()
    v._iniciar_boceto(b, geo.Plano("XY"), {"op": None, "plano": "XY", "marco": None})
    QTest.qWait(300)
    lz = v.modo_boceto.lienzo
    lz.resolver()
    lz.seleccion = list(ids)
    q = lz._manijas_marco(lz._caja_marco())["mover"]
    desde = lz.a_mm(q)
    hasta = (desde[0] + 8, desde[1] + 6)
    QTest.mousePress(lz, Qt.LeftButton, Qt.NoModifier, q.toPoint())
    rep._mover(lz, hasta)
    rep._soltar(lz, hasta)
    QTest.qWait(100)
    assert lz.b.coords(lz.b.ORIGEN) == (0.0, 0.0)
    for c in ids:
        x, y = lz.b.coords(lz.b.curvas[c].centro)
        assert abs(math.hypot(x, y) - 20) < 1e-6                 # la cota sigue midiendo desde el origen
    assert lz.b.coords(lz.b.curvas[ids[0]].centro) != (20.0, 0.0)          # y el arrastre algo movió


# ------------------------------------------------------------ B-1665: girar o voltear un patrón de objetos entero
def _patron_de_objetos(v):
    """Ventana con un boceto: una línea hecha objeto, repetida 3 veces cada 20 mm hacia +X; todo el patrón elegido."""
    b = Boceto()
    obj = objetos.crear(b, [b.agregar_linea((10, 0), (14, 3))], "Forma")
    b.patron_rectangular([obj], 3, 20, dir1=(1.0, 0.0), modo="espaciado")
    v._iniciar_boceto(b, geo.Plano("XY"), {"op": None, "plano": "XY", "marco": None})
    QTest.qWait(300)
    lz = v.modo_boceto.lienzo
    lz.resolver()
    lz.seleccion = list(lz.b.objetos)
    lz.seleccion_cambiada.emit()
    QTest.qWait(200)
    return lz


def _al_reeditar(boceto):
    """Cajas de los objetos antes y después de rehacer el patrón con sus mismos datos (Editar patrón › Aceptar)."""
    def cajas(b):
        return sorted(tuple(round(float(x), 6) for x in objetos.caja(b, [i])) for i in b.objetos)
    b = Boceto.desde_dict(boceto.a_dict())
    registro = b.patrones[0]
    b.editar_patron(registro["id"], **registro["params"])
    return cajas(boceto), cajas(b)


def test_b1665_girar_desde_el_panel_el_patron_entero_gira_su_direccion(ventana):
    lz = _patron_de_objetos(ventana)
    campo = ventana.modo_boceto.lienzo.objetos.panel.campos["angulo"]
    campo.setFocus()
    campo.selectAll()
    QTest.keyClicks(campo, "90")
    QTest.keyClick(campo, Qt.Key_Return)
    QTest.qWait(200)
    registro = lz.b.patrones[0]
    assert registro["params"]["dir1"] == pytest.approx([0.0, 1.0], abs=1e-9)
    antes, despues = _al_reeditar(lz.b)
    assert despues == antes


def _rejilla():
    b = Boceto()
    obj = objetos.crear(b, [b.agregar_linea((10, 5), (14, 8))], "Forma")
    b.patron_rectangular([obj], 3, 20, 2, 30, modo="espaciado")
    return b, list(b.objetos)


@pytest.mark.parametrize(("accion", "dir1", "dir2", "d1", "d2"), [
    (lambda b, ids: objetos.transformar(b, ids, objetos.afin(sx=-1)), (-1, 0), (0, 1), 20, 30),           # voltear
    (lambda b, ids: objetos.transformar(b, ids, objetos.afin(sx=2, sy=3)), (1, 0), (0, 1), 40, 90),       # sin proporciones
    (lambda b, ids: b.transformar(ids, angulo=90), (0, 1), (-1, 0), 20, 30),                              # Mover: una vez
    (lambda b, ids: b.reflejar(ids, (0, 0)), (-1, 0), (0, 1), 20, 30),
    (lambda b, ids: b.escalar(ids, (0, 0), 2), (1, 0), (0, 1), 40, 60)],
    ids=["voltear", "escala sin proporciones", "mover", "reflejar", "escalar"])
def test_b1665_el_patron_entero_de_objetos_lleva_su_direccion(accion, dir1, dir2, d1, d2):
    b, ids = _rejilla()
    accion(b, ids)
    p = b.patrones[0]["params"]
    assert p["dir1"] == pytest.approx(dir1, abs=1e-9) and p["dir2"] == pytest.approx(dir2, abs=1e-9)
    assert (p["distancia1"], p["distancia2"]) == pytest.approx((d1, d2))
    antes, despues = _al_reeditar(b)
    assert despues == antes


def test_b1665_con_un_patron_circular_por_coordenadas_se_puede_mover_lo_demas():
    b = Boceto()
    linea, otra = b.agregar_linea((30, 0), (34, 3)), b.agregar_linea((0, 50), (10, 50))
    b.patron_circular([linea], (10.0, 0.0), 4)
    b.transformar([otra], dx=1)                     # daba TypeError: unhashable type: 'list'
    assert b.patrones[0]["params"]["centro"] == [10.0, 0.0]


def test_b1665_centrar_desde_el_panel_lleva_el_centro_del_patron_circular():
    b = Boceto()
    b.patron_circular([objetos.crear(b, [b.agregar_linea((30, 0), (34, 3))], "Forma")], (10.0, 0.0), 4)
    objetos.alinear(b, list(b.objetos), "origen")
    assert b.patrones[0]["params"]["centro"] != pytest.approx((10.0, 0.0))
    antes, despues = _al_reeditar(b)
    assert despues == antes


def test_b1665_voltear_por_la_api_voltea_la_direccion():
    s = api.Sesion()
    _pedir(s, "create_sketch", plane="XY", name="S")
    op = next(o for o in s.doc.operaciones if o.nombre == "S")
    b, ids = _rejilla()                             # la API no arma patrones de objetos: se carga armado
    op.boceto = b
    s.doc.recalcular()
    _pedir(s, "transform_vector_objects", sketch="S", objects=ids, scale_x=-1, scale_y=1)
    p = s.doc.estado_final.bocetos[op.id].boceto.patrones[0]["params"]
    assert p["dir1"] == pytest.approx((-1, 0), abs=1e-9)


# ------------------------------------------------------------ B-1684: girar 90° cruza horizontales y verticales
def _rect_acotado():
    """Rectángulo 50 × 30 desde el origen (anclado), con una cota horizontal y una vertical."""
    s = api.Sesion()
    _pedir(s, "create_sketch", plane="XY", name="B")
    _pedir(s, "draw_rectangle", sketch="B", x1=0, y1=0, x2=50, y2=30)
    p = {(round(q["x"]), round(q["y"])): q["id"] for q in _pedir(s, "get_sketch", sketch="B")["result"]["points"]}
    _pedir(s, "add_dimension", sketch="B", type="horizontal", entities=[p[0, 0], p[50, 0]])
    _pedir(s, "add_dimension", sketch="B", type="vertical", entities=[p[0, 0], p[0, 30]])
    return s


def _foto(s):
    g = _pedir(s, "get_sketch", sketch="B")["result"]
    return (sorted(c["type"] for c in g["constraints"]), sorted((d["type"], round(d["value"], 6)) for d in g["dimensions"]),
            sorted((round(q["x"], 6), round(q["y"], 6)) for q in g["points"]))


def _resuelto_de_nuevo(s):
    """Los puntos después de mover uno y volver a resolver: las restricciones y cotas tienen que sostener la figura."""
    op = next(o for o in s.doc.operaciones if o.nombre == "B")
    b = s.doc.estado_final.bocetos[op.id].boceto.copia()
    resolver(b, {k: float(c.expresion.split()[0]) for k, c in b.cotas.items()})
    return sorted((round(p.x, 6), round(p.y, 6)) for i, p in b.puntos.items() if i != b.ORIGEN)


@pytest.mark.parametrize(("angulo", "h", "v", "xs", "ys"), [
    (90, 30, 50, (-30, 0), (0, 50)), (-90, 30, 50, (0, 30), (-50, 0)), (270, 30, 50, (0, 30), (-50, 0)),
    (180, 50, 30, (-50, 0), (-30, 0))])
def test_b1684_girar_de_a_90_conserva_restricciones_cotas_y_anclaje(angulo, h, v, xs, ys):
    s = _rect_acotado()
    antes = _foto(s)
    r = _pedir(s, "transform_sketch", sketch="B", angle=angulo, center_x=0, center_y=0)
    assert not r["avisos"], r
    restricciones, cotas, puntos = _foto(s)
    assert restricciones == antes[0] and "fix" in restricciones
    assert cotas == [("horizontal", h), ("vertical", v)]
    esperado = sorted((float(x), float(y)) for x in xs for y in ys)
    assert sorted(set(puntos)) == esperado
    assert _resuelto_de_nuevo(s) == esperado


def test_b1684_girar_90_lejos_del_anclaje_lo_suelta_y_avisa():
    s = _rect_acotado()
    r = _pedir(s, "transform_sketch", sketch="B", angle=90, center_x=100, center_y=0)
    assert r["avisos"] == ["Las restricciones o las cotas se han eliminado durante la operación (1 restricción, 0 cotas)."]
    assert [c["type"] for c in _pedir(s, "get_sketch", sketch="B")["result"]["constraints"]].count("horizontal") == 2


def test_b1684_copiar_girando_90_copia_las_cruzadas():
    b = Boceto()
    linea = b.agregar_linea((10, 0), (30, 0))
    b.agregar_restriccion("horizontal", [linea])
    b.agregar_cota("distancia_h", [linea], 20)
    nueva = next(i for i in b.transformar([linea], angulo=90, copiar=True) if i in b.curvas)
    assert [r.tipo for r in b.restricciones.values() if nueva in r.entidades] == ["vertical"]
    cota = next(c for c in b.cotas.values() if nueva in c.entidades)
    antes = [b.coords(p) for p in b.curvas[nueva].puntos()]
    assert cota.tipo == "distancia_v"
    resolver(b, {k: 20.0 for k in b.cotas})
    assert [b.coords(p) for p in b.curvas[nueva].puntos()] == [pytest.approx(q) for q in antes]


def test_b1684_en_la_ventana_con_el_panel_girar_90(ventana):
    v = ventana
    b = Boceto()
    b.agregar_rectangulo((10, 10), (60, 40))
    v._iniciar_boceto(b, geo.Plano("XY"), {"op": None, "plano": "XY", "marco": None})
    QTest.qWait(300)
    lz = v.modo_boceto.lienzo
    lz.resolver()
    tipos = sorted(r.tipo for r in lz.b.restricciones.values())
    lz.seleccion = list(lz.b.curvas)
    lz.set_herramienta("mover")
    lz.transformar.base = (0.0, 0.0)
    lz.transformar.textos["angulo"] = "90"
    assert lz.transformar.aceptar() is True
    assert sorted(r.tipo for r in lz.b.restricciones.values()) == tipos
    assert sorted({(round(p.x, 6), round(p.y, 6)) for p in lz.b.puntos.values()}) == [(-40, 10), (-40, 60), (-10, 10),
                                                                                      (-10, 60)]
