# -*- coding: utf-8 -*-
"""P-559 (recorte 3D, R4): un proyecto con un tipo de paso quitado dice qué falta; uno desconocido sigue diciendo «versión más nueva»."""
import json
import zipfile

import pytest

from omnicad.io_archivos import proyecto
from omnicad.timeline import operaciones as ops
from omnicad.timeline.documento import Documento


def _con_paso(tmp_path, tipo, nombre):
    doc = Documento()
    ruta = tmp_path / "p.omnicad"
    proyecto.guardar(doc, ruta, avisar=False)
    with zipfile.ZipFile(ruta) as z:
        miembros = {n: z.read(n) for n in z.namelist()}
    receta = json.loads(miembros["receta.json"])
    receta["operaciones"] = [{"id": "op1", "tipo": tipo, "nombre": nombre, "params": {}}]
    miembros["receta.json"] = json.dumps(receta).encode("utf-8")
    with zipfile.ZipFile(ruta, "w") as z:
        for n, b in miembros.items():
            z.writestr(n, b)
    return ruta


def test_un_paso_de_chapa_quitado_da_el_mensaje_nuevo(tmp_path, monkeypatch):
    monkeypatch.setattr(ops, "TIPOS_OPERACION", {k: v for k, v in ops.TIPOS_OPERACION.items() if k not in ops.TIPOS_QUITADOS})
    ruta = _con_paso(tmp_path, "pestana", "Pestaña1")
    with pytest.raises(proyecto.ErrorProyecto) as e:
        proyecto.abrir(ruta)
    assert str(e.value) == "Este proyecto usa chapa metálica, que ya no está en OmniCAD (Pestaña1)."
    assert len(str(e.value)) < 90 and "\n" not in str(e.value)


def test_un_tipo_desconocido_cualquiera_sigue_diciendo_version_mas_nueva(tmp_path):
    ruta = _con_paso(tmp_path, "cosa_que_nunca_existio", "Raro1")
    with pytest.raises(proyecto.ErrorProyecto, match="versión más nueva"):
        proyecto.abrir(ruta)
