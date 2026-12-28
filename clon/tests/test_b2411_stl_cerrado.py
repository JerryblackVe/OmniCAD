# -*- coding: utf-8 -*-
"""B-2411: la malla exportada de un sólido no puede quedar abierta sin avisar."""
import io
import struct
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from OCP.BinTools import BinTools
from OCP.TopoDS import TopoDS_Shape

from omnicad import api
from omnicad.io_archivos import exportar as ex
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import malla as ml

AVISO = "La pieza “Diente” quedó con huecos en la malla"
# Un diente del engranaje vaciado del Auditor: el flanco desfasado tiene un lazo de 0,013 mm (B-2408).
FINO = {"refinamiento": "personalizado", "desviacion": 0.01, "angulo": 3.0}


def _diente():
    forma = TopoDS_Shape()
    BinTools.Read_s(forma, io.BytesIO((Path(__file__).parent / "datos" / "b2411_diente.brep").read_bytes()))
    return SimpleNamespace(id="c1", nombre="Diente", forma=forma, tipo="solido")


def _abiertos(m):
    he = ml._medias_aristas(m.caras)
    he = he[he[:, 0] != he[:, 1]]
    signo = np.where(he[:, 0] < he[:, 1], 1, -1)
    _, donde = np.unique(np.sort(he, axis=1), axis=0, return_inverse=True)
    return int((np.bincount(donde.ravel(), signo) != 0).sum())


def _leer_stl(ruta):
    datos = Path(ruta).read_bytes()
    n = struct.unpack("<I", datos[80:84])[0]
    t = np.frombuffer(datos[84:], dtype=[("n", "<3f4"), ("v", "<9f4"), ("a", "<u2")], count=n)["v"]
    return ml._soldar(ml.Malla.desde_triangulos(t.reshape(-1, 3, 3).astype(float)), 1e-4)


def test_la_pieza_sale_abierta_sin_los_reintentos():
    """El caso de la prueba es real: el mallado pedido, solo, deja bordes abiertos."""
    assert _abiertos(ml.desde_brep(_diente().forma, **FINO)) > 0


def test_guardar_como_malla_cierra_y_no_avisa(tmp_path):
    c, avisos, ruta = _diente(), [], tmp_path / "d.stl"
    ex.exportar_malla([c], ruta, avisos=avisos, **FINO)
    m = _leer_stl(ruta)
    assert avisos == [] and _abiertos(m) == 0
    assert m.volumen() == pytest.approx(geo.volumen(c.forma), rel=0.01)


@pytest.mark.parametrize("extension", ["stl", "obj", "3mf", "ply", "glb"])
def test_si_ninguna_cierra_exporta_y_avisa(tmp_path, monkeypatch, extension):
    monkeypatch.setattr(ex, "_cierra", lambda v, caras: False)
    avisos, ruta = [], tmp_path / f"d.{extension}"
    ex.exportar([_diente()], ruta, avisos=avisos)
    assert ruta.stat().st_size > 0 and avisos == [AVISO]


def test_una_superficie_no_avisa(tmp_path):
    c = _diente()
    c.forma = geo.caras(c.forma)[0]
    avisos = []
    ex.exportar([c], tmp_path / "s.stl", avisos=avisos)
    assert avisos == []


def test_lo_que_ya_cierra_sale_igual(tmp_path, monkeypatch):
    """Byte a byte: con y sin el control, el mismo archivo."""
    for nombre in ("con", "sin"):
        ex.exportar([_diente()], tmp_path / f"{nombre}.stl")
        monkeypatch.setattr(ex, "estanca", lambda forma, mallar, d, a: (mallar(forma, d, a)[0], True))
    assert (tmp_path / "con.stl").read_bytes() == (tmp_path / "sin.stl").read_bytes()


def test_el_mcp_avisa(tmp_path, monkeypatch):
    monkeypatch.setattr(ex, "_cierra", lambda v, caras: False)
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 10, "width": 10, "height": 10})["ok"]
    for herramienta, ruta in (("export_mesh", "a.stl"), ("export", "b.stl")):
        r = api.llamar(s, herramienta, {"path": str(tmp_path / ruta)})
        assert r["ok"] and any("quedó con huecos en la malla" in a for a in r["avisos"]), r


def test_un_reintento_que_falla_o_no_coincide_se_saltea():
    """El camino de Exportar STL y OBJ: se queda con la primera malla cerrada y del volumen del sólido."""
    caja = geo.caja(10, 10, 10)
    bien = geo.triangulos_indexados(caja, 0.1)
    entregas = [(bien[0], bien[1][1:]),             # con un hueco
                RuntimeError("OpenCascade"),        # falla
                (bien[0] * 2, bien[1]),             # cerrada pero de otro volumen
                bien]

    def mallar(_forma, _d, _a):
        r = entregas.pop(0)
        if isinstance(r, Exception):
            raise r
        return r, r[0], r[1]

    res, cerro = ex.estanca(caja, mallar, 0.1, 0.3)
    assert cerro and res is bien and not entregas


def test_un_volumen_mal_medido_no_descarta_una_malla_buena(monkeypatch):
    """`geo.volumen` llega a errar 12 % en paredes de spline (B-1204): la comparación usa el volumen exacto."""
    medir = geo.volumen
    monkeypatch.setattr(geo, "volumen", lambda forma: medir(forma) * 1.12)
    avisos = []
    m = ex.preparar_mallas([_diente()], huecos=avisos, **FINO)[0]
    assert avisos == [] and _abiertos(m) == 0
