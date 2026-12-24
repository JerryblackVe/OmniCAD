"""H55 (B-1906): los puntos del boceto como sello, sin que cambie cómo se ven."""

import numpy as np
import pytest
import test_boceto_rep_pantalla as rep
from PySide6.QtGui import QImage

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
