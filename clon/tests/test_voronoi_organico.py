"""Voronoi orgánico (P-262): cubo de 40 → cáscara hueca redondeada de malla estanca, una pieza, con agujeros en las 6 caras."""
import time

import numpy as np
import pytest

from omnicad import api
from omnicad.nucleo import malla as ml


def llamar(sesion, nombre, **args):
    resultado = api.llamar(sesion, nombre, args)
    assert resultado["ok"], resultado
    return resultado["result"]


def _cubo():
    sesion = api.Sesion()
    llamar(sesion, "create_box", length=40, width=40, height=40, name="Cubo", anchor="corner")
    return sesion


def test_cubo_40_queda_cascara_estanca_de_una_pieza_en_las_6_caras():
    sesion = _cubo()
    inicio = time.perf_counter()
    llamar(sesion, "create_organic_voronoi", body="Cubo")
    segundos = time.perf_counter() - inicio
    (cuerpo,) = sesion.doc.estado_final.cuerpos.values()
    assert cuerpo.tipo == "malla" and cuerpo.nombre == "Cubo"
    info = ml.analizar(cuerpo.forma)
    assert info["cerrada"] and info["orientada"] and info["volumen_positivo"]
    assert info["cascaras"] == 1 and info["aristas_borde"] == 0 and info["aristas_no_manifold"] == 0
    # Macizo: 64 000 mm³; cáscara de 2 mm sin agujeros: 17 344 mm³; con los agujeros queda mucho menos.
    assert 5000 < info["volumen"] < 11000
    v = cuerpo.forma.vertices
    assert np.allclose(v.min(0), 0, atol=0.15) and np.allclose(v.max(0), 40, atol=0.15)   # el alisado pasa ~0,1 mm
    esquinas = np.array([[x, y, z] for x in (0, 40) for y in (0, 40) for z in (0, 40)])
    # Aristas redondeadas (radio 9 mm con la suavidad por defecto): ningún vértice cerca de las 8 esquinas vivas.
    assert np.linalg.norm(v[:, None] - esquinas[None], axis=2).min() > 3
    for eje in range(3):          # material sobre cada una de las 6 caras, no solo un punto suelto
        assert (np.abs(v[:, eje]) < 0.05).sum() > 200 and (np.abs(v[:, eje] - 40) < 0.05).sum() > 200
    # Hueco: el centro del cubo no tiene material y en cada cara hay agujeros (menos área que la cara llena).
    assert info["area"] < 2 * 6 * 1600
    assert segundos < 10, f"tardó {segundos:.1f} s con los valores por defecto"


def test_agujero_mas_grande_saca_mas_material_y_deshacer_vuelve_al_solido():
    sesion = _cubo()
    llamar(sesion, "create_organic_voronoi", body="Cubo", hole=40, smoothness=0, cells=12)
    (chico,) = sesion.doc.estado_final.cuerpos.values()
    vol_chico = ml.analizar(chico.forma)["volumen"]
    llamar(sesion, "undo")
    (cuerpo,) = sesion.doc.estado_final.cuerpos.values()
    assert cuerpo.tipo == "solido"
    llamar(sesion, "create_organic_voronoi", body="Cubo", hole=80, smoothness=0, cells=12)
    (grande,) = sesion.doc.estado_final.cuerpos.values()
    info = ml.analizar(grande.forma)
    assert info["cerrada"] and info["cascaras"] == 1
    assert info["volumen"] < vol_chico < 17344


@pytest.mark.parametrize("args", [{"cells": 1}, {"hole": 95}, {"wall": 25}, {"wall": -1}, {"smoothness": 120}])
def test_valores_invalidos_no_tocan_el_cubo(args):
    sesion = _cubo()
    assert not api.llamar(sesion, "create_organic_voronoi", dict(body="Cubo", **args))["ok"]
    (cuerpo,) = sesion.doc.estado_final.cuerpos.values()
    assert cuerpo.tipo == "solido"


def test_tarjeta_marca_la_seleccion_faltante_y_tiene_5_campos_visibles():
    from omnicad.ui.comando import ErrorSeleccion
    from omnicad.ui.comandos.voronoi import VoronoiOrganico
    with pytest.raises(ErrorSeleccion, match="Seleccioná un sólido") as err:
        VoronoiOrganico().construir({}, None)
    assert err.value.campo == "cuerpo"
    visibles = [c for c in VoronoiOrganico().campos(None) if not getattr(c, "avanzado", False)]
    assert len(visibles) == 5


def test_la_malla_queda_en_el_componente_del_solido_aunque_haya_otro_activo():
    sesion = _cubo()
    llamar(sesion, "create_component", bodies=["Cubo"], name="Pieza")
    llamar(sesion, "activate_component")
    (antes,) = [c.componente for c in sesion.doc.estado_final.cuerpos.values()]
    llamar(sesion, "create_organic_voronoi", body="Cubo", cells=20)
    (despues,) = [c.componente for c in sesion.doc.estado_final.cuerpos.values()]
    assert antes and despues == antes
