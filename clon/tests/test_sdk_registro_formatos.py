"""P-273: los formatos comparten su registro, sin ejecutar motores."""
from types import SimpleNamespace

import pytest

from omnicad import sdk_paquetes_nativos as paquetes
from omnicad import sdk_tareas_nativas as tareas


def test_registro_coherente():
    assert paquetes.FORMATOS_V3 == ("step", "stl", "json", "csv")
    assert paquetes.FORMATOS == (*paquetes.FORMATOS_V3, "3mf", "brep", "gcode", "vtk", "vtu")
    assert paquetes.FORMATOS_ANTERIORES == ("step", "stl")
    assert paquetes.EXTENSIONES == {n: n for n in paquetes.FORMATOS}
    assert paquetes._PERMISO_FORMATO == {"step": "solidos", "stl": "mallas", "json": "datos", "csv": "datos",
                                        "3mf": "mallas", "brep": "solidos", "gcode": "datos", "vtk": "datos", "vtu": "datos"}
    assert tareas.TOPE_RESULTADO == {"step": 256 * 2**20, "stl": 84 + 50 * tareas.TOPE_TRIANGULOS,
                                    "json": 64 * 2**20, "csv": 256 * 2**20,
                                    **dict.fromkeys(("3mf", "brep", "gcode", "vtk", "vtu"), 256 * 2**20)}
    assert {n: f["aplicable"] for n, f in paquetes.REGISTRO_FORMATOS.items()} == {
        "step": True, "stl": True, "json": False, "csv": False, "3mf": True, "brep": True,
        "gcode": False, "vtk": False, "vtu": False}


@pytest.mark.parametrize("formato", ["step", "stl"])
def test_escritura_se_despacha_por_formato(tmp_path, monkeypatch, formato):
    from omnicad.io_archivos import exportar

    def escribir(cuerpos, ruta):
        assert cuerpos == ["c1"]
        ruta.write_text(formato)

    monkeypatch.setattr(exportar, f"exportar_{formato}", escribir)
    ruta = tmp_path / formato
    tareas.escribir_entrada(["c1"], formato)(ruta)
    assert ruta.read_text() == formato


def test_lectura_stl_conserva_limites(tmp_path, monkeypatch):
    ruta = tmp_path / "salida.stl"
    ruta.write_bytes(b"x")
    malla = SimpleNamespace(caras=[1, 2], caja=lambda: ((0, 0, 0), (1, 1, 1)))
    monkeypatch.setattr(tareas.ml, "leer_stl", lambda _: malla)
    assert tareas.leer_resultado(ruta, "stl") is malla
    monkeypatch.setattr(tareas, "TOPE_TRIANGULOS", 1)
    with pytest.raises(ValueError, match="triángulos"):
        tareas.leer_resultado(ruta, "stl")


def test_lectura_step_conserva_validacion(tmp_path, monkeypatch):
    ruta = tmp_path / "salida.step"
    ruta.write_bytes(b"x")
    resultado = object()
    monkeypatch.setattr(tareas.intercambio, "leer_step", lambda _: resultado)
    monkeypatch.setattr(tareas.geo, "caras", lambda _: [1])
    monkeypatch.setattr(tareas.geo, "es_valida", lambda _: True)
    monkeypatch.setattr(tareas.geo, "caja_envolvente", lambda _: ((0, 0, 0), (1, 1, 1)))
    assert tareas.leer_resultado(ruta, "step") is resultado
    monkeypatch.setattr(tareas.geo, "es_valida", lambda _: False)
    with pytest.raises(ValueError, match="geometría válida"):
        tareas.leer_resultado(ruta, "step")


def test_formato_desconocido_no_usa_stl(tmp_path):
    with pytest.raises(ValueError, match="desconocido"):
        tareas.escribir_entrada(["c1"], "otro")
    with pytest.raises(ValueError, match="desconocido"):
        tareas.leer_resultado(tmp_path / "otro", "otro")
