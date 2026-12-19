# -*- coding: utf-8 -*-
"""P-495: nombres cotidianos de los comandos (api/nombres_simples.py) en el buscador, el globo de la cinta, search_help y get_ribbon."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omnicad import api  # noqa: E402
from omnicad.api import cinta_personal as cp  # noqa: E402
from omnicad.api.claves_comandos import CLAVES  # noqa: E402
from omnicad.api.nombres_simples import ANTES, DESPUES, NOMBRES, nombre_simple  # noqa: E402
from omnicad.ui.busqueda_comandos import coincidencias  # noqa: E402

ENTRADAS = [("extruir", "Extruir"), ("sup_extruir", "Extruir superficie"), ("empalme_3d", "Empalme"),
            ("chaflan_3d", "Chaflán"), ("combinar", "Combinar"), ("pulsar_tirar", "Pulsar/tirar")]


def test_las_claves_existen_y_no_chocan_con_ningun_nombre_de_experto():
    assert set(NOMBRES) <= CLAVES
    titulos = {cp.titulo(c).lower() for c in CLAVES}
    assert not [n for n in NOMBRES.values() if n.lower() in titulos]
    assert nombre_simple("pulsar_tirar") == "" and nombre_simple("extruir") == "Dar altura"


def test_el_buscador_encuentra_por_los_dos_nombres():
    assert coincidencias("dar altura", ENTRADAS) == ["extruir"]
    assert coincidencias("REDONDEAR borde", ENTRADAS) == ["empalme_3d"]
    assert coincidencias("biselar", ENTRADAS) == ["chaflan_3d"]
    assert coincidencias("combinar piezas", ENTRADAS) == ["combinar"]
    assert coincidencias("empalme", ENTRADAS) == ["empalme_3d"]                     # el de experto sigue andando
    assert coincidencias("extruir", ENTRADAS) == ["extruir", "sup_extruir"]


def test_search_help_y_get_ribbon_los_nombran():
    s = api.Sesion()
    r = api.llamar(s, "search_help", {"query": "dar altura"})
    assert r["ok"] and any("extruir" in x["text"] for x in r["result"]["results"] if x["source"].startswith("nombre simple"))
    cinta = api.llamar(s, "get_ribbon", {})["result"]["sections"]
    herr = {t["command"]: t["simple_name"] for sec in cinta for t in sec["tools"]}
    assert herr["extruir"] == "Dar altura"
    assert any(t["simple_description"] for sec in cinta for t in sec["tools"] if t["command"] == "extruir")
    assert all(v is None for c, v in herr.items() if c not in NOMBRES)


def test_el_globo_de_la_cinta_muestra_los_dos_nombres(tmp_path):
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication

    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    QApplication.instance() or QApplication([])
    v = VentanaPrincipal(prefs=Preferencias(QSettings(str(tmp_path / "prefs.ini"), QSettings.IniFormat)))
    try:
        assert "Extruir" in v.acciones["extruir"].toolTip() and "Dar altura" in v.acciones["extruir"].toolTip()
        assert "También" not in v.acciones["pulsar_tirar"].toolTip()
    finally:
        v.close()


class _Ventana:                                              # lo único que la tarjeta le pide a la ventana: las preferencias
    def __init__(self, modo):
        self.prefs = {"interfaz/modo": modo}


def _panel(clave, modo):
    from omnicad.timeline.documento import Documento
    from omnicad.ui.comando import ContextoComando, PanelComando
    from omnicad.ui.comandos import CATALOGO
    from omnicad.ui.visor3d import Visor3D
    ctx = ContextoComando(Documento(), _Ventana(modo))
    return PanelComando(CATALOGO[clave](), ctx, Visor3D())


def test_la_tarjeta_simple_explica_el_cambio_solo_en_modo_simple():
    from PySide6.QtWidgets import QApplication, QLabel
    QApplication.instance() or QApplication([])
    from omnicad.api.nombres_simples import FRASES
    assert set(FRASES) == set(NOMBRES) == set(DESPUES) == set(ANTES)
    assert all(len(f) <= 140 for f in FRASES.values())       # 1 o 2 frases cortas (UX-13)
    p = _panel("extruir", "simple")
    assert p.banner_simple is not None
    assert any(FRASES["extruir"] == t.text() for t in p.banner_simple.findChildren(QLabel))
    assert _panel("extruir", "experto").banner_simple is None
    assert _panel("pulsar_tirar", "simple").banner_simple is None        # sin dibujo ni frase: tarjeta de siempre


def test_iconos_de_resultado_y_panel_que_queres_hacer_solo_en_modo_simple(tmp_path):
    from PySide6.QtCore import QSettings, Qt
    from PySide6.QtWidgets import QApplication

    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    QApplication.instance() or QApplication([])
    v = VentanaPrincipal(prefs=Preferencias(QSettings(str(tmp_path / "prefs.ini"), QSettings.IniFormat)))
    try:
        def pm(clave):
            return v.acciones[clave].icon().pixmap(32, 32).toImage()
        assert v.prefs["interfaz/modo"] == "simple"
        simple = {c: pm(c) for c in ("extruir", "empalme_3d", "pulsar_tirar")}
        v.abrir_caja_herramientas()
        assert v.caja.titulo.text() == "¿QUÉ QUERÉS HACER?" and not v.caja.simples.isHidden()
        nombres = [v.caja.simples.item(i).text() for i in range(v.caja.simples.count())]
        assert nombres == [NOMBRES[c] for c in DESPUES]
        assert not v.caja.simples.item(0).icon().isNull() and v.caja.vacio.isHidden()
        assert v.caja.simples.item(0).data(Qt.UserRole) == "extruir"
        v.caja.cerrar()
        v.prefs["interfaz/modo"] = "experto"
        v.aplicar_iconos()
        assert pm("extruir") != simple["extruir"]                      # Extruir: el símbolo (caja + flecha) en vez del resultado
        assert pm("empalme_3d") == simple["empalme_3d"] and pm("pulsar_tirar") == simple["pulsar_tirar"]
        v.abrir_caja_herramientas()
        assert v.caja.titulo.text() == "ATAJOS DE DISEÑO" and v.caja.simples.isHidden()
        v.caja.cerrar()
    finally:
        v.close()


def test_los_nombres_de_la_caja_s_se_cortan_en_renglones_enteros_sin_depender_del_estilo():
    """Bug de la caja S (Windows): «Redondear un borde» salía «Redond… un borde»; ahora cada renglón entra entero."""
    from PySide6.QtCore import QSize
    from PySide6.QtGui import QFont, QFontMetrics
    from PySide6.QtWidgets import QApplication, QListWidget, QStyleOptionViewItem

    from omnicad.ui.caja_herramientas import _IconoArriba
    QApplication.instance() or QApplication([])
    vista = QListWidget()
    vista.setGridSize(QSize(98, 84))
    deleg = _IconoArriba(vista, envolver=True)
    for pt in (9, 12):                                     # el tamaño de siempre y uno más grande (pantallas con zoom)
        fm = QFontMetrics(QFont("Sans", pt))
        for clave in DESPUES:
            renglones = deleg._en_renglones(NOMBRES[clave], fm, 98 - 8).split("\n")
            assert " ".join(renglones) == NOMBRES[clave]
            assert all(fm.horizontalAdvance(r) <= 90 or " " not in r for r in renglones), (clave, renglones)
    fm = QFontMetrics(QFont("Sans", 12))
    assert len(deleg._en_renglones("Redondear un borde", fm, 90).split("\n")) >= 2
    vista.addItem(NOMBRES["empalme_3d"])
    op = QStyleOptionViewItem()
    deleg.initStyleOption(op, vista.model().index(0, 0))
    assert op.text == deleg._en_renglones(NOMBRES["empalme_3d"], op.fontMetrics, 90)

