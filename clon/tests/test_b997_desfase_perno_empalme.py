# -*- coding: utf-8 -*-
"""B-997: Cara de desfase SIN Cadena tangente sobre la pared de un perno con empalme en la base. El kernel iguala el
desfase de las caras tangentes, así que con la pared y su empalme bajaba también la tapa de la placa (−1 mm: Δv −1805).
Ahora la placa queda quieta: se quita el empalme, se desfasa la pared y se vuelve a empalmar con el mismo radio (como el
traslado de B-434, el empalme conserva su radio). B-1009: lo mismo CON Cadena tangente, que sumaba la tapa de la placa por
el empalme y bajaba solo la placa (−1600)."""
import math

import pytest

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_modificar as sm


def _perno(radio):
    """Placa 40 × 40 × 5 con un perno de radio `radio` y 10 de alto, y empalme r2 en su base."""
    pieza = geo.booleano(geo.caja(40, 40, 5, (0, 0, 0)), geo.cilindro(radio, 10, base=(20, 20, 5)), "unir")
    base = [e for e in sm._aristas(pieza)
            if (lambda b: abs(b[0][2] - 5) < 1e-6 and abs(b[1][2] - 5) < 1e-6 and b[0][0] > 10 and b[1][0] < 30)(
                geo.caja_envolvente(e))]
    return sm.empalme(pieza, [{"aristas": base, "tipo": "constante", "radio": 2}])


def _tapa_de_la_placa(forma):
    return [c for c in geo.caras(forma) if (p := sm._plano_de_cara(c)) is not None and abs(p.normal[2]) > 0.99
            and geo.caja_envolvente(c)[1][0] - geo.caja_envolvente(c)[0][0] > 39 and geo.centro_masa(c, True)[2] > 1]


@pytest.mark.parametrize("tangente", [False, True])
@pytest.mark.parametrize("d", [-1.0, 1.0])
def test_b997_la_placa_queda_quieta_y_el_empalme_conserva_su_radio(d, tangente):
    forma = _perno(5)
    pared = [c for c in geo.caras(forma) if sm._plano_de_cara(c) is None and geo.centro_masa(c, True)[2] > 9]
    assert len(pared) == 1
    r = sm.desfasar_caras(forma, pared, d, tangente=tangente)
    assert geo.es_valida(r) and len(geo.solidos(r)) == 1
    tapa = _tapa_de_la_placa(r)
    assert len(tapa) == 1 and geo.centro_masa(tapa[0], True)[2] == pytest.approx(5, abs=1e-6)   # antes bajaba a 4
    # el mismo cuerpo que modelar el perno con el radio nuevo y el mismo empalme r2
    esperado = _perno(5 + d)
    assert geo.volumen_exacto(r) == pytest.approx(geo.volumen_exacto(esperado), rel=1e-6)
    cambio = geo.volumen_exacto(r) - geo.volumen_exacto(forma)
    assert abs(cambio) == pytest.approx(math.pi * abs((5 + d) ** 2 - 25) * 10, rel=0.1)   # solo el perno: ~283–346
    toros = [c for c in geo.caras(r) if sm.BRepAdaptor_Surface(c).GetType() == sm.GeomAbs_Torus]
    assert toros and all(sm.BRepAdaptor_Surface(c).Torus().MinorRadius() == pytest.approx(2) for c in toros)


def _ranura(radio, empalme=False):
    """Placa 60 × 40 × 5 con una ranura redondeada de 20 + 2·`radio` × 2·`radio` y 10 de alto; con `empalme`, r2 en
    toda su base."""
    ranura = geo.booleano(geo.caja(20, 2 * radio, 10, (20, 20 - radio, 5)), geo.cilindro(radio, 10, base=(20, 20, 5)),
                          "unir")
    ranura = geo.booleano(ranura, geo.cilindro(radio, 10, base=(40, 20, 5)), "unir")
    pieza = geo.booleano(geo.caja(60, 40, 5, (0, 0, 0)), ranura, "unir")
    if not empalme:
        return pieza
    base = [e for e in sm._aristas(pieza)
            if (lambda b: abs(b[0][2] - 5) < 1e-6 and abs(b[1][2] - 5) < 1e-6 and b[0][0] > 5 and b[1][0] < 55
                and b[0][1] > 5 and b[1][1] < 35)(geo.caja_envolvente(e))]
    return sm.empalme(pieza, [{"aristas": base, "tipo": "constante", "radio": 2}])


def _media_cana(forma):
    return min((c for c in geo.caras(forma) if sm._plano_de_cara(c) is None and geo.centro_masa(c, True)[2] > 9),
               key=lambda c: geo.centro_masa(c, True)[0])


@pytest.mark.parametrize("tangente", [False, True])
def test_b1009_la_otra_media_cana_de_una_ranura_no_es_un_empalme(tangente):
    """Una media caña de una ranura redondeada en relieve: la otra es tangente solo a planas, no se quita como empalme
    (con el arreglo de B-997 sin la cadena daba «El empalme de la base no se rehace»); se desfasa la ranura entera."""
    forma = _ranura(5)
    cana = _media_cana(forma)
    r = sm.desfasar_caras(forma, [cana], -1.0, tangente=tangente)
    assert geo.es_valida(r)
    # la ranura de 30 × 10 pasa a 28 × 8 (radio 4): 10 × (20 × 8 + π·16 − 20 × 10 − π·25)
    assert geo.volumen_exacto(r) - geo.volumen_exacto(forma) == pytest.approx(10 * (-40 - 9 * math.pi), rel=1e-6)


@pytest.mark.parametrize("tangente", [False, True])
@pytest.mark.parametrize("d", [-1.0, 1.0])
def test_b1010_ranura_con_empalme_en_la_base(d, tangente):
    """B-1010: con empalme en la base, la otra media caña (tangente al toro de abajo) se tomaba por empalme y salía
    «El empalme de la base no se rehace» (en main bajaba la placa: −2802). Las caras planas de la ranura se mueven con
    sus medias cañas y solo la placa, perpendicular a su eje, queda: el mismo cuerpo que la ranura de radio 5 + d."""
    forma = _ranura(5, empalme=True)
    r = sm.desfasar_caras(forma, [_media_cana(forma)], d, tangente=tangente)
    assert geo.es_valida(r) and len(geo.solidos(r)) == 1
    tapa = _tapa_de_la_placa(r)
    assert len(tapa) == 1 and geo.centro_masa(tapa[0], True)[2] == pytest.approx(5, abs=1e-6)
    assert geo.volumen_exacto(r) == pytest.approx(geo.volumen_exacto(_ranura(5 + d, empalme=True)), rel=1e-6)
