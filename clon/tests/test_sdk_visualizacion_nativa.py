import json
import xml.etree.ElementTree as ET

import numpy as np
import pytest

from omnicad import sdk_datos_nativos as datos
from omnicad import sdk_formatos_ciencia as ciencia
from omnicad import sdk_visualizacion_nativa as vis


VTK = b'''# vtk DataFile Version 3.0
Triangulo
ASCII
DATASET UNSTRUCTURED_GRID
POINTS 3 float
0 0 0 2 0 0 0 2 0
CELLS 1 4
3 0 1 2
CELL_TYPES 1
5
POINT_DATA 3
SCALARS altura float 1
LOOKUP_TABLE default
0 2 4
CELL_DATA 1
SCALARS area float 1
LOOKUP_TABLE default
2
'''
VTU = b'''<VTKFile type="UnstructuredGrid" version="0.1" byte_order="LittleEndian">
<UnstructuredGrid><Piece NumberOfPoints="3" NumberOfCells="1">
<Points><DataArray type="Float32" NumberOfComponents="3" format="ascii">0 0 0 2 0 0 0 2 0</DataArray></Points>
<Cells><DataArray type="Int32" Name="connectivity" format="ascii">0 1 2</DataArray>
<DataArray type="Int32" Name="offsets" format="ascii">3</DataArray>
<DataArray type="UInt8" Name="types" format="ascii">5</DataArray></Cells>
<PointData><DataArray type="Float32" Name="altura" format="ascii">0 2 4</DataArray></PointData>
<CellData><DataArray type="Float32" Name="area" format="ascii">2</DataArray></CellData>
</Piece></UnstructuredGrid></VTKFile>'''


def _leer(tmp_path, formato, bruto):
    ruta = tmp_path / f"datos.{formato}"
    ruta.write_bytes(bruto)
    return datos.leer_datos(ruta, formato)


def test_rejillas_equivalentes(tmp_path):
    vtk = _leer(tmp_path, "vtk", VTK)
    vtu = _leer(tmp_path, "vtu", VTU)
    a = vis.visualizar(vtk, projection="xy")
    assert a == vis.visualizar(vtu, projection="xy")
    assert a["range"] == [0, 4]
    assert a["samples"] == [[0, -.5, -.5, 0., list(vis.PALETA[0])],
                            [1, .5, -.5, 2., list(vis.PALETA[2])],
                            [2, -.5, .5, 4., list(vis.PALETA[-1])]]
    celda = vis.visualizar(vtu, field="area", projection="xy")
    assert celda["association"] == "cell"
    assert celda["samples"][0][1:4] == pytest.approx([-1/6, -1/6, 2])
    assert celda["samples"][0][-1] == list(vis.PALETA[2])
    muestra = vis.visualizar(vtk, limit=1)
    assert muestra["range"] == [0, 4] and muestra["sampled"] and muestra["shown"] == 1
    assert vtk.contenido == VTK


@pytest.mark.parametrize("proyeccion", ["iso", "xy", "xz", "yz"])
def test_extremos(proyeccion):
    rejilla = ciencia.Rejilla(np.array([[-1e308, 0., 0.], [1e308, 0., 0.]]), np.array([], dtype=int),
                             np.array([0]), np.array([], dtype=int),
                             {"v": ciencia.Campo("point", np.array([[-1e308], [1e308]]))})
    resultado = datos.Datos("vtk", b"", rejilla.resumen(), rejilla)
    modelo = vis.visualizar(resultado, projection=proyeccion)
    json.dumps(modelo, allow_nan=False)
    assert modelo["range"] == [-1e308, 1e308]
    assert modelo["samples"][0][-1] == list(vis.PALETA[0])
    assert modelo["samples"][-1][-1] == list(vis.PALETA[-1])
    assert all(abs(m[1]) <= .500001 and abs(m[2]) <= .500001 for m in modelo["samples"])


def test_vector_y_vacio():
    for puntos, valores in [(np.zeros((1, 3)), np.zeros((1, 3))), (np.zeros((0, 3)), np.zeros((0, 1)))]:
        r = ciencia.Rejilla(puntos, np.array([], dtype=int), np.array([0]), np.array([], dtype=int),
                            {"v": ciencia.Campo("point", valores)})
        d = datos.Datos("vtk", b"", r.resumen(), r)
        assert not vis.campos_escalares(d)
        with pytest.raises(ValueError, match="campo escalar"):
            vis.visualizar(d)


