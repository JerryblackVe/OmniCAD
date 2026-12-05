"""P-266: caché por forma, superficies abiertas/cerradas y cambio de tipo tras coser."""
from types import SimpleNamespace

from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeSphere
from OCP.TopAbs import TopAbs_FACE, TopAbs_SHELL
from OCP.TopExp import TopExp_Explorer

from omnicad.ui import tipos_cuerpo


def test_cache_cierre_por_forma_y_no_por_id(monkeypatch):
    caja = BRepPrimAPI_MakeBox(10, 10, 10).Shape()
    cara = TopExp_Explorer(caja, TopAbs_FACE).Current()
    cascaron = TopExp_Explorer(caja, TopAbs_SHELL).Current()
    esfera = TopExp_Explorer(BRepPrimAPI_MakeSphere(2).Shape(), TopAbs_FACE).Current()
    llamadas = []
    calcular = tipos_cuerpo._superficie_cerrada

    def contar(forma):
        llamadas.append(forma)
        return calcular(forma)

    monkeypatch.setattr(tipos_cuerpo, "_superficie_cerrada", contar)
    cuerpo = SimpleNamespace(id="op1.c1", tipo="superficie", forma=cara)
    for _ in range(3):
        assert tipos_cuerpo.detalle_cuerpo(cuerpo) == "Superficie abierta"
    cuerpo.forma = cascaron
    for _ in range(3):
        assert tipos_cuerpo.detalle_cuerpo(cuerpo) == "Superficie cerrada"
    assert len(llamadas) == 2
    assert tipos_cuerpo.superficie_cerrada(esfera)
    assert len(llamadas) == 3
    cuerpo.tipo = "solido"
    assert tipos_cuerpo.detalle_cuerpo(cuerpo) == "Cuerpo sólido"
    assert len(llamadas) == 3


def test_icono_cambia_al_coser_en_solido():
    from omnicad import api

    s = api.Sesion()

    def llamar(nombre, **args):
        r = api.llamar(s, nombre, args)
        assert r["ok"], r
        return r["result"]

    cid = llamar("create_surface_box", length=10, width=10, height=10)["bodies_created"][0]["id"]
    assert tipos_cuerpo.icono_cuerpo(s.cuerpo(cid).tipo) == "cuerpo_superficie"
    llamar("unstitch_surfaces", bodies=cid)
    ids = list(s.doc.estado_final.cuerpos)
    assert len(ids) > 1
    assert all(tipos_cuerpo.detalle_cuerpo(s.cuerpo(i)) == "Superficie abierta" for i in ids)
    llamar("stitch_surfaces", bodies=ids)
    assert len(s.doc.estado_final.cuerpos) == 1
    cuerpo = next(iter(s.doc.estado_final.cuerpos.values()))
    assert tipos_cuerpo.icono_cuerpo(cuerpo.tipo) == "cuerpo"
    assert tipos_cuerpo.detalle_cuerpo(cuerpo) == "Cuerpo sólido"
