# -*- coding: utf-8 -*-
"""B-2344: con cuerpos elegidos, la sección corta solo esos; los demás quedan enteros (antes se veían huecos)."""
import numpy as np
import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.api.herramientas_inspeccion import _camara, _con_analisis, _objetos_render
from omnicad.timeline import analisis_vista as av
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


def _llamar(sesion, nombre, **argumentos):
    r = api.llamar(sesion, nombre, argumentos)
    assert r["ok"], r
    return r["result"]


def _dos_cajas():
    """Dos cajas de 10³ (z de 0 a 10), en x=0 y x=30, con una sección XY a media altura que corta solo la primera."""
    s = api.Sesion()
    a, b = (_llamar(s, "create_box", length=10, width=10, height=10, x=x)["bodies_created"][0]["id"] for x in (0, 30))
    _llamar(s, "section_view", plane="XY", offset=5, bodies=[a], hatch=True)
    return s, a, b


def test_la_imagen_corta_solo_el_elegido():
    s, a, b = _dos_cajas()
    cuerpos = [s.doc.estado_final.cuerpos[c] for c in (a, b)]
    cam, _ = _camara((0.0, -1.0, 0.0), np.array([[-5.0, -5, 0], [35, 5, 10]]), 1.0, 40.0)
    objetos, cortes_de, _nombres = _con_analisis(s, _objetos_render(s, cuerpos, cam, 400), cam, 400, None)
    altos = {o["cuerpo"]: float(o["v"][:, 2].max()) for o in objetos if "cuerpo" in o}
    assert altos == {a: pytest.approx(5), b: pytest.approx(10)}
    assert cortes_de(a) and not cortes_de(b)                    # las aristas de la imagen, igual
    assert _llamar(s, "get_viewport_image", style="shaded_visible_edges")["image"]


def test_la_tapa_de_otra_seccion_no_la_recorta_un_corte_que_no_alcanza_al_cuerpo():
    s, a, b = _dos_cajas()
    _llamar(s, "section_view", plane="YZ", offset=30, hatch=True)      # corta todo lo que está en x > 30
    doc = s.doc
    datos = av.combinar([av.calcular(x["tipo"], x["params"], doc.estado_final, doc.propiedades)
                         for x in doc.analisis.values()])
    assert datos["cortes_de"] == [{a}, None]
    tapas = [np.asarray(c[1], float) for c in datos["capas"] if c[0] == "tris"]
    cara_yz = next(t for t in tapas if np.ptp(t[:, 0]) < 1e-3)         # la de B en x = 30
    assert float(cara_yz[:, 2].max()) == pytest.approx(10)             # la sección de A (z=5) no la recorta


def test_en_la_ventana_el_cuerpo_no_elegido_se_elige_entero(tmp_path):
    app = QApplication.instance() or QApplication([])
    s, a, b = _dos_cajas()
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    try:
        v.visor.vista("frente")
        app.processEvents()
        for cid, x, elegible in ((a, 0, False), (b, 30, True)):         # clic a z=8, arriba del corte
            pos = v.visor.proyectar((x, -5, 8))
            bajo = v.visor.cuerpo_bajo_cursor(pos)
            assert (bajo is not None and bajo[0] == cid) == elegible
            assert (v.visor.elegir(pos, planos=False) is not None) == elegible
            hit = v.visor.elegir_entidad(v.visor.proyectar((x + 5, -5, 10)), {"vertice"})
            assert (hit is not None and hit["punto"][2] > 9) == elegible
    finally:
        v.doc.modificado = False
        v.close()
        v.deleteLater()
        app.processEvents()
