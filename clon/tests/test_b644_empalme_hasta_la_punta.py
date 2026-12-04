# -*- coding: utf-8 -*-
"""B-644: el empalme de aristas que llegan a una punta (caras que convergen en un vértice, como la estrella del
exprimidor) tardaba minutos en OpenCascade (133 s una arista). Ahora se saca una bolita chica alrededor de la punta, se
empalma lo demás y se vuelve a pegar la punta; si eso falla, el empalme de siempre."""
import pytest
from OCP.BRep import BRep_Tool
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakePolygon, BRepBuilderAPI_MakeVertex
from OCP.BRepOffsetAPI import BRepOffsetAPI_ThruSections
from OCP.gp import gp_Pnt

from omnicad.nucleo import aislado
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_modificar as sm


@pytest.fixture
def punta_agujereada(monkeypatch):
    """Una solevación de cuadrado a cuadrado a punta, ya modificada por un paso anterior (un agujero en la base)."""
    monkeypatch.setattr(aislado, "EN_HIJO", True)      # la revisión de cruces como en el trabajador, sin abrirlo
    s = BRepOffsetAPI_ThruSections(True, False)
    for a, z in ((20, 0), (10, 20)):
        s.AddWire(BRepBuilderAPI_MakePolygon(gp_Pnt(-a, -a, z), gp_Pnt(a, -a, z), gp_Pnt(a, a, z), gp_Pnt(-a, a, z), True).Wire())
    s.AddVertex(BRepBuilderAPI_MakeVertex(gp_Pnt(0, 0, 40)).Vertex())
    s.Build()
    forma = geo.booleano(geo.solidos(s.Shape())[0], geo.caja(10, 10, 5, (-5, -5, -1)), "cortar")
    crestas = [e for e in sm._aristas(forma) if not BRep_Tool.Degenerated_s(e) and sm._puntas(forma, [e])]
    assert len(crestas) == 4
    return forma, crestas[:1]


def _sin_via_rapida(monkeypatch, forma, aristas, r):
    with monkeypatch.context() as m:
        m.setattr(sm, "_puntas", lambda *a: [])
        return sm.empalme(forma, [{"aristas": aristas, "radio": r}])


def test_b644_via_rapida_da_el_mismo_empalme(punta_agujereada, monkeypatch):
    forma, aristas = punta_agujereada
    usada = []
    original = sm._empalme_sin_puntas
    monkeypatch.setattr(sm, "_empalme_sin_puntas", lambda *a: usada.append(1) or original(*a))
    rapido = sm.empalme(forma, [{"aristas": aristas, "radio": 0.3}])
    assert usada and geo.es_valida(rapido) and len(geo.solidos(rapido)) == 1
    normal = _sin_via_rapida(monkeypatch, forma, aristas, 0.3)
    assert geo.volumen(rapido) == pytest.approx(geo.volumen(normal), abs=1e-3)
    assert geo.volumen(rapido) < geo.volumen(forma)


@pytest.mark.parametrize("romper", [False, True])
def test_b644_si_la_via_rapida_falla_queda_el_empalme_de_siempre(punta_agujereada, monkeypatch, romper):
    """Radio 2 no entra junto a la bolita (la vía rápida falla sola); con `romper`, falla por cualquier otra cosa."""
    forma, aristas = punta_agujereada
    if romper:
        monkeypatch.setattr(sm, "_empalme_sin_puntas", lambda *a: 1 / 0)
    resultado = sm.empalme(forma, [{"aristas": aristas, "radio": 2.0}])
    normal = _sin_via_rapida(monkeypatch, forma, aristas, 2.0)
    assert geo.es_valida(resultado) and geo.volumen(resultado) == pytest.approx(geo.volumen(normal), abs=1e-6)


