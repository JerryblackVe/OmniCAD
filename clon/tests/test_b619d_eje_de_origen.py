"""B-619d: en el Perfil giratorio con «Arista recta» como eje, un clic en un eje del origen o de construcción también vale
como eje del giro (Fusion: «select an axis»); antes solo valían aristas y un barril (sin aristas rectas) dejaba Aceptar gris."""
import os
from types import SimpleNamespace

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from omnicad.nucleo import geometria as geo  # noqa: E402
from omnicad.restricciones import Boceto  # noqa: E402
from omnicad.timeline.parametros import TablaParametros  # noqa: E402
from omnicad.ui import editor_boceto  # noqa: E402


@pytest.fixture
def lienzo():
    app = QApplication.instance() or QApplication([])
    lz = editor_boceto.Lienzo(Boceto(), TablaParametros().evaluar, plano=geo.Plano("XZ"))
    lz.resize(800, 600)
    lz.show()
    yield lz
    lz.close()
    lz.deleteLater()
    app.processEvents()


class _Visor:
    """Visor falso: da la entidad que corresponde al primer tipo admitido por el filtro del clic."""

    def __init__(self, *entidades):
        self.entidades = entidades

    def mapFromGlobal(self, p):
        return p

    def elegir_entidad(self, p, tipos):
        return next((e for e in self.entidades if e["tipo"] in tipos), None)


def test_clic_en_el_eje_del_origen_elige_el_eje_del_giro(lienzo):
    lz = lienzo
    mensajes = []
    lz.mensaje.connect(mensajes.append)
    lz.set_herramienta("perfil_giratorio")
    lz.opciones["eje_giro"] = "arista"
    barril = {"tipo": "cuerpo", "forma": geo.cilindro(10, 20), "ref": {"tipo": "cuerpo", "id": "Cuerpo1"}}
    lz.visor = _Visor({"tipo": "eje", "ref": {"tipo": "eje", "id": "Z"}}, barril)
    assert "eje" in lz._filtros_proyeccion()
    lz._clic_proyectar(QPointF(100, 100))
    assert lz._eje_giro is not None and lz._eje_giro[1] == {"tipo": "eje", "id": "Z"}, mensajes
    assert lz._falta_eje_giro() is False
    lz._clic_proyectar(QPointF(100, 100))          # ahora el eje ya está: el clic sigue a lo que se gira
    assert "eje" not in lz._filtros_proyeccion() and len(lz._elegidos_proy) == 1
    assert lz.estado_proyeccion()["valido"]
    lz.visor = None


def test_un_eje_que_no_existe_avisa_y_no_elige_nada(lienzo):
    lz = lienzo
    mensajes = []
    lz.mensaje.connect(mensajes.append)
    lz.set_herramienta("perfil_giratorio")
    lz.opciones["eje_giro"] = "arista"
    lz.estado_referencias = lambda: SimpleNamespace(ejes={})
    lz.visor = _Visor({"tipo": "eje", "ref": {"tipo": "eje", "id": "no_existe"}})
    lz._clic_proyectar(QPointF(100, 100))
    lz.visor = None
    assert lz._eje_giro is None and mensajes


def test_b1362_clic_en_el_eje_z_del_origen_en_la_ventana_real_elige_el_eje(tmp_path):
    """Con la ventana real y el visor real (que da el hit del eje SIN «forma»), el clic en el eje Z del origen elige el eje y no tira
    excepción (antes: KeyError 'forma' en `_usar_entidad`)."""
    from PySide6.QtCore import QPoint, QSettings
    from PySide6.QtTest import QTest

    from omnicad import api
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    QApplication.instance() or QApplication([])
    v = VentanaPrincipal(prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    try:
        v.resize(1200, 800)
        v.show()
        v.nuevo()
        api.llamar(api.Sesion(v.doc), "create_sphere", {"radius": 10})
        QTest.qWait(200)
        v.crear_boceto()
        v._plano_por_nombre("XZ")
        QTest.qWait(100)
        v.visor.config.origen["z"] = True                       # Origen visible, como en el reporte
        lz = v.modo_boceto.lienzo
        lz.set_herramienta("perfil_giratorio")
        lz.opciones["eje_giro"] = "arista"
        v.visor.encuadrar()
        px = v.visor.proyectar(np.array([0.0, 0.0, v.visor._tam_planos() * 1.2]))
        pos = lz.mapFromGlobal(v.visor.mapToGlobal(QPoint(int(px.x()), int(px.y()))))
        mensajes = []
        lz.mensaje.connect(mensajes.append)
        lz._clic_proyectar(QPointF(pos))
        assert lz._eje_giro is not None and lz._eje_giro[1] == {"tipo": "eje", "id": "Z"}, mensajes
        v.modo_boceto.cancelar()
    finally:
        for p in v._pestanas:
            p.doc.modificado = False
        v.close()
