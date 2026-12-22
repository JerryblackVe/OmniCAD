"""La prueba con piezas reales: compara bien, no toca el original y borra la copia."""
import importlib.util
import json
from pathlib import Path

_spec = importlib.util.spec_from_file_location("piezas_reales", Path(__file__).resolve().parents[2] / "scripts/piezas_reales.py")
piezas = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(piezas)
BUENA = {"pasos": 3, "fallan": [], "volumenes": [100.0, 2000.0]}


def test_diferencias_avisa_volumen_cuerpos_pasos_y_error():
    assert piezas.diferencias(BUENA, {**BUENA, "volumenes": [100.05, 2001.0]}) == []
    assert len(piezas.diferencias(BUENA, {**BUENA, "volumenes": [100.0, 2010.0]})) == 1
    assert "cuerpos" in piezas.diferencias(BUENA, {**BUENA, "volumenes": [100.0]})[0]
    assert "pasos con error" in piezas.diferencias(BUENA, {**BUENA, "fallan": ["op2"]})[0]
    assert piezas.diferencias(BUENA, {"error": "se colgó"}) == ["se colgó"]


def test_medir_usa_una_copia_y_la_borra(tmp_path, monkeypatch):
    original = tmp_path / "pieza.omnicad"
    original.write_bytes(b"receta")
    vistas = []

    def correr(comando, **k):
        copia = Path(comando[-1])
        vistas.append(copia)
        assert copia != original and copia.read_bytes() == b"receta"
        copia.write_bytes(b"pisada")
        return type("R", (), {"stdout": "MEDIDA " + json.dumps(BUENA), "stderr": ""})()
    monkeypatch.setattr(piezas.subprocess, "run", correr)
    assert piezas.medir(original)[0] == BUENA
    assert original.read_bytes() == b"receta" and not vistas[0].exists()
