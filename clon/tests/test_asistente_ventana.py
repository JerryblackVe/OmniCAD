"""El Asistente como ventana (P-675…P-677, B-2535, B-2538, B-2543): suelta o pegada, IA · modelo · cuánto piensa,
la tarjeta «Falta elegir una IA» y la clave. Ventana real offscreen, programas y llavero de mentira: ni red ni gasto.
La clave de las pruebas es FALSA y se busca en todo lo que se escribe."""
import json
import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QRect, QSettings, Qt  # noqa: E402
from PySide6.QtGui import QDesktopServices, QGuiApplication  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QLabel, QLineEdit  # noqa: E402

from omnicad import api, llavero  # noqa: E402
from omnicad.asistente import config, modelos  # noqa: E402

CLAVE = "sk-FALSA-clave-de-prueba-7f3a9c"


@pytest.fixture
def mundo(tmp_path, monkeypatch):
    """Una PC sin nada: ni programas de IA, ni claves, ni llavero. `mundo.clis` agrega programas."""
    clis = {t: None for t in config.AGENTES_LOCALES}
    monkeypatch.setattr(modelos, "detectar_clis", lambda rutas=None: dict(clis))
    monkeypatch.setattr(modelos, "modelos_disponibles", lambda p, *a, **k: {
        "modelos": ["fable", "opus", "sonnet"], "variantes": {}, "motivo": "", "fabrica": ""})
    for v in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("OMNICAD_ASISTENTE_DIR", str(tmp_path / "chats"))
    llavero._sesion.clear()
    llavero._leidas.clear()
    yield clis
    llavero._sesion.clear()
    llavero._leidas.clear()


@pytest.fixture
def abrir(mundo, tmp_path):
    from PySide6.QtWidgets import QApplication

    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    QApplication.instance() or QApplication([])
    ventanas = []

    def abrir(**prefs):
        p = Preferencias(QSettings(str(tmp_path / "prefs.ini"), QSettings.IniFormat))
        p["general/registro_uso"] = True
        for k, v in prefs.items():
            p[f"asistente/{k}"] = v
        ventana = VentanaPrincipal(prefs=p)
        ventanas.append(ventana)
        ventana.resize(1200, 800)
        ventana.show()
        ventana.mostrar_asistente(True)
        panel = ventana.asistente
        for _ in range(200):
            if panel.seccion.rutas is not None:
                break
            QTest.qWait(10)
        QTest.qWait(30)
        return panel

    yield abrir
    for v in ventanas:
        for pestana in v._pestanas:
            pestana.doc.modificado = False
        v.close()
        v.deleteLater()
    QTest.qWait(1)


def clic(w):
    QTest.mouseClick(w, Qt.LeftButton)
    QTest.qWait(20)


def test_abre_suelta_se_pega_se_suelta_y_recuerda_donde_quedo(abrir):
    p = abrir()
    assert p.isFloating() and p.barra.b_pegar.text() == "Pegar"
    assert p.titleBarWidget() is p.barra                              # sin barra blanca del sistema (B-2542)
    p.move(120, 90)
    p.resize(420, 500)
    QTest.qWait(30)
    donde = p.geometry()
    clic(p.barra.b_pegar)
    assert not p.isFloating() and p.barra.b_pegar.text() == "Soltar" and p.ventana.prefs["asistente/ventana_suelta"] is False
    assert p.width() <= 340
    clic(p.barra.b_pegar)
    assert p.isFloating() and p.geometry() == donde
    clic(p.barra.b_cerrar)
    assert not p.isVisible() and not p.ventana.acciones["asistente"].isChecked()
    otra = abrir()                                                    # otra sesión de la app
    assert otra.isFloating() and otra.geometry() == donde


def test_arrastrar_la_barra_mueve_la_ventana_sin_pegarla(abrir):
    p = abrir()
    p.move(300, 200)
    QTest.qWait(30)
    antes = p.pos()
    titulo = p.barra.titulo
    en = QPoint(10, 8)
    QTest.mousePress(titulo, Qt.LeftButton, Qt.NoModifier, en)
    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication
    for paso in (20, 60, 100):
        punto = titulo.mapTo(p, en) + QPoint(paso, paso)
        QApplication.sendEvent(p, QMouseEvent(QEvent.MouseMove, punto, p.mapToGlobal(punto), Qt.LeftButton,
                                              Qt.LeftButton, Qt.NoModifier))
    QTest.mouseRelease(p, Qt.LeftButton, Qt.NoModifier, titulo.mapTo(p, en) + QPoint(100, 100))
    QTest.qWait(30)
    assert p.isFloating() and p.pos() != antes


