# -*- coding: utf-8 -*-
"""B-939: al exportar 3MF, OBJ y STL cada cuerpo sale aparte, con su nombre y, donde se puede, su color."""
import re
import xml.etree.ElementTree as ET
import zipfile
from types import SimpleNamespace

import pytest

from omnicad import api
from omnicad.io_archivos import exportar as ex
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import malla
from omnicad.timeline.operaciones import Cuerpo

NOMBRES = ["Mango", "Placa <\"1\" & 'ñ'>", "anillos", "anillos"]
ROJO, AZUL = [1.0, 0.0, 0.0], [0.0, 0.0, 1.0]
COLORES = ["#FF0000", "#0000FF", "#FF0000", "#0000FF"]
VOLUMEN = 4 * 8.0
NS = "{http://schemas.microsoft.com/3dmanufacturing/core/2015/02}"
NS_M = "{http://schemas.microsoft.com/3dmanufacturing/material/2015/02}"


def _cuerpos():
    return [Cuerpo(f"c{k}", n, geo.caja(2, 2, 2, (10 * k, 0, 0)), "op1") for k, n in enumerate(NOMBRES)]


def _propiedades():
    return {f"c{k}": {"apariencia": ROJO if k % 2 == 0 else AZUL} for k in range(len(NOMBRES))}


def _leer_3mf(ruta):
    """[(nombre, color)] de los objetos del 3MF, en orden."""
    with zipfile.ZipFile(ruta) as z:
        texto = z.read("3D/3dmodel.model").decode()
    raiz = ET.fromstring(texto)
    colores = {g.get("id"): g.find(f"{NS_M}color").get("color") for g in raiz.iter(f"{NS_M}colorgroup")}
    objetos = list(raiz.iter(f"{NS}object"))
    ids = [o.get("id") for o in objetos]
    assert not set(ids) & set(colores) and ids == [i.get("objectid") for i in raiz.iter(f"{NS}item")]
    if colores:
        assert "<m:colorgroup " in texto and "<m:color " in texto     # OrcaSlicer compara el prefijo a la letra
    return [(o.get("name"), colores.get(o.get("pid"))) for o in objetos]


def _leer_obj(ruta):
    """[(nombre, color)] de los objetos del OBJ, con el color de su .mtl."""
    texto = ruta.read_text(encoding="utf-8")
    mtl = ruta.parent / re.search(r"^mtllib (.+)$", texto, re.M).group(1)
    materiales = dict(re.findall(r"^newmtl (\S+)\nKd (.+)$", mtl.read_text(encoding="utf-8"), re.M))
    nombres = re.findall(r"^o (.+)$", texto, re.M)
    usados = re.findall(r"^usemtl (\S+)$", texto, re.M)
    return [(n, "#" + "".join(f"{round(255 * float(x)):02X}" for x in materiales[u].split()))
            for n, u in zip(nombres, usados, strict=True)]


@pytest.mark.parametrize("exportador", [ex.exportar, ex.exportar_malla], ids=["boton_exportar", "guardar_malla"])
@pytest.mark.parametrize("extension,leer", [("3mf", _leer_3mf), ("obj", _leer_obj)])
def test_3mf_y_obj_llevan_nombre_y_color_por_cuerpo(tmp_path, exportador, extension, leer):
    ruta = tmp_path / f"mi pieza.{extension}"
    exportador(_cuerpos(), ruta, propiedades=_propiedades())
    assert leer(ruta) == list(zip(NOMBRES, COLORES, strict=True))
    vuelta = malla.leer(ruta)
    assert len(set(vuelta.grupos.tolist())) == 4 and vuelta.volumen() == pytest.approx(VOLUMEN)


def test_el_nombre_puesto_en_el_navegador_gana_y_no_rompe_la_linea(tmp_path):
    props = {"c0": {"nombre": "Mango\nnuevo\\"}}
    ex.exportar(_cuerpos()[:1], tmp_path / "a.obj", props)
    assert _leer_obj(tmp_path / "a.obj")[0][0] == "Mango nuevo"
    ex.exportar(_cuerpos()[:1], tmp_path / "a.3mf", props)
    assert _leer_3mf(tmp_path / "a.3mf")[0][0] == "Mango nuevo\\"


@pytest.mark.parametrize("binario", [True, False])
def test_stl_lleva_los_nombres(tmp_path, binario):
    ruta = tmp_path / "p.stl"
    assert ex.exportar_stl(_cuerpos(), ruta, binario=binario) == 48
    datos = ruta.read_bytes()
    if binario:
        assert datos[:80].rstrip().startswith(b"OmniCAD STL: Mango, Placa") and len(datos) == 84 + 50 * 48
    else:
        solidos = re.findall(r"^solid (.+)$", datos.decode("ascii"), re.M)
        assert solidos == ["Mango", "Placa <\"1\" & 'n'>", "anillos", "anillos"]
        assert re.findall(r"^endsolid (.+)$", datos.decode("ascii"), re.M) == solidos
    assert malla.leer(ruta).volumen() == pytest.approx(VOLUMEN)


@pytest.mark.parametrize("herramienta", ["export", "export_mesh"])
def test_las_herramientas_dan_nombre_y_color(tmp_path, herramienta):
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 2, "width": 2, "height": 2})["ok"]
    cid = next(iter(s.doc.estado_final.cuerpos))
    s.doc.set_propiedad([cid], "nombre", "Mango")
    s.doc.set_propiedad([cid], "apariencia", ROJO)
    args = {"path": str(tmp_path / "m.obj")} | ({"format": "obj"} if herramienta == "export_mesh" else {})
    assert api.llamar(s, herramienta, args)["ok"]
    assert _leer_obj(tmp_path / "m.obj") == [("Mango", "#FF0000")]
    (tmp_path / "m.obj").unlink()                         # el .mtl que quedó tampoco se pisa sin overwrite
    r = api.llamar(s, herramienta, args)
    assert not r["ok"] and r["error_kind"] == "FILE_EXISTS" and not (tmp_path / "m.obj").exists()


def test_el_dialogo_guardar_malla_pasa_las_propiedades():
    from PySide6.QtWidgets import QApplication, QWidget

    from omnicad.ui.guardar_malla import DialogoGuardarMalla
    app = QApplication.instance() or QApplication([])  # noqa: F841
    padre = QWidget()
    estado = SimpleNamespace(cuerpos={c.id: c for c in _cuerpos()}, componentes={})
    padre.doc = SimpleNamespace(propiedades=_propiedades(), estado_final=estado)
    caja = DialogoGuardarMalla(_cuerpos(), parent=padre)
    assert caja.opciones()["propiedades"] == _propiedades()
    caja.deleteLater()


@pytest.mark.parametrize("extension", ["3mf", "obj", "stl"])
def test_cuerpos_sin_nombre_ni_id_se_exportan_igual(tmp_path, extension):
    """El grafo visual exporta objetos que solo traen la forma."""
    suelto = SimpleNamespace(forma=geo.caja(2, 2, 2))
    ex.exportar([suelto], tmp_path / f"g.{extension}")
    assert malla.leer(tmp_path / f"g.{extension}").volumen() == pytest.approx(8.0)
