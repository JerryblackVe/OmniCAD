"""P-275: los mismos controles 3MF en Insertar y en tareas."""
from zipfile import ZipFile

import numpy as np
import pytest

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import malla as ml

_OBJETO = '''<object id="1" type="model"><mesh><vertices>
    <vertex x="0" y="0" z="0"/><vertex x="1" y="0" z="0"/><vertex x="0" y="1" z="0"/>
    </vertices><triangles><triangle v1="0" v2="1" v3="2"/></triangles></mesh></object>'''


def _modelo(objetos=_OBJETO, armado='<item objectid="1"/>', unidad="millimeter"):
    return f'<model unit="{unidad}"><resources>{objetos}</resources><build>{armado}</build></model>'


def _zip(tmp_path, modelo, rels=None):
    ruta = tmp_path / "pieza.3mf"
    with ZipFile(ruta, "w") as z:
        z.writestr("3D/3dmodel.model", modelo)
        if rels is not None:
            z.writestr("_rels/.rels", rels)
    return ruta


@pytest.mark.parametrize("lugar", ["modelo", "relaciones", "utf16"])
def test_xml_hostil(tmp_path, lugar):
    hostil = '<!DOCTYPE model [<!ENTITY x "0">]>'
    if lugar == "modelo":
        ruta = _zip(tmp_path, hostil + _modelo())
    elif lugar == "relaciones":
        ruta = _zip(tmp_path, _modelo(), hostil + "<Relationships/>")
    else:
        ruta = _zip(tmp_path, (hostil + _modelo()).encode("utf-16"))
    with pytest.raises(geo.ErrorGeometria, match="DTD o entidad|UTF-8"):
        ml.leer_3mf(ruta)


@pytest.mark.parametrize("anterior,nuevo,mensaje", [
    ('v1="0"', 'v1="-1"', "índice fuera"), ('v3="2"', 'v3="3"', "índice fuera"),
    ('x="1"', 'x="nan"', "no finita"), ('y="1"', 'y="inf"', "no finita"),
    ('v3="2"', 'v3="999999999999999999999999"', "datos de malla inválidos"),
])
def test_indices_y_numeros(tmp_path, anterior, nuevo, mensaje):
    ruta = _zip(tmp_path, _modelo(_OBJETO.replace(anterior, nuevo)))
    with pytest.raises(geo.ErrorGeometria, match=mensaje):
        ml.leer_3mf(ruta)


@pytest.mark.parametrize("objeto,mensaje", [
    ('<object id="1"><components/></object>', "sin malla ni componentes"),
    (_OBJETO.replace('<triangle v1="0" v2="1" v3="2"/>', ""), "sin triángulos"),
])
def test_rechaza_objetos_sin_geometria(tmp_path, objeto, mensaje):
    ruta = _zip(tmp_path, _modelo(objeto))
    with pytest.raises(geo.ErrorGeometria, match=mensaje):
        ml.leer_3mf(ruta)


def test_anidados_pulgadas_y_limite(tmp_path):
    t = "1 0 0 0 1 0 0 0 1"
    objetos = _OBJETO + f'''<object id="2"><components>
        <component objectid="1" transform="{t} 2 0 0"/></components></object>
        <object id="3"><components><component objectid="2" transform="{t} 0 3 0"/></components></object>'''
    ruta = _zip(tmp_path, _modelo(objetos, f'<item objectid="3" transform="{t} 0 0 4"/><item objectid="1"/>', "inch"))
    m = ml.leer_3mf(ruta, tope_triangulos=2)
    assert len(m.caras) == 2 and np.unique(m.grupos).tolist() == [0, 1]
    np.testing.assert_allclose(m.caja(), [[0, 0, 0], [76.2, 101.6, 101.6]], atol=1e-9, rtol=0)
    with pytest.raises(geo.ErrorGeometria, match="triángulos"):
        ml.leer_3mf(ruta, tope_triangulos=1)
