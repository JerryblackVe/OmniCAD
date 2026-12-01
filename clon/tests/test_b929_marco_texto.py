import math

import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.api.herramientas_boceto import op_boceto
from omnicad.restricciones import Boceto
from omnicad.restricciones import objetos
from omnicad.timeline.parametros import TablaParametros
from omnicad.ui.editor_boceto import Lienzo
from omnicad.ui.modo_boceto import PanelCaracter


@pytest.fixture
def lienzo():
    app = QApplication.instance() or QApplication([])
    lz = Lienzo(Boceto(), TablaParametros().evaluar)
    lz.resize(900, 650)
    lz.show()
    yield lz
    lz.close()
    lz.deleteLater()
    app.processEvents()


def test_caracter_agrega_marco_a_texto_existente(lienzo):
    lz = lienzo
    tid = lz.b.agregar_texto((10, 20), "Hola", angulo=61.6)
    lz.resolver()
    lz.editar_texto(tid, lz.a_px(10, 20))
    panel = PanelCaracter(lz)
    panel.cargar(lz.opciones)
    panel.cambio.connect(lz.opciones.__setitem__)
    assert panel.con_marco.isEnabled() and not panel.con_marco.isChecked()
    panel.con_marco.click()
    lz.confirmar_texto_pendiente()
    lz.editar_texto(tid, lz.a_px(10, 20))
    panel.cargar(lz.opciones)
    assert panel.con_marco.isChecked()
    assert "ya tiene" in panel.con_marco.toolTip()
    assert len(lz.b._lineas_auxiliares(lz.b.curvas[tid])) == 4


@pytest.mark.parametrize("proporcional", [True, False])
def test_marco_agregado_sigue_giro_y_escala_vectorial(lienzo, proporcional):
    lz = lienzo
    tid = lz.b.agregar_texto((10, 20), "I")
    lz.resolver()
    lz.objetos.registrar_textos()
    lz.seleccion = list(lz.b.objetos)
    assert lz.objetos.confirmar_campo("angulo", 61.6, "61.6")
    lados = lz.b.agregar_marco_texto(tid, 40, 10)
    lz.resolver()
    a, b = lz.b.primitivas(lados[0])[0][2:]
    assert math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) == pytest.approx(61.6)
    oid = lz.seleccion[0]
    lz.b.objetos[oid]["proporciones"] = proporcional
    assert lz.objetos.confirmar_campo("ancho", 60, "60")
    lz.seleccion = []  # El marco se ve sin el rectángulo de las asas de selección.
    poligonos = lz.objetos._datos()[oid][0].toSubpathPolygons()
    def pixel(q):
        return round(q.x(), 5), round(q.y(), 5)

    bordes = {frozenset((pixel(a), pixel(b))) for poli in poligonos for a, b in zip(poli, list(poli)[1:], strict=False)}
    for lid in lados:
        a, b = lz.b.primitivas(lid)[0][2:]
        assert frozenset((pixel(lz.a_px(*a)), pixel(lz.a_px(*b)))) in bordes
    assert math.dist(*lz.b.primitivas(lados[0])[0][2:]) == pytest.approx(60)
    assert math.dist(*lz.b.primitivas(lados[1])[0][2:]) == pytest.approx(15 if proporcional else 10)


def test_arrastrar_texto_mueve_su_marco(lienzo):
    lz = lienzo
    tid = lz.b.agregar_texto((10, 20), "Hola")
    lado = lz.b.agregar_marco_texto(tid, 40, 10)[0]
    lz.resolver()
    lz.objetos.snap = False
    oid = next(iter(lz.b.objetos))
    lz.seleccion = [oid]
    ini, fin = lz.a_px(20, 23), lz.a_px(27, 29)
    for tipo, pos, boton, botones in (
        (QEvent.MouseButtonPress, ini, Qt.LeftButton, Qt.LeftButton),
        (QEvent.MouseMove, fin, Qt.NoButton, Qt.LeftButton),
        (QEvent.MouseButtonRelease, fin, Qt.LeftButton, Qt.NoButton),
    ):
        QApplication.sendEvent(lz, QMouseEvent(tipo, pos, lz.mapToGlobal(pos), boton, botones, Qt.NoModifier))
    assert lz.b.primitivas(lado)[0][2] == pytest.approx((17, 26))


