# -*- coding: utf-8 -*-
"""P-636 y P-643: `verify_design`, el aviso de cuerpo partido y `used_by` de los parámetros que un paso lee anidados."""
import pytest

from omnicad import api
from omnicad.api.sesion import Sesion


def _ll(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], r
    return r


def _controles(r, nombre):
    return [c for c in r["result"]["checks"] if c["check"] == nombre]


def _caja_con_parametro():
    s = Sesion()
    _ll(s, "create_parameter", name="alto", expression="10")
    _ll(s, "create_box", length=20, width=20, height="alto")
    return s


def test_verify_design_pasa_y_no_cambia_el_documento():
    s = _caja_con_parametro()
    receta, deshacer, modificado = s.doc.a_dict(), len(s.doc._deshacer), s.doc.modificado
    r = _ll(s, "verify_design", parameter_tests={"alto": 15})
    assert r["result"]["passed"] and r["result"]["failed"] == 0, r["result"]
    assert [c["stage"] for c in _controles(r, "parameter_change")] == ["alto=15"]
    assert (s.doc.a_dict(), len(s.doc._deshacer), s.doc.modificado) == (receta, deshacer, modificado)


def test_verify_design_falla_con_numeros():
    s = Sesion()
    _ll(s, "create_parameter", name="suelto", expression="1")
    _ll(s, "create_box", length=20, width=20, height=0.6)          # pared de 0,6 mm
    _ll(s, "create_box", length=4, width=4, height=4, x=5)         # choca con la primera
    _ll(s, "create_box", length=300, width=5, height=5, y=60)      # no entra en la cama
    receta = s.doc.a_dict()
    r = _ll(s, "verify_design", parameter_tests={"suelto": 2, "no_existe": 3, "alto": "x +"})
    assert not r["result"]["passed"] and s.doc.a_dict() == receta
    assert [p["name"] for p in _controles(r, "min_wall")[0]["problems"]] == ["Cuerpo1"]
    assert _controles(r, "min_wall")[0]["problems"][0]["min_thickness"] == 0.6
    assert _controles(r, "bed_size")[0]["problems"][0]["size"][0] == 300
    assert _controles(r, "collisions")[0]["problems"][0]["volume"] == 4 * 4 * 0.6
    assert [c["passed"] for c in _controles(r, "parameter_change")] == [False, False, False]
    assert _controles(r, "export_mesh")[0]["passed"]
    ok = _ll(s, "verify_design", min_wall=0.5, wall_exceptions=[], bed=[310, 100, 100],
             allowed_collisions=[["Cuerpo1", "Cuerpo2"]])
    assert ok["result"]["passed"], ok["result"]
    assert any("parameter_tests" in a for a in ok["avisos"])


def test_verify_design_no_cambia_nada_si_falla_a_mitad(monkeypatch):
    from omnicad.api import herramientas_revision as hr
    s = _caja_con_parametro()
    receta = s.doc.a_dict()
    original = hr._revisar_etapa

    def romper(copia, etapa, *args):
        if etapa != "base":
            raise RuntimeError("se cortó")
        return original(copia, etapa, *args)

    monkeypatch.setattr(hr, "_revisar_etapa", romper)
    r = api.llamar(s, "verify_design", {"parameter_tests": {"alto": 15}})
    assert not r["ok"] and s.doc.a_dict() == receta


def test_cuerpo_partido_se_avisa_sin_fallar():
    s = Sesion()
    _ll(s, "create_box", length=10, width=10, height=10)
    _ll(s, "create_box", length=4, width=4, height=4, x=50)
    a, b = [c for c in s.doc.estado_final.cuerpos]
    assert not _ll(s, "check_geometry")["avisos"]
    _ll(s, "boolean_operation", target=a, tools=[b], operation="join")
    for herramienta in ("check_geometry", "recompute_all"):
        assert any("2 sólidos sueltos" in x for x in _ll(s, herramienta)["avisos"]), herramienta
    assert _controles(_ll(s, "verify_design"), "single_solid")[0]["problems"][0]["solids"] == 2


