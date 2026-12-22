"""B-1802: dos chaflanes diminutos que se juntan en una esquina inclinada no sacan material fuera de la pieza: la caja
exacta de OCC del parche B-spline de la esquina pasa unos micrones, pero la superficie real queda dentro."""
import numpy as np
import pytest
from OCP.BRep import BRep_Tool
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.TopLoc import TopLoc_Location

from omnicad import api
from omnicad.nucleo import geometria as geo


def _par_en_una_esquina(aristas):
    """Ids de dos aristas rectas no paralelas que comparten un extremo."""
    rectas = []
    for e in aristas:
        if e["type"] == "line":
            mitad = np.array(e["direction"]) * e["length"] / 2
            rectas.append((e["id"], np.array(e["center"]) - mitad, np.array(e["center"]) + mitad))
    for i, (a, a0, a1) in enumerate(rectas):
        for b, b0, b1 in rectas[i + 1:]:
            if min(np.linalg.norm(p - q) for p in (a0, a1) for q in (b0, b1)) < 1e-3 and \
                    abs(float((a1 - a0) @ (b1 - b0))) < 0.99 * np.linalg.norm(a1 - a0) * np.linalg.norm(b1 - b0):
                return [a, b]
    raise AssertionError("no hay dos aristas en una esquina")


def _puntos_reales(forma):
    BRepMesh_IncrementalMesh(forma, 1e-5, False, 0.1, True)
    puntos = []
    for cara in geo.caras(forma):
        loc = TopLoc_Location()
        malla = BRep_Tool.Triangulation_s(cara, loc)
        for i in range(1, (malla.NbNodes() if malla else 0) + 1):
            p = malla.Node(i).Transformed(loc.Transformation())
            puntos.append((p.X(), p.Y(), p.Z()))
    return np.array(puntos)


@pytest.mark.parametrize("distancia", [0.0003, 0.0022, 0.006])
def test_b1802_el_chaflan_micro_en_una_esquina_inclinada_queda_dentro_de_la_pieza(distancia):
    sesion = api.Sesion()
    for herramienta, args in (("create_sketch", {"plane": "XZ"}), ("draw_rectangle", {"x1": 0, "y1": 0, "x2": 60, "y2": 40}),
                              ("extrude", {"sketch": "Boceto1", "profile": "all", "distance": 45, "taper_angle": -30})):
        assert api.llamar(sesion, herramienta, args)["ok"]
    cuerpo = next(iter(sesion.doc.estado_final.cuerpos))
    antes = sesion.doc.estado_final.cuerpos[cuerpo].forma
    (x0, y0, z0), (x1, y1, z1) = geo.caja_envolvente(antes)
    volumen = geo.volumen_exacto(antes)
    aristas = api.llamar(sesion, "find_edges", {"body": cuerpo})["result"]["edges"]
    r = api.llamar(sesion, "chamfer", {"body": cuerpo, "edges": _par_en_una_esquina(aristas), "distance": distancia})
    assert r["ok"], r
    despues = sesion.doc.estado_final.cuerpos[cuerpo].forma
    assert geo.es_valida(despues) and len(geo.solidos(despues)) == 1
    puntos = _puntos_reales(despues)
    assert (puntos.min(0) >= (x0, y0, z0) - np.float64(1e-6)).all() and (puntos.max(0) <= (x1, y1, z1) + np.float64(1e-6)).all()
    assert geo.volumen_exacto(despues) < volumen                      # un chaflán saca material, nunca agrega
    (a0, b0, c0), (a1, b1, c1) = geo.caja_envolvente(despues)
    assert max(x0 - a0, y0 - b0, z0 - c0, a1 - x1, b1 - y1, c1 - z1) <= 0.1 * distancia + 1e-9   # la holgura de la caja exacta
