"""Lote 32C del boceto: el panel de patrón no redondea, el espejo con cotas contra el origen, el rectángulo de centro y la
cota de un punto a un lado."""
import math

import pytest
import test_boceto_rep_pantalla as rep
from PySide6.QtTest import QTest
from omnicad.nucleo import geometria as geo
from omnicad.restricciones import Boceto, resolver
from omnicad.restricciones.boceto_crear import agregar_poligono, agregar_rectangulo_3p, agregar_rectangulo_centro
from omnicad.restricciones.boceto_entidades import Circulo, Linea

app_qt, ventana_del_modulo, ventana = rep.app_qt, rep.ventana_del_modulo, rep.ventana      # las mismas fixtures


@pytest.mark.parametrize("tipo", ["rectangular", "circular"])
def test_32c_editar_en_el_panel_un_patron_sin_expresiones_conserva_los_valores_exactos(ventana, tipo):
    """Lo hecho por el núcleo no tiene expresiones: el campo muestra 3 decimales y antes eso era lo que se guardaba."""
    b = Boceto()
    circulo = b.agregar_circulo((50, 0), 2)
    if tipo == "rectangular":
        b.patron_rectangular([circulo], 2, 20.1234567, 2, 15.7654321, (1.0, 0.0), (0.0, 1.0), "espaciado")
        quedan = {"distancia1": 20.1234567, "distancia2": 15.7654321}
    else:
        b.patron_circular([circulo], (1.2345678, 2.3456789), 3, 123.4567891)
        quedan = {"angulo_total": 123.4567891, "centro": [1.2345678, 2.3456789]}
    ventana._iniciar_boceto(b, geo.Plano("XY"), {"op": None, "plano": "XY", "marco": None})
    QTest.qWait(300)
    lz = ventana.modo_boceto.lienzo
    assert lz.editar_patron(lz.b.patrones[0]["id"]) is not False
    assert lz.patron.aceptar()
    assert {k: lz.b.patrones[0]["params"][k] for k in quedan} == quedan
    assert not lz.b.patrones[0]["params"]["expresiones"]
    if tipo == "circular":                       # cambiar la X no redondea la Y
        assert lz.editar_patron(lz.b.patrones[0]["id"]) is not False
        lz.patron.recibir({**lz.patron.textos, "centro_x": "3"})
        assert lz.patron.aceptar()
        assert lz.b.patrones[0]["params"]["centro"] == [3.0, 2.3456789]
    else:                                        # ⇄ cambia el signo, no el valor
        assert lz.editar_patron(lz.b.patrones[0]["id"]) is not False
        lz.patron.invertir("distancia1")
        assert lz.patron.aceptar()
        assert lz.b.patrones[0]["params"]["distancia1"] == -20.1234567


@pytest.mark.parametrize("al_reves", [False, True], ids=["desde_el_origen", "hacia_el_origen"])
@pytest.mark.parametrize("horizontal", [True, False])
def test_32c_espejar_con_una_cota_contra_algo_que_no_se_espeja_no_salta_al_otro_lado(horizontal, al_reves):
    b = Boceto()
    b.asegurar_referencias([0])
    abajo, derecha, *_ = b.agregar_rectangulo((10, 5), (40, 25))
    esquina = b.curvas[abajo].p1
    tipo, k, valor = ("distancia_h", 0, 10.0) if horizontal else ("distancia_v", 1, 5.0)
    lado = b.agregar_cota("distancia_h" if horizontal else "distancia_v", [abajo if horizontal else derecha], 30 if horizontal else 20)
    cota = b.agregar_cota(tipo, [esquina, 0] if al_reves else [0, esquina], valor)
    b.reflejar(list(b.curvas), (0, 0), horizontal)
    for nuevo in (valor, valor + 2):
        resolver(b, {cota: nuevo, lado: 30.0 if horizontal else 20.0})
        assert b.coords(esquina)[k] == pytest.approx(-nuevo, abs=1e-6)


def test_32c_espejar_en_el_lugar_no_invierte_la_cota_que_sigue_del_mismo_lado():
    """Espejo sobre el centro del rectángulo: la esquina sigue a la derecha del origen y la cota no cambia de signo."""
    b = Boceto()
    b.asegurar_referencias([0])
    abajo, *_ = b.agregar_rectangulo((10, 5), (40, 25))
    esquina = b.curvas[abajo].p1
    cota = b.agregar_cota("distancia_h", [0, esquina], 10)
    b.reflejar(list(b.curvas), (25, 15), True)
    assert b.cotas[cota].datos["signo"] == 1.0


def _cota(b, tipo, entidades):
    return b.agregar_cota(tipo, entidades, repr(b.medir_cota(tipo, entidades)))