def test_used_by_y_renombrar_con_radios_por_conjunto():
    s = Sesion()
    _ll(s, "create_parameter", name="r1", expression="1")
    _ll(s, "create_parameter", name="r2", expression="1.5")
    _ll(s, "create_box", length=40, width=40, height=20)
    _ll(s, "fillet", edges=["|Z and >X and >Y"], radius="r1", sets=[{"edges": ["|Z and <X and <Y"], "radius": "r2"}])
    usos = {p["name"]: p["used_by"] for p in _ll(s, "get_parameters")["result"]["parameters"]}
    assert usos["r2"] == usos["r1"] == ["Empalme1"]
    assert not api.llamar(s, "delete_parameter", {"name": "r2"})["ok"]
    _ll(s, "set_parameter", name="r2", new_name="chico")
    _ll(s, "set_parameter", name="chico", expression="5")
    from omnicad.nucleo import geometria as geo
    # dos aristas de 20 mm: se saca (1 − π/4)·r² por unidad de largo
    assert abs(geo.volumen(s.doc.estado_final.cuerpos["op1.c1"].forma) - (32000 - 20 * 0.2146018 * (1 + 25))) < 0.01


@pytest.mark.parametrize("como", ["suprimido", "marcador"])
def test_paso_sin_calcular_cuenta_los_radios_anidados(como):
    """P-643: el paso no se calcula; aun así sus parámetros anidados están en uso y se renombran."""
    s = Sesion()
    for nombre, valor in (("r2", "1.5"), ("r3", "2"), ("pos", "0.5")):
        _ll(s, "create_parameter", name=nombre, expression=valor)
    _ll(s, "create_box", length=40, width=40, height=20)
    _ll(s, "fillet", edges=["|Z and >X and >Y"], radius="1", sets=[
        {"edges": ["|Z and <X and <Y"], "radius": "r2"}])
    op = s.doc.operaciones[-1]
    op.p["conjuntos"][0]["puntos_radio"] = [{"posicion": "pos", "radio": "r3"}]
    if como == "suprimido":
        s.doc.suprimir(op.id)
    else:
        s.doc.mover_marcador(1)
    s.doc._usados = []                      # como recién abierto: el paso nunca se calculó
    for nombre in ("r2", "r3", "pos"):
        assert not api.llamar(s, "delete_parameter", {"name": nombre})["ok"], nombre
        _ll(s, "set_parameter", name=nombre, new_name=nombre + "_n")
    conjunto = s.doc.operaciones[-1].p["conjuntos"][0]
    assert conjunto["radio"] == "r2_n"
    assert conjunto["puntos_radio"] == [{"posicion": "pos_n", "radio": "r3_n"}]


@pytest.mark.parametrize("como", ["suprimido", "marcador"])
def test_union_sin_calcular_cuenta_sus_limites(como):
    from omnicad.timeline.ops_ensamblar import OpUnion
    s = Sesion()
    for nombre in ("tope", "resto"):
        _ll(s, "create_parameter", name=nombre, expression="5")
    op = OpUnion("u1", "Unión1", tipo="deslizante", maximo="tope", limites_dof={"desliz": {"reposo": "resto"}})
    op.suprimida = como == "suprimido"
    s.doc.operaciones = [op]
    s.doc.marcador = 0 if como == "marcador" else 1
    s.doc._usados = []
    for nombre in ("tope", "resto"):
        assert not api.llamar(s, "delete_parameter", {"name": nombre})["ok"], nombre
        _ll(s, "set_parameter", name=nombre, new_name=nombre + "_n")
    assert s.doc.operaciones[0].p["maximo"] == "tope_n"
    assert s.doc.operaciones[0].p["limites_dof"]["desliz"]["reposo"] == "resto_n"


def test_expresiones_de_un_paso_mal_formado_no_explota():
    from omnicad.timeline.ops_ensamblar import OpUnion
    from omnicad.timeline.ops_modificar import OpEmpalme
    assert OpEmpalme("e", "e", conjuntos=5, puntos_radio=5).expresiones()
    assert OpUnion("u", "u", limites_dof=[1]).expresiones()
