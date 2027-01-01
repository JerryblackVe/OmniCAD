"""B-2608: `PROFILE_NOT_CLOSED` nombra los extremos que casi se tocan y a qué distancia, sin soldarlos."""
from omnicad import api


def _extruir(entidades):
    s = api.Sesion()
    r = api.llamar(s, "sketch_from_spec", {"name": "Perfil", "entities": entidades})
    assert r["ok"], r
    return api.llamar(s, "extrude", {"sketch": "Perfil", "distance": 5})


def _perfil(x):
    """Dos líneas y dos arcos; `x` es el extremo de la primera línea, que debería ser el inicio del primer arco."""
    return [{"type": "line", "start": [0, 0], "end": [x, 0]},
            {"type": "arc", "start": [20, 0], "mid": [25, 5], "end": [20, 10]},
            {"type": "line", "start": [20, 10], "end": [0, 10]},
            {"type": "arc", "start": [0, 10], "mid": [-5, 5], "end": [0, 0]}]


def test_el_error_dice_que_extremos_casi_se_tocan():
    r = _extruir(_perfil(19.9995))
    assert r["error_kind"] == "PROFILE_NOT_CLOSED", r
    texto = r["mensaje"]
    assert "0.0005 mm" in texto and "línea" in texto and "arco" in texto and "(fin)" in texto and "(inicio)" in texto, texto


def test_si_los_extremos_coinciden_extruye_y_si_estan_lejos_no_inventa_pares():
    assert _extruir(_perfil(20))["ok"]
    r = _extruir(_perfil(12))
    assert r["error_kind"] == "PROFILE_NOT_CLOSED" and "casi se tocan" not in r["mensaje"], r
