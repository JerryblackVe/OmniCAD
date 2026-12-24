"""Lote 28B de la cola de Boceto (carril Pantalla): B-2088, B-2089, B-2090 y B-1688."""
import test_boceto_rep_pantalla as rep

from test_boceto_rep_pantalla import _boceto

app_qt, ventana_del_modulo, ventana = rep.app_qt, rep.ventana_del_modulo, rep.ventana


def test_b2088_con_una_herramienta_puesta_no_pide_elegir_una(ventana):
    lz = _boceto(ventana, "seleccionar")
    estado = ventana.modo_boceto.paleta.estado
    assert estado.text() == "Elegí una herramienta para empezar."
    lz.set_herramienta("linea")
    assert estado.text() == "Todavía no dibujaste nada."
    lz.set_herramienta("seleccionar")
    assert estado.text() == "Elegí una herramienta para empezar."
