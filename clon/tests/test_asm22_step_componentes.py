"""ASM-22: exportar STEP lleva el árbol de componentes y los nombres de los cuerpos (importar ya los lee)."""
from types import SimpleNamespace

from omnicad.io_archivos import exportar as ex
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import intercambio


def _c(nombre, dx, comp=""):
    return SimpleNamespace(nombre=nombre, forma=geo.caja(10, 10, 10, (dx, 0, 0)), componente=comp, id=nombre)


def _ida_y_vuelta(tmp_path, cuerpos, componentes):
    ruta = tmp_path / "x.step"
    ex.exportar(cuerpos, ruta, componentes=componentes)
    return intercambio.leer_step_estructura(ruta)


def test_componentes_anidados_y_nombres_vuelven_al_leer(tmp_path):
    comps = {"k1": {"nombre": "Soporte", "padre": ""}, "k2": {"nombre": "Perno", "padre": "k1"},
             "k3": {"nombre": "Vacio", "padre": ""}}
    datos = _ida_y_vuelta(tmp_path, [_c("Base", 0, "k1"), _c("Cabeza", 20, "k2"), _c("Suelto", 40)], comps)
    por_id = {c["id"]: c for c in datos["componentes"]}
    nombres = {c["nombre"]: c for c in datos["componentes"]}
    assert sorted(nombres) == ["Perno", "Soporte"]                       # «Vacio» no tiene cuerpos: no se escribe
    assert nombres["Perno"]["padre"] == nombres["Soporte"]["id"] and nombres["Soporte"]["padre"] == ""
    de = {c["nombre"]: por_id.get(c["componente"], {}).get("nombre", "") for c in datos["cuerpos"]}
    assert de == {"Base": "Soporte", "Cabeza": "Perno", "Suelto": ""}
    assert all(geo.es_valida(c["forma"]) and abs(geo.volumen(c["forma"]) - 1000) < 1e-3 for c in datos["cuerpos"])


def test_posicion_en_el_mundo_se_conserva(tmp_path):
    datos = _ida_y_vuelta(tmp_path, [_c("A", 100, "k1")], {"k1": {"nombre": "Pieza", "padre": ""}})
    cx = geo.caja_envolvente(datos["cuerpos"][0]["forma"])[0]
    cx = cx[0] if isinstance(cx, (tuple, list)) else cx
    assert abs(cx - 100) < 1e-6


def test_padre_inexistente_o_ciclo_no_rompe_el_archivo(tmp_path):
    comps = {"a": {"nombre": "A", "padre": "b"}, "b": {"nombre": "B", "padre": "a"}, "c": {"nombre": "C", "padre": "zzz"}}
    datos = _ida_y_vuelta(tmp_path, [_c("x", 0, "a"), _c("y", 20, "b"), _c("z", 40, "c")], comps)
    assert sorted(c["nombre"] for c in datos["componentes"]) == ["A", "B", "C"]


def test_sin_componentes_el_step_plano_sigue_igual(tmp_path):
    ruta = tmp_path / "plano.step"
    ex.exportar([_c("A", 0), _c("B", 20)], ruta)                     # sin `componentes`: compuesto plano, como antes
    datos = intercambio.leer_step_estructura(ruta)
    assert datos["componentes"] == [] and len(datos["cuerpos"]) == 2


def test_la_herramienta_export_lleva_los_componentes(tmp_path):
    from omnicad import api
    from omnicad.api.sesion import Sesion
    s = Sesion()
    api.llamar(s, "create_box", {"length": 10, "width": 10, "height": 10})
    api.llamar(s, "create_component", {"name": "Tapa", "bodies": ["op1.c1"]})
    ruta = tmp_path / "t.step"
    assert api.llamar(s, "export", {"path": str(ruta)})["ok"]
    assert [c["nombre"] for c in intercambio.leer_step_estructura(ruta)["componentes"]] == ["Tapa"]
