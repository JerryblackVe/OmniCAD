# -*- coding: utf-8 -*-
"""P-609 y B-2201: elegir una cara curva para dibujar, con clics en la ventana."""
import numpy as np
import pytest
from PySide6.QtCore import QPoint, QPointF, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal

AVISO = "En esta cara curva todavía no se puede dibujar"


@pytest.fixture
def abrir(tmp_path):
    app = QApplication.instance() or QApplication([])
    abiertas = []

    def _abrir(sesion):
        v = VentanaPrincipal(sesion.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
        abiertas.append(v)
        v.resize(1280, 800)
        v.show()
        QTest.qWait(150)
        v.visor.encuadrar()
        QTest.qWait(100)
        v.crear_boceto()
        QTest.qWait(50)
        return v
    yield _abrir
    for v in abiertas:
        if v.modo_boceto.activo:
            v.modo_boceto.terminar()
        v.doc.modificado = False
        v.close()
        v.deleteLater()
    app.processEvents()


def _pixel(vis, curva, plano):
    """Un píxel cuyo rayo toca un cuerpo (cara curva o plana) y un plano de origen 'delante', 'detras' o None. Se mira el
    rayo, no lo que decide `elegir`: es lo que se prueba."""
    hallados = []
    for x in range(10, vis.width(), 14):
        for y in range(10, vis.height(), 14):
            p = QPointF(x, y)
            cara = vis.elegir(p, planos=False)
            if cara is None or cara.get("cuerpo") is None or (cara["plano"] is None or cara.get("ancla") is not None) != curva:
                continue
            o, d = vis.rayo(p)
            t_cara = vis._choque_dibujado(cara["cuerpo"], o, d, np.inf, [], 0.01)[0]
            suelto = vis.elegir(p, caras=False)
            donde = None
            if suelto is not None:
                pl = suelto["plano"]
                donde = "delante" if float((pl.origen - o) @ pl.normal) / float(d @ pl.normal) < t_cara else "detras"
            if donde == plano:
                hallados.append((x, y))
    assert hallados, (curva, plano)
    return QPoint(*hallados[len(hallados) // 2])


def _esfera(centro):
    s = api.Sesion()
    r = api.llamar(s, "create_sphere", {"radius": 20, "x": centro[0], "y": centro[1], "z": centro[2]})
    assert r["ok"], r
    return s


@pytest.mark.parametrize("plano", ["detras", None])
def test_b2201_el_clic_en_una_cara_curva_no_admitida_avisa_y_no_toma_otra_cosa(abrir, plano):
    v = abrir(_esfera([0, 0, 0] if plano else [30, 30, 30]))
    q = _pixel(v.visor, curva=True, plano=plano)
    QTest.mouseClick(v.visor, Qt.LeftButton, Qt.NoModifier, q)
    assert not v.modo_boceto.activo and v.visor.modo == "elegir_plano"
    assert v.area.aviso.isVisibleTo(v.area) and v.area.aviso.text() == AVISO
    QTest.keyClick(v.visor, Qt.Key_Escape)
    assert v.visor.modo is None and not v.area.aviso.isVisibleTo(v.area)


def test_b2201_un_plano_delante_de_la_cara_curva_sigue_ganando(abrir):
    v = abrir(_esfera([-18, 18, -18]))
    QTest.mouseClick(v.visor, Qt.LeftButton, Qt.NoModifier, _pixel(v.visor, curva=True, plano="delante"))
    assert v.modo_boceto.activo and v.modo_boceto.datos["plano"] in ("XY", "XZ", "YZ")


def test_b2201_un_cilindro_que_tapa_un_plano_gana_al_plano(abrir):
    s = api.Sesion()
    assert api.llamar(s, "create_cylinder", {"radius": 20, "height": 40})["ok"]
    v = abrir(s)
    QTest.mouseClick(v.visor, Qt.LeftButton, Qt.NoModifier, _pixel(v.visor, curva=True, plano="detras"))
    assert v.modo_boceto.activo and v.modo_boceto.datos.get("ancla") is not None
