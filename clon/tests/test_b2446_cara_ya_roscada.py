"""B-2446: roscar el fondo de una rosca ya hecha armaba otra encima (y con %CYLINDER de un roscado, más de 120 s)."""
import time

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_crear_roscas as ros


def _roscado(**kw):
    s = api.Sesion()
    assert api.llamar(s, "create_cylinder", {"radius": 10, "height": 40})["ok"]
    assert api.llamar(s, "create_thread", {"faces": "%CYLINDER", "modeled": True, **kw})["ok"]
    return s


def test_roscar_otra_vez_la_rosca_falla_rapido_y_dice_por_que():
    s = _roscado()
    inicio = time.perf_counter()
    r = api.llamar(s, "create_thread", {"faces": "%CYLINDER", "modeled": True})
    assert not r["ok"] and "ya están roscadas" in r["mensaje"], r
    assert time.perf_counter() - inicio < 5 and len(s.doc.operaciones) == 2


def test_el_resto_liso_de_una_rosca_parcial_si_se_rosca():
    s = _roscado(length=15)
    forma = next(iter(s.doc.estado_final.cuerpos.values())).forma
    z = ros.np.array((0.0, 0.0, 1.0))
    sin_rosca = [c for c in ros._caras_cilindricas(forma) if not ros.esta_roscada(c)]
    liso = max(sin_rosca, key=lambda c: ros._tramo_axial(c, 0 * z, z)[1])       # el tramo de z 15 a 40
    assert ros._tramo_axial(liso, 0 * z, z)[0] > 14
    assert geo.es_valida(ros.rosca(forma, liso, clase="auto"))
