# -*- coding: utf-8 -*-
"""P-559 (recorte 3D, R4): un proyecto con un tipo de paso quitado dice qué falta; uno desconocido sigue diciendo «versión más nueva»."""
import json
import zipfile

import pytest

from omnicad.io_archivos import proyecto
from omnicad.timeline.documento import Documento, ErrorDocumento
from omnicad.timeline.operaciones import OpPrimitiva


def _con_paso(tmp_path, tipo, nombre):
    doc = Documento()
    ruta = tmp_path / "p.omnicad"
    proyecto.guardar(doc, ruta, avisar=False)
    with zipfile.ZipFile(ruta) as z:
        miembros = {n: z.read(n) for n in z.namelist()}
    receta = json.loads(miembros["receta.json"])
    receta["operaciones"] = [{"id": "op1", "tipo": tipo, "nombre": nombre, "params": {}}]
    receta["marcador"] = 1
    miembros["receta.json"] = json.dumps(receta).encode("utf-8")
    with zipfile.ZipFile(ruta, "w") as z:
        for n, b in miembros.items():
            z.writestr(n, b)
    return ruta


def test_un_paso_de_chapa_quitado_abre_el_resto_sin_calcular_el_paso_y_se_conserva(tmp_path):
    """B-1740: el proyecto se abre; el paso queda en error con su aviso, sin tocar los demás, y al guardar vuelve igual."""
    ruta = _con_paso(tmp_path, "pestana", "Pestaña1")
    doc = proyecto.abrir(ruta)
    assert [o.TIPO for o in doc.operaciones] == ["pestana"]
    assert doc.resultados[0].estado == "error" and "Quitado: chapa metálica" in doc.resultados[0].mensaje
    assert doc.aviso_quitados() == "⚠ OmniCAD ya no tiene chapa metálica: Pestaña1 queda sin calcular."
    assert "gris" not in doc.aviso_quitados()          # el paso se ve en color, con la marca de error
    with pytest.raises(ErrorDocumento, match="no se edita"):
        doc.exigir_editable("op1")
    salida = tmp_path / "salida.omnicad"
    proyecto.guardar(doc, salida, avisar=False)
    with zipfile.ZipFile(salida) as z:
        paso = json.loads(z.read("receta.json"))["operaciones"][0]
    assert (paso["tipo"], paso["id"], paso["nombre"]) == ("pestana", "op1", "Pestaña1")


def test_el_paso_quitado_conserva_sus_datos_y_el_resto_del_proyecto_se_calcula(tmp_path):
    doc = Documento()
    doc.agregar(OpPrimitiva("c1", None, False, forma="caja", ancho=10, largo=10, alto=10))
    receta = doc.a_dict()
    receta["operaciones"].append({"id": "op9", "tipo": "pestana", "nombre": "P", "suprimida": True,
                                  "params": {"espesor": 1.5, "ref": ["c1.f1"]}, "extra": {"a": [1, 2]}})
    doc2 = Documento.desde_dict(json.loads(json.dumps(receta)))
    assert [r.estado for r in doc2.resultados][0] == "ok" and len(doc2.estado_final.cuerpos) == 1
    paso = doc2.a_dict()["operaciones"][1]
    assert paso["extra"] == {"a": [1, 2]} and paso["params"] == {"espesor": 1.5, "ref": ["c1.f1"]}
    assert paso["suprimida"] is True
    assert doc2.operaciones[1].copia().a_dict() == paso


def test_un_tipo_desconocido_cualquiera_sigue_diciendo_version_mas_nueva(tmp_path):
    ruta = _con_paso(tmp_path, "cosa_que_nunca_existio", "Raro1")
    with pytest.raises(proyecto.ErrorProyecto, match="versión más nueva"):
        proyecto.abrir(ruta)

def test_el_aviso_con_varios_pasos_dice_cuantos():
    receta = Documento().a_dict()
    receta["operaciones"] = [{"id": f"op{i}", "tipo": "pestana", "nombre": f"P{i}", "params": {}} for i in range(1, 5)]
    aviso = "⚠ OmniCAD ya no tiene chapa metálica: 4 pasos quedan sin calcular."
    assert Documento.desde_dict(receta).aviso_quitados() == aviso


def test_el_tooltip_de_un_paso_quitado_no_ofrece_editarlo():
    from PySide6.QtWidgets import QApplication
    from omnicad.ui.panel_timeline import PanelTimeline

    _app = QApplication.instance() or QApplication([])
    receta = Documento().a_dict()
    receta["operaciones"] = [{"id": "op1", "tipo": "pestana", "nombre": "P1", "params": {}}]
    receta["marcador"] = 1
    doc = Documento.desde_dict(receta)
    doc.agregar(OpPrimitiva("op2", params={"forma": "caja"}))
    panel = PanelTimeline()
    panel.actualizar(doc)
    quitado, caja = (panel.lista.item(i).toolTip() for i in (0, 1))
    assert "Doble clic" not in quitado and "Clic derecho: más opciones" in quitado
    assert "Doble clic: editar" in caja
