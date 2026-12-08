"""P-274: parámetros del documento real y permisos (requiere OmniCAD)."""
import json

import pytest

from omnicad import api
from omnicad import sdk_tareas_nativas as tareas


@pytest.fixture
def documento(monkeypatch):
    sesion = api.Sesion()
    for nombre, expresion, unidad in (("largo", "10 mm", "mm"), ("ancho", "2 cm", "cm")):
        r = api.llamar(sesion, "create_parameter", {"name": nombre, "expression": expresion, "unit": unidad})
        assert r["ok"], r
    permisos = ["datos", "parametros"]
    monkeypatch.setattr(tareas.gestor, "instalados", lambda: {"motor": {"manifest": {"permissions": permisos}}})
    monkeypatch.setattr(tareas.gestor, "concedido", lambda _: True)
    return sesion.doc, permisos


def _resultado(tmp_path, valor):
    ruta = tmp_path / "nuevos.json"
    ruta.write_text(json.dumps(valor), encoding="utf-8")
    return tareas.leer_resultado(ruta, "json")


def test_parametros_un_deshacer(tmp_path, documento):
    doc, _ = documento
    antes = tareas.instantanea_parametros(doc)
    assert antes["largo"] == {"value": 10.0, "unit": "mm", "expression": "10 mm"}
    assert antes["ancho"]["value"] == 2.0 and antes["ancho"]["unit"] == "cm"
    r = tareas.aplicar_parametros(doc, "motor", _resultado(tmp_path, {"largo": 20, "ancho": 4}))
    assert r == {"parameters": ["largo", "ancho"]}
    assert tareas.instantanea_parametros(doc)["largo"]["value"] == 20.0
    assert tareas.instantanea_parametros(doc)["ancho"]["value"] == 4.0
    doc.deshacer()
    assert tareas.instantanea_parametros(doc) == antes


@pytest.mark.parametrize("valores", [{"largo": 20, "fantasma": 1}, {"largo": 20, "ancho": "4"},
    {"largo": 20, "ancho": True}, {"largo": 20, "ancho": 10**400}, []])
def test_parametros_invalido_atomico(tmp_path, documento, valores):
    doc, _ = documento
    antes = doc.a_dict()
    with pytest.raises(ValueError):
        tareas.aplicar_parametros(doc, "motor", _resultado(tmp_path, valores))
    assert doc.a_dict() == antes


def test_parametros_sin_permiso_o_revocado(tmp_path, documento, monkeypatch):
    doc, permisos = documento
    antes = doc.a_dict()
    resultado = _resultado(tmp_path, {"largo": 20})
    permisos.remove("parametros")
    with pytest.raises(PermissionError, match="parametros"):
        tareas.aplicar_parametros(doc, "motor", resultado)
    permisos.append("parametros")
    monkeypatch.setattr(tareas.gestor, "concedido", lambda _: False)
    with pytest.raises(PermissionError, match="autorizado"):
        tareas.aplicar_parametros(doc, "motor", resultado)
    assert doc.a_dict() == antes


def test_documento_sin_parametros():
    assert tareas.instantanea_parametros(api.Sesion().doc) == {}
