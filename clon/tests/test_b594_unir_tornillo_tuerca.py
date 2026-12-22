# -*- coding: utf-8 -*-
"""B-594: unir un tornillo Tr12x3 con su tuerca (filetes que solo se tocan) avisaba «22 aristas compartidas por más de dos
caras» y tardaba 3× lo necesario: el primer reintento (sin paralelo) costaba 4× la primera pasada y no lo arreglaba; el
modo pegado, que sí, quedaba al final de la lista."""
import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo


def _ok(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], r
    return r["result"]


@pytest.fixture(scope="module")
def tornillo_y_tuerca():
    s = api.Sesion()
    _ok(s, "create_cylinder", height=40, radius=6, name="Tornillo")
    _ok(s, "create_thread", faces=["%CYLINDER"], body="Tornillo", thread="Tr12x3", modeled=True)
    _ok(s, "create_cylinder", height=15, radius=12, z=10, name="Tuerca")
    _ok(s, "create_cylinder", height=15, radius=4.75, z=10, name="Hueco")
    _ok(s, "boolean_operation", target="Tuerca", tools=["Hueco"], operation="cut")
    cara = next(f["id"] for f in _ok(s, "find_faces", selector="%CYLINDER", body="Tuerca")["faces"]
                if abs(f["radius"] - 4.75) < 1e-6)
    _ok(s, "create_thread", faces=[cara], body="Tuerca", thread="Tr12x3", modeled=True)
    return s.cuerpo("Tornillo").forma, s.cuerpo("Tuerca").forma


def test_unir_tornillo_y_tuerca_sale_limpio_en_dos_pasadas(monkeypatch, tornillo_y_tuerca):
    tornillo, tuerca = tornillo_y_tuerca
    original, pasadas = geo._booleana, []

    def espia(*a, **kw):
        pasadas.append(kw)
        return original(*a, **kw)

    monkeypatch.setattr(geo, "_booleana", espia)
    avisos = []
    unido = geo.booleano(tornillo, tuerca, "unir", avisos)
    assert avisos == []
    assert [bool(p.get("pegar")) for p in pasadas] == [False, True]      # la normal y el modo pegado, nada más
    assert geo._aristas_defectuosas(unido) == (0, 0)
    assert geo.es_valida(unido)
    assert geo.volumen(unido) == pytest.approx(geo.volumen(tornillo) + geo.volumen(tuerca), rel=1e-6)
