# -*- coding: utf-8 -*-
"""B-1147: un componente que solo tiene subcomponentes se puede arrastrar, anclar y editar (se cuentan los cuerpos de la familia)."""
from omnicad import api
from omnicad.timeline.ops_ensamblar import OpAnclar

from test_ensamblar_asm import llamar


def _padre_con_hijo_con_cuerpo():
    s = api.Sesion()
    llamar(s, "create_component", name="Padre")
    llamar(s, "activate_component", component="Padre")
    caja = llamar(s, "create_box", length=10, width=10, height=10)["bodies_created"][0]["id"]
    llamar(s, "create_component", bodies=[caja], name="Hijo")
    llamar(s, "activate_component")
    return s


def test_arrastrar_un_padre_sin_cuerpos_propios_mueve_la_familia():
    s = _padre_con_hijo_con_cuerpo()
    r = api.llamar(s, "drag_component", {"component": "Padre", "offset": [5, 0, 0]})
    assert r["ok"], r


def test_el_comando_anclar_toma_al_padre_si_llega_su_componente():
    from omnicad.ui.comando import ContextoComando, hits_cuerpos
    from omnicad.ui.comandos.ensamblar import AnclarComponente
    s = _padre_con_hijo_con_cuerpo()
    estado = s.doc.estado_final
    padre = next(k for k, d in estado.componentes.items() if d["nombre"] == "Padre")
    cuerpo = next(iter(estado.cuerpos))
    ctx = ContextoComando(s.doc)
    op = AnclarComponente().construir({"cuerpos": hits_cuerpos([cuerpo], estado), "anclado": True, "componente": padre}, ctx)
    assert isinstance(op, OpAnclar) and op.p["componente"] == padre
