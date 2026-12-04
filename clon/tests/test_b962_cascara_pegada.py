# -*- coding: utf-8 -*-
"""B-962: la revisión por partes de una booleana (REN-15) no veía una cáscara que no se puede orientar. La «@» +0,5 de
B-503 (DejaVu Sans), unida pegada, salía con sus 253 caras válidas y el BRepCheck entero en contra; `geo.es_valida` la
daba por buena. Ahora la revisión por partes la rechaza sola, sin el rodeo de B-503."""
import pytest
from OCP.BRepCheck import BRepCheck_Analyzer

from omnicad import api
from omnicad.nucleo import fuentes, motor
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_modificar as sm
from tests.test_b503_arroba import _paredes_de_la_arroba


def test_una_cara_dada_vuelta_no_se_orienta():
    caja = geo.caja(10, 10, 10, (0, 0, 0))
    tapa = geo.caras(caja)[0]
    nuevas = geo.compuesto([tapa])
    assert geo._cascaras_orientables(caja, nuevas, ())
    b, cascara, solido = geo.BRep_Builder(), geo.TopoDS_Shell(), geo.TopoDS_Solid()
    b.MakeShell(cascara)
    for c in geo.caras(caja):
        b.Add(cascara, c.Reversed() if c.IsSame(tapa) else c)
    b.MakeSolid(solido)
    b.Add(solido, cascara)
    assert not BRepCheck_Analyzer(solido).IsValid()
    assert not geo._cascaras_orientables(solido, nuevas, ())


def test_la_arroba_unida_pegada_se_rechaza_sin_rodeo():
    if fuentes.buscar_fuente("DejaVu Sans") is None:
        pytest.skip("sin la fuente DejaVu Sans")
    with motor.fijar_motor("opencascade"):
        s = api.Sesion()
        for nombre, args in (("create_box", {"length": 100, "width": 100, "height": 3, "name": "placa"}),
                             ("create_sketch", {"plane": ">Z", "name": "T"}),
                             ("add_text", {"text": "@tienda", "x": -30, "y": -42, "height": 8, "font": "DejaVu Sans"}),
                             ("extrude", {"sketch": "T", "profile": "text", "distance": 3, "operation": "join"})):
            assert api.llamar(s, nombre, args)["ok"], nombre
        forma = next(iter(s.doc.estado_final.cuerpos.values())).forma
        prismas, original = [], sm._booleana_pegada
        sm._booleana_pegada = lambda f, p, op: prismas.append(p) or original(f, p, op)
        try:
            sm._desfase_por_contorno(forma, sm.caras_en_cadena(forma, _paredes_de_la_arroba(forma), coplanares=False), 0.5)
        finally:
            sm._booleana_pegada = original
        assert len(prismas) == 1
        r, intactas = geo._booleana(forma, prismas[0], "unir", pegar=True, con_historial=True)
        assert len(geo.caras(r)) > geo._MAX_CARAS_REVISADAS      # se revisa por partes, no entero
        assert not BRepCheck_Analyzer(r).IsValid()                 # el kernel la deja rota (el caso de B-503)
        assert not geo._es_valida_tras_booleana(r, (forma, prismas[0]), intactas)
        problema = geo._problema_booleana(forma, prismas[0], "unir", r, geo._volumenes_entrada(forma, prismas[0]),
                                          intactas)
        assert problema is not None and "sólido inválido" in problema[1]
        assert not geo.es_valida(r)
