"""P-275: VTU sin dependencia de VTK salvo en comparaciones."""
import base64
import struct
import zlib

import numpy as np
import pytest

from omnicad import sdk_formatos_ciencia as ciencia


@pytest.mark.parametrize("modo,comprimir,grande,ancho", [
    ("ascii", False, False, 32), ("binary", False, False, 32),
    ("binary", True, False, 32), ("appended", True, False, 32),
    ("raw", True, False, 32), ("binary", True, True, 64),
    ("appended", False, True, 64), ("raw", False, True, 64),
])
def test_vtu_contra_vtk(tmp_path, modo, comprimir, grande, ancho):
    vtk = pytest.importorskip("vtk")
    puntos = vtk.vtkPoints()
    puntos.SetDataTypeToDouble()
    xyz = [(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1), (0, 0, -1)]
    for p in xyz:
        puntos.InsertNextPoint(*p)
    g = vtk.vtkUnstructuredGrid()
    g.SetPoints(puntos)
    for ids in [(0, 1, 2, 3), (0, 1, 2, 4)]:
        celda = vtk.vtkTetra()
        for i, j in enumerate(ids):
            celda.GetPointIds().SetId(i, j)
        g.InsertNextCell(celda.GetCellType(), celda.GetPointIds())
    for asociacion, n, k, nombre in [(g.GetPointData(), 5, 9, "tensor"), (g.GetCellData(), 2, 1, "area")]:
        campo = vtk.vtkDoubleArray()
        campo.SetName(nombre)
        campo.SetNumberOfComponents(k)
        for i in range(n):
            campo.InsertNextTuple([(i * k + j) / 8 for j in range(k)])
        asociacion.AddArray(campo)
    ruta = tmp_path / "rejilla.vtu"
    w = vtk.vtkXMLUnstructuredGridWriter()
    w.SetFileName(str(ruta))
    w.SetInputData(g)
    w.SetCompressorTypeToZLib() if comprimir else w.SetCompressorTypeToNone()
    w.SetBlockSize(32)
    w.SetByteOrderToBigEndian() if grande else w.SetByteOrderToLittleEndian()
    w.SetHeaderTypeToUInt64() if ancho == 64 else w.SetHeaderTypeToUInt32()
    if modo == "ascii":
        w.SetDataModeToAscii()
    elif modo == "binary":
        w.SetDataModeToBinary()
    else:
        w.SetDataModeToAppended()
        if modo == "raw":
            w.EncodeAppendedDataOff()
    assert w.Write() == 1
    r = ciencia.leer_vtu(ruta.read_bytes())
    np.testing.assert_allclose(r.puntos, xyz, atol=1e-12, rtol=0)
    assert r.conectividad.tolist() == [0, 1, 2, 3, 0, 1, 2, 4]
    assert r.desplazamientos.tolist() == [0, 4, 8] and r.tipos.tolist() == [10, 10]
    assert r.campos["tensor"].asociacion == "point" and r.campos["area"].asociacion == "cell"
    np.testing.assert_allclose(r.campos["tensor"].valores, np.arange(45).reshape(5, 9) / 8, atol=1e-12, rtol=0)
    np.testing.assert_allclose(r.campos["area"].valores, [[0], [.125]], atol=1e-12, rtol=0)


def _pieza(n=1, c=1, indices="0", puntos="1 2 3", offsets="1", tipos="1"):
    return f'''<Piece NumberOfPoints="{n}" NumberOfCells="{c}">
      <Points><DataArray type="Float64" NumberOfComponents="3">{puntos}</DataArray></Points>
      <Cells><DataArray type="Int64" Name="connectivity">{indices}</DataArray>
      <DataArray type="Int64" Name="offsets">{offsets}</DataArray>
      <DataArray type="UInt8" Name="types">{tipos}</DataArray></Cells></Piece>'''


def _xml(piezas, attrs='byte_order="LittleEndian"'):
    return f'<VTKFile type="UnstructuredGrid" {attrs}><UnstructuredGrid>{piezas}</UnstructuredGrid></VTKFile>'.encode()


def test_piezas_y_puntos_sueltos():
    r = ciencia.leer_vtu(_xml(_pieza() + _pieza(puntos="4 5 6")))
    assert r.puntos.tolist() == [[1, 2, 3], [4, 5, 6]]
    assert r.conectividad.tolist() == [0, 1] and r.desplazamientos.tolist() == [0, 1, 2]
    r = ciencia.leer_vtu(_xml(_pieza(c=0, indices="", offsets="", tipos="")))
    assert r.resumen()["cells"] == 0 and r.desplazamientos.tolist() == [0]


@pytest.mark.parametrize("contenido,mensaje", [
    (b'<!DOCTYPE VTKFile [<!ENTITY x "a">]>' + _xml(_pieza()), "DTD"),
    (b'<!ENTITY x "a">' + _xml(_pieza()), "entidad"),
    (_xml(_pieza()).decode().encode("utf-16"), "UTF-8"),
    (_xml(_pieza()).replace(b"UnstructuredGrid", b"PolyData"), "No disponible"),
    (_xml(_pieza(n=20_000_001)), "tope"),
    (_xml(_pieza(indices="1")), "índice fuera"),
    (_xml(_pieza(puntos="nan 2 3")), "no finito"),
    (_xml(_pieza(puntos="1 2 3 4")), "sobrantes"),
    (_xml(_pieza(tipos="256")), "ASCII inválidos"),
    (_xml(_pieza(), 'byte_order="LittleEndian" compressor="otro"'), "codificación"),
])
def test_rechazos(contenido, mensaje):
    with pytest.raises(ValueError, match=mensaje):
        ciencia.leer_vtu(contenido)


def _comprimido(cabecera, datos=b""):
    binario = base64.b64encode(struct.pack("<" + "I" * len(cabecera), *cabecera)).decode()
    binario += base64.b64encode(datos).decode()
    pieza = _pieza().replace('NumberOfComponents="3">1 2 3', f'NumberOfComponents="3" format="binary">{binario}')
    return _xml(pieza, 'byte_order="LittleEndian" compressor="vtkZLibDataCompressor"')


def test_tope_descompresion(monkeypatch):
    def no_descomprimir(*args):
        pytest.fail("No debe descomprimir un bloque fuera del tope")

    monkeypatch.setattr(ciencia.zlib, "decompressobj", no_descomprimir)
    with pytest.raises(ValueError, match="tope"):
        ciencia.leer_vtu(_comprimido([2, 2**30, 1, 1, 1]))


def test_bomba_declaracion_falsa():
    datos = zlib.compress(b"0" * 10000)
    with pytest.raises(ValueError, match="tamaño zlib"):
        ciencia.leer_vtu(_comprimido([1, 24, 24, len(datos)], datos))