def _central(corte, esquinas, medida, antes=False):
    """Rectángulo de centro 40×20 con `corte` de 3 en `esquinas` y la cota `medida`, puesta antes o después de cortar."""
    b = Boceto()
    ls = agregar_rectangulo_centro(b, (3, 7), (23, 17))
    centro = next(r.entidades[0] for r in b.restricciones.values() if r.tipo == "punto_medio")
    punta = [b.curvas[ls[i]].p1 for i in range(4)]
    tipo, entidades = {"ancho": ("distancia", [ls[0]]), "alto": ("distancia", [ls[1]]),
                       "ancho_arriba": ("distancia", [ls[2]]), "alto_izq": ("distancia", [ls[3]]),
                       "entre_h": ("distancia", [ls[1], ls[3]]), "entre_v": ("distancia", [ls[0], ls[2]]),
                       "diagonal": ("distancia", [punta[0], punta[2]]), "puntos_h": ("distancia_h", [punta[0], punta[2]]),
                       "puntos_v": ("distancia_v", [punta[2], punta[0]]), "medio_ancho": ("distancia_h", [centro, punta[0]]),
                       "medio_alto": ("distancia_v", [punta[2], centro])}[medida]
    cota = _cota(b, tipo, entidades) if antes else None
    for e in esquinas if corte else ():
        getattr(b, corte)(ls[e], ls[(e + 1) % 4], 3)
    cota = cota or _cota(b, tipo, entidades)
    assert resolver(b, {i: b.medir(c) for i, c in b.cotas.items()}).ok
    return b, centro, cota


def _cambiar(b, cota, delta):
    valores = {i: b.medir(c) for i, c in b.cotas.items()}
    valores[cota] += delta
    r = resolver(b, valores)
    assert r.ok, r.mensaje
    assert b.medir(b.cotas[cota]) == pytest.approx(valores[cota], abs=1e-6)


@pytest.mark.parametrize("delta", [10, -6])
@pytest.mark.parametrize("medida", ["ancho", "alto", "ancho_arriba", "alto_izq", "entre_h", "entre_v", "diagonal",
                                    "puntos_h", "puntos_v", "medio_ancho", "medio_alto"])
@pytest.mark.parametrize("corte,esquinas", [(None, ()), ("chaflan", (0,)), ("chaflan", (2,)), ("empalme", (1,)),
                                            ("empalme", (0, 1, 2, 3))], ids=["sin", "ch0", "ch2", "emp1", "emp4"])
def test_32c_en_un_rectangulo_de_centro_cambiar_una_medida_no_corre_el_centro(corte, esquinas, medida, delta):
    b, centro, cota = _central(corte, esquinas, medida)
    donde = b.coords(centro)
    _cambiar(b, cota, delta)
    assert b.coords(centro) == pytest.approx(donde, abs=1e-6)


@pytest.mark.parametrize("corte", ["chaflan", "empalme"])
@pytest.mark.parametrize("medida", ["ancho", "alto"])
def test_32c_la_cota_puesta_antes_de_cortar_tampoco_corre_el_centro(corte, medida):
    b, centro, cota = _central(corte, (0,), medida, antes=True)
    donde = b.coords(centro)
    _cambiar(b, cota, 10)
    assert b.coords(centro) == pytest.approx(donde, abs=1e-6)


def test_32c_una_cota_de_posicion_sigue_mandando_sobre_el_centro():
    """Acotado desde el origen, el lado izquierdo queda donde dice su cota y el centro se corre la mitad."""
    b, centro, ancho = _central("chaflan", (1,), "entre_h")
    b.asegurar_referencias([0])
    esquina = min(b.puntos, key=lambda p: b.coords(p) if p else (1e9, 1e9))
    _cota(b, "distancia_h", [0, esquina])
    x, donde = b.coords(esquina), b.coords(centro)
    _cambiar(b, ancho, 10)
    assert b.coords(esquina) == pytest.approx(x, abs=1e-6)
    assert b.coords(centro) == pytest.approx((donde[0] + 5, donde[1]), abs=1e-6)


def test_32c_un_archivo_de_antes_se_recalcula_como_entonces():
    b, centro, cota = _central("chaflan", (0,), "ancho")
    b.acomodo = 2
    donde = b.coords(centro)
    _cambiar(b, cota, 10)
    assert math.dist(b.coords(centro), donde) > 1


# ------------------------------------------------------------ cota de un punto a un lado: queda lo más viejo (B-2121)
def _rect(forma, grados):
    b = Boceto()
    if forma == "comun":
        return b, b.agregar_rectangulo((3, 7), (43, 27))
    t = math.radians(grados)
    return b, agregar_rectangulo_3p(b, (3, 7), (3 + 40 * math.cos(t), 7 + 40 * math.sin(t)),
                                    (3 - 20 * math.sin(t), 7 + 20 * math.cos(t)))


