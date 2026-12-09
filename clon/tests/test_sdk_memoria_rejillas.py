"""P-286: el pico de memoria al leer rejillas VTU/VTK grandes queda bajo el presupuesto."""
import base64
import gc
import struct
import tracemalloc
import zlib

import numpy as np
import pytest

from omnicad import sdk_formatos_ciencia as ciencia

PIEZAS, N = 3, 40_000


def _arreglo(a, tipo, nombre, k, modo, comprimir, apendice):
    crudo = a.tobytes()
    if comprimir:
        z = zlib.compress(crudo)
        cabecera = struct.pack("<IIII", 1, len(crudo), len(crudo), len(z))
        bloque, cuerpo = cabecera + z, base64.b64encode(cabecera).decode() + base64.b64encode(z).decode()
    else:
        bloque = struct.pack("<I", len(crudo)) + crudo
        cuerpo = base64.b64encode(bloque).decode()
    nom = f' Name="{nombre}"' if nombre else ""
    if modo == "binary":
        return f'<DataArray type="{tipo}"{nom} NumberOfComponents="{k}" format="binary">{cuerpo}</DataArray>'
    apendice.append(bloque)
    desplazamiento = sum(map(len, apendice[:-1]))
    return (f'<DataArray type="{tipo}"{nom} NumberOfComponents="{k}" format="appended" '
            f'offset="{desplazamiento}"/>')


def _vtu(modo, comprimir):
    """VTU de PIEZAS piezas con puntos, celdas y campos; devuelve bytes y lo esperado."""
    rng = np.random.default_rng(7)
    apendice, xml, esperado = [], [], {k: [] for k in "pcotvs"}
    c = N // 4
    for _ in range(PIEZAS):
        p, con = rng.random((N, 3)), rng.integers(0, N, c * 4).astype("<i8")
        off, tip = (np.arange(1, c + 1) * 4).astype("<i8"), np.full(c, 10, "u1")
        v, s = rng.random((N, 3)), rng.random(c)
        for clave, valor in zip("pcotvs", (p, con, off, tip, v, s), strict=True):
            esperado[clave].append(valor)

        def a(valor, tipo, nombre="", k=1):
            return _arreglo(valor, tipo, nombre, k, modo, comprimir, apendice)

        xml.append(
            f'<Piece NumberOfPoints="{N}" NumberOfCells="{c}"><Points>{a(p, "Float64", "", 3)}</Points><Cells>'
            f'{a(con, "Int64", "connectivity")}{a(off, "Int64", "offsets")}{a(tip, "UInt8", "types")}</Cells>'
            f'<PointData>{a(v, "Float64", "v", 3)}</PointData><CellData>{a(s, "Float64", "s")}</CellData></Piece>')
    atributos = 'byte_order="LittleEndian"' + (' compressor="vtkZLibDataCompressor"' if comprimir else "")
    cuerpo = f'<VTKFile type="UnstructuredGrid" {atributos}><UnstructuredGrid>{"".join(xml)}</UnstructuredGrid>'
    cuerpo = cuerpo.encode()
    if modo == "raw":
        cuerpo += b'<AppendedData encoding="raw">_' + b"".join(apendice) + b"</AppendedData>"
    return cuerpo + b"</VTKFile>", esperado


def _vtk_celdas():
    """VTK legacy binario con muchas celdas hexaédricas (la conectividad domina)."""
    rng = np.random.default_rng(3)
    k = 100_000
    celdas = np.empty((k, 9), ">i4")
    celdas[:, 0] = 8
    celdas[:, 1:] = rng.integers(0, N, (k, 8))
    return (b"# vtk DataFile Version 4.2\nt\nBINARY\nDATASET UNSTRUCTURED_GRID\nPOINTS %d double\n" % N
            + rng.random((N, 3)).astype(">f8").tobytes() + b"\nCELLS %d %d\n" % (k, k * 9) + celdas.tobytes()
            + b"\nCELL_TYPES %d\n" % k + np.full(k, 12, ">i4").tobytes() + b"\n")


def _medir(leer, datos):
    gc.collect()
    tracemalloc.start()
    try:
        base = tracemalloc.get_traced_memory()[0]
        r = leer(datos)
        actual, pico = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return r, actual - base, pico - base


@pytest.mark.parametrize("modo,comprimir", [("binary", False), ("binary", True), ("raw", False), ("raw", True)])
def test_vtu_multipieza_pico_y_valores(modo, comprimir):
    datos, esperado = _vtu(modo, comprimir)
    r, retenido, pico = _medir(ciencia.leer_vtu, datos)
    assert pico <= ciencia.FACTOR_PICO_MEMORIA * retenido, (pico, retenido)
    np.testing.assert_array_equal(r.puntos, np.concatenate(esperado["p"]))
    np.testing.assert_array_equal(r.tipos, np.concatenate(esperado["t"]))
    np.testing.assert_array_equal(r.conectividad, np.concatenate([e + i * N for i, e in enumerate(esperado["c"])]))
    np.testing.assert_array_equal(r.desplazamientos, np.arange(PIEZAS * (N // 4) + 1) * 4)
    np.testing.assert_array_equal(r.campos["v"].valores, np.concatenate(esperado["v"]))
    np.testing.assert_array_equal(r.campos["s"].valores[:, 0], np.concatenate(esperado["s"]))


def test_vtk_celdas_pico():
    r, retenido, pico = _medir(ciencia.leer_vtk, _vtk_celdas())
    assert pico <= ciencia.FACTOR_PICO_MEMORIA * retenido, (pico, retenido)
    assert len(r.tipos) == 100_000 and len(r.conectividad) == 800_000
    assert r.desplazamientos[-1] == 800_000 and r.desplazamientos[1] == 8
