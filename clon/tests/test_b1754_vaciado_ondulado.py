"""B-1754: el vaciado de una solevación de splines onduladas pasaba de 420 s: fallaba el kernel y las booleanas del plan B
corrían sin tope. Ahora TODO el vaciado de un cuerpo libre corre en un solo proceso con tope, y una pared más gruesa que las
curvas de la superficie se avisa enseguida."""
import math
import time

import pytest
from OCP.BRepBuilderAPI import BRepBuilderAPI_NurbsConvert

from omnicad import api
from omnicad.api.sesion import Sesion
from omnicad.nucleo import aislado, revision
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_modificar as sm


def _ondulado():
    """Prisma de una spline de radio 30 + 1,6·cos 24t (curvas de ~1 mm), pasado a B-spline como en la solevación."""
    pts = []
    for k in range(144):
        t = 2 * math.pi * k / 144
        r = 30 + 1.6 * math.cos(24 * t)
        pts.append([r * math.cos(t), r * math.sin(t)])
    s = Sesion()
    for nombre, args in (("create_sketch", {}), ("draw_spline", {"points": pts, "closed": True}), ("extrude", {"sketch": "Boceto1", "distance": 10})):
        r = api.llamar(s, nombre, args)
        assert r["ok"], r
    (cuerpo,) = s.doc.estado_final.cuerpos.values()
    return BRepBuilderAPI_NurbsConvert(cuerpo.forma, True).Shape()


@pytest.mark.parametrize("quitar", [True, False])
def test_la_pared_mas_gruesa_que_las_curvas_se_avisa_enseguida(quitar):
    forma = _ondulado()
    tapa = [max(geo.caras(forma), key=lambda c: geo.caja_envolvente(c)[0][2])] if quitar else []
    t = time.monotonic()
    with pytest.raises(geo.ErrorGeometria, match="Curvas de .* usá menos espesor") as e:
        sm.vaciado(forma, tapa, espesor_interior=2.0)
    assert time.monotonic() - t < 5
    assert "\n" not in str(e.value) and len(str(e.value)) <= 45


def test_la_pared_que_casi_entra_pasa_el_aviso():
    sm._exigir_radio(_ondulado(), [], 1.0, 0.0)     # no lanza


def test_ninguna_etapa_de_un_cuerpo_libre_corre_fuera_del_proceso_con_tope(monkeypatch):
    """Lo que se rompía: el kernel tenía tope, pero el plan B, sus booleanas y la revisión de cruces corrían acá."""
    for nombre in ("_cascara", "_cascara_por_desfase", "_exigir_pared_sin_cruces"):
        monkeypatch.setattr(sm, nombre, lambda *a, _n=nombre, **k: pytest.fail(f"{_n} corrió sin tope"))
    forma = BRepBuilderAPI_NurbsConvert(geo.caja(40, 30, 20), True).Shape()
    hueco = sm.vaciado(forma, [geo.caras(forma)[0]], espesor_interior=2.0)
    assert geo.es_valida(hueco) and 0 < geo.volumen_exacto(hueco) < geo.volumen_exacto(forma)


def test_en_el_proceso_del_vaciado_la_revision_de_cruces_lleva_su_plazo(monkeypatch):
    """En un barrido empalmado BOPAlgo no termina: sin su propio plazo se comía el tope entero del vaciado (y en la
    ventana ya colgaba antes: el trabajador lo analiza sin plazo)."""
    tareas = []
    monkeypatch.setattr(aislado, "EN_HIJO", True)
    monkeypatch.setattr(aislado, "EN_VACIADO", True)
    monkeypatch.setattr(aislado, "_correr", lambda *a, **k: tareas.append(a[0]) or (0, [], True))
    revision._autointersecciones_seguras(BRepBuilderAPI_NurbsConvert(geo.caja(11, 12, 13), True).Shape(), 1, 5.0)
    assert tareas == ["autointersecciones"]
