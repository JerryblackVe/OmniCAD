"""P-545: lo que la guía dice de `nuevo_cuerpo(k=…)`, `origen`, el patrón en ruta y la proyección OCP es verdad."""
import ast
import re
from pathlib import Path

import pytest
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire
from OCP.GeomAbs import GeomAbs_Cylinder
from OCP.gp import gp_Pnt

from omnicad import api, sdk
from omnicad.nucleo import referencias
from omnicad.timeline.operaciones import EstadoModelo, propiedades_cuerpo

GUIA = (Path(__file__).resolve().parents[2] / "docs" / "plugins" / "README.md").read_text(encoding="utf-8")


def _bloque(inicio):
    bloques = re.findall(r"^```python\n(.*?)^```", GUIA, re.M | re.S)
    return next(b for b in bloques if inicio in b)


def test_k_da_ids_estables_y_origen_hereda_el_aspecto():
    estado = EstadoModelo()
    original = estado.nuevo_cuerpo("op1", sdk.geo.caja(5, 5, 5), apariencia=(1, 0, 0), material="Acero")
    copias = [estado.nuevo_cuerpo("op2", sdk.geo.caja(5, 5, 5), k=i + 1, origen=(original, *estado.cuerpos[original].origen))
              for i in range(3)]
    assert copias == ["op2.c1", "op2.c2", "op2.c3"]
    assert estado.nuevo_cuerpo("op2", sdk.geo.caja(1, 1, 1), k=2) == "op2.c4"        # ocupado: sigue con el libre
    props = propiedades_cuerpo({original: {"apariencia": (0, 1, 0), "acabado": "Mate"}}, estado.cuerpos[copias[0]])
    assert props["apariencia"] == (0, 1, 0) and props["acabado"] == "Mate"            # lo que se le puso al original después


def test_el_patron_en_ruta_de_la_guia_corre_con_sus_parametros():
    s = api.Sesion()
    for params in ({"ancho": "100 mm", "largo": "100 mm", "alto": "10 mm"},
                   {"ancho": "5 mm", "largo": "5 mm", "alto": "5 mm", "x": "50", "z": "20"}):
        assert api.llamar(s, "run_operation", {"type": "primitiva", "params": {"forma": "caja", **params}})["ok"]
    arista = api.llamar(s, "find_edges", {"selector": ">Z", "body": "Cuerpo1"})["result"]["edges"][0]["id"]
    r = api.llamar(s, "run_operation", {"type": "patron", "params": {
        "forma_patron": "ruta", "cuerpos": ["op2.c1"], "ruta": [arista], "n1": 4, "d1": "60 mm",
        "orientacion": "direccion_ruta", "inicio": "0.25"}})
    assert r["ok"] and len(r["result"]["new_bodies"]) == 3 and r["result"]["status"] == "ok", r


def test_las_dos_recetas_de_la_guia_son_python_valido_y_la_proyeccion_anda():
    for inicio in ("def ejecutar(self, estado, ctx):", "def pasos(self, v, estado):", "def proyectar(alambre"):
        ast.parse(_bloque(inicio))
    espacio = {}
    exec(_bloque("def proyectar(alambre"), espacio)                  # noqa: S102  (el bloque de la propia guía)
    cilindro = sdk.geo.cilindro(10, 30)
    lateral = next(c for c in referencias.subformas(cilindro, "cara") if BRepAdaptor_Surface(c).GetType() == GeomAbs_Cylinder)
    alambre = BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(gp_Pnt(-5, -30, 5), gp_Pnt(5, -30, 20)).Edge()).Wire()
    salida = espacio["proyectar"](alambre, lateral, (0, 1, 0))
    assert len(salida) == 2 and all(sdk.geo.longitud(w) == pytest.approx(18.2974, abs=1e-3) for w in salida)
