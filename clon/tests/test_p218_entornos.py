from itertools import combinations

import numpy as np
import pytest
from PySide6.QtCore import QSettings
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.api.protocolo_puente import VARIABLE_CARPETA
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.puente import PuenteAgentes
from omnicad.ui.ventana import VentanaPrincipal


ENTORNOS_NUEVOS = {
    "luz_suave": "Luz suave", "luz_calida": "Luz cálida", "luz_fria": "Luz fría",
    "brillos_marcados": "Brillos marcados", "estudio_neutro": "Estudio neutro",
    "campo": "Campo", "plaza": "Plaza",
}


def llamar(sesion, herramienta, **argumentos):
    respuesta = api.llamar(sesion, herramienta, argumentos)
    assert respuesta["ok"], respuesta
    return respuesta["result"]


@pytest.mark.parametrize("clave", ENTORNOS_NUEVOS)
def test_p218_entorno_guardado_por_api(clave):
    sesion = api.Sesion()
    assert llamar(sesion, "set_visual_style", environment=clave)["environment"] == clave
    assert llamar(sesion, "set_visual_style")["environment"] == clave
    llamar(sesion, "undo")
    assert llamar(sesion, "set_visual_style")["environment"] is None
    assert llamar(sesion, "set_render_scene", environment=clave)["environment"] == clave


def pixeles(visor):
    imagen = visor.grabFramebuffer().convertToFormat(QImage.Format_RGB888)
    filas = np.frombuffer(imagen.constBits(), np.uint8).reshape(imagen.height(), imagen.bytesPerLine())
    return filas[:, :imagen.width() * 3].reshape(imagen.height(), imagen.width(), 3).copy()


def test_p218_menu_cambia_la_luz_no_el_fondo(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    if app.platformName() == "offscreen":
        pytest.skip("El framebuffer de OpenGL necesita una ventana Qt.")
    monkeypatch.setenv(VARIABLE_CARPETA, str(tmp_path))
    prefs = Preferencias(QSettings(str(tmp_path / "ajustes.ini"), QSettings.IniFormat))
    prefs["interfaz/fondo_visor"] = "#334d66"
    ventana = VentanaPrincipal(prefs=prefs)
    ventana.resize(1024, 700)
    try:
        ventana.show()
        app.processEvents()
        sesion = PuenteAgentes(ventana).sesion
        llamar(sesion, "create_box", length=20, width=20, height=20)
        llamar(sesion, "create_sphere", radius=12, x=38, z=12)
        visor = ventana.visor
        visor.vista("iso")
        visor.encuadrar()
        visor.config.estilo_visual = "sombreado"
        visor.config.rejilla = False
        visor.config.efectos = dict.fromkeys(visor.config.efectos, False)
        visor.config.visibilidad = dict.fromkeys(visor.config.visibilidad, False)
        assert visor.isValid()
        visor.config.entorno = "fotomaton"
        base = pixeles(visor)
        fondo = [51, 77, 102]
        mascara = np.any(base != fondo, axis=2)
        assert mascara.sum() > 1000 and (~mascara).sum() > 1000
        luces = {"fotomaton": base[mascara].astype(int)}
        for clave, nombre in ENTORNOS_NUEVOS.items():
            accion = ventana.barra_nav.luces.get(clave)
            if accion is None:                              # las que salieron de la barra se eligen en Preferencias
                prefs["vista/entorno"] = clave
                ventana.aplicar_preferencias()
                visor.config.rejilla = False
                visor.config.efectos = dict.fromkeys(visor.config.efectos, False)
                visor.config.visibilidad = dict.fromkeys(visor.config.visibilidad, False)
            else:
                accion.trigger()
            assert visor.config.entorno == prefs["vista/entorno"] == clave, nombre
            imagen = pixeles(visor)
            assert np.all(imagen[~mascara] == fondo), clave
            luces[clave] = imagen[mascara].astype(int)
        for a, b in combinations(luces, 2):
            assert np.abs(luces[a] - luces[b]).mean() > 2, (a, b)
        for clave, canal in (("luz_calida", 0), ("luz_fria", 2)):
            assert (luces[clave][:, canal] - luces[clave][:, 2 - canal]).mean() > 5
        neutro = luces["estudio_neutro"]
        assert np.abs(neutro[:, 0] - neutro[:, 2]).max() <= 3  # el acero de fábrica ya tiene un leve tono azul
        assert np.std(luces["luz_suave"].mean(axis=1)) < np.std(luces["brillos_marcados"].mean(axis=1))
        for clave in ENTORNOS_NUEVOS:
            llamar(sesion, "set_visual_style", environment=clave)
            assert visor.config.entorno == clave and prefs["vista/entorno"] == "plaza"
    finally:
        ventana.doc.modificado = False
        ventana.close()
        ventana.deleteLater()
        prefs.restablecer()
        QTest.qWait(1)
