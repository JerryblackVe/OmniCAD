# -*- coding: utf-8 -*-
"""B-515: las isocurvas de un plano o un cilindro sin recorte salen sin clasificar puntos y con numpy, y las de un plano
recortado, cruzando cada recta con sus bordes; el resultado es el mismo que por el camino de siempre (cuerpos ya cortados
y girados incluidos) y el tiempo baja."""
import time

import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet
from OCP.BRepTools import BRepTools
from OCP.GeomAbs import GeomAbs_Circle, GeomAbs_Torus
from OCP.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf
from OCP.TopAbs import TopAbs_EDGE
from OCP.TopoDS import TopoDS

from omnicad.nucleo import analisis
from omnicad.nucleo import geometria as geo


def _placa(n=8):
    caja = geo.caja(200, 200, 10, (-100, -100, 0))
    return geo.cortar_varias(caja, [geo.cilindro(3, 10, (-85 + i * 24, -85 + j * 24, 0)) for i in range(n) for j in range(n)])


def _girada(forma):
    t = gp_Trsf()
    t.SetRotation(gp_Ax1(gp_Pnt(5, 7, 3), gp_Dir(1, 2, 3)), 0.7)
    return BRepBuilderAPI_Transform(forma, t, True).Shape()


def _extremos(curvas):
    return np.array([c[i] for c in curvas for i in (0, -1)])


def _largo(curvas):
    return sum(float(np.linalg.norm(np.diff(c, axis=0), axis=1).sum()) for c in curvas)


def _comparar(forma, monkeypatch):
    rapida = analisis.isocurvas(forma)
    monkeypatch.setattr(analisis, "RAPIDA_ISOCURVAS", False)
    lenta = analisis.isocurvas(forma)
    for eje in ("u", "v"):
        a, b = rapida[eje], lenta[eje]
        assert len(a) >= len(b)        # puede haber más tramos: el muestreo se saltea un agujero que cae entre dos puntos
        extremos = _extremos(a)
        assert max(np.linalg.norm(extremos - p, axis=1).min() for p in _extremos(b)) < 0.05     # 0,05 mm: la bisección
        assert 0.99 * _largo(b) < _largo(a) < _largo(b) + 0.05 * len(a)
    return rapida


def test_misma_salida_que_el_camino_de_siempre_en_una_placa_ya_cortada_y_girada(monkeypatch):
    forma = _girada(_placa(3))
    r = _comparar(forma, monkeypatch)
    assert len(r["u"]) > 60 and geo.es_valida(forma)


def test_un_cilindro_con_muesca_no_usa_la_via_rapida(monkeypatch):
    cil = geo.cortar_varias(geo.cilindro(10, 20), [geo.caja(8, 30, 30, (0, -15, -5))])
    _comparar(cil, monkeypatch)
    usadas = []
    for cara in geo.caras(cil):
        u0, u1, v0, v1 = BRepTools.UVBounds_s(cara)
        usadas.append(analisis._evaluador_rapido(cara, BRepAdaptor_Surface(cara), u0, u1, v0, v1) is not None)
    assert any(usadas) and not all(usadas)       # las tapas y el plano de la muesca sí; la pared curva recortada no


def test_la_placa_con_64_agujeros_es_mas_rapida(monkeypatch):
    forma = _placa()
    analisis.isocurvas(forma)
    t = time.perf_counter()
    analisis.isocurvas(forma)
    rapida = time.perf_counter() - t
    monkeypatch.setattr(analisis, "RAPIDA_ISOCURVAS", False)
    t = time.perf_counter()
    analisis.isocurvas(forma)
    assert rapida < 0.8 * (time.perf_counter() - t)


def test_un_agujero_entre_dos_muestras_tambien_corta_la_isocurva():
    centro = np.array([-55.3, -100 + 200 / 11])          # sobre la primera isocurva, entre dos de sus 48 muestras
    forma = geo.cortar_varias(geo.caja(200, 200, 10, (-100, -100, 0)), [geo.cilindro(1, 10, (*centro, 0))])
    curvas = analisis.isocurvas(forma)
    tapas = [c for e in ("u", "v") for c in curvas[e] if np.ptp(c[:, 2]) < 1e-6]
    assert tapas
    for c in tapas:
        a, b = c[:-1, :2], c[1:, :2]
        t = np.clip(((centro - a) * (b - a)).sum(1) / ((b - a) ** 2).sum(1), 0, 1)
        assert np.linalg.norm(a + t[:, None] * (b - a) - centro, axis=1).min() > 0.95


def _placa_con_filetes():
    forma = geo.cortar_varias(geo.caja(60, 30, 10, (-30, -15, 0)), [geo.cilindro(4, 10, (x, 0, 0)) for x in (-15, 15)])
    mf = BRepFilletAPI_MakeFillet(forma)
    for e in map(TopoDS.Edge, geo._explorar(forma, TopAbs_EDGE)):
        if BRepAdaptor_Curve(e).GetType() == GeomAbs_Circle:
            mf.Add(1.0, e)
    return mf.Shape()


def _rapidas_por_tipo(forma):
    salida = []
    for cara in geo.caras(forma):
        sup = BRepAdaptor_Surface(cara)
        salida.append((sup.GetType(), analisis._evaluador_rapido(cara, sup, *BRepTools.UVBounds_s(cara)) is not None))
    return salida


def test_los_filetes_redondos_van_por_la_via_rapida_tambien_girados_y_espejados(monkeypatch):
    espejo = gp_Trsf()
    espejo.SetMirror(gp_Ax2(gp_Pnt(3, 4, 5), gp_Dir(1, 1, 2)))
    for forma in (_girada(_placa_con_filetes()), BRepBuilderAPI_Transform(_placa_con_filetes(), espejo, True).Shape()):
        toros = [rapida for tipo, rapida in _rapidas_por_tipo(forma) if tipo == GeomAbs_Torus]
        assert len(toros) == 4 and all(toros)
        monkeypatch.setattr(analisis, "RAPIDA_ISOCURVAS", True)
        _comparar(forma, monkeypatch)


def test_un_toro_recortado_no_usa_la_via_rapida(monkeypatch):
    forma = geo.cortar_varias(_placa_con_filetes(), [geo.caja(10, 30, 30, (17, -15, -5))])      # corta el aro fuera de su eje
    toros = [rapida for tipo, rapida in _rapidas_por_tipo(forma) if tipo == GeomAbs_Torus]
    assert any(toros) and not all(toros)
    _comparar(forma, monkeypatch)