def test_edit_text_puede_agregar_marco():
    s = api.Sesion()
    assert api.llamar(s, "create_sketch", {"plane": "XY"})["ok"]
    assert api.llamar(s, "add_text", {"text": "Hola", "x": 10, "y": 20})["ok"]
    tid = next(i for i, c in op_boceto(s, None).boceto.curvas.items() if c.tipo == "texto")
    r = api.llamar(s, "edit_text", {"entity": tid, "frame": True, "frame_height": 8, "angle": 61.6})
    assert r["ok"], r
    b = op_boceto(s, None).boceto
    assert b.angulo_texto(tid) == pytest.approx(61.6)
    assert math.dist(b.esquina_marco(tid, "bl"), b.esquina_marco(tid, "tl")) == pytest.approx(8)


def _punto_medio(lz, lado):
    a, b = lz.b.primitivas(lado)[0][2:]
    return lz.a_px((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)


def _clic(lz, pos):
    QTest.mouseClick(lz, Qt.LeftButton, Qt.NoModifier, pos.toPoint())


def _escribir_cota(lz, valor):
    assert lz.entrada is not None
    campo = lz.entrada.campos[0]
    campo.selectAll()
    QTest.keyClicks(campo, str(valor))
    QTest.keyClick(campo, Qt.Key_Return)
    assert lz.resultado.ok


def _caja_letras(lz, tid):
    x0, y0, x1, y1 = objetos.caja(lz.b, [tid])
    return x0, y0, x1 - x0, y1 - y0


@pytest.mark.parametrize("giro", [0, 61.6])
def test_lados_vectorizados_se_eligen_y_una_cota_a_otra_linea_mueve_letras(lienzo, giro):
    lz = lienzo
    tid = lz.b.agregar_texto((-20, 0), "I")
    lados = lz.b.agregar_marco_texto(tid, 40, 10)
    oid = next(iter(lz.b.objetos))
    lz.resolver()
    lz.seleccion = [oid]
    assert lz.objetos.confirmar_campo("y", 12, "12")
    if giro:
        assert lz.objetos.confirmar_campo("angulo", giro, str(giro))
    lz.seleccion = []
    a, b = lz.b.primitivas(lados[0])[0][2:]
    nx, ny = -math.sin(math.radians(giro)), math.cos(math.radians(giro))
    ref = lz.b.agregar_linea((a[0] - 24 * nx, a[1] - 24 * ny), (b[0] - 24 * nx, b[1] - 24 * ny))
    lz.b.agregar_restriccion("fijo", [ref])
    lz.resolver()
    for lado in lados:
        _clic(lz, _punto_medio(lz, lado))
        assert lz.seleccion == [lado]
    lz.seleccion = []
    lz.set_herramienta("cota")
    receta = lz.b.a_dict()
    _clic(lz, _punto_medio(lz, lados[0]))
    _clic(lz, _punto_medio(lz, ref))
    assert float(lz.entrada.campos[0].text()) == pytest.approx(24)
    QTest.keyClick(lz.entrada.campos[0], Qt.Key_Escape)
    assert lz.b.a_dict() == receta
    lz.set_herramienta("cota")
    _clic(lz, _punto_medio(lz, lados[0]))
    _clic(lz, _punto_medio(lz, ref))
    _escribir_cota(lz, 24)
    cota, = lz.b.cotas.values()
    assert not cota.referencia and cota.entidades == [lados[0], ref]
    lz.set_herramienta("r_paralela")
    _clic(lz, _punto_medio(lz, lados[0]))
    _clic(lz, _punto_medio(lz, ref))
    assert any(r.tipo == "paralela" and r.entidades == [lados[0], ref] for r in lz.b.restricciones.values())
    lz.b.agregar_cota("distancia", [lados[0]], "40")
    lz.b.agregar_cota("distancia", [lados[1]], "10")
    assert lz.resolver().ok
    antes = _caja_letras(lz, tid)
    lz.editar_cota(cota.id, lz.a_px(25, -5))
    _escribir_cota(lz, 30)
    assert lz.b.medir(cota) == pytest.approx(30)
    despues = _caja_letras(lz, tid)
    assert (despues[0] - antes[0]) * nx + (despues[1] - antes[1]) * ny == pytest.approx(6, abs=1e-5)
    assert despues[2:] == pytest.approx(antes[2:])
    lz.deshacer()
    assert _caja_letras(lz, tid) == pytest.approx(antes)
    lz.rehacer()
    assert _caja_letras(lz, tid) == pytest.approx(despues)


@pytest.mark.parametrize("lado, medida", [(0, 40), (1, 10)])
@pytest.mark.parametrize("proporcional", [True, False])
def test_editar_cota_del_marco_redimensiona_la_tinta(lienzo, lado, medida, proporcional):
    lz = lienzo
    tid = lz.b.agregar_texto((-20, 0), "I")
    lados = lz.b.agregar_marco_texto(tid, 40, 10)
    lz.b.agregar_restriccion("horizontal", [lados[0]])
    lz.b.objetos[next(iter(lz.b.objetos))]["proporciones"] = proporcional
    lz.resolver()
    lz.set_herramienta("cota")
    _clic(lz, _punto_medio(lz, lados[lado]))
    _clic(lz, lz.a_px(0, -12) if lado == 0 else lz.a_px(28, 5))
    _escribir_cota(lz, medida)
    cota = next(c for c in lz.b.cotas.values() if c.entidades == [lados[lado]])
    assert not cota.referencia
    antes = _caja_letras(lz, tid)
    lz.editar_cota(cota.id, lz.a_px(25, -5))
    _escribir_cota(lz, medida * 1.5)
    despues = _caja_letras(lz, tid)
    assert despues[2] / antes[2] == pytest.approx(1.5 if proporcional or lado == 0 else 1, abs=1e-5)
    assert despues[3] / antes[3] == pytest.approx(1.5 if proporcional or lado == 1 else 1, abs=1e-5)
    reabierto = Boceto.desde_dict(lz.b.a_dict())
    assert objetos.caja(reabierto, [tid]) == pytest.approx(objetos.caja(lz.b, [tid]))


def test_horizontal_y_coincidente_usando_el_marco_girado(lienzo):
    lz = lienzo
    tid = lz.b.agregar_texto((-20, 5), "I")
    lados = lz.b.agregar_marco_texto(tid, 40, 10)
    lz.resolver()
    # El lateral vertical local es el que aparece casi horizontal en el visor.
    lz.seleccion = list(lz.b.objetos)
    assert lz.objetos.confirmar_campo("angulo", 75, "75")
    lz.seleccion = []
    lz.set_herramienta("r_horizontal_vertical")
    _clic(lz, _punto_medio(lz, lados[1]))
    assert any(r.tipo == "horizontal" and r.entidades == [lados[1]] for r in lz.b.restricciones.values())
    a, b = lz.b.primitivas(lados[1])[0][2:]
    assert a[1] == pytest.approx(b[1], abs=1e-6)
    p = lz.b.curvas[tid].punto
    x, y = lz.b.coords(p)
    ref = lz.b.agregar_linea((x + 8, y - 12), (x + 25, y - 12))
    q = lz.b.curvas[ref].p1
    lz.b.agregar_restriccion("fijo", [ref])
    lz.resolver()
    lz.set_herramienta("r_coincidente")
    _clic(lz, lz.a_px(*lz.b.coords(p)))
    _clic(lz, lz.a_px(*lz.b.coords(q)))
    assert lz.b.coords(p) == pytest.approx(lz.b.coords(q))
    assert any(r.tipo == "coincidente" and r.entidades == [p, q] for r in lz.b.restricciones.values())
