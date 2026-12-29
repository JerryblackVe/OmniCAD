"""B-2453: el Tamaño de Rosca es una flecha en el borde de arriba (en un agujero, en su boca), con la línea desde el
centro y el tamaño escrito. B-2454: tocar el asa sin moverla no cambia nada y el primer salto va al tamaño vecino."""
import numpy as np
import pytest
from PySide6.QtCore import QEvent, QPointF, QSettings, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.api.herramientas_modificar import _refs
from omnicad.nucleo import solidos_crear as sc
from omnicad.nucleo.solidos_crear_roscas import _radio_cilindro
from omnicad.ui import manipuladores as mp
from omnicad.ui.comando import hits
from omnicad.ui.comandos import CATALOGO
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal

TAMANOS = sc.tamanos_rosca("iso_metrica")


@pytest.fixture
def abrir(tmp_path):
    """abrir("eje" | "agujero" | "ciego") -> (ventana, tarjeta de Rosca con la cara elegida)."""
    app = QApplication.instance() or QApplication([])
    abiertas = []

    def _abrir(pieza):
        s = api.Sesion()
        radio = 10 if pieza == "eje" else 15
        assert api.llamar(s, "create_cylinder", {"radius": radio, "height": 30, "name": "p"})["ok"]
        if pieza != "eje":
            hondo = {"through_all": True} if pieza == "agujero" else {"depth": 12}
            assert api.llamar(s, "create_hole", {"face": "%PLANE and >Z", "diameter": 18, "body": "p",
                                                 "points": [[0, 0, 30]], **hondo})["ok"]
        v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
        abiertas.append(v)
        v.resize(1366, 728)
        v.show()
        QTest.qWait(200)
        v.visor.encuadrar()
        QTest.qWait(100)
        panel = v.ejecutar_comando(CATALOGO["rosca"]())
        refs, _ = _refs(s, "%CYLINDER", "cara", "p")
        buscado = 10 if pieza == "eje" else 9
        panel.set_valor("caras", [next(h for h in hits(refs, v.doc.estado_final)
                                       if round(_radio_cilindro(h["forma"])) == buscado)])
        QTest.qWait(100)
        return v, panel

    yield _abrir
    for v in abiertas:
        if v.panel is not None:
            v.panel.cancelar()
        v.doc.modificado = False
        v.close()
        v.deleteLater()
    app.processEvents()


def _asa(panel):
    (asa,) = panel.manipuladores.manips
    assert isinstance(asa, mp.AsaTamanoRosca)
    return asa


def _raton(v, tipo, p, boton, botones):
    p = QPointF(float(p[0]), float(p[1]))
    QApplication.sendEvent(v.visor, QMouseEvent(tipo, p, v.visor.mapToGlobal(p), boton, botones, Qt.NoModifier))


def _agarrar(v, panel):
    """Aprieta sobre el medio de la flecha. Devuelve (punto en pantalla, píxeles por mm hacia afuera)."""
    g, asa = panel.manipuladores, _asa(panel)
    (cola, punta), _ = g.pantalla(list(asa.puntos(g)))
    base = asa.puntos(g)[1]
    (a, b), _ = g.pantalla([base, base + asa.direccion])
    p = (cola + punta) / 2
    _raton(v, QEvent.MouseButtonPress, p, Qt.LeftButton, Qt.LeftButton)
    assert g.arrastrando
    return p, b - a


def _arrastrar(v, panel, mm, soltar=True):
    """Lleva la flecha `mm` milímetros hacia afuera (negativo: hacia adentro). Devuelve el tamaño de cada paso."""
    p, por_mm = _agarrar(v, panel)
    vistos = []
    for k in range(1, 21):
        _raton(v, QEvent.MouseMove, p + por_mm * mm * k / 20, Qt.NoButton, Qt.LeftButton)
        vistos.append(panel.valores["tam_iso_metrica"])
    if soltar:
        _raton(v, QEvent.MouseButtonRelease, p + por_mm * mm, Qt.LeftButton, Qt.NoButton)
    return vistos


@pytest.mark.parametrize("pieza,auto", [("eje", "M20"), ("agujero", "M20"), ("ciego", "M20")])
def test_b2453_flecha_en_la_boca_con_el_tamano_escrito(abrir, pieza, auto):
    v, panel = abrir(pieza)
    g, asa = panel.manipuladores, _asa(panel)
    cola, punta = asa.puntos(g)
    assert punta[2] == pytest.approx(30)                                      # arriba: en el ciego, su boca
    assert np.hypot(*punta[:2]) == pytest.approx(asa.radios[auto])
    assert np.linalg.norm(cola[:2]) < np.linalg.norm(punta[:2])               # apunta hacia afuera
    assert not g.cajas
    assert g._tamano.isVisible() and g._tamano.text() == auto                 # el tamaño, no el radio
    assert len(asa.dibujar(g, None)) < len(asa.dibujar(g, "flecha"))          # la guía punteada, solo al tocarla


