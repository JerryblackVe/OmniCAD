# -*- coding: utf-8 -*-
"""Cola 25c de Boceto (carril Reparar): B-2055, B-1914 y B-619."""

import pytest
import test_boceto_rep_pantalla as rep
from omnicad import sdk
from omnicad.ui import boceto_plugins

app_qt, ventana_del_modulo, ventana = rep.app_qt, rep.ventana_del_modulo, rep.ventana      # las mismas fixtures
_boceto, _clic = rep._boceto, rep._clic

# ------------------------------------------------------------ B-2055: en Boceto 3D, las herramientas de plugins en gris
_PUNTOS, _ACTUA = "plugin_prueba__poli", "plugin_prueba__marcar"


def _casilla_3d(v, marcada):
    v.modo_boceto.paleta.checks["boceto3d"].setChecked(marcada)


@pytest.fixture
def plugins(ventana):
    """Dos comandos de boceto de plugin: uno que se dibuja con clics y otro que actúa en el acto sobre lo elegido."""
    for nombre, puntos in ((_PUNTOS, None), (_ACTUA, 0)):
        sdk.BOCETOS[nombre] = sdk.sdk_boceto.ComandoBoceto(nombre, lambda trazo, *a: trazo.circulo((0, 20), 1), (), {},
                                                           puntos, "caja", "Prueba")
    boceto_plugins.sincronizar(ventana.modo_boceto)
    yield ventana.modo_boceto
    for nombre in (_PUNTOS, _ACTUA):
        sdk.BOCETOS.pop(nombre, None)
    boceto_plugins.sincronizar(ventana.modo_boceto)


def _estado(m, h):
    a = m.acciones[f"sk_{h}"]
    return a.isEnabled(), "No disponible en Boceto 3D" in a.toolTip()


def test_b2055_en_boceto_3d_las_herramientas_de_plugins_quedan_en_gris(ventana, plugins):
    _boceto(ventana)
    antes = plugins.acciones[f"sk_{_PUNTOS}"].toolTip()
    _casilla_3d(ventana, True)
    assert _estado(plugins, _PUNTOS) == _estado(plugins, _ACTUA) == (False, True)
    _casilla_3d(ventana, False)
    assert _estado(plugins, _PUNTOS) == (True, False) and plugins.acciones[f"sk_{_PUNTOS}"].toolTip() == antes


def test_b2055_el_plugin_que_actua_sobre_lo_2d_elegido_sigue_activo(ventana, plugins):
    lz = _boceto(ventana, preparar=lambda b: b.agregar_linea((-40, -30), (-10, -29)))
    _clic(lz, -25, -29.5)
    assert lz.seleccion
    _casilla_3d(ventana, True)
    assert _estado(plugins, _ACTUA) == (True, False) and _estado(plugins, _PUNTOS) == (False, True)
    plugins.acciones[f"sk_{_ACTUA}"].trigger()              # y de verdad actúa, sin salir del Boceto 3D
    assert len(lz.b.curvas) == 2 and lz.herramienta == "seleccionar"


def test_b2055_recargar_o_quitar_el_plugin_con_boceto_3d_puesto(ventana, plugins):
    _boceto(ventana)
    _casilla_3d(ventana, True)
    boceto_plugins.sincronizar(plugins)                     # recarga: acciones nuevas
    assert _estado(plugins, _PUNTOS) == (False, True)
    del sdk.BOCETOS[_PUNTOS]
    boceto_plugins.sincronizar(plugins)
    plugins.cancelar()                                      # al salir no busca la acción que ya no está
    assert not plugins.activo
