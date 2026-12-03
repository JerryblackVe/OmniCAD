# -*- coding: utf-8 -*-
"""B-942: por defecto se exportan solo los cuerpos visibles (ojo del cuerpo, del grupo, del componente o de «Cuerpos»)."""
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QWidget

from omnicad import api
from omnicad.nucleo import malla
from omnicad.ui.guardar_malla import DialogoGuardarMalla


def _llamar(s, herramienta, **args):
    r = api.llamar(s, herramienta, args)
    assert r["ok"], r
    return r


def _sesion():
    """Tres cajas separadas de volúmenes 1, 8 y 27: «Mango», «Placa» y «Pieza» (esta, dentro de un componente)."""
    s = api.Sesion()
    for k, lado in enumerate((1, 2, 3)):
        _llamar(s, "create_box", length=lado, width=lado, height=lado, x=20 * k)
    ids = list(s.doc.estado_final.cuerpos)
    for cid, nombre in zip(ids, ("Mango", "Placa", "Pieza"), strict=True):
        s.doc.set_propiedad([cid], "nombre", nombre)
    _llamar(s, "create_component", name="diseño", bodies=[ids[2]])
    return s, ids, s.doc.estado_final.cuerpos[ids[2]].componente


def _ocultar(s, *claves):
    s.doc.set_propiedad(["__navegador__"], "ocultos", list(claves))


@pytest.mark.parametrize("herramienta,extension", [("export", "stl"), ("export", "obj"), ("export", "3mf"),
                                                   ("export_mesh", "stl"), ("export_mesh", "3mf")])
def test_las_herramientas_dejan_afuera_lo_oculto(tmp_path, herramienta, extension):
    s, ids, componente = _sesion()
    _ocultar(s, ids[1], componente)                        # un cuerpo y un componente entero
    args = {"format": "3mf" if extension == "3mf" else "stl_binario"} if herramienta == "export_mesh" else {}
    ruta = tmp_path / f"m.{extension}"
    r = _llamar(s, herramienta, path=str(ruta), **args)
    assert r["result"]["bodies"] == [ids[0]] and r["avisos"]
    assert malla.leer(ruta).volumen() == pytest.approx(1)
    _llamar(s, herramienta, path=str(ruta), overwrite=True, include_hidden=True, **args)
    assert malla.leer(ruta).volumen() == pytest.approx(36)
    _llamar(s, herramienta, path=str(ruta), overwrite=True, bodies=["Placa"], **args)    # nombrado: va igual
    assert malla.leer(ruta).volumen() == pytest.approx(8)


def test_con_todo_oculto_avisa_y_no_escribe(tmp_path):
    s, ids, _componente = _sesion()
    _ocultar(s, *ids)
    r = api.llamar(s, "export", {"path": str(tmp_path / "n" / "m.stl")})
    assert not r["ok"] and r["error_kind"] == "INVALID_ARGUMENTS" and not (tmp_path / "n").exists()


def test_step_sigue_llevando_todo(tmp_path):
    s, ids, _componente = _sesion()
    _ocultar(s, ids[1])
    r = _llamar(s, "export", path=str(tmp_path / "m.step"))
    assert r["result"]["bodies"] == ids


class _Ventana(QWidget):
    def __init__(self, doc, ocultos=(), cuerpos_visible=True):
        super().__init__()
        self.doc, self.ocultos = doc, set(ocultos)
        self.vis = {"todo": True, "cuerpos": cuerpos_visible}


def _tildados(caja):
    return [caja.objetos.item(i).checkState() == Qt.Checked for i in range(caja.objetos.count())]


def _dialogo(s, ventana, seleccionados=()):
    return DialogoGuardarMalla(list(s.doc.estado_final.cuerpos.values()), seleccionados, parent=ventana)


def test_el_dialogo_tilda_solo_los_visibles_y_se_puede_tildar_un_oculto(tmp_path):
    app = QApplication.instance() or QApplication([])  # noqa: F841
    s, ids, componente = _sesion()
    ventana = _Ventana(s.doc, ocultos={ids[1], componente})
    caja = _dialogo(s, ventana)
    assert _tildados(caja) == [True, False, False]
    assert [caja.objetos.item(i).text() for i in range(3)] == ["Mango", "Placa (oculto)", "Pieza (oculto)"]
    assert [c.id for c in caja.cuerpos_elegidos()] == [ids[0]]
    caja.objetos.item(1).setCheckState(Qt.Checked)                 # a mano
    assert [c.id for c in caja.cuerpos_elegidos()] == ids[:2]
    assert _tildados(_dialogo(s, ventana, {ids[0], ids[1]})) == [True, False, False]     # elegidos: los visibles
    assert _tildados(_dialogo(s, ventana, {ids[1]})) == [False, True, False]             # clic derecho en un oculto
    assert _tildados(_dialogo(s, _Ventana(s.doc, cuerpos_visible=False))) == [False] * 3  # ojo de «Cuerpos»
