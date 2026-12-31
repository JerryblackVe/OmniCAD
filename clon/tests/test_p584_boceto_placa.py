"""P-584 (B-1906): las curvas del boceto con la placa de video, sin que cambie cómo se ven."""

import numpy as np
import pytest
import test_b1906_sellos as sellos
from test_b1906_sellos import _capa, _parecidas
from omnicad.ui import boceto_placa

app_qt, ventana_del_modulo, ventana, lienzo = sellos.app_qt, sellos.ventana_del_modulo, sellos.ventana, sellos.lienzo


@pytest.fixture(autouse=True)
def placa_sin_abrir(monkeypatch):
    monkeypatch.setattr(boceto_placa, "_contexto", None)
    monkeypatch.setattr(boceto_placa, "_bufer", None)


def test_con_la_placa_un_boceto_modificado_se_ve_igual(lienzo, monkeypatch):
    sin = _capa(lienzo)
    monkeypatch.setenv("OMNICAD_BOCETO_PLACA", "1")
    monkeypatch.setattr(boceto_placa, "_contexto", None)
    con = _capa(lienzo)
    if not boceto_placa._contexto:
        pytest.skip("esta máquina no tiene OpenGL")
    _parecidas(con, sin)


def test_con_la_casilla_sin_la_placa_ni_se_intenta(lienzo, monkeypatch):
    """B-488: la casilla deja QT_OPENGL=software antes de abrir; el boceto no puede tocar la placa."""
    sin = _capa(lienzo)
    monkeypatch.delenv("OMNICAD_BOCETO_PLACA", raising=False)
    monkeypatch.setenv("QT_OPENGL", "software")
    monkeypatch.setattr(boceto_placa, "_contexto", None)
    abiertas = []
    monkeypatch.setattr(boceto_placa, "QOffscreenSurface", lambda: abiertas.append(1))
    assert np.array_equal(sin, _capa(lienzo))
    assert boceto_placa._contexto is False and not abiertas


def test_si_la_placa_falla_se_dibuja_como_siempre_y_sin_aviso(lienzo, monkeypatch, ventana):
    sin = _capa(lienzo)
    avisos = []
    lienzo.mensaje.connect(avisos.append)

    def romper():
        raise RuntimeError("sin placa")
    monkeypatch.setattr(boceto_placa, "_contexto", None)
    monkeypatch.setattr(boceto_placa, "_abrir", romper)
    assert np.array_equal(sin, _capa(lienzo))
    assert boceto_placa._contexto is False and not avisos
