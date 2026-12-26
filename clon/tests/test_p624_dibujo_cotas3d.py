"""P-624: las cotas del Boceto 3D se dibujan como las del boceto plano: auxiliares, línea con flechas y arco en la
esquina; el número va junto a su raya y se puede tocar para cambiarlo."""
import math
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np  # noqa: E402
import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from omnicad.restricciones import Boceto, boceto3d as b3  # noqa: E402
from omnicad.ui.cotas3d import marcas  # noqa: E402
from test_boceto_fase9_3d_ui import boceto3d as boceto3d, v as v, ventana as ventana  # noqa: E402, F401


def _codo(invertida=False):
    b = Boceto()
    a = b3.agregar_linea(b, (40, 0, 0), (0, 0, 0))
    c = b3.agregar_linea(b, *((0, 30, 0), (0, 0, 0)) if invertida else ((0, 0, 0), (0, 30, 0)))
    return b, a, c


def test_p624_el_largo_va_del_lado_de_afuera_de_la_esquina():
    b, a, _c = _codo()
    b3.agregar_cota(b, [a], "40")
    m, = marcas(b, 0.5)
    # la otra línea sale hacia +Y: la cota va hacia −Y, a 45 px (22,5 mm), de punta a punta
    assert np.allclose(m["linea"], [(40, -22.5, 0), (0, -22.5, 0)])
    assert np.allclose(m["auxiliares"][0], [(40, 0, 0), (40, -22.5, 0)])


@pytest.mark.parametrize("invertida", [False, True])
def test_p624_el_arco_va_en_la_esquina_que_se_ve(invertida):
    b, a, c = _codo(invertida)
    b3.agregar_cota(b, [a, c], "90", "angulo")
    b3.agregar_cota(b, [a, c], "90", "angulo")
    m, encima = marcas(b, 0.5)
    arco = np.array(m["linea"])
    assert np.allclose(np.linalg.norm(arco, axis=1), 13) and np.all(arco >= -1e-9)    # el cuadrante de la esquina
    assert not m["auxiliares"]                                                             # radio mínimo, 26 px
    assert np.linalg.norm(encima["linea"][0]) == pytest.approx(13 + 11)                     # la segunda, más afuera (22 px)


def test_p624_una_cota_vieja_se_dibuja_del_lado_que_mide():
    b = Boceto()
    u = (math.cos(math.radians(60)) * 30, math.sin(math.radians(60)) * 30, 0)
    a, c = b3.agregar_linea(b, (40, 0, 0), (0, 0, 0)), b3.agregar_linea(b, (0, 0, 0), u)
    kid = b3.agregar_cota(b, [a, c], "120", "angulo")
    b3.datos(b)["cotas"][kid].pop("al_reves")
    m, = marcas(b, 0.5)
    ini, fin = m["linea"][0], m["linea"][-1]
    assert math.degrees(math.acos(ini @ fin / np.linalg.norm(ini) / np.linalg.norm(fin))) == pytest.approx(120)
    assert len(m["auxiliares"]) == 1                                                        # la línea prolongada


@pytest.mark.parametrize("segunda", [
    ((5, 10, 0), (35, 25, 0)),      # no se tocan
    ((0, 10, 0), (40, 10, 0)),      # paralelas: 0° / 180°
    ((5, 10, 8), (35, 25, -8)),     # se cruzan sin tocarse
    ((0, 0, 0), (-30, 0, 0)),       # esquina de 180°
    ((0, 0, 0), (30, 0, 0)),        # esquina de 0°
])
def test_p624_los_casos_raros_se_dibujan(segunda):
    b = Boceto()
    a, c = b3.agregar_linea(b, (0, 0, 0), (40, 0, 0)), b3.agregar_linea(b, *segunda)
    b3.agregar_cota(b, [a, c], "45", "angulo")
    b3.agregar_cota(b, [c], "30")
    for vista in (None, np.array([0.0, 1.0, 0.0])):
        for m in marcas(b, 0.5, vista):
            assert all(np.isfinite(p).all() for p in (*m["linea"], m["ancla"], m["desde"]))


def test_p624_en_la_ventana_el_numero_sigue_su_raya_y_se_toca(boceto3d):
    m = boceto3d

    def poner(b):
        a, c = b3.agregar_linea(b, (40, 0, 0), (0, 0, 0)), b3.agregar_linea(b, (0, 0, 0), (0, 30, 0))
        for e in ([a], [c]):
            b3.agregar_cota(b, e, "40" if e == [a] else "30")
        b3.agregar_cota(b, [a, c], "90", "angulo")
    assert m.interaccion3d._aplicar(poner)
    vis = m.v.visor
    for giro in (0, 40):
        vis.orbitar(giro, giro / 4)
        QApplication.processEvents()
        dibujo = vis._dibujos["cotas3d"]
        cuadro = dibujo.cuadro()
        assert len(cuadro) == 3 and all(cuadro)
        for i, (_punto, etiqueta) in enumerate(vis._etiquetas["cotas3d"]):
            _aux, _raya, ancla, _desde = cuadro[i]
            centro = etiqueta.geometry().center()
            lejos = math.hypot(centro.x() - ancla.x(), centro.y() - ancla.y())
            if i < 2:       # los largos, centrados sobre su línea en cualquier dirección y al girar
                assert lejos <= 3      # redondeo a píxeles enteros del rótulo
            else:           # el ángulo, por fuera del arco sin taparlo
                assert etiqueta.height() / 2 < lejos < etiqueta.width() + etiqueta.height()
    kid = list(b3.datos(m.boceto)["cotas"])[2]
    assert m.interaccion3d._cota_en(vis._etiquetas["cotas3d"][2][1].geometry().center().toPointF()) == kid
    vis.set_etiquetas("cotas3d", [])
    assert "cotas3d" not in vis._dibujos
