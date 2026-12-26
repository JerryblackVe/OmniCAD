"""B-2352: con un empalme más chico que la pared, el Vaciado «Redondeado» de un contorno spline dejaba hasta 0,02 mm de
pared junto a la boca: el desfase del núcleo se cruza a sí mismo ahí y se daba por bueno."""
import math

import pytest
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.GeomAbs import GeomAbs_Arc

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_modificar as sm

_OVALO = [(40 * math.cos(2 * math.pi * k / 12), 25 * math.sin(2 * math.pi * k / 12)) for k in range(12)]
_TREBOL = [((30 + 6 * math.cos(3 * a)) * math.cos(a), (30 + 6 * math.cos(3 * a)) * math.sin(a))
           for a in (2 * math.pi * k / 16 for k in range(16))]


def _ok(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], r
    return r["result"]


def _prisma(puntos):
    s = api.Sesion()
    _ok(s, "create_sketch", plane="XY", name="S")
    _ok(s, "draw_spline", points=[[round(x, 3), round(y, 3)] for x, y in puntos], closed=True, sketch="S")
    _ok(s, "extrude", sketch="S", distance=10)
    _ok(s, "fillet", edges=[e["id"] for e in _ok(s, "find_edges", body="Cuerpo1", selector=">Z")["edges"]], radius=0.8)
    return s


def _vaciar(s):
    tapa = [f["id"] for f in _ok(s, "find_faces", body="Cuerpo1", selector=">Z")["faces"]]
    return api.llamar(s, "shell", {"body": "Cuerpo1", "faces": tapa, "thickness": 2, "tangent_chain": False,
                                   "corners": "rounded"})


def _piel(forma):
    """Las caras que se conservan: todas menos la tapa."""
    tapa = max(geo.caras(forma), key=lambda c: geo.centro_masa(c, True)[2])
    return geo.compuesto([c for c in geo.caras(forma) if not c.IsSame(tapa)])


def _pared(entera, piel, vaciada):
    return BRepExtrema_DistShapeShape(geo.booleano(entera, vaciada, "cortar"), piel).Value()


@pytest.mark.parametrize("puntos, volumen", [(_OVALO, 9629.0), (_TREBOL, 9103.69)], ids=["ovalo", "trebol"])
def test_b2352_la_pared_junto_a_la_boca_es_la_pedida(puntos, volumen):
    s = _prisma(puntos)
    entera = s.cuerpo("Cuerpo1").forma
    piel = _piel(entera)
    r = _vaciar(s)
    assert r["ok"] and not r.get("avisos"), r
    forma = s.cuerpo("Cuerpo1").forma
    assert geo.es_valida(forma) and len(geo.solidos(forma)) == 1
    assert geo.volumen_exacto(forma) == pytest.approx(volumen, rel=1e-4)
    assert _pared(entera, piel, forma) >= 1.99


def test_b2352_si_el_camino_nuevo_no_sale_no_queda_una_pared_rota(monkeypatch):
    """Sigue con el respaldo de los empalmes (deja 1,25 mm, como «Afilado») o con error: antes daba 0,0 con «ok»."""
    monkeypatch.setattr(sm, "_vaciado_acotado", sm._vaciar)     # en este proceso, donde llega el parche
    monkeypatch.setattr(sm, "_cascara_sin_rizos", lambda *a: None)
    s = _prisma(_OVALO)
    entera = s.cuerpo("Cuerpo1").forma
    piel = _piel(entera)
    r = _vaciar(s)
    assert not r["ok"] or _pared(entera, piel, s.cuerpo("Cuerpo1").forma) >= 1.19, r


def test_b2352_en_afilado_no_cambia_nada_aunque_por_dentro_se_pida_redondeado(monkeypatch):
    """El vaciado por partes llama a `_cascara` con la unión redondeada también cuando el usuario elige «Afilado»."""
    monkeypatch.setattr(sm, "_cascara_sin_rizos", lambda *a: pytest.fail("cambió un Vaciado afilado"))
    entera = _prisma(_OVALO).cuerpo("Cuerpo1").forma
    tapa = max(geo.caras(entera), key=lambda c: geo.centro_masa(c, True)[2])
    antes = sm._NUEVO.set(True), sm._VIVA.set(True)
    try:
        resultado = sm._cascara(entera, [tapa], -2.0, GeomAbs_Arc)
    finally:
        sm._NUEVO.reset(antes[0])
        sm._VIVA.reset(antes[1])
    assert geo.es_valida(resultado)
