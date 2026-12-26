"""B-1083: en la app instalada el lanzador del aislamiento Linux lo atiende OmniCAD, no un `.py` suelto."""
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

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


@pytest.mark.skipif(sys.platform == "win32", reason="el sondeo del aislamiento es de Linux")
def test_el_sondeo_de_la_app_instalada_no_usa_dash_c(monkeypatch, tmp_path):
    """B-1328: la app congelada no entiende `-c`: el sondeo siempre fallaba y el plugin corría sin confinar."""
    from omnicad import sdk, sdk_proceso
    app = tmp_path / "OmniCAD"
    app.write_text("")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path / "datos")
    monkeypatch.setattr(sdk_proceso, "_SONDEOS_LINUX", {})
    vistos = []

    def envolver(trabajo, comando, lecturas, pythonpath):
        vistos.append(list(comando))
        return ["true"]
    monkeypatch.setattr(aislamiento, "envolver_python", envolver)
    sdk_proceso._arranque_linux([str(app), "--anfitrion-plugin", "p.whl", "x"], {"nombre": "x", "ruta": str(tmp_path / "p.whl")})
    assert vistos[0] == [str(app), "--sondeo-anfitrion"] and "-c" not in vistos[0]


def test_la_app_atiende_el_sondeo(monkeypatch):
    assert OmniCAD.main(["--sondeo-anfitrion"]) == 0
