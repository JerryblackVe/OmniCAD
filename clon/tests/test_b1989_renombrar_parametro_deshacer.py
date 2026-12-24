"""B-1989: renombrar un parámetro cambiaba en el lugar la tabla de configuraciones: deshacer una transacción a medias
tenía que recalcular (y con el cálculo diferido de la ventana quedaba a medias)."""
import pytest

from omnicad import api


def test_b1989_volver_atras_recupera_la_tabla_sin_recalcular(monkeypatch):
    s = api.Sesion()
    for nombre, args in (("create_parameter", {"name": "ancho", "expression": "10 mm"}),
                         ("create_box", {"length": "ancho", "width": 10, "height": 10}),
                         ("manage_configurations", {"action": "set", "columns": [{"type": "parameter", "name": "ancho"}],
                                                    "rows": [{"name": "A", "values": ["20"]}]})):
        r = api.llamar(s, nombre, args)
        assert r["ok"], r
    antes = s.doc.a_dict()
    monkeypatch.setattr(s.doc, "_cargar", lambda *a, **k: pytest.fail("volvió recalculando"))
    with pytest.raises(RuntimeError), s.transaccion():
        s.doc.renombrar_parametro("ancho", "base")
        raise RuntimeError("falla a la mitad")
    assert s.doc.a_dict() == antes
