"""B-2468: donde valen caras y aristas (Pulsar/tirar, Desfase), un clic sobre el filete de una rosca modelada elige la
cara y no la hélice que pasa a menos de 9 px. Las tapas, las piezas sin rosca y el campo de solo aristas no cambian."""
import os

import numpy as np
import pytest

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import holgura_rosca as hr
from omnicad.nucleo import referencias as refs
from omnicad.nucleo import solidos_crear as sc

CARA_O_ARISTA = {"cara", "arista"}


def _visor(forma):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from omnicad.timeline.operaciones import EstadoModelo
    from omnicad.ui.visor3d import Visor3D
    QApplication.instance() or QApplication([])
    estado = EstadoModelo()
    estado.nuevo_cuerpo("op1", forma)
    v = Visor3D()
    v.resize(1100, 620)
    v.set_modelo(estado)
    return v


@pytest.fixture(scope="module", params=[3, 10, 20], ids=["M3", "M10", "M20"])
def rosca(request):
    d = request.param
    forma = sc.rosca(geo.cilindro(d / 2, 2 * d), clase="auto")
    v = _visor(forma)
    yield v, forma, d
    v.close()


def _en_pantalla(v, p):
    q = v.proyectar(np.asarray(p, float))
    return np.array([q.x(), q.y()])


@pytest.mark.parametrize("vista", ["frente", "iso"])
@pytest.mark.parametrize("lejos", [1, 3], ids=["encuadrada", "alejada"])
def test_clic_en_el_filete_da_la_cara(rosca, vista, lejos):
    from PySide6.QtCore import QPointF
    v, forma, d = rosca
    v.vista(vista)
    v.encuadrar()
    v.distancia *= lejos
    esquinas = np.array([_en_pantalla(v, (x, y, z)) for x in (-d / 2, d / 2) for y in (-d / 2, d / 2)
                         for z in (0, 2 * d)])
    lo, hi = esquinas.min(axis=0), esquinas.max(axis=0)
    tipos = []
    for fx in np.linspace(.02, .98, 24):
        for fy in np.linspace(.02, .98, 48):
            pos = QPointF(*(lo + (hi - lo) * (fx, fy)))
            sobre = v.elegir_entidad(pos, {"cara"})
            if sobre is not None and sobre["plano"] is None:          # el filete: ni las tapas ni el fondo de la vista
                tipos.append(v.elegir_entidad(pos, CARA_O_ARISTA)["tipo"])
    assert len(tipos) >= 40
    assert tipos.count("cara") >= 0.95 * len(tipos), f"{tipos.count('cara')} de {len(tipos)}"


def _aristas_a_la_vista(v, forma, cuales, filtros):
    """[hit] de clicar el medio de cada arista de `cuales` que se ve."""
    salida = []
    for a in cuales:
        poli = geo.polilinea_arista(a)
        h = v.elegir_entidad(v.proyectar(np.asarray(poli[len(poli) // 2], float)), filtros)
        if h is not None and h["tipo"] == "arista" and h["forma"].IsSame(a):
            salida.append(h)
    return salida


def test_la_helice_sigue_con_solo_aristas_y_en_seleccionar_otro(rosca):
    v, forma, _d = rosca
    v.vista("frente")
    v.encuadrar()
    adentro = hr.aristas_de_filete(forma)[0]
    helices = [a for a in refs.subformas(forma, "arista") if adentro.Contains(a)]
    elegidas = _aristas_a_la_vista(v, forma, helices, {"arista"})
    assert elegidas
    pos = v.proyectar(np.asarray(elegidas[0]["punto"], float))
    assert any(h["tipo"] == "arista" for h in v.entidades_bajo_cursor(pos, CARA_O_ARISTA))


def test_los_bordes_de_las_tapas_se_eligen(rosca):
    v, forma, _d = rosca
    v.vista("iso")
    v.encuadrar()
    adentro = hr.aristas_de_filete(forma)[0]
    bordes = [a for a in refs.subformas(forma, "arista") if not adentro.Contains(a)]
    assert bordes and _aristas_a_la_vista(v, forma, bordes, CARA_O_ARISTA)


@pytest.mark.parametrize("forma", [geo.caja(20, 20, 10), geo.cilindro(10, 20),
                                   geo.booleano(geo.cilindro(10, 20), geo.cilindro(5, 20), "cortar")],
                         ids=["caja", "cilindro", "tubo"])
def test_sin_rosca_las_aristas_como_siempre(forma):
    v = _visor(forma)
    try:
        v.vista("iso")
        v.encuadrar()
        assert not hr.aristas_de_filete(forma)[0].Size()
        aristas = refs.subformas(forma, "arista")
        con_caras = _aristas_a_la_vista(v, forma, aristas, CARA_O_ARISTA)
        assert con_caras and len(con_caras) == len(_aristas_a_la_vista(v, forma, aristas, {"arista"}))
    finally:
        v.close()


def test_pulsar_tirar_y_desfase_aceptan_cara_y_arista():
    from omnicad.ui.comandos.modificar import Desfase, PulsarTirar
    for comando in (PulsarTirar, Desfase):
        assert CARA_O_ARISTA <= set(comando().campos(None)[0].filtros)