def test_si_la_pantalla_ya_no_esta_vuelve_a_la_vista(abrir):
    p = abrir(ventana_lugar="9000,7000,410,640")
    pantalla = QGuiApplication.primaryScreen().availableGeometry()
    assert pantalla.contains(QRect(p.pos(), p.size()).center())


def test_pc_sin_nada_muestra_la_tarjeta_y_como_se_instala(abrir, monkeypatch):
    abiertas = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: abiertas.append(url.toString()) or True)
    p = abrir()
    t = p.tarjeta_ia
    assert t.isVisible() and "no encontré ninguna" in t.frase.text()
    assert not p.b_enviar.isEnabled() and "falta elegir una IA" in p.b_enviar.toolTip()
    assert not any(b.isEnabled() for b in p.seccion.chips.values())
    assert not p.sugerencias.isVisible()
    for tipo in config.AGENTES_LOCALES:
        clic(t.filas[tipo].boton)
    assert [u.split("/")[2] for u in abiertas] == ["code.claude.com", "learn.chatgpt.com", "opencode.ai"]


def test_buscar_de_nuevo_encuentra_el_programa_recien_instalado(abrir, mundo, monkeypatch):
    monkeypatch.setattr(config, "proveedor_por_defecto",      # quien nunca eligió: el primero que haya
                        lambda rutas=None: "claude_code" if mundo["claude_code"] else "anthropic")
    p = abrir()
    mundo["claude_code"] = "/x/claude"
    clic(p.tarjeta_ia.b_buscar)
    for _ in range(100):
        if not p.tarjeta_ia.isVisible():
            break
        QTest.qWait(10)
    assert p.seccion.proveedor == "claude_code" and not p.tarjeta_ia.isVisible() and p.b_enviar.isEnabled()
    assert p.sugerencias.isVisible()
    clic(p.sugerencias.findChildren(type(p.b_enviar))[0])
    assert p.campo.toPlainText() == "Hacé una caja de 40 × 30 × 20"


def test_elegir_ia_modelo_y_cuanto_piensa_guarda_lo_de_preferencias(abrir, mundo):
    mundo.update(claude_code="/x/claude", codex="/x/codex")
    p = abrir(proveedor="claude_code")
    s = p.seccion
    assert [s.ia.itemText(i) for i in range(3)] == ["Claude Code ✓", "Codex", "OpenCode — no instalado"]
    assert not s.ia.model().item(2).isEnabled()
    for _ in range(100):
        if s.modelo.findData("opus") >= 0:
            break
        QTest.qWait(10)
    s.modelo.setCurrentIndex(s.modelo.findData("opus"))
    s.modelo.activated.emit(s.modelo.currentIndex())
    clic(s.chips["high"])
    prefs = p.ventana.prefs
    assert (prefs["asistente/modelo"], prefs["asistente/variante"]) == ("opus", "high")
    s.ia.setCurrentIndex(s.ia.findData("codex"))
    s.ia.activated.emit(s.ia.currentIndex())
    assert (prefs["asistente/proveedor"], prefs["asistente/modelo"]) == ("codex", "")
    assert prefs["asistente/modelo_claude_code"] == "opus"
    s.ia.setCurrentIndex(s.ia.findData("claude_code"))
    s.ia.activated.emit(s.ia.currentIndex())
    assert (prefs["asistente/modelo"], prefs["asistente/variante"]) == ("opus", "high") and s.chips["high"].isChecked()
    p.actualizar_cabecera()                                           # lo que cambie Preferencias se ve acá
    prefs["asistente/variante"] = "max"
    p.actualizar_cabecera()
    assert not any(b.isChecked() for b in s.chips.values()) and "max" in s.nota.text()


def test_lo_que_una_ia_no_acepta_queda_gris_con_su_motivo(abrir):
    p = abrir(proveedor="local")
    assert not any(b.isEnabled() for b in p.seccion.chips.values())
    assert all(b.toolTip().startswith("No disponible") for b in p.seccion.chips.values())
    assert p.seccion.nota.text().startswith("No disponible")


def textos_escritos(carpeta):
    return {r: r.read_bytes() for r in Path(carpeta).rglob("*") if r.is_file()}


