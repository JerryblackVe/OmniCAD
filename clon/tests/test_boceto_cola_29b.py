"""Cola 29b de Boceto (carril Pantalla): H94 (resto de B-1908), pulgadas, B-1907, B-1692, B-1696, B-1682 y B-1683."""
import math

import pytest
from PySide6.QtTest import QTest

import test_boceto_rep_l1 as l1
import test_boceto_rep_pantalla as pantalla
from omnicad.restricciones.boceto_geometria import dominio, evaluar_primitiva
from test_boceto_rep_pantalla import _boceto, _clic, _procesar, _triangulo_imposible

app_qt, ventana_del_modulo, ventana = pantalla.app_qt, pantalla.ventana_del_modulo, pantalla.ventana      # las mismas fixtures


# ------------------------------------------------------------ H94: «Qué choca» deja los nombres a la vista
def test_h94_f5_antes_del_diagnostico_muestra_la_lista_cuando_llega(ventana):
    lz = _boceto(ventana, "seleccionar", _triangulo_imposible)
    lz.resolver()
    ventana.acciones["sk_conflictos"].setEnabled(True)
    lz.mostrar_conflictos()                                    # sin esperar el diagnóstico (otro hilo)
    aviso = ventana.area.toast
    for _ in range(200):
        _procesar()
        if aviso.isVisible():
            break
        QTest.qWait(20)
    assert aviso.isVisible() and aviso.texto.text().replace("\xa0", " ").splitlines()[0] == "Chocan:"
    assert "cota distancia = 200" in aviso.texto.text().replace("\xa0", " ")
    ventana.modo_boceto._conflictos()
    assert aviso.titulo.text() == "1 advertencia(s)"           # pedirlo de nuevo no suma avisos
    assert lz.aplicar_cambio(lambda: lz.b.cotas.pop(max(lz.b.cotas))) and lz.resultado.ok
    ventana.modo_boceto._conflictos()                          # ya resuelto: la lista vieja no se queda
    assert not aviso.isVisible()


def test_h94_una_lista_larga_se_recorta_y_queda_entera_en_mas_informacion(ventana):
    def once(b):
        _triangulo_imposible(b)
        for n in range(8):
            p, q = b.agregar_punto(50, n * 10), b.agregar_punto(80, n * 10)
            b.agregar_cota("distancia", [b.agregar_linea(p, q)], str(30 + n))
    lz = _boceto(ventana, "seleccionar", once)
    lz.resolver()
    lz.conflictos                                              # espera el diagnóstico y le damos once culpables
    assert not lz.resultado.ok
    lz._conflictos = list(lz.b.cotas)
    lz._nombrar_conflictos()
    aviso = ventana.area.toast
    renglones = aviso.texto.text().replace("\xa0", " ").splitlines()
    assert len(renglones) == 10 and renglones[0] == "Chocan:" and renglones[-1] == "y 3 más", renglones
    assert aviso._detalle.startswith("Chocan: ") and aviso._detalle.count("cota ") == 11


def test_h94_sin_conflicto_no_sale_la_lista(ventana):
    lz = _boceto(ventana, "seleccionar", lambda b: b.agregar_punto(4, 4))
    lz.resolver()
    lz.mostrar_conflictos()
    _procesar()
    assert not ventana.area.toast.isVisible()


# ------------------------------------------------------------ en pulgadas, lo que el boceto dice va en pulgadas
def _rectangulo(b):
    p = [b.agregar_punto(*q) for q in ((0, 0), (25.4, 0), (25.4, 50.8), (0, 50.8))]
    for a, c in zip(p, p[1:] + p[:1], strict=True):
        b.agregar_linea(a, c)


