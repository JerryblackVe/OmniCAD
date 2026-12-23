# -*- coding: utf-8 -*-
"""B-2059: lo que pasa entre procesos y la caché del proyecto van en BREP binario; el texto de antes se sigue leyendo."""
import zipfile

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import intercambio


def test_se_lee_el_binario_y_el_texto_de_antes(tmp_path):
    caja = geo.caja(10, 20, 30)
    for escribir in (intercambio.escribir_brep, intercambio.escribir_brep_binario):
        escribir(caja, tmp_path / "f.brep")
        assert abs(geo.volumen_exacto(intercambio.leer_brep(tmp_path / "f.brep")) - 6000) < 1e-6


def test_la_cache_del_proyecto_se_guarda_binaria(tmp_path):
    s = api.Sesion()
    api.llamar(s, "create_box", dict(length=40, width=30, height=20))
    ruta = tmp_path / "p.omnicad"
    assert api.llamar(s, "save_document", dict(path=str(ruta)))["ok"]
    with zipfile.ZipFile(ruta) as z:
        assert z.read("cache/cuerpos.brep").startswith(b"\nOpen CASCADE Topology")
    otra = api.Sesion()
    assert api.llamar(otra, "open_document", dict(path=str(ruta)))["ok"]
    assert abs(sum(geo.volumen_exacto(c.forma) for c in otra.doc.estado_final.cuerpos.values()) - 24000) < 1e-6
