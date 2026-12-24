# -*- coding: utf-8 -*-
"""B-2161: la tarjeta de Extruir con un perfil de un boceto puesto sobre una cara curva (video de Gerardo 24/12 07:49). Abre
en «Unir», hacia adentro pasa a «Cortar», tiene previa, lo que no vale va en gris y la flecha sale del centro del perfil."""
import math
import os

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QPointF, QSettings, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from omnicad import api  # noqa: E402
from omnicad.nucleo import geometria as geo  # noqa: E402
from omnicad.timeline.operaciones import OpExtrusion  # noqa: E402
from omnicad.ui.comando import hit_desde_ref  # noqa: E402
from omnicad.ui.comandos import CATALOGO  # noqa: E402

CILINDRO = math.pi * 100 * 60
PARED = 200.0          # el rectángulo de 20 × 10 sobre R10
RELIEVE, GRABADO = PARED * (1 + 1 / 20), PARED * (1 - 1 / 20)     # 1 mm hacia afuera y hacia adentro


@pytest.fixture
def ventana(tmp_path):
    QApplication.instance() or QApplication([])
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    v = VentanaPrincipal(prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1200, 800)
    v.show()
    v.nuevo()
    s = api.Sesion(v.doc)
    api.llamar(s, "create_cylinder", {"height": 60, "radius": 10})
    cara = api.llamar(s, "find_faces", {"selector": "%CYLINDER"})["result"]["faces"][0]["id"]
    sk = api.llamar(s, "create_sketch", {"plane": cara, "face_point": [0, -10, 30]})["result"]["sketch"]["id"]
    r = api.llamar(s, "draw_rectangle", {"sketch": sk, "center_x": 0, "center_y": 0, "width": 20, "height": 10})
    assert r["ok"], r
    QTest.qWait(300)
    v.boceto_curvo = sk
    yield v
    if v.panel is not None:
        v.panel.cancelar()
    for p in v._pestanas:
        p.doc.modificado = False
    v.close()
    v.deleteLater()
    QTest.qWait(10)


def _perfil(v):
    br = v.doc.estado_final.bocetos[v.boceto_curvo]
    return hit_desde_ref({"tipo": "perfil", "boceto": v.boceto_curvo, **OpExtrusion.referencia_perfil(br.perfiles[0])},
                         v.doc.estado_final)


def _abrir(v):
    """Como en el video: el perfil ya elegido y la tecla E."""
    v._seleccionar([_perfil(v)])
    v.ejecutar_comando(CATALOGO["extruir"]())
    QTest.qWait(200)
    return v.panel


def _raton(visor, tipo, pos, boton, botones):
    q = QPointF(float(pos[0]), float(pos[1]))
    QApplication.sendEvent(visor, QMouseEvent(tipo, q, visor.mapToGlobal(q), boton, botones, Qt.NoModifier))


def _arrastrar(visor, desde, hasta, pasos=6):
    _raton(visor, QEvent.MouseButtonPress, desde, Qt.LeftButton, Qt.LeftButton)
    for k in range(1, pasos + 1):
        _raton(visor, QEvent.MouseMove, desde + (hasta - desde) * k / pasos, Qt.NoButton, Qt.LeftButton)
    _raton(visor, QEvent.MouseButtonRelease, hasta, Qt.LeftButton, Qt.NoButton)


def _volumen(estado):
    return sum(geo.volumen(c.forma) for c in estado.cuerpos.values())


def _previa(panel, **valores):
    """Teclea los valores y devuelve el volumen de la vista previa."""
    estados = []
    panel.previa.connect(estados.append)
    for clave, valor in valores.items():
        panel.set_valor(clave, valor)
    panel._calcular_previa()
    assert panel._previa_ok, panel.mensaje.text()
    assert panel.boton_ok.isEnabled(), panel.mensaje.text()
    panel.previa.disconnect(estados.append)
    return _volumen(estados[-1])


def _habilitadas(panel, clave):
    w = panel.widgets[clave]
    if hasattr(w, "boton"):
        return [w.itemData(i) for i in range(w.count()) if w.boton(w.itemData(i)).isEnabled()]
    return [w.itemData(i) for i in range(w.count()) if w.model().item(i).isEnabled()]


def test_abre_en_unir_hacia_adentro_corta_y_la_previa_se_ve(ventana):
    panel = _abrir(ventana)
    assert panel.valores["operacion"] == "unir"
    assert "Sobre una cara curva" not in panel.mensaje.text()
    assert _previa(panel, distancia="1 mm") == pytest.approx(CILINDRO + RELIEVE, abs=0.05)
    assert panel.valores["operacion"] == "unir"
    assert _previa(panel, distancia="-1 mm") == pytest.approx(CILINDRO - GRABADO, abs=0.05)
    assert panel.valores["operacion"] == "cortar"
    assert _previa(panel, distancia="1 mm") == pytest.approx(CILINDRO + RELIEVE, abs=0.05)
    assert panel.valores["operacion"] == "unir"


def test_cortar_elegido_a_mano_entra_con_la_distancia_positiva(ventana):
    panel = _abrir(ventana)
    panel.widgets["operacion"].setCurrentIndex(panel.widgets["operacion"].findData("cortar"))
    panel.widgets["operacion"].activated.emit(panel.widgets["operacion"].currentIndex())      # el clic de la persona
    assert _previa(panel, distancia="1 mm") == pytest.approx(CILINDRO - GRABADO, abs=0.05)
    assert panel.valores["operacion"] == "cortar"
    flecha = panel.manipuladores.manips[0]
    assert np.allclose(flecha.direccion, [0, 1, 0], atol=1e-6)     # apunta hacia adentro, por donde corta


