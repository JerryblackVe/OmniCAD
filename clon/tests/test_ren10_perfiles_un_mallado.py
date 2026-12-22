# -*- coding: utf-8 -*-
"""REN-10: el relleno azul de los perfiles al entrar al boceto se malla con UNA llamada al kernel (un compuesto),
no una por cara (GRANDE: 1450 caras, 720 ms por entrada). La malla tiene que ser la misma que cara por cara."""
from types import MethodType, SimpleNamespace

import numpy as np

from omnicad.nucleo import geometria as geo
from omnicad.ui.visor3d import Visor3D


def _caras():
    """Caras sueltas de dos cajas que se tocan (aristas compartidas) y una con la orientación invertida."""
    caras = geo.caras(geo.caja(10, 10, 10)) + geo.caras(geo.caja(5, 5, 5, origen=(10, 0, 0)))
    caras[0] = caras[0].Reversed()
    return caras


def _por_cara(caras):
    return np.concatenate([geo.teselar(c)[0] for c in caras])


def _ordenados(v):
    tris = np.sort(np.round(v.reshape(-1, 3, 3), 5), axis=1).reshape(-1, 9)
    return tris[np.lexsort(tris.T[::-1])]


def _visor():
    """Lo mínimo del visor que usa `set_perfiles` (desde B-1423 delega en `set_perfiles_tris`)."""
    v = SimpleNamespace(update=lambda: None)
    v.set_perfiles_tris = MethodType(Visor3D.set_perfiles_tris, v)
    return v


def test_set_perfiles_malla_una_sola_vez(monkeypatch):
    caras = _caras()
    esperado = _por_cara(caras)
    llamadas = []
    orig = geo._triangulaciones

    def contar(forma, *a, **k):
        llamadas.append(forma)
        return orig(forma, *a, **k)
    monkeypatch.setattr(geo, "_triangulaciones", contar)
    visor = _visor()
    Visor3D.set_perfiles(visor, caras)
    assert len(llamadas) == 1, f"{len(llamadas)} mallados para {len(caras)} caras"
    assert visor._perfiles.dtype == np.float32 and visor._perfiles.shape == esperado.shape
    np.testing.assert_allclose(_ordenados(visor._perfiles), _ordenados(esperado), atol=1e-4)


def test_set_perfiles_vacio():
    visor = _visor()
    Visor3D.set_perfiles(visor, [])
    assert visor._perfiles.shape == (0, 3)
    Visor3D.set_perfiles(visor, None)
    assert visor._perfiles.shape == (0, 3)
