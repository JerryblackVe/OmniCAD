"""B-930: referencias de Diseño visibles también cuando XY se mira de canto."""
from unittest.mock import Mock

import numpy as np
import pytest
from PySide6.QtWidgets import QApplication

from omnicad.nucleo.geometria import Plano
from omnicad.ui import visor3d as vis


@pytest.fixture
def dibujo(monkeypatch):
    QApplication.instance() or QApplication([])
    visor = vis.Visor3D()
    visor.resize(800, 600)
    gl = Mock(**{nombre: getattr(vis.GL, nombre) for nombre in dir(vis.GL) if nombre.startswith("GL_")})
    gl.glGetString.return_value = b"prueba"
    gl.glGetIntegerv.return_value = 0
    monkeypatch.setattr(vis, "GL", gl)
    visor.initializeGL()
    rejilla = Mock(wraps=visor._rejilla)
    monkeypatch.setattr(visor, "_rejilla", rejilla)
    yield visor, gl, rejilla
    visor.deleteLater()


@pytest.mark.parametrize(("vista", "plano", "ejes"), [
    ("frente", "XZ", (0, 2)), ("atras", "XZ", (0, 2)),
    ("derecha", "YZ", (1, 2)), ("izquierda", "YZ", (1, 2)),
    ("arriba", "XY", (0, 1)), ("abajo", "XY", (0, 1)),
    ("iso", "XY", (0, 1)), ((-65, 6), "XZ", (0, 2)), ((20, -6), "YZ", (1, 2)),
])
def test_rejilla_ejes_y_origen_visibles(dibujo, vista, plano, ejes):
    visor, gl, rejilla = dibujo
    if isinstance(vista, str):
        visor.vista(vista)
    else:
        visor._fijar_direccion(*vista)
    visor.paintGL()

    assert rejilla.call_args.args[0].nombre == plano
    # Primer envío: líneas de la rejilla; los siguientes llevan los colores de los ejes.
    envios = gl.glColorPointer.call_args_list
    assert len(envios) == 3
    assert envios[0].args[-1][:, 3].max() > 0.1
    for llamada, eje in zip(envios[1:], ejes, strict=True):
        colores = llamada.args[-1]
        assert colores[:, 3].max() > 0.5
        assert np.allclose(colores[:, :3], vis.COLOR_EJE[eje])
    assert any(llamada.args == (gl.GL_POINTS,) for llamada in gl.glBegin.call_args_list)
    assert gl.glVertex3f.call_args.args == (0, 0, 0)


def test_boceto_conserva_su_plano_aunque_se_mire_de_canto(dibujo):
    visor, _, rejilla = dibujo
    visor.vista("frente")
    visor.plano_boceto = Plano("XY", desplazamiento=5)
    visor.paintGL()
    assert rejilla.call_args.args[0] is visor.plano_boceto


def test_reusa_la_rejilla_hasta_que_cambia_el_plano(dibujo):
    visor, _, rejilla = dibujo
    visor.vista("frente")
    visor.paintGL()
    frontal = visor._rejilla_cache
    visor.paintGL()
    assert visor._rejilla_cache is frontal
    visor.vista("derecha")
    visor.paintGL()
    assert visor._rejilla_cache is not frontal
    assert rejilla.call_args.args[0].nombre == "YZ"


def test_rejilla_apagada_no_dibuja_sus_referencias(dibujo):
    visor, gl, rejilla = dibujo
    visor.vista("frente")
    visor.config.rejilla = False
    visor.paintGL()
    rejilla.assert_not_called()
    assert all(llamada.args != (gl.GL_POINTS,) for llamada in gl.glBegin.call_args_list)


def test_b930_rejilla_llena_la_vista(dibujo):
    """Gerardo 1/12: en FRONTAL la rejilla tiene que llenar toda la ventana, como Fusion."""
    visor = dibujo[0]
    visor.resize(1400, 850)
    visor.vista("frente")
    paso = visor.paso_rejilla()
    assert visor.limite_rejilla(paso) >= visor._medio_lado_vista()
    visor.vista("iso")
    assert visor._medio_lado_vista() == 0.0          # en isométrica sigue la rejilla finita de B-764
