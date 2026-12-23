"""SOLIDO-26 (B-1960): línea central muy curva (las tangentes en los dos perfiles difieren más de 90°): el kernel daba
vuelta un perfil y la solevación salía sin volumen. Volúmenes medidos en Fusion (auditoría de Solevación 2026-12-22)."""
import pytest

from omnicad.api import llamar
from omnicad.api.sesion import Sesion
from omnicad.nucleo import geometria as geo
from test_solido23_solevacion_receta_vieja import _circulos, _curva, _ok, _perfil, _vieja


def _solevar(abajo, arriba, puntos, superficie=False):
    """Sesión y parámetros de una solevación con línea central por `puntos` (spline en XZ)."""
    sesion = Sesion()
    secciones = [_circulos(sesion, 0, *abajo) if isinstance(abajo[0], (int, float)) else _rectangulo(sesion, *abajo),
                 _circulos(sesion, 40, *arriba)]
    linea = _ok(sesion, "sketch_from_spec", plane="XZ", entities=[{"type": "spline", "points": puntos}])["sketch"]["id"]
    perfiles = [_curva(sesion, b) if superficie else _perfil(sesion, b) for b in secciones]
    return sesion, {"secciones": perfiles, "linea_central": [_curva(sesion, linea)]}


def _rectangulo(sesion, tipo):
    return _ok(sesion, "sketch_from_spec", plane="XY", entities=[tipo])["sketch"]["id"]


def _correr(sesion, params, tipo="solevacion"):
    r = llamar(sesion, "run_operation", {"type": tipo, "params": params})
    assert r["ok"], r
    (cuerpo,) = sesion.doc.estado_final.cuerpos.values()
    assert geo.es_valida(cuerpo.forma)
    return cuerpo.forma


def _arco(flecha):
    return [[0, 0], [flecha, 20], [0, 40]]


@pytest.mark.parametrize("flecha,volumen", [(12, 9962.6), (15, 9362.5), (20, 8637.7)])
def test_b1960_linea_central_muy_curva_da_lo_de_fusion(flecha, volumen):
    forma = _correr(*_solevar((10,), (10,), _arco(flecha)))
    assert geo.volumen(forma) == pytest.approx(volumen, rel=2e-4) and len(geo.caras(forma)) == 3


def test_b1960_la_linea_dibujada_al_reves_da_la_misma_pieza():
    forma = _correr(*_solevar((10,), (10,), _arco(15)[::-1]))
    assert geo.volumen(forma) == pytest.approx(9362.5, rel=1e-3)


def test_b1960_tubo():
    tubo = geo.volumen(_correr(*_solevar((10, 6), (10, 6), _arco(15))))
    fuera, dentro = (geo.volumen(_correr(*_solevar((r,), (r,), _arco(15)))) for r in (10, 6))
    assert tubo == pytest.approx(fuera - dentro, rel=1e-4)


def test_b1960_rectangulo_a_circulo():
    """Con pesos racionales distintos las puntas de las aristas no coincidían: contorno abierto y caída del kernel."""
    rect = {"type": "rectangle", "center": [0, 0], "width": 20, "height": 20}
    volumenes = [geo.volumen(_correr(*_solevar((rect,), (6,), _arco(f)))) for f in (8, 15)]     # 8: barrido del kernel
    assert 0.8 * volumenes[0] < volumenes[1] < volumenes[0]


def test_b1960_tres_perfiles():
    """El del medio va sobre la línea (x = 20 en z = 20): pared válida y sin cruzarse."""
    sesion, params = _solevar((10,), (10,), _arco(20))
    plano = _ok(sesion, "create_construction_plane", plane="XY", offset=20)["plane"]["id"]
    medio = _ok(sesion, "sketch_from_spec", plane=plano,
                entities=[{"type": "circle", "center": [20, 0], "radius": 7}])["sketch"]["id"]
    params["secciones"].insert(1, _perfil(sesion, medio))
    forma = _correr(sesion, params)
    assert len(geo.caras(forma)) == 3 and 8000 < geo.volumen(forma) < 10000


def test_b1960_superficie():
    forma = _correr(*_solevar((10,), (10,), _arco(15), superficie=True), tipo="sup_solevacion")
    solido = _correr(*_solevar((10,), (10,), _arco(15)))
    assert len(geo.caras(forma)) == 1
    assert geo.area(forma) == pytest.approx(max(geo.area(c) for c in geo.caras(solido)), rel=1e-3)


def test_b1960_receta_vieja_no_cambia():
    """Sin `version_solevacion` sigue el barrido de antes: con flecha 8 da cuerpo y con 15, el mismo error."""
    sesion, params = _solevar((10,), (10,), _arco(8))
    doc, resultado, _ = _vieja(sesion, "solevacion", params)
    assert resultado.estado == "ok", resultado.mensaje
    sesion, params = _solevar((10,), (10,), _arco(15))
    _, resultado, _ = _vieja(sesion, "solevacion", params)
    assert resultado.estado == "error" and "no encierra volumen" in resultado.mensaje
