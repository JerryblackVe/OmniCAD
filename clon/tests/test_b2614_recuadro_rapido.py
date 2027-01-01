# -*- coding: utf-8 -*-
"""B-2614: el recuadro armaba cada referencia recorriendo todo el cuerpo y la volvía a buscar para resaltarla. Lo que
sale (y se guarda) tiene que ser, byte a byte, lo de antes."""
import json
import os

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omnicad import api  # noqa: E402
from omnicad.nucleo import geometria as geo  # noqa: E402
from omnicad.nucleo import referencias as refs  # noqa: E402
from omnicad.ui.comando import hit_de_subforma, hit_desde_ref  # noqa: E402
from omnicad.ui.ventana import cada_4_px  # noqa: E402


def _pieza_modificada():
    s = api.Sesion()

    def x(nombre, **a):
        r = api.llamar(s, nombre, a)
        assert r["ok"], r

    x("create_box", length=60, width=60, height=10, name="A")
    x("create_sketch", plane="XY", name="Ag")
    for i in range(5):
        for j in range(5):
            x("draw_circle", radius=2, center_x=-20 + 10 * i, center_y=-20 + 10 * j, sketch="Ag")
    x("extrude", sketch="Ag", profile="all", distance=10, operation="cut", target="A")
    x("create_cylinder", radius=7, height=40, x=3, y=1, z=-10, operation="cut", target="A")
    cid, cuerpo = next(iter(s.doc.estado_final.cuerpos.items()))
    return s.doc.estado_final, cid, cuerpo.forma


def _como_antes(ref, sub, forma):
    """`ordenes` y la familia calculadas como antes de B-2614, recorriendo el cuerpo entero por cada referencia."""
    niveles, _, medidas, _ = refs._entornos(forma)
    nivel, medidas = niveles[ref["tipo"]], medidas[ref["tipo"]]
    k = refs.mapa_de_subformas(forma, ref["tipo"]).FindIndex(sub) - 1
    ordenes = []
    for hasta in (1, 2, 3):
        iguales = [i for i, n in enumerate(nivel) if n[:hasta] == nivel[k][:hasta]]
        ordenes.append([iguales.index(k), len(iguales)])
    familia = np.isclose(medidas[:, :2], medidas[k, :2], rtol=1e-6, atol=1e-5).all(axis=1)
    lugares = sorted(refs._huella(x) for x in (np.round(medidas[familia, 3:], 3) + 0.0).tolist())
    entorno = list(ref["entorno"])
    entorno[7], entorno[10] = ordenes, lugares if len(lugares) <= 64 else [refs._huella(lugares)]
    return dict(ref, entorno=entorno)


def test_las_referencias_y_el_resalte_son_los_de_antes():
    estado, cid, forma = _pieza_modificada()
    for tipo in ("arista", "vertice"):
        for sub in refs.subformas(forma, tipo):
            ref = refs.referencia(cid, sub, forma)
            assert json.dumps(ref).encode() == json.dumps(_como_antes(ref, sub, forma)).encode()
            nuevo = hit_de_subforma(ref, sub, geo.polilinea_arista(sub) if tipo == "arista" else None)
            viejo = hit_desde_ref(ref, estado)
            assert nuevo.keys() == viejo.keys()
            assert nuevo["forma"].IsSame(viejo["forma"])
            assert {k: v for k, v in nuevo.items() if k not in ("forma", "dibujo", "punto")} == \
                {k: v for k, v in viejo.items() if k not in ("forma", "dibujo", "punto")}
            for a, b in zip(nuevo["dibujo"], viejo["dibujo"], strict=True):
                assert (a[0], a[2], a[3]) == (b[0], b[2], b[3]) and np.array_equal(a[1], b[1])


def test_cada_4_px_es_el_linspace_por_tramo():
    q = np.array([[0.0, 0.0], [103.0, 7.0], [103.0, 7.0], [-20000.0, 5.5]])
    esperado = np.concatenate([np.linspace(a, b, int(min(np.hypot(*(b - a)), 16000) // 4) + 2)
                               for a, b in zip(q[:-1], q[1:], strict=True)])
    assert np.allclose(cada_4_px(q), esperado, rtol=0, atol=1e-9)
