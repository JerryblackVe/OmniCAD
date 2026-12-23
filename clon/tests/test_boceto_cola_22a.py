# -*- coding: utf-8 -*-
"""Cola 22a de Boceto (carril Pantalla): P-589, P-588 y B-2026."""

import test_boceto_rep_pantalla as rep
from omnicad.ui.cinta_boceto import GRUPOS_BOCETO
from omnicad.ui.modo_boceto import ACCIONES_BOCETO
from omnicad.ui.triada3d import EN_3D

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


# ------------------------------------------------------------ P-588: en Boceto 3D, en gris lo que ahí no existe
_QUEDAN = ["sk_linea", "sk_circulo", "sk_proyectar_eje", "sk_construccion", "sk_limpiar", "sk_terminar"]
_GRISES = ["sk_cota", "sk_desfase", "sk_rectangulo_3p", "sk_recortar", "sk_r_paralela"]
_MOTIVO = "No disponible en Boceto 3D"


def _casilla_3d(v, marcada):
    v.modo_boceto.paleta.checks["boceto3d"].setChecked(marcada)


def test_p588_en_boceto_3d_lo_que_no_existe_ahi_queda_en_gris_con_su_motivo(ventana):
    _boceto(ventana)
    m = ventana.modo_boceto
    antes = {k: m.acciones[k].toolTip() for k in _GRISES}
    _casilla_3d(ventana, True)
    assert all(m.acciones[k].isEnabled() for k in _QUEDAN)
    for k in _GRISES:
        assert not m.acciones[k].isEnabled() and _MOTIVO in m.acciones[k].toolTip(), k
    herramientas = {clave for clave, _t, h, _a, _i in ACCIONES_BOCETO if h not in EN_3D and h != "proyectar_eje"}
    assert {k for k, a in m.acciones.items() if not a.isEnabled()} == herramientas
    _casilla_3d(ventana, False)
    assert all(m.acciones[k].isEnabled() and m.acciones[k].toolTip() == antes[k] for k in _GRISES)


def test_p588_una_restriccion_se_activa_con_lo_2d_elegido_que_le_sirve(ventana):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    lz = _boceto(ventana, preparar=lambda b: (b.agregar_linea((-40, -30), (-10, -29)),
                                              b.agregar_linea((-40, -10), (-10, -5))))
    m = ventana.modo_boceto
    _clic(lz, -25, -29.5)                                       # las dos líneas se eligen en 2D, antes de marcar la casilla
    QTest.mouseClick(lz, Qt.LeftButton, Qt.ShiftModifier, rep._px(lz, -25, -7.5))
    assert len(lz.seleccion) == 2
    _casilla_3d(ventana, True)
    paralela = m.acciones["sk_r_paralela"]
    assert paralela.isEnabled() and not m.acciones["sk_r_simetria"].isEnabled()      # Simetría pide tres
    paralela.trigger()
    assert [r.tipo for r in lz.b.restricciones.values()].count("paralela") == 1
    assert not lz.seleccion and not paralela.isEnabled()       # sin nada elegido vuelve a gris


def test_p588_el_atajo_de_algo_en_gris_dice_por_que(ventana):
    from PySide6.QtCore import Qt
    lz = _boceto(ventana)
    _casilla_3d(ventana, True)
    avisos = []
    ventana.mensaje = lambda t, ms=5000: avisos.append(t)
    try:
        rep._tecla(lz, Qt.Key_D)
    finally:
        del ventana.mensaje
    assert avisos == ["⚠ Apagá Boceto 3D para «Cota de boceto»."] and lz.herramienta != "cota"


def test_p588_salir_del_boceto_en_3d_no_deja_el_motivo_pegado(ventana):
    _boceto(ventana)
    m = ventana.modo_boceto
    antes = m.acciones["sk_cota"].toolTip()
    _casilla_3d(ventana, True)
    m.cancelar()
    _boceto(ventana)
    assert m.acciones["sk_cota"].isEnabled() and m.acciones["sk_cota"].toolTip() == antes
