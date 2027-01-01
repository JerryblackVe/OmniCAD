# -*- coding: utf-8 -*-
"""B-2588: con cientos de bordes elegidos, reconocer cada uno medía su parecido contra todas las aristas de la pieza."""
import pytest

from omnicad import api
from omnicad.nucleo import referencias as refs


def _pieza_modificada():
    """Placa con 16 agujeros (un paso anterior ya modificó la caja) y las referencias a sus bordes de arriba."""
    s = api.Sesion()

    def x(nombre, **a):
        r = api.llamar(s, nombre, a)
        assert r["ok"], r

    x("create_box", length=40, width=40, height=10, name="A")
    x("create_sketch", plane="XY", name="Ag")
    for i in range(4):
        for j in range(4):
            x("draw_circle", radius=2, center_x=-15 + 10 * i, center_y=-15 + 10 * j, sketch="Ag")
    x("extrude", sketch="Ag", profile="all", distance=10, operation="cut", target="A")
    cid, cuerpo = next(iter(s.doc.estado_final.cuerpos.items()))
    aristas = [a for a in refs.subformas(cuerpo.forma, "arista") if refs.firma_arista(a)["geom"] == "circulo"]
    referencias = [refs.referencia(cid, a, cuerpo.forma) for a in aristas]
    x("create_cylinder", radius=3, height=20, x=0, y=0, z=-5, operation="cut", target="A")     # un paso más, después
    return cuerpo.forma, aristas, referencias, next(iter(s.doc.estado_final.cuerpos.values())).forma


def test_una_arista_intacta_no_se_compara_con_todas(monkeypatch):
    forma, aristas, referencias, _ = _pieza_modificada()
    medidas = []
    real = refs._distancia
    monkeypatch.setattr(refs, "_distancia", lambda *a: medidas.append(1) or real(*a))
    assert all(refs.resolver(forma, r).IsSame(a) for r, a in zip(referencias, aristas, strict=True))
    assert len(medidas) <= 2 * len(aristas)     # antes: una por cada arista de la pieza, por cada referencia


@pytest.mark.parametrize("roto", [False, True])
def test_el_atajo_da_lo_mismo_que_el_camino_normal(monkeypatch, roto):
    forma, _, referencias, despues = _pieza_modificada()
    corridas = [dict(r, firma=dict(r["firma"], medio=[c + 0.3 for c in r["firma"]["medio"]])) for r in referencias]

    def resolver():
        salida = []
        for f in (forma, despues):      # en `despues` la pieza ya cambió: el atajo no vale
            todas = refs.subformas(f, "arista")
            halladas = [refs.resolver(f, r) for r in referencias + corridas]
            salida += [None if h is None else next(k for k, a in enumerate(todas) if a.IsSame(h)) for h in halladas]
        return salida

    if roto:    # si el atajo falla, cae solo al camino normal
        monkeypatch.setattr(refs, "_identica", lambda *a: None)
    con = resolver()
    monkeypatch.setattr(refs, "_identica", lambda *a: None)
    assert con == resolver()
