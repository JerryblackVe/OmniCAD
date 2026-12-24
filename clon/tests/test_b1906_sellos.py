"""H55 (B-1906): los puntos del boceto como sello, sin que cambie cómo se ven."""

import numpy as np
import pytest
import test_boceto_rep_pantalla as rep
from PySide6.QtCore import QRectF, QSizeF
from PySide6.QtGui import QImage

from omnicad.ui import colores_boceto

app_qt, ventana_del_modulo, ventana = rep.app_qt, rep.ventana_del_modulo, rep.ventana      # las mismas fixtures


def _dibujo(b):
    for i in range(8):
        b.agregar_linea((i * 8 - 30, -20.3), (i * 8 - 24, 15.7), construccion=i % 3 == 0)
    b.agregar_circulo((0.4, 0.2), 17.3)
    b.agregar_spline([(-30, 20), (-10, 28), (10, 19), (30, 27)], "ajuste")


@pytest.fixture
def lienzo(ventana, monkeypatch):
    monkeypatch.setenv("OMNICAD_BOCETO_PLACA", "0")     # P-584: las curvas sin placa, para comparar imágenes
    lz = rep._boceto(ventana, "seleccionar", _dibujo)
    rep._procesar()
    lz.aplicar_cambio(lambda: lz.b.agregar_linea((-30, -26), (30, -26)))    # sobre un boceto ya modificado
    rep._procesar()
    return lz


def _capa(lz):
    """La imagen guardada de curvas y puntos, rearmada."""
    lz._capa_clave = None
    lz.grab()
    a = lz._capa_img.toImage().convertToFormat(QImage.Format_ARGB32_Premultiplied)
    return np.frombuffer(a.constBits(), np.uint8).reshape(a.height(), a.width(), 4).astype(int).copy()


def _parecidas(a, b):
    """Mismo dibujo: solo cambia el suavizado de los bordes."""
    d = np.abs(a - b).max(axis=2)
    tocados = (b[:, :, 3] > 0).sum()
    assert tocados and (d > 96).sum() < 0.01 * tocados and abs((a[:, :, 3] > 0).sum() - tocados) < 0.1 * tocados


def test_los_puntos_estampados_se_ven_como_trazados(lienzo, monkeypatch):
    con = _capa(lienzo)
    monkeypatch.setattr(lienzo, "_dibujar_cuadros", lienzo._trazar_cuadros)
    _parecidas(con, _capa(lienzo))


def test_si_estampar_falla_los_puntos_se_trazan_de_a_uno(lienzo, monkeypatch):
    def romper(*_):
        raise RuntimeError("sin sellos")
    monkeypatch.setattr(lienzo, "_estampar_cuadros", romper)
    fallo = _capa(lienzo)
    monkeypatch.setattr(lienzo, "_dibujar_cuadros", lienzo._trazar_cuadros)
    assert np.array_equal(fallo, _capa(lienzo))


def test_la_grilla_guardada_de_los_puntos_sigue_al_boceto(lienzo):
    """B-1906: las cotas esquivan los puntos con una grilla que se guarda; si el boceto cambia, se rearma, y lo que
    cada cuadro le agrega no la ensucia."""
    def celdas():
        return {k: [c.getRect() for c in v] for k, v in lienzo._ocupadas_tapadas().celdas.items()}

    def de_cero():
        lienzo._grilla_puntos = None
        return celdas()

    antes = celdas()
    lienzo._ocupadas_tapadas().agregar(QRectF(0, 0, 500, 500))
    assert celdas() == antes == de_cero()
    punto = list(lienzo.b.puntos.values())[-1]
    punto.x, punto.y = punto.x + 9, punto.y + 7
    assert celdas() != antes and celdas() == de_cero()
    assert lienzo._ocupadas_tapadas().choca(QRectF(lienzo.a_px(punto.x, punto.y), QSizeF(1, 1)))


def test_las_plumas_reusadas_toman_el_color_nuevo(lienzo, monkeypatch):
    """B-1906: las plumas se reusan dentro de un cuadro, no entre cuadros."""
    antes = _capa(lienzo)
    monkeypatch.setitem(colores_boceto._ACTUAL, colores_boceto.clave("halo"), "#ff0000")
    assert not np.array_equal(antes, _capa(lienzo))
