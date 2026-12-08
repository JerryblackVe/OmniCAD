"""P-275: formatos científicos en el registro y las copias de los trabajos."""
import pytest

from omnicad import sdk_datos_nativos as datos
from omnicad import sdk_paquetes_nativos as paquetes
from omnicad import sdk_puertos_nativos as puertos

_VTK = (b"# vtk DataFile Version 4.2\n\nASCII\nDATASET POLYDATA\nPOINTS 3 double\n"
        b"0 0 0 1 0 0 0 1 2\nPOLYGONS 1 4\n3 0 1 2\nPOINT_DATA 3\n"
        b"SCALARS altura double\nLOOKUP_TABLE default\n0 0 2\n")
_VTU = (b'<VTKFile type="UnstructuredGrid" byte_order="LittleEndian"><UnstructuredGrid>'
        b'<Piece NumberOfPoints="1" NumberOfCells="0"><Points><DataArray type="Float64" '
        b'NumberOfComponents="3">1 2 3</DataArray></Points><Cells>'
        b'<DataArray type="Int64" Name="connectivity"/><DataArray type="Int64" Name="offsets"/>'
        b'<DataArray type="UInt8" Name="types"/></Cells></Piece></UnstructuredGrid></VTKFile>')


@pytest.mark.parametrize("formato,contenido", [("gcode", b"G21\nG0 Z1\nM83\nG1 X1 E2\n"),
                                                ("vtk", _VTK), ("vtu", _VTU)])
def test_copia_y_lectura(tmp_path, formato, contenido):
    origen = tmp_path / f"origen.{formato}"
    origen.write_bytes(contenido)
    tarea = {"inputs": {"dato": {"format": formato, "label": "Dato", "source": "file"}},
             "outputs": {"resultado": {"format": formato, "label": "Resultado"}},
             "command": ["{dato}", "{resultado}"]}
    trabajo = tmp_path / "trabajo"
    _, salidas = puertos.preparar_archivos(trabajo, tarea, paquetes.EXTENSIONES, {"dato": origen}, {})
    copia = trabajo / "entrada" / f"dato.{formato}"
    assert copia.read_bytes() == contenido
    salidas["resultado"].write_bytes(copia.read_bytes())
    resultado = puertos.leer_salidas(trabajo, tarea, paquetes.EXTENSIONES,
        {formato: paquetes.REGISTRO_FORMATOS[formato]["tope_bytes"]}, datos.leer_datos)["resultado"]["resultado"]
    salidas["resultado"].unlink()
    assert resultado.exportar(tmp_path / f"exportado.{formato}").read_bytes() == contenido
    if formato == "gcode":
        assert resultado.leer(1, 2) == ["G0 Z1", "M83"]
        assert resultado.resumen["extrude_mm"] == 2
        assert datos.vista_previa(resultado).splitlines() == contenido.decode().splitlines()
    else:
        assert resultado.leer(0, 1) == resultado.rejilla().puntos[:1].tolist()
        assert "Campo | Asociación" in datos.vista_previa(resultado)
        if formato == "vtk":
            assert resultado.leer(1, 100, "altura") == [[0], [2]]
            assert "altura | Puntos | 1 | 0.0 | 2.0" in datos.vista_previa(resultado)
        with pytest.raises(ValueError, match="Campo desconocido"):
            resultado.leer(field="fantasma")
    assert resultado.leer(10_000, 100) == []
    with pytest.raises(ValueError, match="Página"):
        resultado.leer(-1)


@pytest.mark.parametrize("formato,permiso", [("3mf", "mallas"), ("brep", "solidos"),
    ("gcode", "datos"), ("vtk", "datos"), ("vtu", "datos")])
def test_manifiesto_por_version(formato, permiso):
    entrada = {"format": formato, "label": "Entrada"}
    if permiso == "datos":
        entrada["source"] = "file"
    tarea = {"engine": "motor", "title": "Ciencia", "inputs": {"dato": entrada}, "outputs": {},
             "command": ["{dato}"]}
    def validar(version, permisos):
        paquetes._tarea("ciencia", tarea, {"motor": "engines/motor.exe"}, permisos, lambda _: True, version)
    validar(4, ["motores", permiso])
    with pytest.raises(ValueError, match="Formato de puerto desconocido"):
        validar(3, ["motores", permiso])
    with pytest.raises(ValueError, match="permiso"):
        validar(4, ["motores"])
    if permiso == "datos":
        entrada.pop("source")
        with pytest.raises(ValueError, match="Claves"):
            validar(4, ["motores", permiso])
    else:
        entrada["source"] = "file"
        with pytest.raises(ValueError, match="Claves"):
            validar(4, ["motores", permiso])


def test_previa_gcode_no_corta_renglon(tmp_path):
    ruta = tmp_path / "largo.gcode"
    ruta.write_bytes(b"G21\n;" + b"x" * 40000 + b"\nG0\n")
    resultado = datos.leer_datos(ruta, "gcode")
    assert datos.vista_previa(resultado) == "G21\n…"
    ruta.write_bytes(b"G21\n" * 201)
    resultado = datos.leer_datos(ruta, "gcode")
    assert len(datos.vista_previa(resultado).splitlines()) == 200


@pytest.mark.parametrize("formato", ["gcode", "vtk", "vtu"])
def test_archivo_borrado_antes_de_correr(tmp_path, formato):
    origen = tmp_path / f"origen.{formato}"
    origen.touch()
    tarea = {"inputs": {"dato": {"format": formato, "label": "Dato", "source": "file"}},
             "outputs": {}, "command": ["{dato}"]}
    entradas, _ = puertos.puertos(tarea)
    seleccion = puertos.validar_seleccion(entradas, seleccion={"dato": {"file": str(origen)}})
    origen.unlink()
    trabajo = tmp_path / "trabajo"
    with pytest.raises(ValueError, match="dato: No se encuentra el archivo"):
        puertos.preparar_archivos(trabajo, tarea, paquetes.EXTENSIONES, {"dato": seleccion["dato"]["file"]}, {})
    assert not (trabajo / "entrada" / f"dato.{formato}").exists()
