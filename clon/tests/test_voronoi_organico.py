"""Voronoi orgánico (P-262): cubo de 40 → cáscara hueca redondeada de malla estanca, una pieza, con agujeros en las 6 caras."""
import math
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
    assert segundos < 3, f"tardó {segundos:.1f} s con los valores por defecto"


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
    from omnicad.ui.comandos.celosia import Celosia
    with pytest.raises(ErrorSeleccion, match="Seleccioná un cuerpo sólido") as err:
        Celosia().construir({}, None)
    assert err.value.campo == "cuerpo"
    visibles = [c for c in Celosia().campos(None) if not c.avanzado and
                (c.visible_si is None or c.visible_si({"patron": "voronoi_organico"}))]
    assert len(visibles) <= 5
    # B-1047: con un sólido elegido, la previa oculta su resaltado azul (la caja del cubo original).
    assert Celosia().oculta_seleccion({"cuerpo": [{"ref": {"cuerpo": "c1"}}]})
    assert not Celosia().oculta_seleccion({})


def test_la_malla_queda_en_el_componente_del_solido_aunque_haya_otro_activo():
    sesion = _cubo()
    llamar(sesion, "create_component", bodies=["Cubo"], name="Pieza")
    llamar(sesion, "activate_component")
    (antes,) = [c.componente for c in sesion.doc.estado_final.cuerpos.values()]
    llamar(sesion, "create_organic_voronoi", body="Cubo", cells=20)
    (despues,) = [c.componente for c in sesion.doc.estado_final.cuerpos.values()]
    assert antes and despues == antes


def test_celdas_de_tamanos_muy_distintos_pocas_enormes():
    """P-262b: como en la foto de Gerardo, unas pocas celdas enormes (agujero del 40–50 % del lado) entre muchas chicas."""
    from omnicad.nucleo import geometria as geo
    from omnicad.nucleo.voronoi_organico import _muestras, _sitios
    m = ml.desde_brep(geo.caja(40, 40, 40))
    rng = np.random.default_rng(42)
    puntos, _ = _muestras(m, 0.33, rng)
    sitios, radios = _sitios(puntos, np.ones(len(puntos)), 120, 40, rng)
    assert len(sitios) == len(radios) <= 120
    assert (radios > 0.2 * 40).sum() >= 6 and radios.max() > 3 * np.median(radios)



def _forma(nombre):
    from omnicad.nucleo import geometria as geo
    if nombre == "esfera":
        return geo.esfera(20)
    if nombre == "cilindro":
        return geo.cilindro(15, 40)
    if nombre == "caja_con_agujero":
        return geo.cortar_varias(geo.caja(40, 40, 20), [geo.cilindro(8, 20, base=(20, 20, 0))])
    sesion = api.Sesion()          # pieza real: la brida de ejemplo (disco, cuello y 6 agujeros pasantes)
    llamar(sesion, "open_example", example="brida")
    (cuerpo,) = sesion.doc.estado_final.cuerpos.values()
    return cuerpo.forma


@pytest.mark.parametrize("nombre", ["esfera", "cilindro", "caja_con_agujero", "brida"])
def test_cualquier_forma_queda_de_una_pieza_estanca_y_cubre_toda_la_piel(nombre):
    """P-262b: esfera Ø40, cilindro Ø30×40, caja con agujero pasante y una pieza real: 1 pieza, estanca, con
    nervios sobre toda la piel (ningún lugar de la piel queda más lejos de la malla que un agujero grande) y < 10 s."""
    from scipy.spatial import cKDTree

    from omnicad.nucleo import geometria as geo
    from omnicad.nucleo.voronoi_organico import _muestras, cascara_organica
    forma = _forma(nombre)
    avisos = []
    inicio = time.perf_counter()
    m = cascara_organica(forma, avisar=avisos.append)
    segundos = time.perf_counter() - inicio
    info = ml.analizar(m)
    assert info["cerrada"] and info["orientada"] and info["volumen_positivo"]
    assert info["cascaras"] == 1 and info["aristas_borde"] == 0 and info["aristas_no_manifold"] == 0
    caja = np.array(geo.caja_envolvente(forma))
    assert (m.vertices.min(0) > caja[0] - 0.3).all() and (m.vertices.max(0) < caja[1] + 0.3).all()   # no se sale
    piel = ml.desde_brep(forma)
    lado = math.sqrt(piel.areas_caras().sum() / 12)
    lejos = cKDTree(m.vertices).query(_muestras(piel, 1.0, np.random.default_rng(0))[0])[0]
    assert lejos.max() < 0.35 * lado, f"{nombre}: un lugar de la piel quedó a {lejos.max():.1f} mm de la malla"
    assert not avisos, avisos
    # Espesor mínimo (0,8 mm) con margen: en Windows el teselado cambia y la pared fina medía 0,24 mm menos.
    from omnicad.nucleo.revision import espesores
    fina = np.nanpercentile(espesores(m)[1], 1)
    assert fina > 1.1, f"{nombre}: pared más fina {fina:.2f} mm"
    assert segundos < 10, f"{nombre} tardó {segundos:.1f} s"


