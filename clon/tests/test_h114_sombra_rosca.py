# -*- coding: utf-8 -*-
"""H-114: una rosca cosmética (sin «Modelado») muestra su sombra sobre la cara, sin cambiar la geometría."""
import numpy as np
import pytest
from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.api.herramientas_modificar import _refs
from omnicad.nucleo import geometria as geo
from omnicad.nucleo.solidos_crear_roscas import sombra_rosca
from omnicad.ui.comando import hits
from omnicad.ui.comandos import CATALOGO
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


def _ok(sesion, nombre, datos=None):
    r = api.llamar(sesion, nombre, datos or {})
    assert r["ok"], r
    return r


def _sombra(sesion, cuerpo="eje"):
    """(puntos, fase) de la sombra de ese cuerpo tal como está ahora, o None."""
    estado = sesion.doc.estado_final
    forma = next(c.forma for c in estado.cuerpos.values() if c.nombre == cuerpo)
    return sombra_rosca(forma, tuple(estado.roscas.values()), 0.05, 0.3)


def _esperar(condicion, segundos=30):
    for _ in range(int(segundos * 20)):
        if condicion():
            return True
        QTest.qWait(50)
    return False


def _eje(**rosca):
    s = api.Sesion()
    _ok(s, "create_cylinder", {"radius": 10, "height": 30, "name": "eje"})
    forma = next(iter(s.doc.estado_final.cuerpos.values())).forma
    _ok(s, "create_thread", {"faces": "%CYLINDER", "body": "eje", **rosca})
    return s, forma


def test_cosmetica_tiene_sombra_y_no_toca_la_geometria():
    s, antes = _eje()
    forma = next(iter(s.doc.estado_final.cuerpos.values())).forma
    assert geo.volumen(forma) == pytest.approx(geo.volumen(antes)) and len(geo.caras(forma)) == 3
    puntos, fase = _sombra(s)
    assert np.linalg.norm(puntos[:, :2], axis=1) == pytest.approx(10, abs=1e-5)
    assert puntos[:, 2].min() == pytest.approx(0, abs=1e-5) and puntos[:, 2].max() == pytest.approx(30, abs=1e-5)
    # M20×2,5 a la derecha: la fase menos z/paso solo depende del giro (una vuelta = un paso)
    giro = np.arctan2(puntos[:, 1], puntos[:, 0]) / (2 * np.pi)
    resto = fase - puntos[:, 2] / 2.5 + giro
    assert np.abs(resto - np.round(resto) - (resto[0] - np.round(resto[0]))).max() < 1e-4


def test_modelada_no_tiene_sombra_ni_queda_la_cosmetica():
    s, _ = _eje(modeled=True)
    assert not s.doc.estado_final.roscas
    s, _ = _eje()
    _ok(s, "create_thread", {"faces": "%CYLINDER", "body": "eje", "modeled": True})
    assert not s.doc.estado_final.roscas and _sombra(s) is None


def test_largo_y_desfase_recortan_la_sombra():
    s, _ = _eje(length=12, offset=5)
    z = _sombra(s)[0][:, 2]
    assert (z.min(), z.max()) == (pytest.approx(5), pytest.approx(17))


def test_guardar_abrir_suprimir_deshacer_y_retroceder(tmp_path):
    s, _ = _eje()
    ruta = str(tmp_path / "r.omnicad")
    _ok(s, "save_document", {"path": ruta})
    otra = api.Sesion()
    _ok(otra, "open_document", {"path": ruta})
    assert _sombra(otra) is not None
    paso = otra.doc.operaciones[-1].id
    _ok(otra, "suppress_feature", {"feature": paso})
    assert _sombra(otra) is None
    _ok(otra, "undo")
    assert _sombra(otra) is not None
    _ok(otra, "redo")
    assert _sombra(otra) is None
    _ok(otra, "undo")
    _ok(otra, "set_marker", {"position": 1})
    assert _sombra(otra) is None
    _ok(otra, "set_marker", {"position": 2})
    _ok(otra, "delete_feature", {"feature": paso})
    assert _sombra(otra) is None


def test_sigue_al_cuerpo_movido_copiado_y_no_flota_donde_se_corto():
    s, _ = _eje()
    _ok(s, "move_body", {"body": "eje", "translate": [30, 0, 0], "rotate": [90, 0, 0]})
    puntos = _sombra(s)[0]
    assert (puntos[:, 0].min(), puntos[:, 0].max()) == (pytest.approx(20, abs=0.1), pytest.approx(40, abs=0.1))
    _ok(s, "move_body", {"body": "eje", "translate": [0, 0, 50], "copy": True})
    assert len(s.doc.estado_final.roscas) == 2
    assert all(_sombra(s, c.nombre) for c in s.doc.estado_final.cuerpos.values())
    s, _ = _eje()
    _ok(s, "create_box", {"length": 40, "width": 40, "height": 10, "z": 20, "operation": "cut"})
    assert _sombra(s)[0][:, 2].max() == pytest.approx(20)


def test_agujero_cosmetico():
    s = api.Sesion()
    _ok(s, "create_box", {"length": 40, "width": 40, "height": 20, "name": "eje"})
    _ok(s, "create_hole", {"face": "%PLANE and >Z", "points": [[0, 0, 20]], "hole_tap": "cosmetic", "thread": "M16",
                           "through_all": True})
    puntos = _sombra(s)[0]
    radio = np.linalg.norm(puntos[:, :2], axis=1)
    assert radio.min() == pytest.approx(radio.max()) and 6 < radio.max() < 8
    assert puntos[:, 2].min() == pytest.approx(0, abs=1e-5) and puntos[:, 2].max() == pytest.approx(20, abs=1e-5)


def test_la_ventana_la_dibuja_en_la_previa_y_despues_de_aceptar(tmp_path):
    app = QApplication.instance() or QApplication([])
    s = api.Sesion()
    _ok(s, "create_cylinder", {"radius": 10, "height": 30, "name": "eje"})
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    try:
        v.show()
        panel = v.ejecutar_comando(CATALOGO["rosca"]())
        panel.set_valor("modelada", False)     # nace tildada: la sombra es de la cosmética
        refs, _ = _refs(s, "%CYLINDER", "cara", "eje")
        panel.set_valor("caras", list(hits(refs, v.doc.estado_final)))
        QTest.qWait(400)
        assert _esperar(lambda: any(d[2] for d in v.visor._sombras_rosca.values()))
        panel.set_valor("modelada", True)
        assert _esperar(lambda: not any(d[2] for d in v.visor._sombras_rosca.values()))
        panel.set_valor("modelada", False)
        QTest.qWait(400)
        panel.aceptar()
        assert _esperar(lambda: v.panel is None and any(d[2] for d in v.visor._sombras_rosca.values()))
        punto = v.visor.proyectar((7.07, -7.07, 15))       # la cara roscada se sigue eligiendo con el mouse
        assert v.visor.elegir_entidad(punto, {"cara"})["ref"]["firma"]["geom"] == "cilindro"
        v.visor.grabFramebuffer()
        if v.visor.isValid():       # sin OpenGL (offscreen, la suite de Windows) el visor no pinta: no hay textura
            assert v.visor._tex_rosca
        v.ocultos.add(next(iter(v.doc.estado_final.cuerpos)))
        v._refrescar_visibilidad()
        assert not v.visor._sombras_rosca
    finally:
        v.doc.modificado = False
        v.close()
        v.deleteLater()
        app.processEvents()
