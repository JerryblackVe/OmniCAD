"""B-475: la caja de superficie acepta el mismo empalme grande (r40 en las 12 aristas) que la sólida."""
import pytest

from omnicad import api


@pytest.mark.parametrize("herramienta", ["create_box", "create_surface_box"])
def test_empalme_r40_en_todas_las_aristas(herramienta):
    s = api.Sesion()
    assert api.llamar(s, herramienta, {"length": 100, "width": 100, "height": 100})["ok"]
    r = api.llamar(s, "fillet", {"body": "Cuerpo1", "edges": "all", "radius": 40})
    assert r["ok"], r
    # P-733: redondear también los bordes de la cama sí lleva su aviso de impresión; ningún otro
    avisos = r.get("avisos") or []
    assert len(avisos) == 1 and "apoya en la cama" in avisos[0], avisos
