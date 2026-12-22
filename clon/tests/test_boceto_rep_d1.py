"""H55: repintar un boceto grande. Lo que se ve es lo mismo; cambia cuánto se rehace en cada cuadro."""
import math
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QEvent, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QImage, QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from omnicad.nucleo import geometria as g  # noqa: E402
from omnicad.restricciones import Boceto  # noqa: E402
from omnicad.timeline.parametros import TablaParametros  # noqa: E402
from omnicad.ui.editor_boceto import Lienzo  # noqa: E402


def _lienzo(n=12, visor=False):
    """`n` líneas sueltas y separadas (ninguna cruza a otra), un círculo y una spline."""
    QApplication.instance() or QApplication([])
    b = Boceto()
    lineas = [b.agregar_linea(b.agregar_punto(-60 + 30 * (i % 4), -40 + 12 * (i // 4)),
                              b.agregar_punto(-40 + 30 * (i % 4), -36 + 12 * (i // 4))) for i in range(n)]
    b.agregar_circulo(b.agregar_punto(70, 30), 8)
    b.agregar_spline([b.agregar_punto(-60 + 8 * i, 45 + 4 * (i % 2)) for i in range(5)])
    plano = g.Plano("XY")
    if visor:
        from omnicad.ui.visor3d import Visor3D
        v = Visor3D()                    # no se muestra: solo da la cámara
        v.resize(600, 400)
        v.mirar_a_plano(plano)
        v.objetivo, v.distancia = v.objetivo * 0, 250.0
        lz = Lienzo(b, TablaParametros().evaluar, plano=plano, visor=v)
        lz.resize(600, 400)
    else:
        lz = Lienzo(b, TablaParametros().evaluar, plano=plano)
        lz.resize(600, 400)
        lz.centro, lz.escala = [0.0, 0.0], 3.5
    lz.set_herramienta("seleccionar")
    lz.grab()
    return lz, lineas


def _raton(lz, tipo, pos, boton=Qt.LeftButton, apretados=Qt.LeftButton):
    getattr(lz, tipo)(QMouseEvent(QEvent.MouseMove, pos, pos, boton, apretados, Qt.NoModifier))


def _arrastrar(lz, linea, pasos=4):
    """Aprieta el extremo de `linea` y lo lleva de a pasos; devuelve dónde quedó el ratón (sin soltar)."""
    pos = lz.a_px(*lz.b.coords(lz.b.curvas[linea].p2))
    _raton(lz, "mousePressEvent", pos)
    lz.grab()
    for _ in range(pasos):
        pos = pos + QPointF(3, 2)
        _raton(lz, "mouseMoveEvent", pos, Qt.NoButton)
        lz.grab()
    return pos


def _soltar(lz, pos):
    _raton(lz, "mouseReleaseEvent", pos, apretados=Qt.NoButton)


def _de_cero(lz):
    """El mismo cuadro dibujado por el camino de siempre (sin arrastre y sin imagen guardada)."""
    arrastre, lz._arrastre = lz._arrastre, None
    lz._capa_clave = None
    imagen = lz.grab().toImage()
    lz._arrastre = arrastre
    lz._capa_clave = None
    return imagen


def _diferencia(a, b):
    """La mayor diferencia de un canal entre dos imágenes iguales de tamaño."""
    assert a.size() == b.size()
    a, b = (i.convertToFormat(QImage.Format_RGBA8888) for i in (a, b))   # con nombre: suelta, se leía ya liberada
    x, y = bytes(a.constBits()), bytes(b.constBits())
    return max((abs(p - q) for p, q in zip(x, y, strict=True) if p != q), default=0)


def _trazadas(lz):
    vistas, trazar = [], lz._trazar_curva
    lz._trazar_curva = lambda q, cid, *resto: (vistas.append(cid), trazar(q, cid, *resto))
    return vistas


@pytest.mark.parametrize("visor", [False, True], ids=["2d", "visor"])
def test_h55_arrastrando_solo_se_retraza_lo_que_se_mueve(visor):
    lz, lineas = _lienzo(visor=visor)
    _soltar(lz, _arrastrar(lz, lineas[0]))       # el boceto ya viene modificado por un paso anterior
    lz.grab()
    pos = _arrastrar(lz, lineas[5])
    antes = lz.b.coords(lz.b.curvas[lineas[5]].p2)
    vistas = _trazadas(lz)
    _raton(lz, "mouseMoveEvent", pos + QPointF(24, 16), Qt.NoButton)
    lz.grab()
    assert lz.b.coords(lz.b.curvas[lineas[5]].p2) != antes
    assert set(vistas) == {lineas[5]}
    vistas.clear()
    _soltar(lz, pos + QPointF(24, 16))
    lz.grab()
    assert set(vistas) == set(lz.b.curvas)       # al soltar se arma la imagen entera
    assert lz._capas_arrastre is None
    lz.close()


def test_h55_arrastrando_se_ve_como_dibujado_de_cero_aunque_cambie_algo_a_mitad():
    lz, lineas = _lienzo()
    _soltar(lz, _arrastrar(lz, lineas[0]))
    lz.grab()
    pos = _arrastrar(lz, lineas[5])
    cambios = {
        "nada": lambda: None,
        "selección": lambda: lz.seleccion.append(lineas[2]),
        "zoom": lambda: setattr(lz, "escala", lz.escala * 1.3),
        "vista": lambda: lz.centro.__setitem__(0, lz.centro[0] + 4),
        "tema": lambda: setattr(lz, "_oscuro", lambda: True),
        "geometría quieta": lambda: setattr(lz.b.puntos[lz.b.curvas[lineas[7]].p1], "x",
                                            lz.b.puntos[lz.b.curvas[lineas[7]].p1].x + 3),
        "curva nueva": lambda: lz.b.agregar_linea(lz.b.agregar_punto(50, -40), lz.b.agregar_punto(75, -30)),
        "construcción oculta": lambda: lz.mostrar.__setitem__("construccion", False),
    }
    for nombre, cambiar in cambios.items():
        cambiar()
        pos = pos + QPointF(2, 1)
        _raton(lz, "mouseMoveEvent", pos, Qt.NoButton)
        con_capas = lz.grab().toImage()
        assert _diferencia(con_capas, _de_cero(lz)) <= 8, nombre     # componer capas redondea unos niveles
    lz.close()


def test_h55_si_las_capas_del_arrastre_fallan_se_dibuja_como_siempre():
    lz, lineas = _lienzo()
    _arrastrar(lz, lineas[5])

    fallos = []

    def romper(*_a):
        fallos.append(True)
        raise MemoryError("sin memoria para la imagen")
    lz._pintar_capa_arrastrando, lz._capa_clave = romper, None
    con_fallo = lz.grab().toImage()
    assert fallos and con_fallo == _de_cero(lz)
    lz.close()


def test_h55_mover_la_vista_proyecta_las_curvas_juntas_y_ralas():
    lz, _lineas = _lienzo()
    de_a_una, poli_px = [], lz._poli_px
    lz._poli_px = lambda m: (de_a_una.append(m), poli_px(m))[1]
    lz.escala *= 4
    lz.grab()
    assert not de_a_una                              # antes: una proyección por curva en cada paso de la vista
    for c in lz.b.curvas.values():
        for muestras in lz._polilineas(c):
            entera, rala = poli_px(muestras), lz._poli_rala(muestras)
            assert rala[0] == entera[0] and rala[-1] == entera[-1]
            if len(rala) < len(entera):
                assert all(math.dist(a.toTuple(), b.toTuple()) >= 2 for a, b in zip(rala[:-2], rala[1:-1], strict=True))
    lz.close()


def test_h55_si_proyectar_juntas_falla_se_proyecta_de_a_una():
    lz, _lineas = _lienzo()
    bien = lz.grab().toImage()
    ralear = lz._ralear

    def romper(polis):
        if len(polis) > 1:
            raise MemoryError("el lote no entra")
        ralear(polis)
    lz._ralear, lz._cache_rala, lz._capa_clave = romper, {}, None
    assert lz.grab().toImage() == bien
    lz.close()


def test_h55_en_reposo_no_se_recorre_punto_por_punto():
    cuentas = []
    for n in (8, 40):
        lz, _lineas = _lienzo(n)
        llamadas, a_px, oscuro = {"a_px": 0, "oscuro": 0}, lz.a_px, lz._oscuro

        def contar(clave, f, llamadas=llamadas):
            def g_(*a):
                llamadas[clave] += 1
                return f(*a)
            return g_
        lz.a_px, lz._oscuro = contar("a_px", a_px), contar("oscuro", oscuro)
        lz.grab()
        cuentas.append(llamadas)
        lz.close()
    assert cuentas[0] == cuentas[1]                  # antes crecían con cada punto y cada curva


@pytest.mark.parametrize("visor", [False, True], ids=["2d", "visor"])
def test_h55_los_puntos_proyectados_juntos_caen_donde_antes(visor):
    lz, _lineas = _lienzo(visor=visor)
    pintados, capa = [], lz._dibujar_capa_curvas
    lz._dibujar_capa_curvas = lambda p, c, cuadros: (pintados.append(cuadros), capa(p, c, cuadros))
    lz.grab()
    esperados = [lz.a_px(pt.x, pt.y) for pt in lz.b.puntos.values()]
    dentro = [(q.x(), q.y()) for q in esperados if -8 <= q.x() <= 608 and -8 <= q.y() <= 408]
    assert len(dentro) > 10
    assert [(x, y) for x, y, *_ in pintados[-1]] == [pytest.approx(q, abs=1e-6) for q in dentro]
    lz.close()
