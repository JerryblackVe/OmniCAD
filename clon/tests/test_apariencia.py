"""Recorridos de Apariencia con QSettings y carpeta de temas aislados."""
import json

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QSettings, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad.api import espacio_trabajo as espacio
from omnicad.ui import colores_boceto as cb
from omnicad.ui import estilo_asas, temas
from omnicad.ui.preferencias import DEFECTOS, PAGINAS, DialogoPreferencias, Preferencias


@pytest.fixture
def prefs(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setenv("OMNICAD_TEMAS_DIR", str(tmp_path / "temas"))
    temas.activar(temas.DEFECTO)
    yield Preferencias(QSettings(str(tmp_path / "persona.ini"), QSettings.IniFormat))
    for dlg in app.topLevelWidgets():
        if isinstance(dlg, DialogoPreferencias):
            dlg.close()
            dlg.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    cb.aplicar(DEFECTOS)
    estilo_asas.aplicar(DEFECTOS)
    temas.configurar_lienzo(DEFECTOS)
    temas.activar(temas.DEFECTO)


def test_un_lugar_para_cada_ajuste_y_apertura_directa(prefs):
    paginas = [p for p in PAGINAS if p[1] == "apariencia"]
    assert [p[2] for p in paginas] == ["Mis temas", "Letras y tamaños", "Ventanas y botones", "Vista 3D",
                                       "Bocetos y medidas", "Selección y herramientas", "Planos y dibujos"]
    claves = [k for p in paginas for k, *_ in p[4] if k] + list(estilo_asas.CLAVES)
    assert len(claves) == len(set(claves))
    assert set(claves) == {*espacio.APARIENCIA, "general/tema"}
    for pagina, _, _, descripcion, filas in paginas:
        dlg = DialogoPreferencias(prefs, inicial=pagina)
        assert dlg.cabecera.text() == descripcion
        assert set(dlg.controles) == ({k for k, *_ in filas if k} or set(estilo_asas.CLAVES))
        if pagina in dlg.paginas_visuales:
            panel = dlg.paginas_visuales[pagina]
            for i, grupo in enumerate(panel.grupos.values()):
                panel.selector.setCurrentIndex(i)
                assert len(grupo) <= 5      # UX-5: máximo 5 campos visibles por grupo
                assert sum(not f.isHidden() for f in panel.formularios) == 1
        dlg.reject()
        dlg.deleteLater()


def test_buscar_sin_tildes_y_tocar_el_numero_llevan_al_control(prefs):
    dlg = DialogoPreferencias(prefs)
    dlg.show()
    dlg.activateWindow()
    assert QTest.qWaitForWindowActive(dlg)
    dlg.buscar.setFocus()
    dlg.buscar.setText("trazo del simbolo")
    QApplication.processEvents()
    pagina = dlg.paginas_visuales["colores_boceto"]
    assert dlg.pila.currentWidget() is pagina and dlg.controles[cb.clave("simbolo")].isVisible()
    assert dlg.buscar.hasFocus()
    mini = pagina.mini
    mini.grab()
    QTest.mouseClick(mini, Qt.LeftButton, pos=QPoint(round(mini.width() * .44), 130))
    assert dlg.controles[cb.clave("cota")].boton.hasFocus()
    pagina.enlace.click()
    assert dlg.controles["boceto/fuente_cotas"].isVisible()


def test_aplicar_seguido_de_cancelar_vuelve_a_lo_confirmado(prefs):
    dlg = DialogoPreferencias(prefs, inicial="vista_3d")
    controles = dlg.controles
    controles["vista/efecto_sombra_suelo"].setChecked(True)
    assert prefs["vista/efecto_sombra_suelo"] and "graficos/preset" not in controles
    cambios = {"lienzo/cota_color": "#012345", "asas/flechas_color": "#225533",
               "interfaz/fondo_visor": "#ffffff", "interfaz/color_panel": "#151515"}
    for k, valor in cambios.items():
        controles[k].setValue(valor)
    assert dlg._aplicar()
    for k in cambios:
        controles[k].setValue("#333333")
    controles["vista/efecto_sombra_suelo"].setChecked(False)
    dlg.reject()
    assert prefs["vista/efecto_sombra_suelo"] and all(prefs[k] == v for k, v in cambios.items())
    assert cb.hex("cota_linea") == "#012345" and temas.colores_lienzo()[0] == "#ffffff"
    assert QColor.fromRgbF(*estilo_asas.rgb("flechas")).name() == "#225533"


def test_lectura_comoda_respeta_fuentes_y_colores(prefs):
    prefs["interfaz/color_borde"] = "#901234"
    prefs["interfaz/fuente_cubo"] = "Arial"
    prefs["interfaz/tamano_cubo"] = 135
    dlg = DialogoPreferencias(prefs, inicial="letras")
    dlg.controles["interfaz/tamano_pct"].setValue(135)
    assert temas.letra("cotas", 10, temas.tipografia_de(prefs)).pointSizeF() == 13.5
    perfil = dlg.controles["interfaz/perfil"]
    perfil.setCurrentIndex(perfil.findData("lectura_comoda"))
    tip = temas.tipografia_de(prefs)
    assert prefs["interfaz/color_borde"] == "#901234"
    assert temas.letra("cubo", 10, tip).family() == "Arial"
    assert temas.letra("cubo", 10, tip).pointSizeF() == 13.5
    assert temas.letra("vista", 10, tip).pointSizeF() == 12
    assert temas.letra("cotas", 10, tip).pointSizeF() == 12


def test_json_visual_aislado_e_invalido_no_aplica_a_medias(prefs, tmp_path):
    ruta = tmp_path / "apariencia.json"
    dlg = DialogoPreferencias(prefs, inicial="mis_temas")
    dlg.controles["interfaz/tamano_pct"].setValue(121)
    dlg.controles[cb.clave("luz")].setValue("#f0eedd")
    assert dlg._guardar_config_json(ruta)
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    assert not {"cinta", "atajos", "catalogo", "iconos"} & datos.keys()
    assert "interfaz/modo" not in datos["preferencias"]
    assert espacio.leer_apariencia(datos)["interfaz/tamano_pct"] == 121
    dlg.reject()
    otro = DialogoPreferencias(prefs, inicial="mis_temas")
    assert prefs["interfaz/tamano_pct"] == 100
    datos.update(atajos={}, cinta={}, catalogo={})
    datos["preferencias"].update({"interfaz/modo": "experto", "lienzo/luz_color": "mal"})
    ruta.write_text(json.dumps(datos), encoding="utf-8")
    assert otro._cargar_config_json(ruta) is None and prefs["interfaz/tamano_pct"] == 100
    datos["preferencias"]["lienzo/luz_color"] = "#fedcba"
    ruta.write_text(json.dumps(datos), encoding="utf-8")
    assert otro._cargar_config_json(ruta) and prefs["interfaz/tamano_pct"] == 121
    assert cb.hex("luz") == "#fedcba" and prefs["interfaz/modo"] == "simple"
    assert all(not prefs.q.contains(k) for k in ("cinta/personal", "atajos/teclas", "cinta/catalogo"))
    assert not hasattr(otro, "aviso_espacio")


def test_tema_guardado_actualizado_predeterminado_y_de_fabrica(prefs):
    dlg = DialogoPreferencias(prefs, inicial="mis_temas")
    dlg.controles["interfaz/tamano_pct"].setValue(125)
    ruta = dlg._guardar_tema("Mi tema")
    assert ruta.is_file() and dlg.guardar_cambios.isEnabled()
    dlg.controles[cb.clave("malla")].setValue("#001122")
    assert dlg._guardar_tema(actualizar=True) == ruta
    propio = dlg.tema_actual()
    combo = dlg.controles["general/tema"]
    combo.setCurrentIndex(combo.findData("claro_moderno"))
    dlg.controles["interfaz/tamano_pct"].setValue(85)
    dlg.controles[cb.clave("malla")].setValue("")
    combo.setCurrentIndex(combo.findData(propio))
    assert prefs["interfaz/tamano_pct"] == 125 and cb.hex("malla") == "#001122"
    dlg._hacer_predeterminado()
    assert dlg._aplicar()
    dlg.reject()
    prefs["interfaz/tamano_pct"] = 90
    nueva = Preferencias(QSettings(prefs.q.fileName(), QSettings.IniFormat))
    nueva.apariencia_inicial()
    assert nueva["general/tema"] == propio and nueva["interfaz/tamano_pct"] == 125
    fin = DialogoPreferencias(nueva, inicial="mis_temas")
    fin._restablecer_apariencia()
    assert fin._aplicar()
    assert nueva["general/tema"] == temas.DEFECTO and nueva[cb.clave("malla")] == ""
    assert not nueva.q.contains("apariencia/predeterminada") and ruta.exists()


def test_el_grosor_de_lineas_y_cotas_escala_lo_pintado(prefs):
    from omnicad.nucleo import geometria as g
    from omnicad.restricciones import Boceto
    from omnicad.timeline.parametros import TablaParametros
    from omnicad.ui.editor_boceto import Lienzo

    temas.activar_grosores({"lineas": 9999, "cotas": "mucho"})
    assert (temas.grosor("lineas"), temas.grosor("cotas")) == (3.0, 1.0)    # se acota y lo raro vuelve a 100
    temas.activar_grosores()
    dlg = DialogoPreferencias(prefs, inicial="colores_boceto")
    panel = dlg.paginas_visuales["colores_boceto"]
    nombres = list(panel.grupos)
    panel.selector.setCurrentIndex(nombres.index("Líneas y puntos"))
    dlg.controles["boceto/grosor_lineas_pct"].setValue(200)
    panel.selector.setCurrentIndex(nombres.index("Medidas (cotas)"))
    dlg.controles["boceto/grosor_cotas_pct"].setValue(300)
    assert prefs["boceto/grosor_lineas_pct"] == 200 and prefs["boceto/grosor_cotas_pct"] == 300
    temas.activar_grosores(temas.grosores_de(prefs))
    assert (temas.grosor("lineas"), temas.grosor("cotas")) == (2.0, 3.0)
    b = Boceto()
    lid = b.agregar_linea((0, 0), (60, 40))
    lz = Lienzo(b, TablaParametros().evaluar, plano=g.Plano("XY"))
    try:
        assert lz._color_curva(b.curvas[lid], frozenset(), frozenset())[1] == 4.0   # libre: 2 px × 200 %
    finally:
        lz.deleteLater()
        temas.activar_grosores()
    dlg.reject()
    assert prefs["boceto/grosor_lineas_pct"] == 100 and prefs["boceto/grosor_cotas_pct"] == 100


def test_la_barra_de_espera_aparece_al_cambiar_el_tema_y_se_oculta(prefs):
    dlg = DialogoPreferencias(prefs, inicial="mis_temas")
    dlg.show()
    assert not dlg.espera.isVisible()
    combo = dlg.controles["general/tema"]
    combo.setCurrentIndex(combo.findData("claro_moderno"))
    assert dlg.espera.isVisible() and dlg.barra_espera.maximum() == 0      # indeterminada: no hay % que contar
    dlg.mostrar_espera(False)
    assert not dlg.espera.isVisible()
    dlg.reject()
    dlg.deleteLater()


@pytest.mark.parametrize("fondo", ["#78988d", "#ffffff", "#111111"])
def test_contraste_del_numero_y_del_simbolo(prefs, fondo):
    cb.aplicar({**DEFECTOS, cb.clave("cota"): fondo, cb.clave("simbolo"): fondo})
    assert temas.razon_contraste(fondo, cb.fondo_cota(fondo, cb.hex("cota"))) >= 4.5
    assert temas.razon_contraste(fondo, cb.tinta_simbolo(fondo)) >= 4.5


def test_color_de_pantalla_no_sale_en_la_impresion(prefs):
    from omnicad.ui.dibujo import Pintura
    cb.aplicar({**DEFECTOS, cb.clave("tinta_dibujo"): "#cc1122", cb.clave("texto_dibujo"): "#3322aa"})
    ruta = QPainterPath()
    ruta.addRect(0, 0, 6, 6)
    pieza = Pintura([])
    pieza.rellenos = {"trazo": ruta}
    pieza.textos = [(10, 0, 1, 0, 0, ruta)]
    for pantalla, tintas in ((True, ["#cc1122", "#3322aa"]), (False, ["#000000", "#000000"])):
        imagen = QImage(20, 10, QImage.Format_RGB32)
        imagen.fill(Qt.white)
        with QPainter(imagen) as pintor:
            pieza.pintar(pintor, pantalla=pantalla)
        assert [imagen.pixelColor(x, 2).name() for x in (2, 12)] == tintas
        assert imagen.pixelColor(19, 9).name() == "#ffffff"


@pytest.mark.parametrize("antes,aplicado,despues", [(100, 110, 115), (120, 130, 135)])
def test_b1175_cancelar_tras_aplicar_conserva_el_tamano_aplicado(prefs, antes, aplicado, despues):
    prefs["interfaz/tamano_pct"] = antes
    dlg = DialogoPreferencias(prefs, inicial="letras")
    dlg.controles["interfaz/tamano_pct"].setValue(aplicado)
    assert dlg._aplicar() and prefs["interfaz/tamano_pct"] == aplicado
    dlg.controles["interfaz/tamano_pct"].setValue(despues)
    dlg.reject()
    assert prefs["interfaz/tamano_pct"] == aplicado
    dlg2 = DialogoPreferencias(prefs, inicial="letras")          # sin la última edición
    dlg2.controles["interfaz/tamano_pct"].setValue(aplicado + 5)
    assert dlg2._aplicar()
    dlg2.reject()
    assert prefs["interfaz/tamano_pct"] == aplicado + 5