def test_b644_en_la_previa_la_punta_va_al_lado_sin_pegar(punta_agujereada, monkeypatch):
    """La previa del trabajador no paga la unión (1,3-2 s por paso en el exprimidor): se ve igual; Aceptar la pega."""
    forma, aristas = punta_agujereada
    pegada = sm.empalme(forma, [{"aristas": aristas, "radio": 0.3}])
    uniones = []
    original = geo.booleano
    monkeypatch.setattr(geo, "booleano", lambda o, h, op, *a: uniones.append(op) or original(o, h, op, *a))
    monkeypatch.setattr(aislado, "EN_PREVIA", True)
    previa = sm.empalme(forma, [{"aristas": aristas, "radio": 0.3}])
    assert "unir" not in uniones and geo.solidos(previa)
    assert sum(map(geo.volumen, geo.solidos(previa))) == pytest.approx(geo.volumen(pegada), abs=1e-3)


def test_b644_crestas_vecinas_que_no_entran_dan_error_enseguida(punta_agujereada, monkeypatch):
    """Dos aristas que bordean la misma cara de la punta: si el radio no entra junto a la bolita y el empalme de siempre no
    termina a tiempo en el proceso aparte (B-975; 13 aristas del exprimidor con radio 2: más de 600 s), la previa da el
    aviso sin ese empalme sobre la pieza entera en el trabajador; al Aceptar, el de siempre en el proceso aparte (B-1007)."""
    forma, _ = punta_agujereada
    real = aislado.correr
    monkeypatch.setattr(aislado, "correr", lambda *a, **k: (_ for _ in ()).throw(aislado.TiempoAgotado("pasó de 10 s")))
    monkeypatch.setattr(sm, "_PUNTA_AGOTADA", {})
    crestas = [e for e in sm._aristas(forma) if not BRep_Tool.Degenerated_s(e) and sm._puntas(forma, [e])]
    par = next([a, b] for a in crestas for b in crestas if a is not b and sm._par_vecino(forma, [a, b]) is not None)
    sobre = []
    original = sm.BRepFilletAPI_MakeFillet
    monkeypatch.setattr(sm, "BRepFilletAPI_MakeFillet", lambda f: sobre.append(f) or original(f))
    monkeypatch.setattr(aislado, "EN_PREVIA", True)
    with pytest.raises(geo.ErrorGeometria, match="cerca de la punta"):
        sm.empalme(forma, [{"aristas": par, "radio": 2.0}])
    assert sobre and not any(f.IsSame(forma) for f in sobre)
    monkeypatch.setattr(aislado, "EN_PREVIA", False)       # Aceptar: el empalme de siempre sí lo logra (aparte, a tiempo)
    monkeypatch.setattr(aislado, "correr", real)
    monkeypatch.setattr(sm, "_PUNTA_AGOTADA", {})
    assert geo.es_valida(sm.empalme(forma, [{"aristas": par, "radio": 2.0}]))


def test_b644_la_previa_no_espera_la_revision_de_cruces_aparte(monkeypatch):
    """En la previa del trabajador, la revisión que iría a otro proceso cuenta como tope agotado sin esperarlo (5 s por
    paso); fuera de la previa, se corre como siempre."""
    from omnicad.nucleo import revision
    pedidas = []
    monkeypatch.setattr(aislado, "correr", lambda *a, **k: pedidas.append(a[0]) or (0, [], True))
    s = BRepOffsetAPI_ThruSections(True, False)
    for a, z in ((20, 0), (10, 20)):
        s.AddWire(BRepBuilderAPI_MakePolygon(gp_Pnt(-a, -a, z), gp_Pnt(a, -a, z), gp_Pnt(a, a, z), gp_Pnt(-a, a, z), True).Wire())
    s.Build()
    libre = geo.solidos(s.Shape())[0]
    monkeypatch.setattr(aislado, "EN_PREVIA", True)
    assert revision._autointersecciones_seguras(libre, 1, 5.0) == (None, [], False) and not pedidas
    monkeypatch.setattr(aislado, "EN_PREVIA", False)
    assert revision._autointersecciones_seguras(libre, 1, 5.0) == (0, [], True) and pedidas == ["autointersecciones"]
