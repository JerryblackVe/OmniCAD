"""P-275: rejillas VTK legacy; vtk solo como referencia de pruebas."""
import struct

import numpy as np
import pytest

from omnicad import sdk_formatos_ciencia as ciencia

_CAB = b"# vtk DataFile Version 4.2\n\nASCII\nDATASET "


def test_polydata_y_campos():
    r = ciencia.leer_vtk(_CAB + b"POLYDATA\nPOINTS 3 double\n0 0 0 1 0 0 0 1 0\n"
        b"VERTICES 1 2\n1 0\nLINES 1 3\n2 0 1\nPOLYGONS 1 4\n3 0 1 2\n"
        b"TRIANGLE_STRIPS 1 4\n3 0 1 2\nPOINT_DATA 3\nSCALARS altura float\nLOOKUP_TABLE default\n0 1 2\n"
        b"VECTORS velocidad double\n1 2 3 4 5 6 7 8 9\nNORMALS normal float\n0 0 1 0 0 1 0 0 1\n"
        b"CELL_DATA 4\nFIELD FieldData 1\ntensor 9 4 double\n" + b"1 " * 36)
    assert r.puntos.dtype == np.float64 and r.conectividad.dtype == np.int64
    assert r.tipos.dtype == np.uint8 and r.desplazamientos.tolist() == [0, 1, 3, 6, 9]
    assert r.tipos.tolist() == [1, 4, 7, 6]
    assert r.resumen() == {"points": 3, "cells": 4, "bbox": [[0, 0, 0], [1, 1, 0]],
        "cell_types": {"1": 1, "4": 1, "6": 1, "7": 1}, "point_fields": [
        {"name": "altura", "components": 1, "min": 0, "max": 2},
        {"name": "velocidad", "components": 3, "min": 1, "max": 9},
        {"name": "normal", "components": 3, "min": 0, "max": 1}],
        "cell_fields": [{"name": "tensor", "components": 9, "min": 1, "max": 1}]}


def test_puntos_sueltos():
    r = ciencia.leer_vtk(_CAB + b"POLYDATA\nPOINTS 1 float\n1 2 3\n")
    assert r.resumen()["bbox"] == [[1, 2, 3], [1, 2, 3]]
    assert r.desplazamientos.tolist() == [0] and r.resumen()["cells"] == 0


@pytest.mark.parametrize("extra, mensaje", [
    (b"STRUCTURED_POINTS\n", "No disponible: VTK"),
    (b"POLYDATA\nPOINTS 20000001 float\n", "tope"),
    (b"POLYDATA\nPOINTS 1 float\nnan 0 0\n", "no finito"),
    (b"POLYDATA\nPOINTS 1 float\n0 0 0\nPOLYGONS 1 4\n3 0 0 1\n", "índice fuera"),
    (b"POLYDATA\nPOINTS 1 float\n0 0 0\nPOLYGONS 1 2\n3 0\n", "tamaño de celda"),
    (b"POLYDATA\nPOINTS 1 float\n0 0 0\nPOINT_DATA 2\n", "cantidad de datos"),
    (b"POLYDATA\nPOINTS 1 float\n0 0 0\nPOINT_DATA 1\nFIELD f 1\na 10 1 float\n", "tope"),
    (b"UNSTRUCTURED_GRID\nPOINTS 1 float\n0 0 0\nCELLS 1 2\n1 0\nCELL_TYPES 1\n256\n", "fuera de rango"),
])
def test_rechazos(extra, mensaje):
    with pytest.raises(ValueError, match=mensaje):
        ciencia.leer_vtk(_CAB + extra)


def test_truncado_binario():
    with pytest.raises(ValueError, match="truncado"):
        ciencia.leer_vtk(_CAB.replace(b"ASCII", b"BINARY") + b"POLYDATA\nPOINTS 1 double\n1234")


