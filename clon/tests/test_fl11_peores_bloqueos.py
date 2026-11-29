"""FL-11: informe diario de los peores bloqueos de la ventana, de todas las sesiones (get_worst_freezes)."""
import json

import pytest

from omnicad import api, registro_uso as ru
from omnicad.cli import main as cli
from omnicad.registro_uso import almacen


@pytest.fixture(autouse=True)
def aislado(tmp_path, monkeypatch):
    ru.configurar(False)
    monkeypatch.setenv("OMNICAD_REGISTRO_DIR", str(tmp_path / "registro"))
    yield
    ru.configurar(False)


def _sesion(tmp_path, bloqueos):
    r = ru.Registro({"version": "0.1", "so": "Windows"}, destino=tmp_path / "registro")
    for datos in bloqueos:
        r.emitir("bloqueo_ui", datos)
    r.cerrar()
    return r.id


def test_peores_de_todas_las_sesiones_ultimo_dia(tmp_path, capsys):
    pila = [{"archivo": "omnicad/ui/visor3d.py", "linea": 9, "funcion": "paintGL"}]
    a = _sesion(tmp_path, [{"duracion_ms": 300, "comando": "extruir"}, {"duracion_ms": 200},
                           {"duracion_ms": 9000, "suspension_probable": True}])
    b = _sesion(tmp_path, [{"duracion_ms": 900, "cpu_ms": 850, "pila": pila}])
    viejo = {"t": 1, "ts": "2020-01-01T00:00:00.000+00:00", "tipo": "bloqueo_ui", "datos": {"duracion_ms": 7000}, "seq": 99}
    with open(almacen.rutas(b)[-1], "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(viejo) + "\n")

    r = api.llamar(api.Sesion(), "get_worst_freezes", {})
    assert r["ok"], r
    filas = r["result"]["freezes"]
    assert [f["duracion_ms"] for f in filas] == [900, 300]        # sin el de 200 ms, la suspensión ni el de 2020
    assert filas[0]["sesion"] == b and filas[0]["culpable"] == "omnicad/ui/visor3d.py:paintGL"
    assert filas[1]["sesion"] == a and filas[1]["comando"] == "extruir"
    assert r["result"]["threshold_ms"] == 250

    assert api.llamar(api.Sesion(), "get_worst_freezes", {"limit": 1})["result"]["freezes"][0]["duracion_ms"] == 900
    assert not api.llamar(api.Sesion(), "get_worst_freezes", {"days": 0})["ok"]
    assert not api.llamar(api.Sesion(), "get_worst_freezes", {"limit": 0})["ok"]
    assert cli(["call", "get_worst_freezes", "--json", "days=2"]) == 0
    assert "paintGL" in capsys.readouterr().out