def test_pieza_grande_sale_con_la_pared_pedida_y_sin_avisos():
    """P-262b: la grilla fina va solo cerca de la piel, así un cubo de 75 mm con pared de 2 mm tiene sus 3 pasos en
    la pared (con la grilla entera de antes salían 2,7 pasos y avisaba)."""
    from omnicad.nucleo import geometria as geo
    from omnicad.nucleo.revision import espesores
    from omnicad.nucleo.voronoi_organico import cascara_organica
    avisos = []
    m = cascara_organica(geo.caja(75, 75, 75), celdas=60, avisar=avisos.append)
    assert avisos == [] and ml.analizar(m)["cascaras"] == 1
    assert 1.8 < np.nanmedian(espesores(m)[1]) < 2.2


def test_grilla_al_tope_partes_sueltas_y_pared_debajo_del_minimo_avisan_en_un_renglon(monkeypatch):
    from omnicad.nucleo import geometria as geo
    from omnicad.nucleo import voronoi_organico
    from omnicad.nucleo.voronoi_organico import cascara_organica
    avisos = []
    monkeypatch.setattr(voronoi_organico, "_TOPE_GRILLA", 100_000)      # como una pieza enorme: menos de 3 pasos
    cascara_organica(geo.caja(40, 40, 40), celdas=30, avisar=avisos.append)
    monkeypatch.undo()
    # Avisa la grilla gruesa y, al medir, que la pared quedó más fina que 0,8 mm (lo que hace una grilla gruesa).
    assert "pasos en el espesor" in avisos[0] and not any("\n" in a for a in avisos)
    avisos = []      # dos cajas sueltas: queda la grande y se dice cuánto material se descartó
    m = cascara_organica(geo.compuesto([geo.caja(40, 40, 40), geo.caja(30, 30, 30, origen=(60, 0, 0))]), celdas=40,
                         avisar=avisos.append)
    assert ml.analizar(m)["cascaras"] == 1 and m.vertices[:, 0].max() < 41
    assert len(avisos) == 1 and avisos[0].startswith("Se descartó el ") and "partes sueltas" in avisos[0]
    sesion = _cubo()
    resultado = api.llamar(sesion, "create_organic_voronoi", {"body": "Cubo", "min_thickness": 3})
    assert resultado["ok"] and "más fina que el mínimo imprimible (3 mm)" in " ".join(resultado["avisos"])


def test_espesor_minimo_sale_de_preferencias_y_va_en_mas_opciones():
    from omnicad.ui.comandos.celosia import Celosia
    from omnicad.ui.preferencias import DEFECTOS
    (campo,) = [c for c in Celosia().campos(None) if c.clave == "espesor_min"]
    assert campo.avanzado and campo.defecto == f"{DEFECTOS['impresion/pared_min_mm']:g} mm" == "0.8 mm"
    sesion = _cubo()
    llamar(sesion, "create_organic_voronoi", body="Cubo", cells=20)
    (op,) = [o for o in sesion.doc.operaciones if o.TIPO == "voronoi_organico"]
    assert op.p["espesor_min"] == "0.8 mm"
