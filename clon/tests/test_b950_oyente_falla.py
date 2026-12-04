"""B-950: un oyente que falla al avisar el cambio no hace fallar `agregar`, `reemplazar` ni `eliminar`."""
import logging

from omnicad.ejemplo import boceto_perfil_revolucion
from omnicad.timeline.documento import Documento
from omnicad.timeline.operaciones import OpBoceto


def test_oyente_que_falla_no_hace_fallar_el_cambio(caplog):
    doc = Documento()
    llamadas = []

    def roto():                         # como el menú de Qt ya borrado de B-591
        raise RuntimeError("objeto borrado")
    doc.suscribir(roto)
    doc.suscribir(lambda: llamadas.append(1))
    sk = OpBoceto(doc.nuevo_id(), "Boceto1", plano="XY", boceto=boceto_perfil_revolucion())
    with caplog.at_level(logging.ERROR):
        doc.agregar(sk)
        assert [o.id for o in doc.operaciones] == [sk.id] and len(llamadas) == 1
        nuevo = OpBoceto(sk.id, "Boceto1b", plano="XY", boceto=boceto_perfil_revolucion())
        doc.reemplazar(sk.id, nuevo)
        assert [o.nombre for o in doc.operaciones] == ["Boceto1b"] and len(llamadas) == 2
        doc.eliminar(sk.id)
        assert doc.operaciones == [] and len(llamadas) == 3
    assert sum("objeto borrado" in (r.exc_text or "") for r in caplog.records) == 3
