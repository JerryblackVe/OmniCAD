"""B-1610: la malla del visor de una Bobina fina (Ø20, sección 2, 5 vueltas) tenía 93 000 triángulos y tardaba 1,4 s."""
import time

import pytest

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import render_cpu as rc
from omnicad.nucleo import solidos_crear as sc
from omnicad.ui.visor3d import teselar_cuerpo


def test_bobina_fina_se_malla_con_pocos_triangulos():
    forma = sc.bobina((0, 0, 0), (0, 0, 1), diametro=20, revoluciones=5, altura=30, tamano_seccion=2)
    defl = rc.deflexion_automatica(forma)
    assert defl > 0.03                              # antes 0,017
    t = time.perf_counter()
    vertices, _ = teselar_cuerpo(forma, defl, 0.3, True)
    assert time.perf_counter() - t < 1.0            # antes 1,4 s (0,3 s medido en Oracle)
    assert 5000 < len(vertices) // 3 < 40000        # antes 93 000; sigue siendo una hélice lisa


def test_las_caras_analiticas_no_cambian_el_detalle_automatico():
    cilindro = geo.cilindro(10, 30, (0, 0, 0))
    assert geo.area_libre(cilindro) == 0
    mn, mx = geo.caja_aproximada(cilindro)
    esperada = sum((a - b) ** 2 for a, b in zip(mx, mn, strict=True)) ** 0.5 * rc.FACTOR_DETALLE_AUTO
    assert rc.deflexion_automatica(cilindro) == pytest.approx(max(esperada, rc.DEFLEXION_MIN), rel=0.1)


def test_con_muchas_caras_libres_no_se_integra_ninguna(monkeypatch):
    forma = sc.bobina((0, 0, 0), (0, 0, 1), diametro=20, revoluciones=5, altura=30, tamano_seccion=2)
    assert geo.area_libre(forma) > 1000
    monkeypatch.setattr(geo, "TOPE_CARAS_LIBRES", 0)        # la bobina tiene al menos una
    assert geo.area_libre(forma) == 0.0
