"""Lote 28C del carril Reparar: B-1915, B-1928, B-1665 y B-1684."""

import numpy as np
import test_boceto_rep_pantalla as rep
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from omnicad import api
from omnicad.ui import dialogos_boceto

app_qt, ventana_del_modulo, ventana = rep.app_qt, rep.ventana_del_modulo, rep.ventana      # las mismas fixtures


def _pedir(s, herramienta, **a):
    r = api.llamar(s, herramienta, a)
    assert r["ok"], r
    return r


def _clic_mm(v, x, y, z):
    """Clic del mouse (evento al lienzo) donde se ve el punto del modelo."""
    lz = v.modo_boceto.lienzo
    p = v.visor.proyectar(np.array([x, y, z], float))
    pos = lz.mapFromGlobal(v.visor.mapToGlobal(QPoint(round(p.x()), round(p.y()))))
    assert lz.rect().contains(pos), (x, y, z, pos)
    QTest.mouseClick(lz, Qt.LeftButton, Qt.NoModifier, pos)


# ------------------------------------------------------------ B-1915: re-vincular la proyección de un eje a un círculo
def _eje_perdido(v, s):
    """Boceto «S» con la proyección de un eje de trabajo que después se suprimió, abierto y con «Re-vincular» pulsado."""
    eje = _pedir(s, "create_construction_axis", type="dos_planos", references=["XY", "XZ"])["result"]["axis"]["id"]
    _pedir(s, "create_sketch", plane="XY", name="S")
    _pedir(s, "project_to_sketch", sketch="S", references=[eje])
    caja = _pedir(s, "create_box", length=4, width=4, height=4, x=40, y=40)["result"]["feature"]["id"]
    _pedir(s, "suppress_feature", feature=[eje, caja])          # con dos pasos, lo que dependía queda perdido
    v._actualizar()
    v.editar_operacion(next(o for o in v.doc.operaciones if o.nombre == "S").id)
    QTest.qWait(400)
    v.visor.encuadrar()
    QTest.qWait(400)
    lz = v.modo_boceto.lienzo
    assert lz.perdidas, "el eje suprimido deja la proyección perdida"
    d = dialogos_boceto.DialogoPerdidas(lz)
    d.lista.setCurrentRow(0)
    d.b_revincular.click()
    d.deleteLater()
    mensajes = []
    lz.mensaje.connect(mensajes.append)
    return lz, mensajes


def test_b1915_revincular_un_eje_a_una_arista_circular_avisa_en_vez_de_romperse(ventana):
    v = ventana
    v.resize(1400, 900)
    s = api.Sesion(v.doc)
    _pedir(s, "create_cylinder", radius=10, height=5)
    lz, mensajes = _eje_perdido(v, s)
    antes = lz.b.a_dict()
    _clic_mm(v, 0, -10, 5)
    assert mensajes and mensajes[-1] == "La proyección cambió: rompé el vínculo.", (mensajes, v.cuadros)
    assert lz.b.a_dict() == antes


def test_b1915_revincular_un_eje_a_una_arista_recta_no_la_alarga_como_al_eje(ventana):
    v = ventana
    v.resize(1400, 900)
    s = api.Sesion(v.doc)
    _pedir(s, "create_box", length=30, width=20, height=5)
    lz, mensajes = _eje_perdido(v, s)
    _clic_mm(v, 0, -10, 5)                      # la arista de 30 mm del lado -Y
    assert not lz.perdidas, (mensajes, v.cuadros)
    registro = lz.b.proyecciones[0]
    a, b = lz.b.curvas[registro["ids"][0]].puntos()
    assert abs(float(np.linalg.norm(np.subtract(lz.b.coords(a), lz.b.coords(b)))) - 30) < 1e-6
    assert not registro.get("infinitas")
