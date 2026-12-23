"""RESTO-6 · B-1550: el área de una cara libre con muchísimos tramos (la pared con pliegue de B-1451) no espera una malla de
control de decenas de segundos: con más tramos que el tope de partir, la malla de control es más gruesa."""
import time

from omnicad import api
from omnicad.nucleo import geometria as g
from omnicad.nucleo import superficies as sf
from test_superficie_guias import circulo


def _pared_con_pliegue():
    """Cilindro r5 de 10 mm y solevación Suave peso 3 hasta un círculo r5 diez mm más arriba (B-1451): una cara de 799×21 polos.
    El de arriba va corrido 0,5 mm: coaxial sale como revolución exacta y liviana (SOLIDO-28)."""
    s = api.Sesion()
    cuerpo = None
    for tool, args in [("create_sketch", {}), ("draw_circle", {"radius": 5}), ("extrude", {"sketch": "Boceto1", "distance": 10}),
                       ("create_construction_plane", {"plane": "XY", "offset": 20, "name": "P20"}),
                       ("create_sketch", {"plane": "P20"}), ("draw_circle", {"radius": 5, "center_x": 0.5})]:
        r = api.llamar(s, tool, args)
        assert r["ok"], r
        cuerpo = cuerpo or (r["result"].get("bodies_created") or [{}])[0].get("id")
    r = api.llamar(s, "create_surface_loft", {"profiles": [{"body": cuerpo, "edges": ">Z"}, {"sketch": "Boceto2", "curve": 1}],
                                              "start_condition": {"type": "smooth", "weight": 3}})
    assert r["ok"], r
    return s.cuerpo(r["result"]["bodies_created"][0]["id"]).forma


def test_la_malla_de_control_es_gruesa_con_muchos_tramos_y_el_area_sale_igual(monkeypatch):
    f = _pared_con_pliegue()
    assert sum(g._tramos_curvos(f)) > g._TOPE_TRAMOS
    g._INTEGRALES.clear()      # el informe de la API ya midió esta cara
    llamadas = []
    original = g._por_malla
    monkeypatch.setattr(g, "_por_malla", lambda *a, **k: llamadas.append(a[2:]) or original(*a, **k))
    t = time.perf_counter()
    area = g.area(f)
    assert time.perf_counter() - t < 2
    assert llamadas and llamadas[0] == (g._CONTROL_RELATIVO * 10, True, 0.5)
    exacta = g._gprop_integral(f, g.BRepGProp.SurfaceProperties_s).Mass()
    assert abs(area - exacta) <= 0.01 * exacta and g.es_valida(f)


def test_una_forma_libre_chica_conserva_la_malla_de_control_fina(monkeypatch):
    llamadas = []
    original = g._por_malla
    monkeypatch.setattr(g, "_por_malla", lambda *a, **k: llamadas.append(a[2:]) or original(*a, **k))
    cara = sf.solevar_superficie([circulo(5), circulo(3, (0, 0, 10)), circulo(4, (0, 0, 20))])
    assert 0 < sum(g._tramos_curvos(cara)) <= g._TOPE_TRAMOS
    g.area(cara)
    assert llamadas and all(a == (g._CONTROL_RELATIVO, True, 0.2) for a in llamadas)