@pytest.mark.parametrize("tipo, codigo, valores", [
    ("long", "i", (-5, 2**30)),
    ("long", "q", (-5, 2**40)),
    ("unsigned_long", "I", (10, 2**31)),
    ("unsigned_long", "Q", (10, 2**40)),
    ("vtktypeint64", "q", (-5, 2**40)),
])
@pytest.mark.parametrize("siguiente", [b"", b"\r\notro 1 2 int\r\n" + struct.pack(">2i", 3, 7)])
def test_ancho_long_binario(tmp_path, tipo, codigo, valores, siguiente):
    ruta = tmp_path / "ancho.vtk"
    cantidad = 2 if siguiente else 1
    ruta.write_bytes(_CAB.replace(b"ASCII", b"BINARY") + b"POLYDATA\nPOINTS 2 float\n"
        + struct.pack(">6f", 0, 0, 0, 1, 1, 1)
        + f"\nPOINT_DATA 2\nFIELD campos {cantidad}\nvalor 1 2 {tipo}\n".encode()
        + struct.pack(f">2{codigo}", *valores) + siguiente)
    r = ciencia.leer_vtk(ruta.read_bytes())
    assert r.campos["valor"].valores[:, 0].tolist() == list(valores)
    if siguiente:
        assert r.campos["otro"].valores[:, 0].tolist() == [3, 7]


@pytest.mark.parametrize("version, binario", [(51, False), (42, True), (51, True), (42, False)])
def test_contra_vtk(tmp_path, version, binario):
    vtk = pytest.importorskip("vtk")

    puntos = vtk.vtkPoints()
    puntos.SetDataTypeToDouble()
    for xyz in [(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1), (0, 0, -1)]:
        puntos.InsertNextPoint(*xyz)
    g = vtk.vtkUnstructuredGrid()
    g.SetPoints(puntos)
    for ids in [(0, 1, 2, 3), (0, 1, 2, 4)]:
        celda = vtk.vtkTetra()
        for i, j in enumerate(ids):
            celda.GetPointIds().SetId(i, j)
        g.InsertNextCell(celda.GetCellType(), celda.GetPointIds())
    for asociacion, n, nombre in [(g.GetPointData(), 5, "altura z"), (g.GetCellData(), 2, "area")]:
        campo = vtk.vtkDoubleArray()
        campo.SetName(nombre)
        for i in range(n):
            campo.InsertNextValue(i / 2)
        campo.GetInformation().Set(vtk.vtkDataArray.UNITS_LABEL(), "mm")
        asociacion.AddArray(campo)
    largos = vtk.vtkLongArray()
    largos.SetName("largos")
    largos.InsertNextValue(-3)
    largos.InsertNextValue(2**30 if largos.GetDataTypeSize() == 4 else 2**40)
    g.GetCellData().AddArray(largos)
    ruta = tmp_path / "rejilla.vtk"
    w = vtk.vtkUnstructuredGridWriter()
    w.SetFileName(str(ruta))
    w.SetInputData(g)
    w.SetFileVersion(version)
    if binario:
        w.SetFileTypeToBinary()
    else:
        w.SetFileTypeToASCII()
    assert w.Write() == 1
    r = ciencia.leer_vtk(ruta.read_bytes())
    np.testing.assert_allclose(r.puntos, [puntos.GetPoint(i) for i in range(5)], atol=1e-12, rtol=0)
    assert r.conectividad.tolist() == [0, 1, 2, 3, 0, 1, 2, 4]
    assert r.desplazamientos.tolist() == [0, 4, 8] and r.tipos.tolist() == [10, 10]
    assert r.campos["altura z"].asociacion == "point" and r.campos["area"].asociacion == "cell"
    np.testing.assert_allclose(r.campos["altura z"].valores[:, 0], np.arange(5) / 2, atol=1e-12, rtol=0)
    np.testing.assert_allclose(r.campos["area"].valores[:, 0], [0, .5], atol=1e-12, rtol=0)
    np.testing.assert_array_equal(r.campos["largos"].valores[:, 0], [largos.GetValue(i) for i in range(2)])


def test_field_metadatos_entre_campos():
    r = ciencia.leer_vtk(_CAB + b"POLYDATA\nPOINTS 1 double\n0 0 0\nPOINT_DATA 1\nFIELD f 2\n"
        b"a 1 1 double\n1\nMETADATA\nINFORMATION 1\nNAME UNITS_LABEL LOCATION vtkDataArray\nDATA mm\n\n"
        b"b 1 1 double\n2\n")
    assert r.campos["a"].valores.tolist() == [[1]] and r.campos["b"].valores.tolist() == [[2]]
