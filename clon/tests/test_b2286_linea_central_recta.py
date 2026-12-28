"""B-2286 / B-2287: Solevación de círculos con línea central, contra Fusion."""
import math

import pytest
from test_b1950_solevacion_agujeros import _cara, _circulo, _linea
from test_b478_linea_central_cintura import GUIA, _circulos
from test_b1965_solevacion_rieles import Pieza
from test_solido35_un_riel import _guardado, _volumen

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import revision as rv
from omnicad.nucleo import solidos_crear as sc
from omnicad.nucleo import superficies as sf
from omnicad.timeline.operaciones import operacion_desde_dict


def _solevar(radios, alturas, guia):
    d = Pieza()
    bocetos = [d.boceto(_circulos(r), z) for r, z in zip(radios, alturas, strict=True)]
    nombre = d.boceto([{"type": "spline", "points": [list(p) for p in guia]}], plano="XZ")
    curva = next(iter(d.s.doc.estado_final.bocetos[d.s.paso(nombre).id].boceto.curvas))
    d.L("loft", sketches=bocetos, center_line=[{"sketch": nombre, "curve": curva}])
    (cuerpo,) = d.s.doc.estado_final.cuerpos.values()
    assert geo.es_valida(cuerpo.forma)
    return d, cuerpo.forma


def test_b2286_cintura_con_linea_recta_como_fusion():
    d, forma = _solevar((10, 6, 10), (0, 20, 40), ((0, 0), (0, 20), (0, 40)))
    assert geo.volumen(forma) == pytest.approx(7543.67, rel=0.001)
    paso = d.s.doc.operaciones[-1]
    assert paso.p["version_solevacion"] == 7


def test_b2286_lo_guardado_con_la_version_6_no_cambia():
    d, _forma = _solevar((10, 6, 10), (0, 20, 40), ((0, 0), (0, 20), (0, 40)))
    assert _volumen(_guardado(d.s.doc, 6)) == pytest.approx(6936.64, rel=0.005)


def test_b2287_tres_circulos_iguales_con_linea_curva():
    _d, forma = _solevar((10, 10, 10), (0, 30, 60), GUIA)
    assert rv._autointersecciones_seguras(forma, 0, 60)[0] == 0
    assert geo.volumen(forma) == pytest.approx(15283, rel=0.01)    # sin medir en Fusion: el barrido del kernel


def test_b2286_al_editar_un_paso_de_la_version_6_avisa():
    d, _forma = _solevar((10, 6, 10), (0, 20, 40), ((0, 0), (0, 20), (0, 40)))
    doc = _guardado(d.s.doc, 6)
    paso = doc.operaciones[-1]
    nueva = operacion_desde_dict(paso.a_dict())
    nueva.p["version_solevacion"] = 7       # lo que hacen el panel y la API al editar
    resultado = doc.reemplazar(paso.id, nueva)
    assert resultado.estado == "aviso"
    assert "reglas de hoy" in resultado.mensaje
    assert _volumen(doc) == pytest.approx(7543.67, rel=0.001)


@pytest.mark.parametrize("hueco", [(3, 3, 3), (3, 3, 4)])
def test_b2286_agujero_con_vecinos_iguales_sigue_por_el_camino_de_siempre(hueco):
    """Sin la guarda dividía por cero y lo tapaba el `except`; el agujero tiene que ser el mismo que con la versión 6."""
    secciones = [_cara(_circulo(fuera, z), _circulo(dentro, z))
                 for fuera, dentro, z in zip((10, 6, 10), hueco, (0, 20, 40), strict=True)]
    espina = _linea((0, 0, 0), (0, 0, 40))
    pared, agujero = (sc.solevar([_circulo(r, z) for r, z in zip(radios, (0, 20, 40), strict=True)], linea_central=espina,
                                 version=version) for radios, version in (((10, 6, 10), 7), (hueco, 6)))
    forma = sc.solevar(secciones, linea_central=espina)
    assert geo.es_valida(forma)
    assert geo.volumen(forma) == pytest.approx(geo.volumen(pared) - geo.volumen(agujero), rel=1e-4)


@pytest.mark.parametrize("version", [2, 6, 7])
def test_b2286_la_superficie_sigue_al_solido_y_lo_guardado_no_cambia(version):
    """La superficie llamaba al sólido sin versión: con la 7 por defecto, lo guardado habría cambiado solo."""
    perfiles = [_circulo(r, z) for r, z in zip((10, 6, 10), (0, 20, 40), strict=True)]
    espina = _linea((0, 0, 0), (0, 0, 40))
    lamina = sf.solevar_superficie(perfiles, linea_central=espina, version=version)
    solido = sc.solevar(perfiles, linea_central=espina, version=max(version, 6))
    assert geo.area(lamina) == pytest.approx(geo.area(solido) - 2 * math.pi * 100, rel=1e-4)


def test_b2286_vecinos_casi_iguales_sigue_por_el_camino_de_siempre():
    """Con r10-r6-r6,001 la ley del área se saldría de los dos perfiles del segundo tramo."""
    perfiles = [_circulo(r, z) for r, z in zip((10, 6, 6.001), (0, 20, 40), strict=True)]
    espina = _linea((0, 0, 0), (0, 0, 40))
    nueva, vieja = (sc.solevar(perfiles, linea_central=espina, version=v) for v in (7, 6))
    assert geo.volumen(nueva) == pytest.approx(geo.volumen(vieja), rel=1e-6)
