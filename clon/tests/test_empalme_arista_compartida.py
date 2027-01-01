# -*- coding: utf-8 -*-
"""Empalme o chaflán en la arista que comparten dos partes que solo se tocan ahí: error claro, no caída del proceso."""
import subprocess
import sys
from pathlib import Path

import pytest

CODIGO = """
from omnicad import api
from omnicad.api.sesion import Sesion
s = Sesion()
api.llamar(s, "create_box", {"length": 60, "width": 20, "height": 20})
api.llamar(s, "create_box", {"length": 10, "width": 10, "height": 20, "x": 35, "y": 15, "operation": "join"})
aristas = api.llamar(s, "find_edges", {"selector": "|Z"})["result"]["edges"]
r = api.llamar(s, %r, {"edges": [a["id"] for a in aristas], %s})
print("MENSAJE", r["ok"], r.get("mensaje"))
"""


@pytest.mark.parametrize("herramienta, medida", [("fillet", '"radius": 3'), ("chamfer", '"distance": 2')])
def test_arista_compartida_no_tira_el_proceso(herramienta, medida):
    # en un proceso aparte: sin el rechazo, el kernel tira el proceso entero
    r = subprocess.run([sys.executable, "-c", CODIGO % (herramienta, medida)], capture_output=True, text=True,
                       cwd=Path(__file__).resolve().parents[1], timeout=120)
    assert r.returncode == 0, r.stderr[-500:]
    assert "MENSAJE False" in r.stdout and "solo se tocan ahí" in r.stdout, r.stdout
