# -*- coding: utf-8 -*-
"""Simulación de impresión capa por capa y orden de armado (visor 3D) con piezas de resultado conocido."""
import math

import numpy as np
from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCone
from OCP.gp import gp_Pnt

from omnicad.io_archivos.exportar import _indexados
from omnicad.nucleo import revision as rv


def _caja(x0, y0, z0, x1, y1, z1):
    return BRepPrimAPI_MakeBox(gp_Pnt(x0, y0, z0), gp_Pnt(x1, y1, z1)).Shape()


def _simular(*formas):
    forma = formas[0]
    for otra in formas[1:]:
        forma = BRepAlgoAPI_Fuse(forma, otra).Shape()
    v, i = _indexados(forma, 0.05)
    return v, i, rv.simular_impresion(v, i)


def test_t_tiene_voladizo_grave_a_los_dos_lados_y_va_dada_vuelta():
    v, i, s = _simular(_caja(-5, -5, 0, 5, 5, 20), _caja(-20, -5, 20, 20, 5, 24))
    graves = [z for z in s["malas"] if z["clase"] == "grave"]
    assert len(graves) == 1 and abs(graves[0]["z0"] - 20) < 1
    assert abs(graves[0]["alcance"] - 15) < 0.5 and abs(graves[0]["area"] - 2 * 15 * 10) < 25      # los dos brazos
    assert abs(s["apoyo"] - 100) < 5 and not s["se_cae"] and s["borde"]
    rojos = rv.triangulos_en_zonas(v, i, s)
    assert len(rojos) and np.allclose(rojos[:, :, 2], 20) and np.abs(rojos[:, :, 0]).max() > 19
    assert rv.mejor_orientacion(v, i) == "vuelta"


def test_puente_isla_y_conos():
    _v, _i, puente = _simular(_caja(0, 0, 0, 5, 10, 10), _caja(15, 0, 0, 20, 10, 10), _caja(0, 0, 10, 20, 10, 13))
    assert [z["clase"] for z in puente["zonas"]] == ["puente"] and not puente["malas"]
    assert abs(puente["zonas"][0]["alcance"] - 5) < 0.4                      # la mitad de la luz de 10 mm
    # una C con un pasador colgando del techo: el pasador empieza en el aire
    _v, _i, isla = _simular(_caja(0, 0, 0, 30, 10, 3), _caja(0, 0, 0, 3, 10, 20), _caja(0, 0, 17, 30, 10, 20),
                            _caja(20, 3, 8, 24, 7, 17))
    colgando = [z for z in isla["malas"] if z["clase"] == "isla"]
    assert len(colgando) == 1 and abs(colgando[0]["z0"] - 8) < 1 and abs(colgando[0]["area"] - 16) < 3
    for grados, clases in ((30, []), (60, ["rugoso"])):
        v, i = _indexados(BRepPrimAPI_MakeCone(5.0, 5 + 10 * math.tan(math.radians(grados)), 10.0).Shape(), 0.05)
        assert [z["clase"] for z in rv.simular_impresion(v, i)["malas"]] == clases, grados


def test_torre_alta_pide_borde_y_la_inclinada_se_cae():
    _v, _i, torre = _simular(_caja(0, 0, 0, 5, 5, 80))
    assert not torre["malas"] and torre["borde"] and not torre["se_cae"]
    assert np.allclose(torre["apoyo_medidas"], (5, 5), atol=0.4)
    _v, _i, ele = _simular(_caja(0, 0, 0, 4, 4, 30), _caja(0, 0, 30, 30, 4, 40))
    assert ele["se_cae"]
    assert rv.simular_impresion(_v, _i, hasta=0)["completa"] is False


def test_orden_de_armado_saca_lo_de_arriba_y_lo_del_costado():
    piezas = [_caja(0, 0, 0, 30, 30, 10), _caja(5, 5, 10, 25, 25, 15), _caja(30, 10, 0, 34, 20, 10)]
    orden, direcciones, trabadas = rv.orden_de_armado([_indexados(f, 0.05) for f in piezas])
    assert orden[0] == 0 and sorted(orden) == [0, 1, 2] and not trabadas
    assert direcciones[1] == (0, 0, 1) and direcciones[2] == (1, 0, 0)
