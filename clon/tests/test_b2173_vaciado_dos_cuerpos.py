"""B-2173: agujero ciego y se quita la cara de su boca: eran 2 piezas sueltas en un cuerpo, sin aviso."""
import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo


def test_b2173_las_piezas_sueltas_son_dos_cuerpos():
    s = api.Sesion()

    def pedir(nombre, **args):
        r = api.llamar(s, nombre, args)
        assert r["ok"], (nombre, r)
        return r["result"]

    pedir("create_box", length=40, width=30, height=20)
    pedir("create_cylinder", radius=5, height=10, z=10, operation="cut")
    arriba = pedir("find_faces", body="Cuerpo1", selector=">Z")["faces"][0]["id"]
    pedir("shell", body="Cuerpo1", faces=[arriba], thickness=2)
    cuerpos = list(s.doc.estado_final.cuerpos.values())
    assert len(cuerpos) == 2 and all(len(geo.solidos(c.forma)) == 1 for c in cuerpos)
    assert sum(geo.volumen_exacto(c.forma) for c in cuerpos) == pytest.approx(8178.5, rel=1e-4)     # Fusion 8.213,86: el plan B redondea el fondo (fila aparte)
