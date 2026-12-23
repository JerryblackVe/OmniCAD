"""El Vaciado nunca contesta ok con una pieza mala (B-2036, B-2037)."""
import pytest
from OCP.TopAbs import TopAbs_SHELL
from omnicad import api
from omnicad.nucleo import geometria as geo


def _ok(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], r
    return r["result"]


def _boceto(s, z, entidad, i):
    plano = "XY"
    if z:
        plano = f"P{i}"
        _ok(s, "create_construction_plane", plane="XY", offset=z, name=plano)
    _ok(s, "sketch_from_spec", plane=plano, name=f"S{i}", entities=[entidad])
    return f"S{i}"


def _cascaras(forma):
    return len(list(geo._explorar(forma, TopAbs_SHELL)))


def _o_hueco_o_intacto(s, nombre, antes):
    r = api.llamar(s, "shell", {"body": nombre, "faces": [], "thickness": 1})
    forma = s.cuerpo(nombre).forma
    if r["ok"]:
        assert _cascaras(forma) == 2 and geo.volumen_exacto(forma) < antes * 0.9
    else:
        assert "\n" not in r["mensaje"] and geo.volumen_exacto(forma) == pytest.approx(antes, rel=1e-9)
    assert geo.es_valida(forma)


def test_b2036_cerrado_suave_que_cortaba_nada_no_miente():
    """El desfase afilado sale bien y el corte devuelve la pieza maciza."""
    s = api.Sesion()
    _ok(s, "create_cylinder", radius=10, height=20)
    b = _boceto(s, 50, {"type": "circle", "center": [0, 0], "radius": 5}, 1)
    lado = _ok(s, "find_faces", body="Cuerpo1", selector="not (>Z or <Z)")["faces"][0]["id"]
    _ok(s, "loft", sections=[">Z", {"sketch": b, "profile": 0}], operation="join", body="Cuerpo1",
        start_condition={"type": "smooth", "face": lado, "weight": 3})
    _o_hueco_o_intacto(s, "Cuerpo1", geo.volumen_exacto(s.cuerpo("Cuerpo1").forma))


@pytest.mark.parametrize("escala_final", [1.0, 0.4])
def test_b2036_cerrado_sobre_elipses_que_giran_no_miente(escala_final):
    """Con un desfase de volumen casi nulo el corte no quitaba nada y contestaba ok: ahora hueco de verdad o error
    con la pieza como estaba."""
    s = api.Sesion()
    bocetos = []
    for i in range(7):
        e = 1 + (escala_final - 1) * i / 6
        bocetos.append(_boceto(s, 10 * i, {"type": "ellipse", "center": [0, 0], "major_radius": 10 * e,
                                           "minor_radius": 6 * e, "angle": 30 * i}, i + 1))
    _ok(s, "loft", sketches=bocetos, ruled=escala_final == 1.0)
    cuerpo = next(iter(s.doc.estado_final.cuerpos.values()))
    _o_hueco_o_intacto(s, cuerpo.nombre, geo.volumen_exacto(cuerpo.forma))
