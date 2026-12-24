"""B-2058: el vaciado cerrado de una solevación reglada de elipses que giran daba error."""
from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_modificar as sm


def _elipses_que_giran():
    s = api.Sesion()

    def pedir(nombre, **args):
        r = api.llamar(s, nombre, args)
        assert r["ok"], (nombre, r)

    bocetos = []
    for i in range(7):
        plano = "XY"
        if i:
            plano = f"P{i}"
            pedir("create_construction_plane", plane="XY", offset=10 * i, name=plano)
        pedir("sketch_from_spec", plane=plano, name=f"S{i}",
              entities=[{"type": "ellipse", "center": [0, 0], "major_radius": 10, "minor_radius": 6, "angle": 30 * i}])
        bocetos.append(f"S{i}")
    pedir("loft", sketches=bocetos, ruled=True)
    return s


def test_b2058_reglada_de_elipses_que_giran_sale_hueca():
    s = _elipses_que_giran()
    r = api.llamar(s, "shell", {"body": "Cuerpo1", "thickness": 1, "faces": []})
    assert r["ok"], r
    forma = next(iter(s.doc.estado_final.cuerpos.values())).forma
    assert geo.es_valida(forma) and len(geo.solidos(forma)) == 1
    assert len(sm._unicos(forma, sm.TopAbs_SHELL)) == 2
    assert 3000 < geo.volumen(forma) < 3300
