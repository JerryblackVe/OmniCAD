"""B-2380: en el Boceto 3D la cota de ángulo medía entre los sentidos de dibujo de las dos líneas: en dos seguidas (la
primera termina donde empieza la otra) se escribía 60 y la esquina quedaba en 120°. Ahora mide la esquina que se ve,
desde la punta común; las cotas guardadas antes no cambian."""
import math
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np  # noqa: E402
import pytest  # noqa: E402

from omnicad import api  # noqa: E402
from omnicad.restricciones import Boceto, boceto3d as b3  # noqa: E402
from omnicad.ui.triada3d import _medir, rotulos_cotas  # noqa: E402

_ESQUINA, _A, _B = (0, 0, 0), (30, 0, 0), (0, 20, 10)


def _ok(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], r
    return r["result"]


def _esquina(boceto):
    """El ángulo que se ve en el origen: entre los dos vectores que salen de él, en grados."""
    g = b3.datos(boceto)
    u, w = (np.subtract(*sorted((g["puntos"][p] for p in c["puntos"]), key=np.linalg.norm, reverse=True))
            for c in g["curvas"].values())
    return math.degrees(math.acos(float(u @ w / np.linalg.norm(u) / np.linalg.norm(w))))


@pytest.mark.parametrize("grados", [60, 90])
@pytest.mark.parametrize("sale1", [False, True], ids=["1 llega", "1 sale"])
@pytest.mark.parametrize("sale2", [False, True], ids=["2 llega", "2 sale"])
def test_b2380_el_angulo_es_el_de_la_esquina_que_se_ve(sale1, sale2, grados):
    s = api.Sesion()
    _ok(s, "create_sketch", plane="XY", name="S")
    lineas = []
    for sale, punta in ((sale1, _A), (sale2, _B)):
        a, c = (_ESQUINA, punta) if sale else (punta, _ESQUINA)
        _ok(s, "draw_line_3d", sketch="S", start=list(a), end=list(c))
        lineas = [e["id"] for e in _ok(s, "get_sketch", sketch="S")["entities_3d"]]
    boceto = s.doc.operaciones[0].boceto
    antes = _esquina(boceto)
    assert _medir(boceto, lineas, True)[1] == pytest.approx(antes, abs=1e-6)     # lo que la caja propone
    _ok(s, "add_dimension_3d", sketch="S", entities=lineas, type="angle", value=grados)
    boceto = s.doc.estado_final.bocetos[s.doc.operaciones[0].id].boceto
    assert _esquina(boceto) == pytest.approx(grados, abs=1e-6)
    assert [t for _p, t in rotulos_cotas(boceto, b3.geo.Plano("XY"))] == [f"{grados}°"]


def _dos_seguidas():
    b = Boceto()
    return b, [b3.agregar_linea(b, _A, _ESQUINA), b3.agregar_linea(b, _ESQUINA, _B)]


def test_b2380_una_cota_guardada_antes_sigue_midiendo_entre_los_sentidos():
    """Las recetas de la 0.4.0 (cota creada por la API) no traen la marca: la geometría y el rótulo quedan iguales."""
    b, lineas = _dos_seguidas()
    kid = b3.datos(b)["cotas"][b3.agregar_cota(b, lineas, "60", "angulo")]
    kid.pop("al_reves", None)
    viejo = Boceto.desde_dict(b.a_dict())
    assert b3.resolver(viejo, {k: 60.0 for k in b3.datos(viejo)["cotas"]}).ok
    assert _esquina(viejo) == pytest.approx(120, abs=1e-6)
    assert [t for _p, t in rotulos_cotas(viejo, b3.geo.Plano("XY"))] == ["60°"]


def test_b2380_la_marca_se_guarda_y_sin_punta_comun_no_hay():
    b, lineas = _dos_seguidas()
    b3.agregar_cota(b, lineas, "60", "angulo")
    assert [c.get("al_reves") for c in b3.datos(Boceto.desde_dict(b.a_dict()))["cotas"].values()] == [True]
    sueltas = Boceto()
    lineas = [b3.agregar_linea(sueltas, _A, (1, 0, 0)), b3.agregar_linea(sueltas, (1, 5, 0), _B)]
    b3.agregar_cota(sueltas, lineas, "60", "angulo")
    assert [c.get("al_reves") for c in b3.datos(sueltas)["cotas"].values()] == [None]
