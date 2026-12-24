"""B-2243: con espesor exterior, un agujero de radio menor que la pared no se tapaba (el kernel lo daba vuelta: r2 con
exterior 3 dejaba un agujero r1) y decía ok. Se tapa, como en Fusion (volúmenes medidos el 24/12). Lo guardado abre
igual y avisa."""
from math import pi

import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_modificar as sm

AVISO = "Agujero sin tapar: editá el paso."


def _ok(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], r


def _forma(s):
    return next(iter(s.doc.estado_final.cuerpos.values())).forma


def _agujereada(radio, hondo=20, xs=(20,)):
    """Caja 40 × 30 × 20 con agujeros que entran `hondo` desde arriba (20 = pasantes): un cuerpo ya cortado."""
    s = api.Sesion()
    _ok(s, "create_box", length=40, width=30, height=20, anchor="corner")
    for x in xs:
        _ok(s, "create_cylinder", radius=radio, height=hondo + 5 if hondo < 20 else 40, x=x, y=15,
            z=20 - hondo if hondo < 20 else -10, operation="cut")
    return s


def _vaciar(s, espesor, caras=(), direccion="outside"):
    _ok(s, "shell", body="Cuerpo1", faces=list(caras), thickness=espesor, direction=direccion)
    forma = _forma(s)
    assert geo.es_valida(forma) and len(geo.solidos(forma)) == 1
    return geo.volumen_exacto(forma)


@pytest.mark.parametrize("radio,espesor,volumen", [
    (2, 3, 19307.33), (1.5, 2, 12045.37), (3, 5, 36565.49), (2, 2, 12155.33), (3, 3, 43056 - (24000 - pi * 9 * 20)),
    (4, 3, 19979.63)])     # el último es el control: ahí queda un agujero r1
def test_b2243_cerrada_como_fusion(radio, espesor, volumen):
    assert _vaciar(_agujereada(radio), espesor) == pytest.approx(volumen, rel=1e-5)


@pytest.mark.parametrize("cara,volumen", [
    ("<Z", 46 * 36 * 23 - (24000 - pi * 4 * 20)),      # la boca en la cara del agujero: tapón a ras
    (">X", 43 * 36 * 26 - (24000 - pi * 4 * 20))])
def test_b2243_abierta(cara, volumen):
    assert _vaciar(_agujereada(2), 3, [cara]) == pytest.approx(volumen, rel=1e-5)


def test_b2243_agujero_ciego_y_dos_agujeros():
    assert _vaciar(_agujereada(2, hondo=8), 3) == pytest.approx(43056 - (24000 - pi * 4 * 8), rel=1e-5)
    assert _vaciar(_agujereada(2, xs=(10, 30)), 3) == pytest.approx(43056 - (24000 - 2 * pi * 4 * 20), rel=1e-5)


def test_b2243_escariado():
    """El agujero fino de adentro del escariado se tapa; el ancho queda (r5 - 3 = 2)."""
    s = _agujereada(1.5)
    _ok(s, "create_cylinder", radius=5, height=10, x=20, y=15, z=14, operation="cut")
    hueco = pi * 25 * 6 + pi * 1.5 ** 2 * 14
    # afuera queda el escariado r2 desde el fondo corrido (z = 17) hasta arriba (z = 23)
    assert _vaciar(s, 3) == pytest.approx(43056 - pi * 4 * 6 - (24000 - hueco), rel=1e-5)


def test_b2243_empalme_concavo():
    """El rincón empalmado con radio menor que la pared queda vivo por fuera, como el de una L sin empalme."""
    s = api.Sesion()
    _ok(s, "create_box", length=40, width=30, height=20, anchor="corner")
    _ok(s, "create_box", length=25, width=40, height=15, anchor="corner", x=20, y=-5, z=10, operation="cut")
    rincon = next(a for a in sm._aristas(_forma(s))
                  if all(esquina[0::2] == pytest.approx((20, 10), abs=1e-4) for esquina in geo.caja_envolvente(a)))
    forma = sm.empalme(_forma(s), [{"aristas": [rincon], "tipo": "constante", "radio": 2}])
    afuera = sm.vaciado(forma, [], espesor_interior=0, espesor_exterior=3, direccion="exterior")
    assert geo.es_valida(afuera)
    assert geo.volumen_exacto(afuera) == pytest.approx(996 * 36 - (18000 + (4 - pi) * 30), rel=1e-5)


def test_b2243_redondeado_no_deja_agujero():
    s = _agujereada(2)
    _ok(s, "shell", body="Cuerpo1", faces=[], thickness=3, direction="outside", corners="rounded")
    forma = _forma(s)
    assert geo.es_valida(forma) and len(geo.solidos(forma)) == 1
    afuera = 24000 + 2 * (1200 + 800 + 600) * 3 + pi * 9 * (40 + 30 + 20) + 4 / 3 * pi * 27
    assert geo.volumen_exacto(forma) == pytest.approx(afuera - (24000 - pi * 4 * 20), rel=1e-5)


def test_b2243_hacia_ambos_lados():
    """«Ambos» es la pared de adentro (la de siempre) más la de afuera, con el agujero tapado."""
    volumen = {d: _vaciar(_agujereada(2), 2, direccion=d) for d in ("inside", "outside", "both")}
    assert volumen["outside"] == pytest.approx(12155.33, rel=1e-5)
    assert volumen["both"] == pytest.approx(volumen["inside"] + volumen["outside"], rel=1e-5)


@pytest.mark.parametrize("version", [1, 2])
@pytest.mark.parametrize("caras,volumen", [([], 19225.65), (["<Z"], 14267.07)])
def test_b2243_lo_guardado_queda_igual_y_avisa(version, caras, volumen):
    s = _agujereada(2)
    _ok(s, "shell", body="Cuerpo1", faces=caras, thickness=3, direction="outside")
    s.doc.operaciones[-1].p["version_vaciado"] = version
    _ok(s, "recompute_all")
    assert geo.volumen_exacto(_forma(s)) == pytest.approx(volumen, rel=1e-5)
    assert AVISO in s.doc.resultados[-1].mensaje


def test_b2243_nunca_ok_sin_tapar(monkeypatch):
    """Si el otro camino se rompe, un paso nuevo da error (sin mostrar el de ese camino), no una pieza mal hecha."""
    def romper(*_a, **_k):
        raise RuntimeError("respaldo roto")
    monkeypatch.setattr(sm, "_suprimir", romper)
    s = _agujereada(2)
    antes = geo.volumen_exacto(_forma(s))
    r = api.llamar(s, "shell", {"body": "Cuerpo1", "faces": [], "thickness": 3, "direction": "outside"})
    assert not r["ok"] and "no se tapa" in r["mensaje"] and "respaldo roto" not in r["mensaje"], r
    assert geo.volumen_exacto(_forma(s)) == pytest.approx(antes, rel=1e-9)


def test_b2243_si_el_respaldo_falla_y_el_de_siempre_sirve_no_hay_error(monkeypatch):
    """Un agujero más ancho que la pared no pasa por el camino nuevo."""
    def romper(*_a, **_k):
        raise RuntimeError("respaldo roto")
    monkeypatch.setattr(sm, "_suprimir", romper)
    assert _vaciar(_agujereada(4), 3) == pytest.approx(19979.63, rel=1e-5)
