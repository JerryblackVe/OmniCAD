"""VEL-24 (B-1045): abierto desde la caché, el trabajador queda con las mismas mallas que sin caché."""
from OCP.BRep import BRep_Tool
from OCP.TopLoc import TopLoc_Location

from omnicad import api
from omnicad.nucleo import aislado
from omnicad.nucleo import geometria as geo
from omnicad.timeline import calculo_aislado
from omnicad.timeline.documento import Documento

MALLAR = [None, 0.3]


def _receta():
    s = api.Sesion()
    for nombre, args in (("create_box", dict(length=40, width=40, height=10, name="Placa")),
                         ("create_cylinder", dict(height=10, radius=5, operation="cut", target="Placa"))):
        r = api.llamar(s, nombre, args)
        assert r["ok"], r
    return s.doc.a_dict()


def _con_malla(doc):
    caras = [c for cuerpo in doc.estado_final.cuerpos.values() for c in geo.caras(cuerpo.forma)]
    return sum(BRep_Tool.Triangulation_s(c, TopLoc_Location()) is not None for c in caras), len(caras)


def test_al_abrir_con_las_mallas_en_la_cache_las_formas_se_mallan_despues(tmp_path, monkeypatch):
    receta, ruta = _receta(), tmp_path / "mallas.npz"
    monkeypatch.setattr(aislado, "formas_enviadas", None)
    primero = Documento.desde_dict(receta)
    calculo_aislado._empaquetar(primero, mallar=MALLAR, mallas_en=ruta)
    calculo_aislado.guardar_mallas()
    assert ruta.exists()

    doc = Documento.desde_dict(receta)                     # la 2.ª apertura: formas nuevas, sin triangulación
    calculo_aislado._empaquetar(doc, mallar=MALLAR, mallas_en=ruta)
    assert _con_malla(doc)[0] == 0
    calculo_aislado.mallar_leidas()                        # el rato libre del trabajador
    con, total = _con_malla(doc)
    assert con == total > 0
    assert con == _con_malla(primero)[0]


def test_calentar_deja_el_documento_del_trabajador_mallado(monkeypatch):
    monkeypatch.setattr(aislado, "formas_enviadas", {})
    monkeypatch.setattr(aislado, "documento_vivo", None)
    aislado._calentar(receta=_receta(), mallar=MALLAR)
    assert _con_malla(aislado.documento_vivo)[0] == 0
    calculo_aislado.mallar_leidas()
    con, total = _con_malla(aislado.documento_vivo)
    assert con == total > 0