def _todo_un_lado(b, cota, delta):
    """Cambia la cota y comprueba que cada punto quedó quieto o se corrió `delta` entero, y que algo quedó quieto."""
    antes = {p: b.coords(p) for p in b.puntos}
    _cambiar(b, cota, delta)
    movs = [math.dist(q, b.coords(p)) for p, q in antes.items()]
    assert all(min(m, abs(m - abs(delta))) < 1e-5 for m in movs) and min(movs) < 1e-6 < max(movs), movs


@pytest.mark.parametrize("delta", [10, -6])
@pytest.mark.parametrize("esquina,lado", [(e, (e + k) % 4) for e in range(4) for k in (1, 2)])
@pytest.mark.parametrize("corte,cortada", [(None, 0), ("chaflan", 0), ("empalme", 2), ("chaflan", 3)])
@pytest.mark.parametrize("forma,grados", [("comun", 0), ("tres", 30)])
def test_32c_la_cota_de_una_esquina_a_un_lado_deja_quieto_el_mas_viejo(forma, grados, corte, cortada, esquina, lado, delta):
    b, ls = _rect(forma, grados)
    punto = b.curvas[ls[esquina]].p1
    if corte:
        getattr(b, corte)(ls[cortada], ls[(cortada + 1) % 4], 3)
    if punto not in b.puntos:
        pytest.skip("el corte se llevó esa punta")
    primero = b.coords(min(b.puntos))
    _todo_un_lado(b, _cota(b, "distancia", [punto, ls[lado]]), delta)
    if corte is None:
        assert b.coords(min(b.puntos)) == pytest.approx(primero, abs=1e-6)


@pytest.mark.parametrize("esquina,lado", [(0, 2), (1, 3), (2, 0), (3, 1)])
def test_32c_la_cota_del_centro_de_un_empalme_al_lado_opuesto_tambien(esquina, lado):
    b, ls = _rect("comun", 0)
    arco = b.empalme(ls[esquina], ls[(esquina + 1) % 4], 3)
    _todo_un_lado(b, _cota(b, "distancia", [b.curvas[arco].centro, ls[lado]]), 10)


@pytest.mark.parametrize("primero", ["punto", "linea"])
def test_32c_con_un_punto_y_una_linea_sueltos_se_mueve_lo_nuevo_sin_inclinar_la_linea(primero):
    b = Boceto()
    punto = b.agregar_punto(10, 15) if primero == "punto" else None
    linea = b.agregar_linea((0, 0), (30, 0))
    punto = punto or b.agregar_punto(10, 15)
    puntas = [b.coords(p) for p in b.curvas[linea].puntos()]
    _cambiar(b, _cota(b, "distancia", [punto, linea]), 5)
    if primero == "punto":
        assert b.coords(punto) == pytest.approx((10, 15), abs=1e-6)
        assert [b.coords(p) for p in b.curvas[linea].puntos()] == [pytest.approx((x, y - 5), abs=1e-6) for x, y in puntas]
    else:
        assert b.coords(punto) == pytest.approx((10, 20), abs=1e-6)
        assert [b.coords(p) for p in b.curvas[linea].puntos()] == [pytest.approx(q, abs=1e-6) for q in puntas]


@pytest.mark.parametrize("corte", [None, "chaflan", "empalme"])
@pytest.mark.parametrize("lado", range(4))
def test_32c_en_un_rectangulo_de_centro_la_cota_del_centro_a_un_lado_no_lo_corre(lado, corte):
    b = Boceto()
    ls = agregar_rectangulo_centro(b, (3, 7), (23, 17))
    centro = next(r.entidades[0] for r in b.restricciones.values() if r.tipo == "punto_medio")
    if corte:
        getattr(b, corte)(ls[1], ls[2], 3)
    cota, donde = _cota(b, "distancia", [centro, ls[lado]]), b.coords(centro)
    _cambiar(b, cota, 5)
    assert b.coords(centro) == pytest.approx(donde, abs=1e-6)


def test_32c_un_punto_medio_en_un_lado_no_hace_de_centro_a_un_rectangulo_comun():
    b = Boceto()
    ls = b.agregar_rectangulo((0, 0), (40, 20))
    puntas = [b.curvas[linea].p1 for linea in ls]
    b.agregar_linea(puntas[0], puntas[2], True)
    b.agregar_linea(puntas[1], puntas[3], True)
    b.agregar_restriccion("punto_medio", [b.agregar_punto(20, 0), ls[0]])
    _cambiar(b, _cota(b, "distancia", [ls[0], ls[2]]), 5)
    assert [b.coords(p)[1] for p in puntas] == pytest.approx([0, 0, 25, 25], abs=1e-6)


