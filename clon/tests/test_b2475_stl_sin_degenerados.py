# -*- coding: utf-8 -*-
"""B-2475 / B-2479: la malla exportada de un sólido no lleva triángulos sin área ni aristas de más, releyendo el
archivo como un laminador. Una caja con todas sus aristas redondeadas los daba en los polos de las esferas."""
import re
import struct
import zipfile

import numpy as np
import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import malla as ml


@pytest.fixture(scope="module")
def sesion():
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 20, "width": 11, "height": 8})["ok"]
    cuerpo = next(iter(s.doc.estado_final.cuerpos))
    assert api.llamar(s, "fillet", {"body": cuerpo, "radius": 2, "edges": "all"})["ok"]
    return s


def _leer(ruta):
    """Triángulos Mx3x3 del archivo, en float32."""
    ext = ruta.suffix
    if ext == ".3mf":
        with zipfile.ZipFile(ruta) as z:
            texto = z.read("3D/3dmodel.model").decode()
        v = np.array(re.findall(r'<vertex x="([^"]+)" y="([^"]+)" z="([^"]+)"', texto), float)
        return v[np.array(re.findall(r'<triangle v1="(\d+)" v2="(\d+)" v3="(\d+)"', texto), int)].astype(np.float32)
    datos = ruta.read_bytes()
    if ext == ".obj":
        v = np.array(re.findall(rb"^v (\S+) (\S+) (\S+)", datos, re.M), float)
        return v[np.array(re.findall(rb"^f (\d+)\S* (\d+)\S* (\d+)", datos, re.M), int) - 1].astype(np.float32)
    if datos.startswith(b"solid"):
        return np.array(re.findall(rb"vertex\s+(\S+)\s+(\S+)\s+(\S+)", datos), float).reshape(-1, 3, 3).astype(np.float32)
    n = struct.unpack_from("<I", datos, 80)[0]
    return np.frombuffer(datos, [("n", "<3f4"), ("v", "<(3,3)f4"), ("a", "<u2")], n, 84)["v"]


def _revisar(t, volumen):
    """Sin soldar con tolerancia: solo puntos idénticos, y cada arista compartida por exactamente dos caras."""
    m = ml.Malla.desde_triangulos(t.astype(float))
    assert m.es_cerrada()                       # sin vértices repetidos en una cara ni aristas abiertas o de más
    assert m.areas_caras().min() > 0
    assert m.volumen() == pytest.approx(volumen, rel=0.01)


def test_el_caso_es_real(sesion):
    _v, c = geo.triangulos_indexados(next(iter(sesion.doc.estado_final.cuerpos.values())).forma, 0.02, 0.3)
    assert ((c[:, 0] == c[:, 1]) | (c[:, 1] == c[:, 2]) | (c[:, 0] == c[:, 2])).any()


@pytest.mark.parametrize("herramienta, nombre, opciones", [
    ("export", "a.stl", {}), ("export", "a.obj", {}), ("export", "a.3mf", {}),
    ("export_mesh", "b.stl", {"format": "stl_binario"}), ("export_mesh", "c.stl", {"format": "stl_ascii"}),
    ("export_mesh", "d.stl", {"format": "stl_binario", "units": "in"})])
def test_el_archivo_sale_sano(sesion, tmp_path, herramienta, nombre, opciones):
    ruta = tmp_path / nombre
    r = api.llamar(sesion, herramienta, {"path": str(ruta), **opciones})
    assert r["ok"] and not r.get("avisos"), r
    volumen = geo.volumen_exacto(next(iter(sesion.doc.estado_final.cuerpos.values())).forma)
    _revisar(_leer(ruta), volumen / 25.4 ** 3 if opciones.get("units") == "in" else volumen)


def test_pliegue_de_dos_caras_opuestas():
    """Dos caras iguales y al revés sobre una arista (lampara_greca_v5, Base en detalle alto): se van las dos."""
    v = [(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1), (.5, -.5, 0)]
    tetraedro = [(0, 2, 1), (0, 1, 3), (0, 3, 2), (1, 2, 3)]
    m = ml.sanear_exportada(ml.Malla(v, tetraedro + [(0, 1, 4), (0, 4, 1)]))
    assert len(m.caras) == 4 and m.es_cerrada() and len(m.vertices) == 4


def test_cara_de_tres_puntos_en_linea():
    """Se saca volteando la arista larga: la malla sigue cerrada."""
    v = [(0, 0, 0), (2, 0, 0), (0, 2, 0), (0, 0, 2), (1, 0, 0)]
    caras = [(0, 2, 1), (1, 2, 3), (0, 3, 2), (0, 4, 3), (4, 1, 3), (0, 1, 4)]
    antes = ml.Malla(v, caras)
    assert antes.es_cerrada() and antes.areas_caras().min() == 0
    m = ml.sanear_exportada(antes)
    assert m.es_cerrada() and m.areas_caras().min() > 0 and m.volumen() == pytest.approx(antes.volumen())


def test_un_hueco_de_menos_de_una_diezmilesima_se_suelda():
    """La malla que `_cierra` da por cerrada con tolerancia tiene que salir cerrada también en el archivo."""
    v = [(0, 0, 0), (10, 0, 0), (0, 10, 0), (0, 0, 10), (10, 0.00005, 0)]
    m = ml.sanear_exportada(ml.Malla(v, [(0, 2, 1), (0, 1, 3), (0, 3, 2), (4, 2, 3)]))
    assert m.es_cerrada() and len(m.vertices) == 4
