"""B-995: una receta anterior a B-694 guarda una referencia por cada pieza de las letras encimadas de una cursiva; hoy
esas piezas forman una sola letra. Al recalcular, cada pieza vuelve a su letra unida, sin avisar «ya no tiene región»
(LINCES: 12 de los 15 perfiles de «Bauti» se perdían). Una pieza lejos de toda letra sigue avisando."""
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
from OCP.gp import gp_Pnt

from omnicad.nucleo import geometria as geo
from omnicad.nucleo.perfiles import UNIDA, _perfil_de_cara, buscar_perfiles
from omnicad.timeline.entidades import resolver_todas

FIRMA = frozenset({16})          # todas las letras de un texto comparten la firma del texto


def _rectangulo(u0, v0, u1, v1):
    poligono = BRepBuilderAPI_MakePolygon()
    for u, v in ((u0, v0), (u1, v0), (u1, v1), (u0, v1)):
        poligono.Add(gp_Pnt(u, v, 0))
    poligono.Close()
    return BRepBuilderAPI_MakeFace(poligono.Wire(), True).Face()


def _letras():
    """Una letra unida de dos trazos encimados (0..18 × 0..4) y otra suelta (40..50 × 0..4), en el plano XY."""
    plano = geo.Plano("XY")
    return plano, [_perfil_de_cara(_rectangulo(0, 0, 18, 4), plano, FIRMA),
                   _perfil_de_cara(_rectangulo(40, 0, 50, 4), plano, FIRMA)]


def _ref(u, v):
    return {"tipo": "perfil", "boceto": "op1", "firma": sorted(FIRMA), "centroide": [u, v]}


def test_cada_pieza_vieja_vuelve_a_su_letra_unida():
    plano, (unida, suelta) = _letras()
    # piezas de la receta vieja: trazo izquierdo, cruce, trazo derecho, una medialuna con el centroide 0,5 mm afuera
    piezas = [_ref(4, 2), _ref(9, 2), _ref(13, 2), _ref(9, 4.5), _ref(45, 2)]
    salida = buscar_perfiles([unida, suelta], piezas, plano)
    assert [p for p, _ in salida] == [unida] * 4 + [suelta]
    assert all(nota in (None, UNIDA) for _, nota in salida)
    assert sum(nota is None for _, nota in salida) == 2     # una referencia por letra queda como siempre


def test_una_pieza_lejos_de_toda_letra_sigue_avisando():
    plano, letras = _letras()
    salida = buscar_perfiles(letras, [_ref(4, 2), _ref(45, 2), _ref(30, 2)], plano)
    assert salida[2][0] is None and "ya no tiene región" in salida[2][1]


def test_las_referencias_de_una_misma_letra_dan_una_sola_cara(monkeypatch):
    """El resolver de referencias (`resolver_todas`) deja la letra unida una vez, sin avisar."""
    from omnicad.timeline import entidades

    plano, letras = _letras()

    class Boceto:
        perfiles, boceto = letras, None
    Boceto.plano = plano
    monkeypatch.setattr(entidades, "_boceto", lambda estado, bid: Boceto)
    caras = resolver_todas([_ref(4, 2), _ref(9, 2), _ref(13, 2), _ref(45, 2)], estado=None)
    assert len(caras) == 2 and caras[0].forma.IsSame(letras[0].cara) and caras[1].forma.IsSame(letras[1].cara)


def test_extruir_las_piezas_viejas_da_cada_letra_una_vez_sin_avisos():
    from types import SimpleNamespace

    from omnicad.timeline.operaciones import Contexto, OpExtrusion

    plano, letras = _letras()
    estado = SimpleNamespace(bocetos={"op1": SimpleNamespace(perfiles=letras, plano=plano, boceto=None)})
    for orden in ([_ref(4, 2), _ref(9, 2), _ref(13, 2), _ref(45, 2)], [_ref(9, 4.5), _ref(45, 2), _ref(4, 2)]):
        ctx = Contexto({})
        _, caras = OpExtrusion("op2", boceto="op1", perfiles=orden)._caras(estado, ctx)
        assert len(caras) == 2 and {id(c) for c in caras} == {id(p.cara) for p in letras}
        assert ctx.avisos == []