def test_en_pulgadas_el_arrastre_el_area_y_la_espiral_no_dicen_mm(ventana):
    ventana.elegir_unidad("longitud", "in")
    lz = _boceto(ventana, "seleccionar", _rectangulo)
    lz.perfiles_sel = [0]
    assert len(lz.perfiles_seleccionados()) == 1
    assert lz.describir_seleccion() == "1 perfil de boceto | Área: 2 in²"
    lz.seleccion = set(lz.b.curvas)
    lz._marco = {"tipo": "mover", "caja": lz._caja_marco(), "giro": 0.0, "inicio": (0, 0), "actual": (25.4, 12.7),
                 "shift": False}
    assert lz._transformacion_marco()[0] == "Δ 1 ; 0.5 in"
    lz._marco = None
    with pytest.raises(Exception, match=r"la espiral pasa de [0-9.]+ in\.$"):
        lz._tope_espiral((0, 0), (1, 0), 1e7, 1e7)


def test_en_pulgadas_el_texto_y_limpiar_dicen_pulgadas_y_vuelven_a_mm(ventana):
    ventana.elegir_unidad("longitud", "in")
    lz = _boceto(ventana, "texto")
    dichos = []
    lz.mensaje.connect(dichos.append)
    _clic(lz, 0, 0)
    assert "Texto: clic en la otra esquina (o el mismo lugar: 0.197 in)." in dichos, dichos
    limpiar = ventana.modo_boceto.acciones["sk_limpiar"]
    assert "hasta 0.00039 in y" in limpiar.toolTip() and "mm" not in limpiar.toolTip()
    ventana.elegir_unidad("longitud", "mm")                    # con el boceto abierto
    assert "hasta 0.01 mm y" in limpiar.toolTip()


# ------------------------------------------------------------ B-1907: lo escrito no se redondea a lo que se muestra
def _direccion(lz, linea):
    (x1, y1), (x2, y2) = lz.b.coords(linea.p1), lz.b.coords(linea.p2)
    return math.degrees(math.atan2(y2 - y1, x2 - x1))


@pytest.mark.parametrize(("previa", "escrito", "cota", "direccion"), [
    (True, "33.333", "146.667", 146.667), (False, "210.05", "149.95", -149.95)])
def test_b1907_el_angulo_escrito_de_una_linea_no_se_redondea(ventana, previa, escrito, cota, direccion):
    lz = _boceto(ventana, "linea")
    dichos = l1._mensajes(lz)
    _clic(lz, 0, 0)
    if previa:
        _clic(lz, 20, 0)
    lz.cursor = (30, 12) if previa else (-9, -5)
    l1._teclear(lz, "15")
    l1._tab(lz)
    l1._teclear(lz, escrito)
    l1._enter(lz)
    assert cota in [c.expresion for c in lz.b.cotas.values()], (dichos, [c.expresion for c in lz.b.cotas.values()])
    nueva = [c for c in lz.b.curvas.values() if c.tipo == "linea" and not c.construccion][-1]
    assert _direccion(lz, nueva) == pytest.approx(direccion, abs=1e-6)


def test_b1907_una_cota_de_angulo_con_la_caja_vacia_queda_como_se_mostraba(ventana):
    def armar(b):
        o = b.agregar_punto(0, 0)
        b.agregar_linea(o, b.agregar_punto(20, 0))
        b.agregar_linea(o, b.agregar_punto(16.0, 10.5))
    lz = _boceto(ventana, "cota", armar)
    lz.centro, lz.escala = (8.0, 3.0), 12.0
    for q in ((10, 0), (8, 5.3), (14, 4)):
        _clic(lz, *q)
    mostrado = lz.entrada.campos[0].text()
    lz.entrada.campos[0].clear()
    l1._enter(lz)
    assert [c.expresion for c in lz.b.cotas.values()] == [mostrado] and mostrado == "33.275"


# ------------------------------------------------------------ B-1692: tras el empalme, la cota conservada mueve la línea
def _empalme_sin_tocarse(b, cortar):
    a, c, d, e = (b.agregar_punto(*q) for q in ((-20, 0), (-2, 0), (0, 2), (0, 20)))
    l1, l2 = b.agregar_linea(a, c), b.agregar_linea(d, e)
    k = b.agregar_cota("distancia", [l1], "18")
    getattr(b, cortar)(l1, l2, 5)
    return l1, k


