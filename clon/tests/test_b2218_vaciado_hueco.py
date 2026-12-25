"""B-2218: el Vaciado nunca contesta «ok» con un hueco que falta, caiga donde caiga en la pieza."""
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_modificar as sm


def _escalera(peldanos=24):
    """Barra de peldaños de alturas alternadas: más de 40 caras."""
    forma = geo.caja(10 * peldanos, 20, 6)
    for i in range(0, peldanos, 2):
        forma = geo.booleano(forma, geo.caja(10, 20, 4, (10 * i, 0, 6)), "unir")
    return geo.solidos(forma)[0]


def _abajo(forma):
    return [c for c in geo.caras(forma) if geo.centro_masa(c, True)[2] < 1e-6]


def test_un_tramo_macizo_se_ve_en_cualquier_cara():
    forma = _escalera()
    abajo = _abajo(forma)
    bien = sm.vaciado(forma, abajo, espesor_interior=1.0)
    quedan = [c for c in geo.caras(forma) if not sm._contiene(abajo, c)]
    assert len(quedan) > 40 and sm._juzgar(forma, abajo, 1.0, bien, True) == (False, False)
    # el tramo que no miran las primeras 40 caras, vuelto a rellenar: como el «ok» casi macizo de B-2218
    lejanas = [geo.centro_masa(c, True)[0] for c in quedan[40:]]
    ya_vistas = [geo.centro_masa(c, True)[0] for c in quedan[:40]]
    x = max(lejanas, key=lambda v: min(abs(v - w) for w in ya_vistas))
    mal = geo.booleano(bien, geo.booleano(forma, geo.caja(8, 20, 20, (x - 4, 0, 0)), "intersecar"), "unir")
    assert geo.volumen_exacto(mal) > geo.volumen_exacto(bien) + 100
    assert sm._juzgar(forma, abajo, 1.0, mal, True)[0]


def test_en_el_hueco_cerrado_un_bloque_macizo_de_mas_se_acusa():
    forma = _escalera()
    bien = sm.vaciado(forma, [], espesor_interior=1.0)
    assert sm._juzgar(forma, [], 1.0, bien, True) == (False, False)
    bloque = geo.booleano(geo.booleano(forma, bien, "cortar"), geo.caja(40, 20, 20, (100, 0, 0)), "intersecar")
    mal = geo.booleano(bien, bloque, "unir")
    assert geo.volumen_exacto(mal) > geo.volumen_exacto(bien) + 1000
    assert sm._juzgar(forma, [], 1.0, mal, True)[0]
