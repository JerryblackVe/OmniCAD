"""B-2446 [MUESTRA]: al roscar el fondo de una rosca ya hecha, el paso lo avisa (y la roscada de cero, no)."""
from omnicad import api
from omnicad.nucleo import solidos_crear_roscas as ros
from omnicad.timeline.ops_solido import OpRosca
from omnicad.ui.comando import hits

from omnicad.api.herramientas_modificar import _refs


def test_el_paso_sobre_una_rosca_avisa():
    s = api.Sesion()
    assert api.llamar(s, "create_cylinder", {"radius": 10, "height": 30, "name": "c"})["ok"]
    r = api.llamar(s, "create_thread", {"faces": "%CYLINDER", "modeled": True})
    assert r["ok"] and "roscada" not in str(r.get("warnings")), r
    refs, _ = _refs(s, "%CYLINDER", "cara", "c")
    fondo = next(x for x, h in zip(refs, hits(refs, s.doc.estado_final), strict=True)
                 if ros.esta_roscada(h["forma"]) and ros._radio_cilindro(h["forma"]) < 9)
    op = OpRosca(s.doc.nuevo_id(), "Rosca2", caras=[fondo])
    s.doc.agregar(op)
    assert "Esa cara ya está roscada: editá esa rosca." in s.doc.resultados[-1].mensaje
