# -*- coding: utf-8 -*-
"""P-261: el Asistente detecta solo Claude Code, Codex y OpenCode (rutas y modelos) en las carpetas típicas de Windows y
Linux, aunque no estén en el PATH. En Linux los CLI simulados son guiones reales que se ejecutan; Windows se simula."""
import gc
import json
import os
import sys
import time

import pytest

from omnicad.asistente import config, modelos  # config primero: evita el ciclo con agente_local
from omnicad.asistente.proveedores import agente_local

solo_posix = pytest.mark.skipif(os.name == "nt", reason="los CLI simulados son guiones de sh")
OPENCODE = ('Migrando la base de datos {una vez}...\n\x1b[2mopencode/big-pickle\x1b[0m\n{\n  "variants": {"high": {}}\n}\n'
            'openai/gpt-6.1-sol\n{\n  "variants": {}\n}\n')
CODEX = "aviso: actualizá codex\n" + json.dumps({"models": [{"slug": "gpt-6.1-sol", "visibility": "list"}]})


@pytest.fixture(autouse=True)
def _dialogos_destruidos_en_este_hilo():
    """Un diálogo de Preferencias SIN ventana madre (los de estas pruebas; la app siempre le pone una) queda en un ciclo:
    si lo recoge la basura desde otro hilo, Qt se cae con un segmentation fault en una prueba cualquiera de después."""
    yield
    gc.collect()


