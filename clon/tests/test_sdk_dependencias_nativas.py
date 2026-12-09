"""Contrato de dependencias y directorio ZIP64 sin Qt ni motores instalados."""
import io
import re
import struct
import zipfile

import pytest

from omnicad import sdk_dependencias_nativas as dep
from omnicad import sdk_zip_nativo as z


def ruta(r):
    return isinstance(r, str) and all(re.fullmatch(r"[a-zA-Z0-9_. -]+", p) and p not in (".", "..")
                                      for p in r.split("/"))


def manifiesto(windows=False):
    ext = "dll" if windows else "so.1"
    return {"format": 9, "platform": "win-amd64" if windows else "linux-x64",
            "engines": {"a": "engines/a", "b": "engines/b"}, "python_engines": {"a": {}},
            "files": {f"libraries/a/uno.{ext}": "a", f"libraries/b/dos.{ext}": "b",
                      "engines/site/mod.py": "c"},
            "licenses": [{"component": "NumPy"}, {"component": "Motor B"}],
            "self_tests": {"a": "prueba_a", "b": "prueba_b"},
            "dependencies": {"a": {"libraries": ["libraries/a"], "python_paths": ["engines/site"],
                                    "components": ["NumPy"]},
                             "b": {"libraries": ["libraries/b"], "python_paths": [], "components": ["Motor B"]}}}


@pytest.mark.parametrize("windows", [True, False])
def test_dos_motores(windows, tmp_path):
    m = manifiesto(windows)
    dep.validar(m, m["files"], ruta)
    assert dep.rutas(tmp_path, m, "a", "libraries", aislado=True) == ["/paquete/libraries/a"]
    assert dep.rutas(tmp_path, m, "b", "libraries") == [str(tmp_path / "libraries/b")]
    assert dep.rutas(tmp_path, m, "otro", "libraries") == []
    assert len(dep.archivos_control(m)) == 2
    assert dep.metadatos(m, "a")["dependencies"]["components"] == ["NumPy"]
    assert dep.path_windows(tmp_path / "engines/a", ["biblioteca"]) == str(tmp_path / "engines") + ";biblioteca"


@pytest.mark.parametrize("caso", ["viejo", "vacio", "motor", "extra", "externa", "separador", "dolar", "repetida",
                                  "no_incluida", "no_lib", "python", "licencia", "duplicada", "prueba", "sin_rutas"])
def test_rechazos(caso):
    m = manifiesto()
    a = m["dependencies"]["a"]
    if caso == "viejo":
        m["format"] = 8
    elif caso == "vacio":
        m["dependencies"] = {}
    elif caso == "motor":
        m["dependencies"]["otro"] = a
    elif caso == "extra":
        a["env"] = {}
    elif caso == "externa":
        a["libraries"] = ["/usr/lib"]
    elif caso == "separador":
        a["libraries"] = ["libraries/a:otro"]
    elif caso == "dolar":
        a["libraries"] = ["libraries/$ORIGIN"]
    elif caso == "repetida":
        a["libraries"] *= 2
    elif caso == "no_incluida":
        a["libraries"] = ["libraries/otra"]
    elif caso == "no_lib":
        a["libraries"] = ["engines/site"]
    elif caso == "python":
        m["python_engines"] = {}
    elif caso == "licencia":
        a["components"] = ["Sin licencia"]
    elif caso == "duplicada":
        a["components"] *= 2
    elif caso == "prueba":
        m["self_tests"] = {}
    else:
        a["libraries"] = a["python_paths"] = []
    with pytest.raises(ValueError):
        dep.validar(m, m["files"], ruta)


def zip_bytes(monkeypatch, grande):
    if grande:
        monkeypatch.setattr(zipfile, "ZIP64_LIMIT", 100)
    f = io.BytesIO()
    with zipfile.ZipFile(f, "w", zipfile.ZIP_STORED) as paquete:
        paquete.writestr("manifest.json", b"{}")
        paquete.writestr("engines/motor", b"x" * 200)
    return f.getvalue()


@pytest.mark.parametrize("grande", [False, True])
def test_directorio(monkeypatch, grande):
    b = zip_bytes(monkeypatch, grande)
    usa64, largo = z.directorio(io.BytesIO(b), len(b), 2, 1024)
    assert usa64 is grande and largo > 92
    with zipfile.ZipFile(io.BytesIO(b)) as paquete:
        assert paquete.read("engines/motor") == b"x" * 200
    for n, d in ((1, 1024), (2, 20)):
        with pytest.raises(ValueError, match="demasiado grande"):
            z.directorio(io.BytesIO(b), len(b), n, d)


@pytest.mark.parametrize("caso", ["truncado", "multidisco", "offset", "largo", "cuenta"])
def test_zip64_danado(monkeypatch, caso):
    b = bytearray(zip_bytes(monkeypatch, True))
    if caso == "truncado":
        b.pop()
    elif caso == "multidisco":
        struct.pack_into("<I", b, len(b) - 26, 2)
    elif caso == "offset":
        struct.pack_into("<Q", b, len(b) - 34, 0)
    elif caso == "largo":
        struct.pack_into("<Q", b, len(b) - 94, 1000)
    else:
        struct.pack_into("<Q", b, len(b) - 74, 3)
    with pytest.raises(ValueError):
        z.directorio(io.BytesIO(b), len(b), 10, 1024)