def test_lo_que_no_vale_sobre_una_cara_curva_va_en_gris(ventana):
    panel = _abrir(ventana)
    assert _habilitadas(panel, "operacion") == ["unir", "cortar"]
    assert _habilitadas(panel, "tipo") == ["solida"]
    for clave in ("inicio", "direccion", "extension", "conicidad", "invertir"):
        assert not panel.widgets[clave].isEnabled(), clave
        assert panel.widgets[clave].toolTip() == "No disponible: sobre una cara curva.", clave
    panel.set_valor("perfiles", [])        # sin el perfil curvo vuelve todo
    assert len(_habilitadas(panel, "operacion")) == 5 and len(_habilitadas(panel, "tipo")) == 2
    assert panel.widgets["direccion"].isEnabled() and panel.widgets["conicidad"].isEnabled()


def test_la_flecha_sale_del_centro_del_perfil_sobre_la_cara(ventana):
    panel = _abrir(ventana)
    flechas = panel.manipuladores.manips
    assert [m.ident for m in flechas] == ["flecha:distancia"]
    assert np.allclose(flechas[0].origen, [0, -10, 30], atol=0.05)          # sobre el cilindro, no en la hoja plana
    assert np.allclose(flechas[0].direccion, [0, -1, 0], atol=1e-6)         # hacia afuera de la cara


def test_arrastrar_la_flecha_hacia_afuera_une_y_hacia_adentro_corta(ventana):
    """Los pasos del video, con eventos de mouse sobre el visor."""
    v = ventana
    panel = _abrir(v)

    def arrastrar(milimetros):
        gestor = panel.manipuladores
        a, b = gestor.manips[0].puntos(gestor)
        s, _ = gestor.pantalla([a, b, gestor.manips[0].origen, gestor.manips[0].origen + gestor.manips[0].direccion])
        desde, un_mm = (s[0] + s[1]) / 2, s[3] - s[2]
        _arrastrar(v.visor, desde, desde + un_mm * milimetros)
        panel._calcular_previa()
        assert panel._previa_ok, panel.mensaje.text()
        return float(panel.ctx.evaluar(panel.valores["distancia"]))

    v.visor.vista("arriba")                       # la flecha sale por −Y: de arriba se ve entera
    QTest.qWait(300)
    assert arrastrar(3) > 1 and panel.valores["operacion"] == "unir"
    assert arrastrar(-6) < -1 and panel.valores["operacion"] == "cortar"


def test_en_un_agujero_la_flecha_apunta_hacia_el_eje_y_unir_agrega(ventana):
    v = ventana
    v.nuevo()
    s = api.Sesion(v.doc)
    api.llamar(s, "create_cylinder", {"height": 60, "radius": 20})
    r = api.llamar(s, "create_cylinder", {"height": 60, "radius": 10, "operation": "cut"})
    assert r["ok"], r
    cara = next(c["id"] for c in api.llamar(s, "find_faces", {"selector": "%CYLINDER"})["result"]["faces"]
                if c["area"] < 5000)
    sk = api.llamar(s, "create_sketch", {"plane": cara, "face_point": [0, -10, 30]})["result"]["sketch"]["id"]
    assert api.llamar(s, "draw_rectangle", {"sketch": sk, "center_x": 0, "center_y": 0, "width": 8, "height": 10})["ok"]
    QTest.qWait(300)
    v.boceto_curvo = sk
    antes = _volumen(v.doc.estado_final)
    panel = _abrir(v)
    flecha = panel.manipuladores.manips[0]
    assert np.allclose(flecha.origen, [0, -10, 30], atol=0.05) and np.allclose(flecha.direccion, [0, 1, 0], atol=1e-6)
    assert _previa(panel, distancia="1 mm") == pytest.approx(antes + 80 * (1 - 1 / 20), abs=0.05)
    assert panel.valores["operacion"] == "unir"
    assert _previa(panel, distancia="-1 mm") == pytest.approx(antes - 80 * (1 + 1 / 20), abs=0.05)
    assert panel.valores["operacion"] == "cortar"


def test_reabrir_un_cortar_guardado_con_distancia_positiva_apunta_hacia_adentro(ventana):
    v = ventana
    s = api.Sesion(v.doc)
    r = api.llamar(s, "extrude", {"sketch": v.boceto_curvo, "distance": "1 mm", "operation": "cut"})
    assert r["ok"], r
    QTest.qWait(300)
    v.editar_operacion(v.doc.operaciones[-1].id)
    QTest.qWait(200)
    panel = v.panel
    assert panel.valores["operacion"] == "cortar"
    assert np.allclose(panel.manipuladores.manips[0].direccion, [0, 1, 0], atol=1e-6)
    assert _previa(panel, distancia="1 mm") == pytest.approx(CILINDRO - GRABADO, abs=0.05)


def test_aceptar_deja_el_paso_con_el_volumen(ventana):
    v = ventana
    panel = _abrir(v)
    _previa(panel, distancia="1 mm")
    panel.aceptar()
    QTest.qWait(800)
    op = v.doc.operaciones[-1]
    assert op.TIPO == "extrusion" and op.p["operacion"] == "unir"
    assert _volumen(v.doc.estado_final) == pytest.approx(CILINDRO + RELIEVE, abs=0.05)
    v.editar_operacion(op.id)          # reabrirlo: sin error y con la misma previa
    QTest.qWait(200)
    assert v.panel.valores["operacion"] == "unir"
    assert _previa(v.panel, distancia="2 mm") > CILINDRO + RELIEVE
