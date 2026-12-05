# -*- coding: utf-8 -*-
"""F11-C: el empalme de una arista de un prisma de muchas caras revisaba cruces en TODAS (la tapa plana cambia y su
caja cubría la pieza: 0,3 s en el banco de fluidez «c»). La zona sale de las aristas nuevas de las caras planas."""
import numpy as np

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import referencias as refs
from omnicad.nucleo import solidos_modificar as sm


def test_f11c_zona_del_empalme_queda_cerca_de_la_arista():
    s = api.Sesion()
    n = 60
    radios = [150 if i % 2 == 0 else 140 for i in range(n)]
    pts = [[r * np.cos(2 * np.pi * i / n), r * np.sin(2 * np.pi * i / n)] for i, r in enumerate(radios)]
    lineas = [{"type": "line", "start": a, "end": b} for a, b in zip(pts, pts[1:] + pts[:1], strict=True)]
    assert api.llamar(s, "sketch_from_spec", {"name": "Estrella", "plane": "XY", "entities": lineas})["ok"]
    cid = api.llamar(s, "extrude", {"sketch": "Estrella", "distance": 30})["result"]["bodies_created"][0]["id"]
    forma = s.cuerpo(cid).forma
    # una arista de las que sobresalen (radio 150): en una entrante el empalme suma material y el orden cambia por sistema
    arista = next(a for a in refs.subformas(forma, "arista")
                  if abs(refs.direccion_curva(a)[2]) > 0.99 and np.hypot(*refs.firma_arista(a)["medio"][:2]) > 145)
    resultado = sm.empalme(forma, [{"aristas": [arista], "radio": 2.0}])
    zona_resultado, zona_entrada = sm._zona_cambiada(forma, resultado)
    assert len(geo.caras(resultado)) == n + 3 and geo.es_valida(resultado)
    assert len(geo.caras(zona_resultado)) <= 8 and len(geo.caras(zona_entrada)) <= 8    # antes: las 63 y las 62
    assert geo.volumen(resultado) < geo.volumen(forma)
