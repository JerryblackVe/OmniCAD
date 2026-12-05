# -*- coding: utf-8 -*-
"""P-9g: los íconos siguen al tema sin reiniciar (`iconos.IconoVivo` + `iconos_tema`), y el navegador dibuja la insignia
de estado de cada fila a 16 px."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSize, Qt  # noqa: E402
from PySide6.QtGui import QIcon  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from omnicad.ui import iconos, iconos_tema, temas  # noqa: E402
from omnicad.ui.navegador import ROL_ESTADO, Navegador  # noqa: E402
from omnicad.ui.panel_timeline import PanelTimeline  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def app_qt():
    app = QApplication.instance() or QApplication([])
    iconos_tema.instalar()
    return app


@pytest.fixture(autouse=True)
def tema_de_fabrica():
    previo = temas.clave_activa()
    yield
    temas.activar(previo)


def _bytes(ico, tam=24):
    return bytes(ico.pixmap(tam, tam).toImage().constBits())


def test_el_icono_se_dibuja_al_tamano_pedido_y_con_pixeles_de_pantalla_densa():
    ico = iconos.icono("extruir")
    assert ico.pixmap(24, 24).size() == QSize(24, 24)
    denso = ico.pixmap(QSize(24, 24), 2.0)
    assert denso.size() == QSize(48, 48) and denso.devicePixelRatio() == 2.0


def test_paint_dibuja_el_icono_centrado_en_el_rectangulo_y_en_pantalla_densa():
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QImage, QPainter
    img = QImage(96, 96, QImage.Format_ARGB32_Premultiplied)
    img.fill(0)
    img.setDevicePixelRatio(2.0)                       # 48×48 unidades lógicas
    p = QPainter(img)
    iconos.icono("extruir").paint(p, QRect(8, 8, 32, 32))
    p.end()
    opacos = [(x, y) for x in range(96) for y in range(96) if img.pixelColor(x, y).alpha() > 40]
    assert len(opacos) > 200
    assert all(16 <= x < 80 and 16 <= y < 80 for x, y in opacos)       # solo dentro del rectángulo (8..40 unidades × 2)


def test_el_modo_deshabilitado_es_otra_imagen():
    ico = iconos.icono("extruir")
    assert ico.pixmap(24, 24, QIcon.Disabled).toImage() != ico.pixmap(24, 24).toImage()


def test_cambiar_de_tema_cambia_los_iconos_sin_recrearlos():
    ico = iconos.icono("tl_reproducir")             # trazo gris oscuro: sobre un tema oscuro pasa al color del texto
    temas.activar("claro_moderno")
    claro = _bytes(ico)
    temas.activar("oscuro_moderno")
    assert _bytes(ico) != claro
    temas.activar("claro_moderno")
    assert _bytes(ico) == claro


def test_el_timeline_reconstruye_sus_pasos_apagados_al_cambiar_de_tema():
    from omnicad import api
    s = api.Sesion()
    api.llamar(s, "create_box", {"length": 10, "width": 10, "height": 10})
    s.doc.operaciones[0].suprimida = True
    s.doc.recalcular(0)
    t = PanelTimeline()
    t.actualizar(s.doc)
    antes = t.lista.item(0).icon()
    t.resaltar(s.doc.operaciones[0].id)
    t.repintar_iconos()
    assert t.lista.item(0).icon().cacheKey() != antes.cacheKey()       # se armó de nuevo
    assert t.lista.currentItem().data(Qt.UserRole) == s.doc.operaciones[0].id      # y sigue en el mismo paso
    assert t.lista.count() == 2                                         # el paso y el marcador


def test_el_navegador_guarda_el_estado_de_cada_fila():
    nav = Navegador()
    vis = {k: True for k in ("todo", "origen", "planos", "cuerpos", "bocetos", "calcomanias")}
    nav.estados = {"op2.c1": "aviso"}
    nav.actualizar("Doc", [("op2.c1", "Cuerpo1", "solido", "Cuerpo sólido"),
                            ("op3.c1", "Cuerpo2", "solido", "Cuerpo sólido")], [], set(), vis)
    assert nav.item("op2.c1").data(0, ROL_ESTADO) == "aviso" and nav.item("op3.c1").data(0, ROL_ESTADO) is None


def _contraste_con_el_fondo(ico, modo, fondo):
    """Contraste WCAG (percentil 95 de los píxeles dibujados) del ícono a 32 px pintado sobre `fondo`."""
    import numpy as np
    from PySide6.QtGui import QImage
    img = ico.pixmap(32, 32, modo).toImage().convertToFormat(QImage.Format_ARGB32)
    px = np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.width(), 4).astype(float)
    alfa, f = px[..., 3:4] / 255, np.array(temas.rgb_f(fondo)) * 255
    c = (px[..., 2::-1] * alfa + f * (1 - alfa)) / 255
    lum = np.where(c <= 0.03928, c / 12.92, ((c + 0.055) / 1.055) ** 2.4) @ np.array([0.2126, 0.7152, 0.0722])
    lf = temas.luminancia(fondo)
    return np.percentile(((np.maximum(lum, lf) + 0.05) / (np.minimum(lum, lf) + 0.05))[px[..., 3] > 0], 95)


@pytest.mark.parametrize("clave", list(temas.INCLUIDOS))
def test_b1006_el_icono_deshabilitado_se_ve_apagado_en_cada_tema(clave):
    """B-1006: en oscuro_moderno el gris de Qt dejaba el deshabilitado casi como el habilitado (contraste 11,6 contra
    15,8); ahora es gris a `temas.OPACIDAD_INACTIVO` y queda apagado en todos los temas."""
    temas.activar(clave)
    fondo = temas.activo()["fondo"]
    for nombre in ("extruir", "boceto", "ojo"):
        ico = iconos.icono(nombre)
        normal, apagado = (_contraste_con_el_fondo(ico, m, fondo) for m in (QIcon.Normal, QIcon.Disabled))
        assert apagado <= 3.0 and apagado <= normal / 2, (nombre, normal, apagado)

@pytest.mark.parametrize("tema", ["claro_moderno", "oscuro_moderno"])
def test_p266_iconos_cuerpo_distintos_a_16_px(tema):
    temas.activar(tema)
    nombres = ("cuerpo", "cuerpo_superficie", "cuerpo_malla")
    imagenes = [iconos.icono(n).pixmap(16, 16).toImage() for n in nombres]
    assert all(any(img.pixelColor(x, y).alpha() > 80 for x in range(16) for y in range(16)) for img in imagenes)
    assert len({bytes(img.constBits()) for img in imagenes}) == 3