def test_pegar_la_clave_no_la_deja_en_ningun_lado(abrir, tmp_path, caplog, capfd):
    caplog.set_level(0)
    p = abrir()
    t = p.tarjeta_ia
    clic(t.fila_clave.boton)
    assert t.clave.isVisible() and t.clave.echoMode() == QLineEdit.Password
    t.servicio.setCurrentIndex(t.servicio.findData("openai"))
    QTest.keyClicks(t.clave, "mala")
    clic(t.b_guardar)
    assert t.error.isVisible() and "mala" not in t.error.text()
    t.clave.clear()
    QTest.keyClicks(t.clave, CLAVE)
    QTest.keyClick(t.clave, Qt.Key_Return)
    assert t.clave.text() == "" and not t.isVisible()
    assert p.seccion.proveedor == "openai" and llavero.leer("openai") == CLAVE
    assert p.seccion.estado_clave.text() == "Clave solo hasta cerrar OmniCAD."      # sin llavero: se avisa
    chat = [w.text() for w in p.lista.findChildren(QLabel)]
    assert any("Sin llavero" in x for x in chat) and p.b_enviar.isEnabled()
    proveedor = config.crear_proveedor({"proveedor": "openai"})
    assert proveedor.clave == CLAVE
    with pytest.raises(Exception) as e:                               # no se desvía a otra dirección
        config.crear_proveedor({"proveedor": "openai", "base_url": "http://localhost:9/v1"})
    assert CLAVE not in str(e.value)
    local = config.crear_proveedor({"proveedor": "local", "base_url": "http://localhost:9/v1"})
    assert local.clave is None
    # en todo lo escrito: preferencias, historial, chat, globos, la herramienta, salida y registro
    p.ventana.prefs.q.sync()
    assert all(CLAVE.encode() not in datos for datos in textos_escritos(tmp_path).values())
    visibles = chat + [w.text() for w in p.findChildren(QLabel)] + [w.toolTip() for w in p.findChildren(QLabel)]
    assert not any(CLAVE in x for x in visibles)
    from omnicad import api
    r = api.llamar(api.Sesion(), "get_assistant_config")
    assert CLAVE not in json.dumps(r)
    salida = capfd.readouterr()
    assert CLAVE not in salida.out + salida.err + caplog.text
    clic(p.seccion.b_borrar)
    assert llavero.leer("openai") is None and t.isVisible()


def test_los_plugins_y_el_registro_de_uso_no_ven_la_clave(abrir, tmp_path, monkeypatch):
    from omnicad import sdk_proceso
    monkeypatch.setenv("OMNICAD_REGISTRO_DIR", str(tmp_path / "registro"))
    p = abrir()
    p.tarjeta_ia.pedir_clave("anthropic")
    QTest.keyClicks(p.tarjeta_ia.clave, CLAVE)
    clic(p.tarjeta_ia.b_guardar)
    assert llavero.leer("anthropic") == CLAVE
    assert CLAVE not in json.dumps(sdk_proceso._entorno())            # el de los plugins
    assert CLAVE not in json.dumps(dict(os.environ))                  # no se exporta: ni a los CLI ni a sus hijos
    QTest.qWait(200)
    p.ventana.close()
    assert textos_escritos(tmp_path / "registro"), "el registro de uso tenía que estar prendido"
    assert all(CLAVE.encode() not in datos for datos in textos_escritos(tmp_path).values())


def test_el_atajo_cierra_la_ventana_suelta_y_la_vuelve_a_abrir_con_el_foco_en_el_campo(abrir):
    p = abrir()
    assert p.isFloating()
    for visible in (False, True):
        QTest.keyClick(p.campo if not visible else p.ventana, Qt.Key_A, Qt.ControlModifier | Qt.ShiftModifier)
        QTest.qWait(50)
        assert p.isVisible() is visible
    assert p.focusWidget() is p.campo              # la ventana suelta tiene su propio foco


def test_la_tarjeta_de_plan_entra_en_el_panel_angosto(abrir):
    from PySide6.QtWidgets import QBoxLayout

    from omnicad.ui.asistente import _Tarjeta
    p = abrir(ventana_suelta=False)
    t = p._agregar(_Tarjeta("Plan", [], lambda si: None))
    for ancho, direccion in ((300, QBoxLayout.LeftToRight), (120, QBoxLayout.TopToBottom)):
        t.setFixedWidth(ancho)
        QTest.qWait(30)
        assert t.botones.direction() == direccion


def test_cambiar_de_ia_no_borra_la_direccion_propia_y_una_ruta_nueva_se_busca(abrir, mundo):
    p = abrir(proveedor="local", base_url="http://localhost:1234/v1")
    p.seccion.elegir("openai")
    assert p.ventana.prefs["asistente/base_url"] == ""
    p.seccion.elegir("local")
    assert p.ventana.prefs["asistente/base_url"] == "http://localhost:1234/v1"
    mundo["codex"] = "/y/codex"                                       # escrita en Preferencias
    p.ventana.prefs["asistente/ruta_codex"] = "/y/codex"
    p.actualizar_cabecera()
    for _ in range(100):
        if p.seccion.rutas["codex"]:
            break
        QTest.qWait(10)
    assert p.seccion.lista("codex")