def test_b2453_la_boca_de_un_ciego_abierto_abajo(abrir):
    v, panel = abrir("eje")
    assert api.llamar(api.Sesion(v.doc), "create_hole", {"face": "%PLANE and <Z", "diameter": 8, "body": "p",
                                                         "depth": 10, "points": [[0, 0, 0]]})["ok"]
    panel.cancelar()
    panel = v.ejecutar_comando(CATALOGO["rosca"]())
    refs, _ = _refs(api.Sesion(v.doc), "%CYLINDER", "cara", "p")
    panel.set_valor("caras", [next(h for h in hits(refs, v.doc.estado_final) if round(_radio_cilindro(h["forma"])) == 4)])
    g, asa = panel.manipuladores, _asa(panel)
    assert asa.puntos(g)[1][2] == pytest.approx(0)          # el fondo (z = 10) queda adentro: la flecha va en la boca


@pytest.mark.parametrize("pieza", ["eje", "agujero"])
def test_b2454_tocar_sin_mover_no_cambia_nada(abrir, pieza):
    v, panel = abrir(pieza)
    antes = dict(panel.valores)
    for corrimiento in (0, 1):                              # un clic, y un clic con el pulso de una mano (1 px)
        p, _ = _agarrar(v, panel)
        _raton(v, QEvent.MouseMove, p + corrimiento, Qt.NoButton, Qt.LeftButton)
        _raton(v, QEvent.MouseButtonRelease, p + corrimiento, Qt.LeftButton, Qt.NoButton)
        assert panel.valores["tam_iso_metrica"] == antes["tam_iso_metrica"] == "auto"
        assert panel.valores["des_tipo_rosca"] == antes["des_tipo_rosca"]


@pytest.mark.parametrize("pieza", ["eje", "agujero"])
@pytest.mark.parametrize("sentido", [1, -1])
def test_b2454_el_primer_salto_va_al_vecino(abrir, pieza, sentido):
    v, panel = abrir(pieza)
    vistos = _arrastrar(v, panel, sentido * 2.0)
    i = TAMANOS.index("M20")
    assert next(t for t in vistos if t != "auto") == TAMANOS[i + sentido]


@pytest.mark.parametrize("pieza", ["eje", "agujero"])
@pytest.mark.parametrize("modelada", [False, True])
def test_b2453_afuera_adentro_y_de_vuelta(abrir, pieza, modelada):
    v, panel = abrir(pieza)
    panel.set_valor("modelada", modelada)
    i = TAMANOS.index("M20")
    _arrastrar(v, panel, 8)
    mayor = panel.valores["tam_iso_metrica"]
    assert TAMANOS.index(mayor) > i and panel.widgets["tam_iso_metrica"].currentData() == mayor
    assert panel.manipuladores._tamano.text() == mayor
    QTest.qWait(600)                                                        # la previa sale con un respiro
    assert panel.ultima_op.p["designacion"].startswith(mayor + "x")          # la previa (y la sombra) lo siguen
    _arrastrar(v, panel, -12)
    assert TAMANOS.index(panel.valores["tam_iso_metrica"]) < i
    panel.set_valor("tam_iso_metrica", "auto")
    _arrastrar(v, panel, 8, soltar=False)
    g = panel.manipuladores
    p = g.pantalla([g._arrastre["estado"]["origen"] + g._arrastre["estado"]["dir"] * g._arrastre["estado"]["s0"]])[0][0]
    _raton(v, QEvent.MouseMove, p, Qt.NoButton, Qt.LeftButton)              # sin soltar, de vuelta a donde estaba
    assert panel.valores["tam_iso_metrica"] == "auto"
    _raton(v, QEvent.MouseButtonRelease, p, Qt.LeftButton, Qt.NoButton)


def test_b2453_esc_a_mitad_del_arrastre_cancela(abrir):
    v, panel = abrir("eje")
    pasos = len(v.doc.operaciones)
    _arrastrar(v, panel, 8, soltar=False)
    QTest.keyClick(v.visor, Qt.Key_Escape)
    assert v.panel is None and len(v.doc.operaciones) == pasos
    assert not [c for c in v.visor.children() if c.objectName() == "etiqueta_asa" and c.isVisible()]
