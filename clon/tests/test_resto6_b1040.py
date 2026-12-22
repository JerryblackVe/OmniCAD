"""RESTO-6 · B-1040: el mapa de desviación se mide aparte (otro hilo) y `calcular` sale después de la caché."""
import threading

import numpy as np

from omnicad import api
from omnicad.timeline import analisis_vista as av


def _sesion():
    s = api.Sesion()
    for tool, args in [("create_box", {"length": 20, "width": 20, "height": 8}),
                       ("create_box", {"length": 20, "width": 20, "height": 8.5, "x": 100})]:
        assert api.llamar(s, tool, args)["ok"]
    return s


def test_el_mapa_se_precalcula_en_otro_hilo_y_calcular_sale_de_la_cache():
    s = _sesion()
    est = s.doc.estado_final
    a, b = list(est.cuerpos)[:2]
    params = {"cuerpos": [a], "referencia": b, "tolerancia": 0.123}
    assert av.desviacion_pendiente(params, est)
    hilo = threading.Thread(target=av.precalcular_desviacion, args=(params, est))
    hilo.start()
    hilo.join(60)
    assert not hilo.is_alive()
    assert not av.desviacion_pendiente(params, est)
    datos = av.calcular("desviacion", params, est)
    vertices, valores = datos["valores"][a]
    assert len(vertices) == len(valores) > 0 and np.isfinite(valores).all()
    # la tolerancia es parte de la clave: otra tolerancia vuelve a quedar pendiente
    assert av.desviacion_pendiente({**params, "tolerancia": 0.5}, est)
    # sin referencia no hay nada que medir
    assert not av.desviacion_pendiente({"cuerpos": [a]}, est)
