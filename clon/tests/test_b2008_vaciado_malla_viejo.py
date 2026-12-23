"""B-2008: un Vaciado de malla guardado sin hueco sigue abriendo con aviso; el nuevo da error."""
from omnicad import api
from omnicad.timeline.documento import Documento
from omnicad.timeline.ops_malla import OpVaciadoMalla


def test_b2008_paso_viejo_avisa_y_paso_nuevo_falla():
    s = api.Sesion()
    cid = api.llamar(s, "create_box", {"length": 10, "width": 10, "height": 10})["result"]["bodies_created"][0]["id"]
    malla = api.llamar(s, "tessellate", {"bodies": cid, "keep_original": False})["result"]["bodies_created"][0]["id"]
    r = api.llamar(s, "shell_mesh", {"bodies": malla, "thickness": 6})
    assert not r["ok"] and "Sin hueco" in r["mensaje"], r
    s.doc.agregar(OpVaciadoMalla(s.doc.nuevo_id(), cuerpos=[malla], espesor="2 mm"))
    receta = s.doc.a_dict()
    paso = receta["operaciones"][-1]
    del paso["params"]["exigir_hueco"]             # como lo guardaba la versión anterior
    paso["params"]["espesor"] = "6 mm"
    doc = Documento.desde_dict(receta)
    paso = doc.resultados[-1]
    assert paso.estado == "aviso" and "Sin hueco" in paso.mensaje, paso
