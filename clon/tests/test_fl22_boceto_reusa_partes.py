# -*- coding: utf-8 -*-
"""FL-22: al recalcular un boceto del timeline (Terminar, cambiar una cota), el solver reusa las partes que no cambiaron
desde su último cálculo (REN-03, `operaciones._SOLVER_PREVIO`) y el resultado es el mismo que resolver todo de nuevo."""
import pytest

from omnicad import api
from omnicad.restricciones import Boceto, solver
from omnicad.timeline import operaciones
from omnicad.timeline.documento import Documento
from omnicad.timeline.operaciones import OpBoceto


def _contar_partes(monkeypatch):
    llamadas = []
    original = solver._resolver_parte
    monkeypatch.setattr(solver, "_resolver_parte", lambda *a, **k: llamadas.append(1) or original(*a, **k))
    return llamadas


def test_cambiar_una_cota_resuelve_solo_su_parte(monkeypatch):
    b = Boceto()
    cotas = []
    for i in range(4):
        c = b.agregar_circulo((30 * i, 0), 3 + i)
        b.agregar_restriccion("fijo", [b.curvas[c].centro])
        cotas.append(b.agregar_cota("radio", [c], str(3 + i)))
    assert solver.resolver(b, {k: float(c.expresion) for k, c in b.cotas.items()}).ok      # lo que hace el editor
    doc = Documento()
    op = OpBoceto(doc.nuevo_id(), "Boceto1", boceto=b)
    doc.agregar(op)
    b2 = b.copia()
    b2.cotas[cotas[2]].expresion = "9"
    assert solver.resolver(b2, {k: float(c.expresion) for k, c in b2.cotas.items()}).ok
    llamadas = _contar_partes(monkeypatch)
    doc.reemplazar(op.id, OpBoceto(op.id, "Boceto1", boceto=b2))
    assert len(llamadas) == 1                   # sin FL-22 se resolvían las 4 partes
    radios = sorted(round(c.radio, 6) for c in doc.estado_final.bocetos[op.id].boceto.curvas.values())
    assert radios == [3, 4, 6, 9]


def test_boceto_sobre_cuerpo_modificado_da_lo_mismo_que_sin_reuso():
    """Regla de las vías rápidas (B-453): el boceto proyecta un cuerpo que cambia un paso anterior."""
    s = api.Sesion()

    def ll(nombre, **args):
        r = api.llamar(s, nombre, args)
        assert r["ok"], r
        return r["result"]

    ll("create_parameter", name="L", expression="20")
    ll("create_box", length="L", width=10, height=5)
    ll("create_construction_plane", plane="XY", offset=10, name="Arriba")
    ll("create_sketch", plane="Arriba", name="P")
    ll("project_to_sketch", bodies=["Cuerpo1"])
    esquina = max((p for p in ll("get_sketch", sketch="P")["points"] if p["fixed"]), key=lambda p: p["x"] + p["y"])
    c = ll("draw_circle", radius=3, center_x=1, center_y=1)
    ll("add_constraint", sketch="P", type="coincident", entities=[c["points"][0], esquina["id"]])
    ll("set_parameter", name="L", expression="30")

    def centro():
        return next((p["x"], p["y"]) for p in ll("get_sketch", sketch="P")["points"] if p["id"] == c["points"][0])

    con_reuso = centro()
    assert con_reuso == pytest.approx((15, 5))
    operaciones._SOLVER_PREVIO.clear()
    s.doc.recalcular()
    assert centro() == pytest.approx(con_reuso)
