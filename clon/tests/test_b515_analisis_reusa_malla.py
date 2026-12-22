"""B-515: el análisis de curvatura, radio mínimo y desmoldeo, sin detalle pedido, usa el del visor cuando es más grueso que
0,05 mm: OpenCascade reusa la malla que el visor ya hizo en vez de rehacerla (231 caras: curvatura 1,05 → 0,36 s en Oracle)."""
import pytest

from omnicad.nucleo import analisis
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import render_cpu as rc


@pytest.fixture
def pedidos(monkeypatch):
    anotados = []
    original = geo.teselar_por_cara_con_indices
    monkeypatch.setattr(geo, "teselar_por_cara_con_indices",
                        lambda forma, deflexion=0.05, *a, **k: anotados.append(deflexion) or original(forma, deflexion, *a, **k))
    return anotados


def test_sin_detalle_pedido_una_pieza_grande_usa_el_del_visor(pedidos):
    forma = geo.caja(400, 400, 10, (0, 0, 0))
    esperada = rc.deflexion_automatica(forma)
    assert esperada > 0.05
    analisis.colores_curvatura(forma)
    assert pedidos == [esperada]


def test_una_pieza_chica_y_un_detalle_pedido_no_cambian(pedidos):
    chica = geo.caja(5, 5, 5, (0, 0, 0))
    analisis.colores_curvatura(chica)
    analisis.colores_curvatura(geo.caja(400, 400, 10, (0, 0, 0)), deflexion=0.05)
    assert pedidos == [0.05, 0.05]
