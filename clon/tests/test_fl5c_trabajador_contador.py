"""FL-5c: el trabajador de previas no recarga la receta entera si solo cambió el contador de ids.

La ventana pide el id del paso nuevo (`nuevo_id`) antes de mandar la receta; antes eso hacía que el
trabajador la recargara completa en cada pedido, con un costo que crecía con el largo del documento.
"""
import json

import numpy as np

from omnicad.nucleo import aislado, referencias as refs
from omnicad.timeline.documento import Documento
from omnicad.timeline.operaciones import OpPrimitiva
from omnicad.timeline.ops_modificar import OpEmpalme


def _empalme(d, k):
    cid = d.operaciones[k].id + ".c1"
    f = d.estado_final.cuerpos[cid].forma
    ar = [refs.referencia(cid, s, f) for s in refs.subformas(f, "arista")
          if np.isclose(refs.firma(s)["medio"][2], 10)]
    return OpEmpalme(d.nuevo_id(), "E", aristas=ar, radio="1 mm")


def test_contador_distinto_no_recarga_la_receta(monkeypatch):
    monkeypatch.setattr(aislado, "EN_HIJO", True)
    monkeypatch.setattr(aislado, "documento_vivo", None)
    monkeypatch.setattr(aislado, "formas_enviadas", {})
    monkeypatch.setattr(aislado, "huellas_enviadas", {})
    d = Documento()
    for i in range(3):
        d.agregar(OpPrimitiva(d.nuevo_id(), forma="caja", ancho="10 mm", largo="10 mm", alto="10 mm",
                              x=str(20 * i)))
    aislado._calentar(d.a_dict())
    cargas = []
    original = Documento._cargar
    monkeypatch.setattr(Documento, "_cargar", lambda self, datos: (cargas.append(1), original(self, datos))[1])
    for k in (2, 1):
        o = _empalme(d, k)  # nuevo_id: la receta llega con el contador adelantado
        cambio = {"tipo": "agregar", "indice": len(d.operaciones), "operacion": o.a_dict()}
        res = json.loads(json.dumps(aislado._prevuelo_cambio(d.a_dict(), cambio), default=aislado._a_json))
        assert res.get("ok", True) is not False and "error" not in res
        assert aislado.documento_vivo._contador == d._contador
        d.agregar(o)
    assert cargas == [], "el trabajador recargó la receta entera por un contador distinto"