@pytest.mark.parametrize("cortar", ["empalme", "chaflan"])
@pytest.mark.parametrize(("acomodo", "largo", "punta"), [(2, "25", -27.0), (2, "10", -12.0), (1, "25", -20.0)])
def test_b1692_la_cota_de_una_linea_que_no_llegaba_sigue_moviendo_la_linea(ventana, cortar, acomodo, largo, punta):
    lz = _boceto(ventana, "seleccionar", lambda b: None)
    lz.b.acomodo = acomodo                                     # 1: un archivo ya guardado se acomoda como antes
    hechos = []
    assert lz.aplicar_cambio(lambda: hechos.append(_empalme_sin_tocarse(lz.b, cortar)))
    (linea, cota), = hechos

    def cambiar():
        lz.b.cotas[cota].expresion = largo
    assert lz.aplicar_cambio(cambiar) and lz.resultado.ok
    x = [lz.b.coords(p)[0] for p in lz.b.curvas[linea].extremos()]
    assert min(x) == pytest.approx(punta, abs=1e-6) and max(x) == pytest.approx(-5.0, abs=1e-6)
    assert lz.b.medir(lz.b.cotas[cota]) == pytest.approx(float(largo), abs=1e-6)


def test_b1692_un_punto_puesto_sobre_la_linea_se_sigue_moviendo_el(ventana):
    lz = _boceto(ventana, "seleccionar", lambda b: None)
    hechos = []

    def armar():
        a, c = lz.b.agregar_punto(0, 0), lz.b.agregar_punto(20, 0)
        p = lz.b.agregar_punto(8, 0)
        lz.b.agregar_restriccion("coincidente", [p, lz.b.agregar_linea(a, c)])
        hechos.append((a, p, lz.b.agregar_cota("distancia", [a, p], "8")))
    assert lz.aplicar_cambio(armar)
    (a, p, cota), = hechos

    def cambiar():
        lz.b.cotas[cota].expresion = "12"
    assert lz.aplicar_cambio(cambiar)
    assert lz.b.coords(p)[0] == pytest.approx(12.0, abs=1e-6) and lz.b.coords(a) == pytest.approx((0, 0), abs=1e-6)


# ------------------------------------------------------------ B-1696: la manija activada después de espejar
def _muestras(b, sid):
    prim = b.primitivas(sid)[0]
    t0, t1, _periodica = dominio(prim)
    return [evaluar_primitiva(prim, t0 + (t1 - t0) * i / 20)[0] for i in range(21)]


@pytest.mark.parametrize("pts", [[(2, 0), (8, 6), (14, 0)], [(0, 0), (8, 6), (14, 0)]])
@pytest.mark.parametrize("en", ["original", "copia"])
def test_b1696_la_manija_activada_despues_de_espejar_queda_en_las_dos(ventana, pts, en):
    lz = _boceto(ventana, "seleccionar", lambda b: None)
    hechos = []

    def armar():
        s = lz.b.agregar_spline([lz.b.agregar_punto(*q) for q in pts])
        eje = lz.b.agregar_linea(lz.b.agregar_punto(0, -10), lz.b.agregar_punto(0, 10))
        hechos.extend([s, next(i for i in lz.b.simetria([s], eje) if lz.b.curvas[i].tipo == "spline")])
    assert lz.aplicar_cambio(armar)
    s, espejada = hechos
    tocada = s if en == "original" else espejada
    punto = lz.b.curvas[tocada].pts[1]
    assert lz.aplicar_cambio(lambda: lz.b.activar_manija(tocada, punto, 40.0, 8.0), operacion=True)
    assert len(lz.b.curvas[s].manijas) == len(lz.b.curvas[espejada].manijas) == 1
    reflejo = sorted((-x, y) for x, y in _muestras(lz.b, s))
    for a, b in zip(reflejo, sorted(_muestras(lz.b, espejada)), strict=True):
        assert a == pytest.approx(b, abs=1e-6)