@pytest.fixture
def casa(monkeypatch, tmp_path):
    """Una PC vacía: casa propia, PATH vacío y solo las carpetas típicas de la casa (las del sistema, no)."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("PATH", "")
    for v in ("CODEX_HOME", "CLAUDE_CONFIG_DIR", "OMNICAD_PROVEEDOR_DEFECTO"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setattr(agente_local, "CARPETAS_LINUX", tuple(c for c in agente_local.CARPETAS_LINUX if c[0] == "~"))
    monkeypatch.setattr(modelos, "_memoria", {})
    return tmp_path


def poner(carpeta, nombre, cuerpo="exit 0", interprete="/bin/sh"):
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / nombre
    ruta.write_text(f"#!{interprete}\n{cuerpo}\n", encoding="utf-8")
    ruta.chmod(0o755)
    return str(ruta)


def imprime(texto):
    return "printf '%s' '" + texto + "'"


@solo_posix
def test_linux_detecta_los_tres_fuera_del_path_y_lista_sus_modelos(casa):
    claude = poner(casa / ".local" / "bin", "claude")
    poner(casa / ".nvm" / "versions" / "node" / "v9.0.0" / "bin", "codex", "exit 1")
    codex = poner(casa / ".nvm" / "versions" / "node" / "v22.1.0" / "bin", "codex", imprime(CODEX))
    # como los de npm: «#!/usr/bin/env node», con el intérprete al lado (solo anda si su carpeta va en el PATH)
    poner(casa / ".opencode" / "bin", "mi-node", 'exec /bin/sh "$@"')
    opencode = poner(casa / ".opencode" / "bin", "opencode", imprime(OPENCODE), "/usr/bin/env mi-node")
    (casa / ".claude").mkdir()
    (casa / ".claude" / "settings.json").write_text('{"model": "claude-mio"}', encoding="utf-8")

    assert modelos.detectar_clis() == {"claude_code": claude, "codex": codex, "opencode": opencode}
    r = modelos.modelos_disponibles("claude_code")
    assert r["fabrica"] == "claude-mio" and r["modelos"][-1] == "claude-mio" and "claude-fable-5-2" in r["modelos"]
    assert modelos.modelos_disponibles("codex")["modelos"] == ["gpt-6.1-sol"]
    r = modelos.modelos_disponibles("opencode")
    assert r["variantes"] == {"opencode/big-pickle": ["high"], "openai/gpt-6.1-sol": []} and r["motivo"] == ""


@solo_posix
def test_opencode_sin_verbose_lista_los_nombres(casa):
    poner(casa / ".opencode" / "bin", "opencode",
          'if [ "$2" = --verbose ]; then echo "error: unknown option --verbose" >&2; exit 1; fi\n'
          "printf 'opencode/a\\nopenai/b\\n'")
    assert modelos.modelos_disponibles("opencode")["modelos"] == ["opencode/a", "openai/b"]


@solo_posix
def test_un_cli_colgado_se_corta_con_todo_su_arbol(casa, monkeypatch):
    marca = casa / "sobrevivio"
    poner(casa / ".opencode" / "bin", "opencode", f"(/bin/sleep 3; echo si > '{marca}') &\n/bin/sleep 30")
    monkeypatch.setattr(modelos, "ESPERA", 1)
    t = time.monotonic()
    r = modelos.modelos_disponibles("opencode")
    assert time.monotonic() - t < 10 and r["modelos"] == [] and r["motivo"] == "OpenCode no respondió en 1 s"
    time.sleep(3)
    assert not marca.exists()          # el nieto murió con el padre


def test_windows_carpetas_tipicas(monkeypatch, tmp_path):
    """Las rutas reales de Windows: npm global, instaladores propios, WinGet y la extensión de VS Code."""
    appdata, local, perfil = tmp_path / "Roaming", tmp_path / "Local", tmp_path / "perfil"
    esperadas = {"claude": appdata / "npm" / "claude.cmd", "opencode": appdata / "npm" / "opencode.cmd",
                 "codex": local / "OpenAI" / "Codex" / "bin" / "a1b2" / "codex.exe"}
    for ruta in esperadas.values():
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_bytes(b"")
    otras = [local / "Programs" / "OpenAI" / "Codex" / "bin", local / "Microsoft" / "WinGet" / "Links",
             local / "Microsoft" / "WindowsApps", perfil / ".local" / "bin", perfil / "scoop" / "shims",
             perfil / ".vscode" / "extensions" / "openai.chatgpt-1.2.0" / "bin" / "windows-x86_64"]
    for carpeta in otras:
        carpeta.mkdir(parents=True)

    def which(comando, path=None):                      # como el de Windows: con PATHEXT
        for carpeta in (path or "").split(os.pathsep):
            for ext in (".exe", ".cmd"):
                if carpeta and os.path.isfile(os.path.join(carpeta, comando + ext)):
                    return os.path.join(carpeta, comando + ext)
        return None

    for variable, valor in (("APPDATA", appdata), ("LOCALAPPDATA", local), ("USERPROFILE", perfil)):
        monkeypatch.setenv(variable, str(valor))
    for variable in ("ProgramData", "ProgramFiles", "NVM_SYMLINK"):
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setattr(agente_local.shutil, "which", which)
    monkeypatch.setattr(agente_local, "codex_de_la_store", lambda: "no hace falta")
    monkeypatch.setattr(agente_local.os, "name", "nt")
    carpetas = agente_local.carpetas_tipicas()
    encontrados = {t: agente_local.ejecutable(t) for t in config.AGENTES_LOCALES}
    monkeypatch.undo()                                  # os.name de vuelta antes de que pytest use pathlib
    assert {str(c) for c in otras} <= set(carpetas)
    assert encontrados == {"claude_code": str(esperadas["claude"]), "codex": str(esperadas["codex"]),
                           "opencode": str(esperadas["opencode"])}


def test_entorno_la_carpeta_del_cli_va_primera_solo_si_no_estaba(monkeypatch, tmp_path):
    monkeypatch.setenv("PATH", os.pathsep.join(["/a", "/b"]))
    assert agente_local.entorno_cli("/nvm/bin/codex")["PATH"].split(os.pathsep)[:3] == ["/nvm/bin", "/a", "/b"]
    assert agente_local.entorno_cli("/b/codex")["PATH"].split(os.pathsep)[:2] == ["/a", "/b"]      # su orden manda


def test_ruta_pegada_entre_comillas(tmp_path):
    assert agente_local.ejecutable("claude_code", f'"{sys.executable}"') == sys.executable


@solo_posix
def test_proveedor_por_defecto_es_el_primero_instalado(casa, tmp_path):
    from PySide6.QtCore import QSettings

    from omnicad import api
    from omnicad.ui import preferencias as pref

    assert config.proveedor_por_defecto() == "anthropic"
    opencode = poner(casa / ".opencode" / "bin", "opencode")
    assert config.proveedor_por_defecto() == "opencode"
    poner(casa / ".local" / "bin", "claude")
    assert config.proveedor_por_defecto() == "claude_code"
    prefs = pref.Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.Format.IniFormat))
    assert prefs["asistente/proveedor"] == "claude_code"
    prefs["asistente/proveedor"] = "openrouter"                      # lo elegido manda
    assert prefs["asistente/proveedor"] == "openrouter"
    r = api.llamar(api.Sesion(), "detect_assistant_clis", {})["result"]
    assert r["default_provider"] == "claude_code"
    assert r["clis"][2] == {"provider": "opencode", "installed": True, "path": opencode}
    assert r["clis"][1] == {"provider": "codex", "installed": False, "path": ""}


# ---------------------------------------------------------------- assistant_ask sin ventana y sin proveedor elegido
def test_assistant_ask_sin_elegir_usa_el_cli_sobre_una_copia_y_es_un_paso(monkeypatch, tmp_path):
    from PySide6.QtCore import QSettings

    from omnicad import api
    from omnicad.api import herramientas_asistente
    from omnicad.servidor_mcp.servidor import crear_servidor

    monkeypatch.delenv("OMNICAD_PROVEEDOR_DEFECTO", raising=False)
    ajustes = QSettings(str(tmp_path / "p.ini"), QSettings.Format.IniFormat)
    monkeypatch.setattr(herramientas_asistente, "_ajustes", lambda: ajustes)
    monkeypatch.setattr(modelos, "ejecutable", lambda t, ruta="": "/bin/opencode" if t == "opencode" else None)
    monkeypatch.setattr(agente_local, "ejecutable", lambda t, ruta="", **k: "/bin/opencode" if t == "opencode" else None)
    vistos = {}

    def correr(self, texto, sistema, modo, al_evento=None, cancelado=None, adjuntos=()):
        """El CLI y su MCP: el servidor real sin ventana sobre la copia, con la línea de comandos que armó el agente."""
        argv, extra = self.argumentos(modo, str(tmp_path), str(_sistema(tmp_path)))
        vistos["mcp"] = json.loads(extra["OPENCODE_CONFIG_CONTENT"])["mcp"]["omnicad"]["command"]
        sesion = api.Sesion()
        sesion.abrir(self.documento)
        servidor = crear_servidor(sesion, herramientas=vistos["mcp"][vistos["mcp"].index("--tools") + 1].split(","))
        servidor.guardar_en = self.documento
        if "create_box" in servidor.nombres:
            assert servidor.despachar("create_box", {"length": 10, "width": 10, "height": 10})["ok"]
        al_evento("texto", "listo")
        return {"motivo": "fin", "uso": {"entrada": 1, "salida": 2, "costo_usd": None}}

    monkeypatch.setattr(agente_local.AgenteLocal, "correr", correr)
    s = api.Sesion()
    r = api.llamar(s, "assistant_ask", {"prompt": "una caja"})
    assert r["ok"], r
    assert r["result"]["text"] == "listo" and len(s.doc.operaciones) == 1 and s.doc.ruta is None
    assert "--doc" in vistos["mcp"] and "--guardar-cambios" in vistos["mcp"]
    assert "--meta-tools" not in vistos["mcp"] and "vivo" not in vistos["mcp"]     # el modo limita lo que toca
    assert api.llamar(s, "undo", {})["ok"] and len(s.doc.operaciones) == 0         # todo el pedido, un paso
    r = api.llamar(s, "assistant_ask", {"prompt": "explicame", "mode": "explicar"})
    assert r["ok"] and len(s.doc.operaciones) == 0
    assert "create_box" not in vistos["mcp"][vistos["mcp"].index("--tools") + 1].split(",")


def _sistema(tmp_path):
    ruta = tmp_path / "sistema.md"
    ruta.write_text("sistema", encoding="utf-8")
    return ruta


def test_guardar_cambios_necesita_doc():
    from omnicad.servidor_mcp import principal
    with pytest.raises(SystemExit):
        principal.main(["--guardar-cambios"])


# ---------------------------------------------------------------- rutas de Codex en Windows
@pytest.mark.parametrize("donde", ["Roaming/npm/codex.cmd", "Local/Programs/codex/codex.exe",
                                   "Local/Programs/OpenAI Codex/bin/codex.exe", "Local/Microsoft/WindowsApps/codex.exe",
                                   "solo_en_el_path_del_registro/codex.cmd"])
def test_windows_codex_en_cada_lugar(monkeypatch, tmp_path, donde):
    exe = tmp_path / donde
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"")

    class Llave:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

    class Winreg:      # el PATH guardado: lo que vería «where codex» en una terminal nueva
        HKEY_CURRENT_USER, HKEY_LOCAL_MACHINE = 1, 2
        OpenKey = staticmethod(lambda raiz, clave: Llave())
        QueryValueEx = staticmethod(lambda llave, nombre: (str(tmp_path / "solo_en_el_path_del_registro"), 2))

    def which(comando, path=None):
        for carpeta in (path or "").split(os.pathsep):
            for ext in (".exe", ".cmd"):
                if carpeta and os.path.isfile(os.path.join(carpeta, comando + ext)):
                    return os.path.join(carpeta, comando + ext)
        return None

    monkeypatch.setitem(sys.modules, "winreg", Winreg)
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    monkeypatch.setattr(agente_local.shutil, "which", which)
    monkeypatch.setattr(agente_local, "codex_de_la_store", lambda: None)
    monkeypatch.setattr(agente_local.os, "name", "nt")
    hallado = agente_local.ejecutable("codex")
    monkeypatch.undo()
    assert hallado == str(exe)


# ---------------------------------------------------------------- Preferencias › Asistente IA
def _dialogo(app, tmp_path, rutas, monkeypatch):
    from PySide6.QtCore import QSettings

    from omnicad.ui import preferencias as pref
    monkeypatch.setattr(pref, "_ULTIMAS_RUTAS_CLI", None)
    monkeypatch.setattr(pref, "ejecutable", lambda tipo, ruta="": (ruta if ruta == "/mio/codex" else None) if ruta
                        else rutas.get(tipo))
    monkeypatch.setattr(modelos, "modelos_disponibles", lambda p, *a, **k: {
        "modelos": [] if p == "codex" else ["m1"], "fabrica": "", "variantes": {},
        "motivo": "no se encontró Codex en esta PC" if p == "codex" else ""})
    prefs = pref.Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.Format.IniFormat))
    dlg = pref.DialogoPreferencias(prefs, inicial="asistente")
    for _ in range(200):
        app.processEvents()
        if dlg._rutas is not None and dlg.b_modelos.isEnabled():
            break
        time.sleep(0.01)
    return prefs, dlg


@pytest.fixture
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_preferencias_detecta_solo_y_deja_en_gris_lo_que_no_esta(app, tmp_path, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    monkeypatch.delenv("OMNICAD_PROVEEDOR_DEFECTO", raising=False)
    rutas = {"claude_code": None, "codex": None, "opencode": "/bin/opencode"}
    monkeypatch.setattr(config.agente_local, "ejecutable", lambda t, *a, **k: rutas[t])
    prefs, dlg = _dialogo(app, tmp_path, rutas, monkeypatch)
    combo = dlg.controles["asistente/proveedor"]
    assert combo.currentData() == "opencode" and dlg.estado_modelos.text() == "1 modelo"
    i = combo.findData("codex")
    assert combo.itemText(i) == "Codex — No disponible: no instalado" and not combo.model().item(i).isEnabled()
    assert combo.model().item(combo.findData("opencode")).isEnabled()
    assert dlg.estado_clis.text() == "✗ Claude Code · ✗ Codex · ✓ OpenCode"
    assert not dlg.seccion_mas.abierta and not dlg.b_aplicar.isEnabled()
    campo = dlg.controles["asistente/ruta_codex"]
    assert campo.placeholderText() == "no se encontró en esta PC"
    dlg.show()
    dlg.activateWindow()
    QTest.mouseClick(dlg.seccion_mas.boton, Qt.LeftButton)          # escribir la ruta a mano lo habilita
    campo.setFocus()
    QTest.keyClicks(campo, "/mio/codex")
    QTest.keyClick(campo, Qt.Key_Tab)
    assert combo.model().item(i).isEnabled() and combo.itemText(i) == config.PROVEEDORES["codex"][0]
    combo.setCurrentIndex(i)
    for _ in range(200):
        app.processEvents()
        if dlg.b_modelos.isEnabled():
            break
        time.sleep(0.01)
    assert dlg.estado_modelos.text() == "✗ No disponible: no se encontró Codex en esta PC"
    assert len(dlg.estado_modelos.text()) <= 60
    largo = {"modelos": [], "fabrica": "", "variantes": {}, "motivo": "no se encuentra «codex» en «D:/una/ruta/larga/codex.exe»"}
    dlg._modelos_listos(dlg._pedido_modelos, largo)                   # ruta mal escrita: no dice «no respondió»
    assert dlg.estado_modelos.text() == "✗ No disponible: Codex no está en la ruta escrita"
    assert dlg.estado_modelos.toolTip() == largo["motivo"]
    gratis = {**largo, "modelos": ["opencode/x-free"], "no_van": ["opencode/x-free"], "motivo": ""}
    dlg._modelos_listos(("opencode", *dlg._pedido_modelos[1:]), gratis)                       # de otro proveedor: no cambia
    pedido, dlg._pedido_modelos = dlg._pedido_modelos, ("opencode", *dlg._pedido_modelos[1:])
    dlg._modelos_listos(dlg._pedido_modelos, gratis)                  # P-655: usuario nuevo de OpenCode
    assert dlg.estado_modelos.text() == "✗ No disponible: conectá una cuenta en OpenCode"
    assert "/connect" in dlg.estado_modelos.toolTip()
    dlg._modelos_listos(dlg._pedido_modelos, {**gratis, "modelos": ["openai/y", "opencode/x-free"]})
    assert dlg.estado_modelos.text() == "1 modelo"
    dlg._pedido_modelos = pedido
    for motivo in ("El sistema no puede ejecutar el programa especificado.", "memory allocation of 196604 bytes failed"):
        dlg._modelos_listos(dlg._pedido_modelos, {**largo, "motivo": motivo})      # B-1053: Windows sin memoria
        assert dlg.estado_modelos.text() == "✗ No disponible: falta memoria, cerrá programas y tocá ↻"
    dlg.reject()


def test_el_codex_de_la_store_queda_elegido_al_terminar_la_busqueda(app, tmp_path, monkeypatch):
    monkeypatch.delenv("OMNICAD_PROVEEDOR_DEFECTO", raising=False)
    monkeypatch.setattr(config.agente_local, "ejecutable", lambda t, *a, **k: None)   # sin Store: nada
    _prefs, dlg = _dialogo(app, tmp_path, {"codex": "C:/store/codex.exe"}, monkeypatch)
    assert dlg.controles["asistente/proveedor"].currentData() == "codex"
    dlg.reject()


def test_ux_cinco_campos_ayuda_y_mas_opciones_en_simple_y_experto(app, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QAbstractSpinBox, QCheckBox, QComboBox, QLineEdit, QPlainTextEdit

    from omnicad.ui import preferencias as pref
    prefs, dlg = _dialogo(app, tmp_path, {}, monkeypatch)
    pagina = dlg.pila.currentWidget()
    dlg.show()
    app.processEvents()
    campos = [w for tipo in (QComboBox, QLineEdit, QCheckBox, QAbstractSpinBox, QPlainTextEdit)
              for w in pagina.findChildren(tipo) if w.isVisibleTo(pagina)
              and not isinstance(w.parentWidget(), (QComboBox, QAbstractSpinBox))]
    assert len(campos) == 5, campos                                   # UX-5 (simple: «Más opciones» plegada)
    assert not dlg.seccion_mas.abierta and 1 <= dlg.b_ayuda.toolTip().count(".") <= 2          # UX-13
    dlg.controles["asistente/instrucciones"].setPlainText("PLA")
    assert dlg.seccion_mas.resumen.text() == "instrucciones"
    dlg.reject()
    prefs.q.setValue("interfaz/modo", "experto")                      # UX-16: recordada abierta
    otro = pref.DialogoPreferencias(prefs, inicial="asistente")
    otro.seccion_mas.boton.setChecked(True)
    otro.reject()
    tercero = pref.DialogoPreferencias(prefs, inicial="asistente")
    assert tercero.seccion_mas.abierta
    tercero.reject()


def test_probar_conexion_no_ensancha_el_dialogo_con_la_ruta(app, tmp_path, monkeypatch):
    rutas = {"claude_code": None, "codex": None, "opencode": "/muy/larga/" + "x" * 90 + "/opencode"}
    monkeypatch.delenv("OMNICAD_PROVEEDOR_DEFECTO", raising=False)
    monkeypatch.setattr(config.agente_local, "ejecutable", lambda t, *a, **k: rutas[t])
    monkeypatch.setattr(config.agente_local.AgenteLocal, "probar", lambda self: (True, "OK"))
    _, dlg = _dialogo(app, tmp_path, rutas, monkeypatch)
    dlg.probar_conexion()
    for _ in range(200):
        app.processEvents()
        if dlg.b_probar.isEnabled():
            break
        time.sleep(0.01)
    assert dlg.resultado_conexion.text() == "✓ Conectó: el modelo respondió «OK»."
    assert "x" * 90 in dlg.resultado_conexion.toolTip()
    dlg.deleteLater()
