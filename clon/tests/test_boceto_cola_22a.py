# -*- coding: utf-8 -*-
"""Cola 22a de Boceto (carril Pantalla): P-589, P-588 y B-2026."""

import test_boceto_rep_pantalla as rep
from omnicad.ui.cinta_boceto import GRUPOS_BOCETO

app_qt, ventana_del_modulo, ventana = rep.app_qt, rep.ventana_del_modulo, rep.ventana      # las mismas fixtures
_boceto, _clic = rep._boceto, rep._clic


# ------------------------------------------------------------ P-589: «Limpiar geometría» en la cinta de Boceto
def _sucio(b):
    """Una línea repetida, un hueco de 0,005 mm y dos tramos alineados."""
    b.agregar_linea((0, 0), (10, 0))
    b.agregar_linea((0, 0), (10, 0))
    b.agregar_linea((10.005, 0), (20, 0))
    b.agregar_linea((0, 10), (0, 20))


def test_p589_esta_en_modificar_de_la_cinta_de_boceto():
    modificar = next(g for g in GRUPOS_BOCETO if g[0] == "MODIFICAR")[2]
    assert ("item", "Limpiar geometría", "sk_limpiar", "", None) in modificar


def test_p589_limpia_el_boceto_abierto_y_vuelve_con_un_solo_deshacer(ventana):
    lz = _boceto(ventana, preparar=_sucio)
    antes = lz.b.a_dict()
    pasos = len(lz.historial)
    mensajes = []
    lz.mensaje.connect(mensajes.append)
    accion = ventana.modo_boceto.acciones["sk_limpiar"]
    assert accion.isEnabled()
    accion.trigger()
    assert len(lz.b.curvas) == 2 and len(lz.historial) == pasos + 1
    assert mensajes[-1] == "Limpiado: repetidas 1 · huecos 1 · unidas 1."
    assert not ventana.area.toast.texto.text()                  # salió bien: no es una advertencia
    lz.deshacer()
    assert lz.b.a_dict() == antes


def test_p589_sin_nada_que_limpiar_no_gasta_un_paso_de_deshacer(ventana):
    lz = _boceto(ventana, preparar=lambda b: b.agregar_linea((0, 0), (10, 0)))
    pasos = len(lz.historial)
    mensajes = []
    lz.mensaje.connect(mensajes.append)
    ventana.modo_boceto.acciones["sk_limpiar"].trigger()
    assert len(lz.historial) == pasos and any("no había nada para limpiar" in m for m in mensajes)


def test_p589_con_una_figura_a_medias_la_suelta_antes_de_limpiar(ventana):
    lz = _boceto(ventana, "linea", preparar=_sucio)
    _clic(lz, 10.005, 0)               # engancha el extremo que la limpieza va a fundir
    assert lz.clics
    ventana.modo_boceto.acciones["sk_limpiar"].trigger()
    assert lz.herramienta == "seleccionar" and lz.clics == [] and len(lz.b.curvas) == 2