def test_32c_el_apotema_de_un_poligono_inscrito_lo_agranda_desde_el_centro():
    b = Boceto()
    agregar_poligono(b, (7, 3), 20, 6, 0)
    lado = next(k for k, c in b.curvas.items() if isinstance(c, Linea) and not c.construccion)
    centro = next(c.centro for c in b.curvas.values() if isinstance(c, Circulo))
    cota = _cota(b, "distancia", [centro, lado])
    apotema = b.medir(b.cotas[cota])
    assert resolver(b, {cota: apotema}).ok
    dibujo = {p: b.coords(p) for p in b.puntos}
    _cambiar(b, cota, 5)
    assert b.coords(centro) == pytest.approx((7, 3), abs=1e-6)
    f = (apotema + 5) / apotema
    for p, (x, y) in dibujo.items():                   # B-2191: ni se corre ni gira
        assert b.coords(p) == pytest.approx((7 + f * (x - 7), 3 + f * (y - 3)), abs=1e-6)


def test_32c_la_cota_del_centro_de_un_circulo_tangente_al_lado_opuesto_deja_quieto_el_de_apoyo():
    b = Boceto()
    abajo, arriba = (b.agregar_linea((0, y), (40, y)) for y in (0, 30))
    for linea in (abajo, arriba):
        b.agregar_restriccion("horizontal", [linea])
    circulo = b.agregar_circulo((20, 8), 8)
    b.agregar_restriccion("tangente", [abajo, circulo])
    centro = b.curvas[circulo].centro
    _cambiar(b, _cota(b, "distancia", [centro, arriba]), 5)
    assert [b.coords(p)[1] for p in b.curvas[abajo].puntos()] == pytest.approx([0, 0], abs=1e-6)
    assert [b.coords(p)[1] for p in b.curvas[arriba].puntos()] == pytest.approx([35, 35], abs=1e-6)
    assert b.coords(centro) == pytest.approx((20, 8), abs=1e-6)


@pytest.mark.parametrize("delta", [10, -6])
@pytest.mark.parametrize("medida", ["ancho", "alto", "ancho_arriba", "alto_izq", "entre_h", "entre_v", "centro_abajo",
                                    "centro_derecha", "medio_diagonal"])
@pytest.mark.parametrize("corte,esquinas", [(None, ()), ("chaflan", (0,)), ("chaflan", (2,)), ("empalme", (0, 1, 2, 3))],
                         ids=["sin", "ch0", "ch2", "emp4"])
@pytest.mark.parametrize("grados", [30, 45])
def test_32c_en_un_rectangulo_de_centro_inclinado_el_centro_y_el_otro_largo_quedan(grados, corte, esquinas, medida, delta):
    b, ls = _rect("tres", grados)
    puntas = [b.curvas[linea].p1 for linea in ls]
    diagonal = b.agregar_linea(puntas[0], puntas[2], True)
    b.agregar_linea(puntas[1], puntas[3], True)
    centro = b.agregar_punto(*((p + q) / 2 for p, q in zip(b.coords(puntas[0]), b.coords(puntas[2]), strict=True)))
    b.agregar_restriccion("punto_medio", [centro, diagonal])
    for e in esquinas:
        getattr(b, corte)(ls[e], ls[(e + 1) % 4], 3)
    entidades = {"ancho": [ls[0]], "alto": [ls[1]], "ancho_arriba": [ls[2]], "alto_izq": [ls[3]],
                 "entre_h": [ls[1], ls[3]], "entre_v": [ls[0], ls[2]], "centro_abajo": [centro, ls[0]],
                 "centro_derecha": [centro, ls[1]], "medio_diagonal": [centro, puntas[0]]}[medida]
    if any(e not in b.puntos and e not in b.curvas for e in entidades):
        pytest.skip("el corte se llevó esa punta")
    cota = _cota(b, "distancia", entidades)
    assert resolver(b, {i: b.medir(c) for i, c in b.cotas.items()}).ok
    largos = lambda: (b.medir_cota("distancia", [ls[1], ls[3]]), b.medir_cota("distancia", [ls[0], ls[2]]))  # noqa: E731
    donde, (ancho, alto) = b.coords(centro), largos()
    _cambiar(b, cota, delta)
    assert b.coords(centro) == pytest.approx(donde, abs=1e-5)
    if medida in ("ancho", "ancho_arriba", "entre_h", "centro_derecha"):
        assert largos()[1] == pytest.approx(alto, abs=1e-5)
    elif medida != "medio_diagonal":
        assert largos()[0] == pytest.approx(ancho, abs=1e-5)