def test_cancelar_justo_al_terminar_igual_vuelve_atras():
    from omnicad.asistente.proveedores.base import ProveedorFalso, Respuesta
    from omnicad.ui.asistente import _Trabajo
    herramientas = type("H", (), {"modo": "hacer", "definiciones": lambda self: []})()
    t = _Trabajo(ProveedorFalso([Respuesta("listo")]), [], None, herramientas, "", 0)
    visto = []
    t.termino.connect(visto.append)
    t.cancelado = lambda: False          # el bucle no llegó a enterarse
    t.cancelar.set()
    t.correr()
    assert visto[0]["motivo"] == "cancelado"


def test_la_primera_vez_se_abre_sin_tapar_el_cubo_ni_la_barra_de_vista(abrir):
    panel = abrir()
    ventana, area = panel.ventana, panel.ventana.area
    ventana.resize(1366, 768)
    QTest.qWait(30)
    ventana.prefs["asistente/ventana_lugar"] = ""
    panel.poner_suelta(True)
    QTest.qWait(30)
    lugar = panel.geometry()                 # la real: Qt la agranda si no entra el contenido
    for w in (area.viewcube, ventana.barra_nav, area.menu_vista.barra):
        assert not lugar.intersects(QRect(w.mapToGlobal(w.rect().topLeft()), w.size())), w.objectName()


def test_la_tarjeta_de_ver_adentro_no_queda_debajo_del_asistente(abrir):
    """P-652 (captura de Gerardo): el Asistente suelto tapaba «Salir» y media tarjeta."""
    panel = abrir()
    ventana, m = panel.ventana, panel.ventana.menu_vista
    ventana.resize(1366, 768)
    assert api.llamar(api.Sesion(ventana.doc), "create_box", {"length": 20, "width": 20, "height": 10})["ok"]
    ventana._actualizar()
    panel.poner_suelta(True)
    m.poner("adentro")
    QTest.qWait(30)

    def en_pantalla(w):
        return QRect(w.mapToGlobal(w.rect().topLeft()), w.size())
    sola = en_pantalla(m.tarjeta)
    panel.move(sola.center())                         # la persona lo arrastra encima
    QTest.qWait(30)
    assert not panel.geometry().intersects(en_pantalla(m.tarjeta)) and m.tarjeta.isVisible()
    panel.move(sola.left(), sola.bottom() + 40)       # al sacarlo, la tarjeta vuelve a su lugar
    QTest.qWait(30)
    assert en_pantalla(m.tarjeta) == sola


def test_el_nombre_del_modelo_va_sin_el_prefijo_repetido(abrir):
    """P-654: «opencode/muse-ember-1…» salía cortado; lo que se guarda y se manda sigue siendo el nombre entero."""
    s = abrir().seccion
    s.prefs["asistente/proveedor"] = "opencode"
    s.prefs["asistente/modelo"] = "opencode/muse-ember-1.0"
    s._mostrar_modelos()
    assert s.modelo.currentText() == "muse-ember-1.0" and s.modelo.currentData() == "opencode/muse-ember-1.0"


def test_los_gratis_de_opencode_en_gris_y_el_error_una_sola_vez(abrir):
    """P-655 (Gerardo: «hay que revisar bien la conexión con opencode»)."""
    panel = abrir()
    s = panel.seccion
    s.prefs["asistente/proveedor"], s.prefs["asistente/modelo"] = "opencode", ""
    s._pedido = ("opencode", "", "", "")
    s._lista = {"modelos": ["openai/x", "opencode/beam-free"], "variantes": {}, "no_van": ["opencode/beam-free"], "motivo": ""}
    s._mostrar_modelos()
    assert "/connect" not in s.nota.text()
    s._lista["modelos"] = s._lista["no_van"]                 # usuario nuevo, sin cuenta: qué hacer
    s._mostrar_modelos()
    assert "/connect" in s.nota.text()
    s._lista["modelos"] = ["openai/x", "opencode/beam-free"]
    s._mostrar_modelos()
    modelo = s.modelo.model()
    gris = s.modelo.findData("opencode/beam-free")
    assert modelo.item(1).isEnabled() and not modelo.item(gris).isEnabled() and not modelo.item(gris - 1).isEnabled()
    assert "No disponible" in s.modelo.itemData(gris, Qt.ToolTipRole)
    dichos = []
    panel._agregar_texto = lambda texto, rol="": dichos.append(texto) or QLabel()
    panel._error_dicho = None
    panel._decir_error("OpenCode: Free usage limit reached. Free models work in OpenCode", "OpenCode", "opencode")
    panel._decir_error("Free usage limit reached", "OpenCode", "opencode")
    panel._evento("aviso", "OpenCode no deja usar este modelo gratis desde OmniCAD.")
    assert len(dichos) == 1 and "no deja usar este modelo gratis" in dichos[0]
