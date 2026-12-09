"""P-288: un campo con el mismo nombre en puntos y celdas se distingue por asociación."""
import pytest

from omnicad import sdk_datos_nativos as datos_nativos
from omnicad import sdk_formatos_ciencia as ciencia

_VTK = (b"# vtk DataFile Version 4.2\n\nASCII\nDATASET UNSTRUCTURED_GRID\nPOINTS 3 double\n0 0 0 1 0 0 0 1 0\n"
        b"CELLS 1 4\n3 0 1 2\nCELL_TYPES 1\n5\n")


def _vtk(puntos=b"SCALARS T float\nLOOKUP_TABLE default\n1 2 3\nSCALARS U float\nLOOKUP_TABLE default\n4 5 6\n",
         celdas=b"SCALARS T float\nLOOKUP_TABLE default\n9\n"):
    return _VTK + b"POINT_DATA 3\n" + puntos + b"CELL_DATA 1\n" + celdas


def _vtu(puntos="T", celdas="T"):
    return (f'<VTKFile type="UnstructuredGrid" byte_order="LittleEndian"><UnstructuredGrid>'
            f'<Piece NumberOfPoints="3" NumberOfCells="1"><Points><DataArray type="Float64" NumberOfComponents="3">'
            f'0 0 0 1 0 0 0 1 0</DataArray></Points><Cells><DataArray type="Int64" Name="connectivity">0 1 2'
            f'</DataArray><DataArray type="Int64" Name="offsets">3</DataArray>'
            f'<DataArray type="UInt8" Name="types">5</DataArray></Cells>'
            f'<PointData><DataArray type="Float64" Name="{puntos}">1 2 3</DataArray></PointData>'
            f'<CellData><DataArray type="Float64" Name="{celdas}">9</DataArray></CellData>'
            f'</Piece></UnstructuredGrid></VTKFile>').encode()


@pytest.mark.parametrize("formato,leer,contenido", [("vtk", ciencia.leer_vtk, _vtk()),
                                                    ("vtu", ciencia.leer_vtu, _vtu())])
def test_homonimos_por_asociacion(formato, leer, contenido):
    r = leer(contenido)
    assert r.campos["point:T"].asociacion == "point" and r.campos["cell:T"].asociacion == "cell"
    assert r.campos["point:T"].valores[:, 0].tolist()[:3] == [1, 2, 3]
    assert r.campos["cell:T"].valores[:, 0].tolist() == [9]
    assert "T" not in r.campos
    resumen = r.resumen()
    assert [c["name"] for c in resumen["point_fields"]][:1] == ["point:T"]
    assert [c["name"] for c in resumen["cell_fields"]] == ["cell:T"]
    d = datos_nativos.Datos(formato, b"", resumen, r)
    assert d.leer(field="point:T")[:3] == [[1.0], [2.0], [3.0]] and d.leer(field="cell:T") == [[9.0]]
    with pytest.raises(ValueError, match="Campo desconocido"):
        d.leer(field="T")


def test_nombre_sin_repetir_conserva_su_clave():
    r = ciencia.leer_vtk(_vtk())
    assert r.campos["U"].asociacion == "point" and r.campos["U"].valores[:, 0].tolist() == [4, 5, 6]
    r = ciencia.leer_vtu(_vtu(puntos="A", celdas="B"))
    assert set(r.campos) == {"A", "B"}


@pytest.mark.parametrize("leer,contenido", [
    (ciencia.leer_vtk, _vtk(puntos=b"SCALARS T float\nLOOKUP_TABLE default\n1 2 3\n"
                            b"SCALARS T float\nLOOKUP_TABLE default\n4 5 6\n")),
    (ciencia.leer_vtk, _vtk(celdas=b"SCALARS T float\nLOOKUP_TABLE default\n9\nSCALARS T float\nLOOKUP_TABLE default\n8\n")),
    (ciencia.leer_vtu, _vtu().replace(b"</PointData>", b'<DataArray type="Float64" Name="T">1 2 3</DataArray></PointData>')),
])
def test_repetido_en_la_misma_asociacion_se_rechaza(leer, contenido):
    with pytest.raises(ValueError, match="nombre o componentes|campo inválido"):
        leer(contenido)


def test_homonimos_en_varias_piezas():
    pieza = _vtu().split(b"<UnstructuredGrid>")[1].split(b"</UnstructuredGrid>")[0]
    contenido = b'<VTKFile type="UnstructuredGrid" byte_order="LittleEndian"><UnstructuredGrid>' + pieza * 2
    r = ciencia.leer_vtu(contenido + b"</UnstructuredGrid></VTKFile>")
    assert list(r.campos) == ["point:T", "cell:T"]
    assert r.campos["point:T"].valores[:, 0].tolist() == [1, 2, 3, 1, 2, 3] and r.campos["cell:T"].valores.shape == (2, 1)
