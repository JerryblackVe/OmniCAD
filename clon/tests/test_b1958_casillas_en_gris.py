# -*- coding: utf-8 -*-
"""B-1958 / B-1959: con rieles o línea central, «Tramos rectos» queda en gris (y «Fusionar» con rieles), con su motivo.
La superficie de perfiles proporcionales también fusiona."""
import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_crear as sc
from omnicad.ui.comandos.crear import Solevacion
from omnicad.ui.comandos.superficie import SupSolevacion
from test_b431_solevacion_operacion_inicial import _llamar, escena, hit_desde_ref  # noqa: F401
from test_solido25_tramos_rectos_y_fusionar import _ranura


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
    assert _boton(panel, "reglada").isEnabled() and _boton(panel, "aristas_tangentes").isEnabled()
    panel._activar(panel._por_clave["carriles"])
    ventana.visor.entidad_elegida.emit(hit_desde_ref({"tipo": "curva_boceto", "boceto": boceto, "curva": curva},
                                                     panel.ctx.estado))
    QTest.qWait(800)
    assert not _boton(panel, "reglada").isEnabled()
    assert _boton(panel, "reglada").toolTip() == "No disponible: con rieles o línea central."
    assert not _boton(panel, "aristas_tangentes").isEnabled()
    assert _boton(panel, "aristas_tangentes").toolTip() == "No disponible: con rieles no se fusionan."
    assert panel._previa_ok, panel.mensaje.text()
    QTest.mouseClick(panel.boton_ok, Qt.LeftButton)
    assert ventana.panel is None
    paso = ventana.doc.operaciones[-1]
    assert paso.p["reglada"] is False and ventana.doc.resultados[-1].estado != "error"


@pytest.mark.parametrize("reglada", [False, True])
def test_b1959_la_superficie_tambien_fusiona(reglada):
    secciones = [_ranura(1, 0), _ranura(0.6, 30)]
    suelta = sc.solevar(secciones, solido=False, reglada=reglada)
    unida = sc.solevar(secciones, solido=False, reglada=reglada, fusionar_tangentes=True)
    assert (len(geo.caras(suelta)), len(geo.caras(unida))) == (4, 1) and geo.es_valida(unida)
