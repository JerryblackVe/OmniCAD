"""VEL-21 (B-1045): una cara plana con muchos agujeros se malla con Delabella antes que el resto del cuerpo: Watson tarda
al cuadrado de los agujeros. Tiene que quedar la misma malla cerrada, y si Delabella falla se malla como siempre."""
import numpy as np
import pytest

from omnicad.nucleo import geometria as geo


def _placa():
    """Placa YA modificada por dos pasos (cortar los agujeros y unir una tapa): sus dos caras grandes quedan con 36 y 37 contornos."""
    agujeros = geo.compuesto([geo.cilindro(1.2, 5, (8 + 9 * i, 8 + 9 * j, -1)) for i in range(6) for j in range(6)])
    placa = geo.booleano(geo.caja(60, 60, 3), agujeros, "cortar")
    return geo.booleano(placa, geo.caja(10, 10, 2, (0, 0, 3)), "unir")


def _malla(forma):
    tris = np.concatenate([t for _cara, t in geo.teselar_por_cara(forma, 0.05, 0.3)])
    ids = np.unique(np.round(tris.reshape(-1, 3), 4), axis=0, return_inverse=True)[1].reshape(-1, 3)
    aristas = np.sort(np.concatenate([ids[:, [0, 1]], ids[:, [1, 2]], ids[:, [2, 0]]]), axis=1)
    assert (np.unique(aristas, axis=0, return_counts=True)[1] == 2).all(), "la malla tiene grietas"
    return np.linalg.norm(np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]), axis=1).sum() / 2


def _mallada(cara):
    from OCP.BRep import BRep_Tool
    from OCP.TopLoc import TopLoc_Location
    return BRep_Tool.Triangulation_s(cara, TopLoc_Location()) is not None


def test_la_tapa_agujereada_se_malla_aparte_y_la_malla_queda_cerrada():
    forma = _placa()
    geo.mallar_tapas(forma, 0.05, 0.3)
    hechas = [c for c in geo.caras(forma) if _mallada(c)]
    assert sorted(geo._contar(c, geo.TopAbs_WIRE) for c in hechas) == [36, 37]   # solo las dos caras agujereadas
    assert _malla(forma) == pytest.approx(geo.area(forma), rel=2e-3)


def test_si_delabella_falla_la_cara_se_malla_como_siempre(monkeypatch):
    import OCP.IMeshTools

    def roto():
        raise RuntimeError("sin Delabella")

    monkeypatch.setattr(OCP.IMeshTools, "IMeshTools_Parameters", roto)
    forma = _placa()
    geo.mallar_tapas(forma, 0.05, 0.3)
    assert not any(_mallada(c) for c in geo.caras(forma))
    assert _malla(forma) == pytest.approx(geo.area(forma), rel=2e-3)
