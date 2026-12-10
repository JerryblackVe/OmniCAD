"""B-1083: en la app instalada el lanzador del aislamiento Linux lo atiende OmniCAD, no un `.py` suelto."""
import sys
from pathlib import Path
from types import SimpleNamespace

import omnicad
import OmniCAD
from omnicad import sdk_aislamiento_nativo as aislamiento


def test_instalada_despacha_por_omnicad(monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", "/app/omnicad-cli")
    assert aislamiento._comando_lanzador() == [str(Path("/app/OmniCAD")), "--lanzador-aislado"]
    vistos = []
    falso = SimpleNamespace(principal=lambda: vistos.append(sys.argv[1:]))   # el real solo se importa en Linux
    monkeypatch.setitem(sys.modules, "omnicad.sdk_aislamiento_linux", falso)
    monkeypatch.delattr(omnicad, "sdk_aislamiento_linux", raising=False)
    monkeypatch.setattr(sys, "argv", ["OmniCAD"])
    OmniCAD.main(["--lanzador-aislado", "/paquete", "/trabajo", "--probe", "/x"])
    assert vistos == [["/paquete", "/trabajo", "--probe", "/x"]]


def test_desde_el_codigo_corre_el_py_aislado():
    assert aislamiento._comando_lanzador()[1:3] == ["-I", "-S"]