@pytest.mark.parametrize("puntos, valores", [
    ([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.]], [[5.], [5.], [5.]]),     # constante: color medio
    ([[3., 4., 5.]], [[7.]]),                                             # un punto: centrado
    ([[2., 2., 2.], [2., 2., 2.]], [[0.], [9.]]),                         # puntos coincidentes
])
def test_campo_constante_un_punto_y_coincidentes(puntos, valores):
    r = ciencia.Rejilla(np.array(puntos), np.array([], dtype=int), np.array([0]), np.array([], dtype=int),
                        {"v": ciencia.Campo("point", np.array(valores))})
    d = datos.Datos("vtk", b"", r.resumen(), r)
    m = vis.visualizar(d, projection="xy")
    json.dumps(m, allow_nan=False)
    assert m["shown"] == m["total"] == len(puntos)
    assert all(abs(s[1]) <= .5 and abs(s[2]) <= .5 for s in m["samples"])
    if len({v for fila in valores for v in fila}) == 1:
        assert all(s[4] == list(vis.PALETA[2]) for s in m["samples"])
    else:
        assert m["samples"][0][4] == list(vis.PALETA[0]) and m["samples"][-1][4] == list(vis.PALETA[-1])


def test_leyenda_y_textos_seguros(tmp_path):
    d = _leer(tmp_path, "vtk", VTK)
    raiz = ET.fromstring(vis.svg(vis.visualizar(d, limit=1)))
    textos = [t.text for t in raiz.iter("{http://www.w3.org/2000/svg}text")]
    assert "0" in textos and "4" in textos                  # leyenda = rango completo, no el de la muestra
    assert "1 de 3" in " ".join(textos)
    unicode = _leer(tmp_path, "csv", "a,<b>&ñ\n1,2\n".encode())
    bruto = vis.svg(vis.visualizar(unicode, y_column=1))
    assert b"&lt;b&gt;" in bruto
    assert "<b>&ñ" in ET.fromstring(bruto).find("{http://www.w3.org/2000/svg}text").text


def test_csv_sin_filas(tmp_path):
    with pytest.raises(ValueError, match="pares numéricos"):
        vis.visualizar(_leer(tmp_path, "csv", b"x,y\n"))


def test_csv(tmp_path):
    bruto = b"a,a\n" + b"".join(f"{i},{2*i}\n".encode() for i in range(1000)) + b"nan,2\n1,inf\n,\n"
    d = _leer(tmp_path, "csv", bruto)
    m = vis.visualizar(d, x_column=0, y_column=1, limit=20)
    assert (m["total"], m["valid"], m["omitted"], m["shown"]) == (1003, 1000, 3, 20)
    assert m["x_range"] == [0, 999] and m["y_range"] == [0, 1998]
    assert m == vis.visualizar(d, x_column=0, y_column=1, limit=20)
    assert vis.visualizar(d, y_column=1)["x_range"] == [1, 1001]
    assert d.contenido == bruto


def test_csv_grande_y_constante(tmp_path):
    d = _leer(tmp_path, "csv", b"x,y\n" + b"3,7\n" * 9000)
    m = vis.visualizar(d, x_column=0, y_column=1, limit=5000)
    assert m["shown"] == 5000 and m["valid"] == 9000 and m["sampled"]
    assert all(f[3:] == [.5, .5] for f in m["samples"])
    assert len(vis.svg(m)) < 600000


@pytest.mark.parametrize("opciones", [{"limit": 0}, {"limit": True}, {"limit": 5001}, {"x_column": -1},
                                      {"y_column": 3}, {"field": "x"}, {"projection": "xy"}])
def test_csv_opciones_invalidas(tmp_path, opciones):
    with pytest.raises(ValueError):
        vis.visualizar(_leer(tmp_path, "csv", b"x\n1\n"), **opciones)


def test_svg_seguro(tmp_path):
    d = _leer(tmp_path, "csv", b"<script>alert(1)</script>\n1\n")
    m = vis.visualizar(d)
    destino = tmp_path / "grafico.svg"
    assert vis.exportar_svg(m, destino) == destino
    bruto = destino.read_bytes()
    raiz = ET.fromstring(bruto)
    assert not list(raiz.iter("{http://www.w3.org/2000/svg}script"))
    assert b"&lt;script&gt;" in bruto
    with pytest.raises(FileExistsError):
        vis.exportar_svg(m, destino)
    assert destino.read_bytes() == bruto
    with pytest.raises(ValueError, match="pares numéricos"):
        vis.visualizar(_leer(tmp_path, "csv", b"x\nNaN\n"))
