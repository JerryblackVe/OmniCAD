# -*- coding: utf-8 -*-
"""B-1958: con rieles o línea central, «Tramos rectos» queda en gris con su motivo."""
import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from omnicad.ui.comandos.crear import Solevacion
from omnicad.ui.comandos.superficie import SupSolevacion
from test_b431_solevacion_operacion_inicial import _llamar, escena, hit_desde_ref  # noqa: F401


def _boton(panel, clave):
    return panel.widgets[clave]


@pytest.mark.parametrize("comando", [Solevacion, SupSolevacion])
def test_con_un_riel_quedan_en_gris_y_no_se_aplica(escena, comando):  # noqa: F811
    sesion, ventana, cuerpo, perfiles = escena
    _llamar(sesion, "sketch_from_spec", plane="XZ", entities=[{"type": "line", "start": [5, 0], "end": [5, 20]}])
    boceto = sesion.doc.operaciones[-1].id
    curva = next(iter(sesion.doc.estado_final.bocetos[boceto].boceto.curvas))
    panel = ventana.ejecutar_comando(comando())
    for ref in perfiles:
        ventana.visor.entidad_elegida.emit(hit_desde_ref(ref, panel.ctx.estado))
    panel.set_valores({"reglada": True})
    panel._activar(panel._por_clave["carriles"])
    ventana.visor.entidad_elegida.emit(hit_desde_ref({"tipo": "curva_boceto", "boceto": boceto, "curva": curva},
                                                     panel.ctx.estado))
    QTest.qWait(800)
    assert not _boton(panel, "reglada").isEnabled()
    assert _boton(panel, "reglada").toolTip() == "No disponible: con rieles o línea central."
    assert panel._previa_ok, panel.mensaje.text()
    QTest.mouseClick(panel.boton_ok, Qt.LeftButton)
    assert ventana.panel is None
    paso = ventana.doc.operaciones[-1]
    assert paso.p["reglada"] is False and ventana.doc.resultados[-1].estado != "error"
