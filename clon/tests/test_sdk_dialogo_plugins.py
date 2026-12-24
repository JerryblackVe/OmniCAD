"""Activación de plugins instalados desde una tarjeta de OmniCAD."""
import shutil
import tempfile
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest
from PySide6.QtCore import QSettings, QStandardPaths, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QLabel, QMessageBox
from test_sdk_gestor_nativo import _paquete
from test_sdk_paquetes import rueda

from omnicad import sdk, sdk_aprobaciones, sdk_descarga, sdk_gestor_nativo
from omnicad.ui import dialogo_plugins
from omnicad.ui.dialogo_instalar_plugin import DialogoInstalarPlugin
from omnicad.ui.dialogo_plugins import DialogoAutorizarNativo, DialogoPlugins, DialogoPreferenciasPlugin


@pytest.fixture
def app_plugins(monkeypatch, tmp_path):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(dialogo_plugins, "QSettings", lambda *_: QSettings(str(tmp_path / "prefs.ini"), QSettings.IniFormat))
    monkeypatch.delenv("OMNICAD_PLUGINS", raising=False)
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    monkeypatch.setattr(sdk_gestor_nativo, "carpeta_datos", lambda: tmp_path)

    def prohibido():
        pytest.fail("El gestor no debe importar el plugin")

    monkeypatch.setattr(sdk, "entry_points", lambda **_: [SimpleNamespace(name="prueba", load=prohibido)])
    return app


def test_aceptar_y_cancelar(app_plugins):
    dlg = DialogoPlugins()
    dlg.show()
    dlg.lista.setCurrentRow(0)
    QTest.keyClick(dlg.lista, Qt.Key_Space)
    assert dlg.lista.item(0).checkState() == Qt.Checked
    QTest.mouseClick(dlg.boton_cancelar, Qt.LeftButton)
    assert sdk.autorizados() == ()
    dlg.close()

    dlg = DialogoPlugins()
    dlg.show()
    dlg.lista.setCurrentRow(0)
    QTest.keyClick(dlg.lista, Qt.Key_Space)
    QTest.mouseClick(dlg.boton_ok, Qt.LeftButton)
    assert sdk.autorizados() == ("prueba",)
    dlg.close()


def _eliminar(dlg):
    """P-492: «Eliminar» es de cada tarjeta; este es el de la tarjeta elegida."""
    return dlg._tarjetas[dlg._nombre_elegido()].eliminar


def _a_la_vista(dlg):
    """Los botones de «Más opciones» que sirven al plugin elegido."""
    botones = ("aprobar", "recargar", "autorizar", "correr", "diagnostico", "actualizar", "preferencias")
    return [n for n in botones if not getattr(dlg, n).isHidden()]


def test_solo_se_ven_los_botones_que_sirven(app_plugins, tmp_path):
    """P-407b: sin nada elegido solo se instala; cada tipo de plugin muestra lo suyo, el resto no ocupa lugar."""
    sdk_gestor_nativo.instalar(_paquete(tmp_path))
    dlg = DialogoPlugins()
    assert _a_la_vista(dlg) == [] and not dlg.instalar.isHidden()
    dlg.lista.setCurrentItem(dlg._items["prueba"])
    externo = dlg._tarjetas["prueba"]
    assert _a_la_vista(dlg) == []                                    # externo (pip): acá no se toca
    assert externo.eliminar.isHidden() and externo.carpeta.isHidden() and externo.mas.isHidden()
    (tmp_path / "plugins").mkdir(exist_ok=True)
    (tmp_path / "plugins" / "prueba.whl").write_bytes(b"")           # el que instaló la persona
    dlg.lista.setCurrentItem(None)
    dlg.lista.setCurrentItem(dlg._items["prueba"])
    assert _a_la_vista(dlg) == ["actualizar"]
    assert not (externo.eliminar.isHidden() or externo.carpeta.isHidden() or externo.mas.isHidden())
    dlg.lista.setCurrentItem(dlg._nativos["motor"])
    assert _a_la_vista(dlg) == ["autorizar", "correr", "diagnostico", "actualizar", "preferencias"]
    en_la_grilla = [dlg.acciones.itemAt(i).widget() for i in range(dlg.acciones.count())]
    assert len(en_la_grilla) == 5 and dlg.recargar not in en_la_grilla
    dlg.close()


def test_rueda_cambiada_avisa_y_se_aprueba_desde_la_tarjeta(app_plugins, monkeypatch, tmp_path):
    """P-525: si la rueda ya no es la que aprobaste, la tarjeta lo dice y «Aprobar…» la vuelve a aprobar (con aviso)."""
    monkeypatch.setattr(sdk, "entry_points", lambda **_: [])               # el plugin es solo la rueda local
    destino = tmp_path / "plugins" / "prueba.whl"
    destino.parent.mkdir()
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    shutil.copy(rueda(tmp_path / "a"), destino)
    sdk_aprobaciones.aprobar("prueba", destino)
    dlg = DialogoPlugins()
    dlg.lista.setCurrentItem(dlg._items["prueba"])
    assert dlg._cambiadas == {} and "aprobar" not in _a_la_vista(dlg)          # la rueda es la aprobada: nada que avisar
    dlg.close()
    shutil.copy(rueda(tmp_path / "b", codigo_calculo="def doble(x): return x * 3\n"), destino)
    dlg = DialogoPlugins()
    dlg.lista.setCurrentItem(dlg._items["prueba"])
    assert list(dlg._cambiadas) == ["prueba"] and "aprobar" in _a_la_vista(dlg)
    assert "La rueda cambió" in dlg.estado.text()
    preguntas = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: preguntas.append(a[2]) or QMessageBox.No)
    dlg.aprobar.click()
    assert len(preguntas) == 1 and "prueba" in preguntas[0]
    assert not sdk_aprobaciones.estado("prueba", destino)["vigente"]              # dijo que no: sigue sin valer
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    dlg.aprobar.click()
    assert sdk_aprobaciones.estado("prueba", destino)["vigente"] and dlg._cambiadas == {}
    assert "Aprobado" in dlg.estado.text()
    dlg.close()


def test_botones_nuevos_no_quedan_en_la_esquina(app_plugins, tmp_path):
    """B-1161: al abrir «Más opciones» los botones van a la grilla en el acto, dentro de la tarjeta; si no, se dibujan
    encima del texto de arriba."""
    sdk_gestor_nativo.instalar(_paquete(tmp_path))
    dlg = DialogoPlugins()
    dlg.show()
    dlg.lista.setCurrentItem(None)
    tarjeta = dlg._tarjetas["motor"]
    tarjeta.mas.setChecked(True)                                     # sin procesar eventos: como la primera vista
    assert dlg.lista.currentItem() is tarjeta.item and dlg.opciones.parent() is tarjeta.zona
    assert dlg.opciones.isVisible() and dlg.preferencias.isVisible() and dlg.preferencias.y() > dlg.autorizar.y()
    assert tarjeta.mas.y() < dlg.opciones.mapTo(tarjeta, dlg.opciones.rect().topLeft()).y()
    dlg.lista.setCurrentItem(None)
    assert dlg.lista.currentItem() is None and not dlg.opciones.isVisible()
    dlg.close()


def test_tarjeta_muestra_descripcion_y_etiqueta_sin_importar_el_plugin(app_plugins, monkeypatch, tmp_path):
    """P-492: la descripción se lee de la rueda y está siempre a la vista; «Autorizado» sale de lo guardado."""
    monkeypatch.setattr(sdk, "entry_points", lambda **_: [])          # solo la rueda local, sin el «prueba» de pip
    ruta = rueda(tmp_path, resumen="Hace cajas con tapa")
    sdk_gestor_nativo.instalar(_paquete(tmp_path))
    sdk.instalar_plugin(ruta)
    sdk.guardar_autorizados(["prueba"])
    dlg = DialogoPlugins()
    dlg.show()
    local, nativo = dlg._tarjetas.get("prueba"), dlg._tarjetas["motor"]
    assert local is not None
    assert local.texto.isVisible() and local.texto.text() == "Hace cajas con tapa"
    assert local.etiqueta.text() == "Autorizado" and local.interruptor.isChecked() and local.titulo.text() == "prueba"
    assert nativo.etiqueta.text() == "Sin autorizar" and nativo.interruptor.isHidden()
    assert nativo.texto.text().startswith("Tareas: ")
    dlg.buscar.setText("tapa")                                        # busca también por la descripción
    assert not local.item.isHidden() and nativo.item.isHidden()
    dlg.buscar.setText("zzz")
    assert local.item.isHidden() and nativo.item.isHidden()
    dlg.close()


def test_list_plugins_dice_la_descripcion_sin_cargar(app_plugins, monkeypatch, tmp_path):
    """P-492 (MCP): lo que muestra la tarjeta —versión y descripción del paquete— también lo da `list_plugins`."""
    from omnicad import api
    monkeypatch.setattr(sdk, "entry_points", lambda **_: [])
    sdk.instalar_plugin(rueda(tmp_path, resumen="Hace cajas con tapa"))
    respuesta = api.llamar(api.Sesion(), "list_plugins", {})
    assert respuesta["ok"], respuesta
    plugin = next(p for p in respuesta["result"]["plugins"] if p["id"] == "prueba")
    assert not plugin["loaded"] and plugin["description"] == "Hace cajas con tapa" and plugin["version"] == "1.0"


def test_interruptor_y_tilde_de_la_lista_van_juntos(app_plugins):
    """P-492: el interruptor de la tarjeta es el tilde de siempre: Aceptar guarda lo que muestre."""
    dlg = DialogoPlugins()
    dlg.show()
    tarjeta = dlg._tarjetas["prueba"]
    tarjeta.interruptor.click()
    assert dlg.lista.item(0).checkState() == Qt.Checked and dlg.lista.currentItem() is tarjeta.item
    dlg.lista.setCurrentRow(0)
    QTest.keyClick(dlg.lista, Qt.Key_Space)
    assert dlg.lista.item(0).checkState() == Qt.Unchecked and not tarjeta.interruptor.isChecked()
    tarjeta.interruptor.click()
    QTest.mouseClick(dlg.boton_ok, Qt.LeftButton)
    assert sdk.autorizados() == ("prueba",)
    dlg.close()


def test_variable_bloquea_edicion(app_plugins, monkeypatch):
    monkeypatch.setenv("OMNICAD_PLUGINS", "prueba")
    dlg = DialogoPlugins()
    assert dlg.lista.item(0).checkState() == Qt.Checked
    assert not dlg.lista.isEnabled()
    assert not dlg.instalar.isEnabled()
    assert not dlg.boton_ok.isEnabled()
    assert _a_la_vista(dlg) == ["recargar"]      # con la variable, recargar vale para todos sin elegir
    dlg.close()


def test_instalar_avisa_antes_de_confirmar_y_no_activa(app_plugins, monkeypatch, tmp_path):
    dlg = DialogoPlugins()
    dlg.show()
    dlg.lista.setCurrentRow(0)
    QTest.keyClick(dlg.lista, Qt.Key_Space)
    ruta = str(rueda(tmp_path, codigo_calculo="import scipy\n"))
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a: (ruta, ""))
    confirmaciones = []
    llamados = []

    def confirmar(caja):
        assert caja.boton_cancelar.isDefault() and not caja.boton_ok.isDefault()      # Enter no instala
        assert "calculo.py:1" in caja.detalle.toPlainText()
        assert "Se lee de su código; no es un límite" in " ".join(l.text() for l in caja.findChildren(QLabel))
        confirmaciones.append(caja.aviso.text())
        return QDialog.Rejected if len(confirmaciones) == 1 else QDialog.Accepted

    def instalar(ruta, nombre=None):
        llamados.append(ruta)
        monkeypatch.setattr(sdk, "entry_points", lambda **_: [SimpleNamespace(name="prueba"),
                                                               SimpleNamespace(name="otro")])
        return "otro"

    monkeypatch.setattr(DialogoInstalarPlugin, "exec", confirmar)
    monkeypatch.setattr(sdk, "instalar_plugin", instalar)
    QTest.mouseClick(dlg.instalar, Qt.LeftButton)
    assert llamados == []
    assert len(confirmaciones) == 1 and "scipy" in confirmaciones[0]
    assert len(confirmaciones[0]) <= 60 and "\n" not in confirmaciones[0]
    QTest.mouseClick(dlg.instalar, Qt.LeftButton)
    assert llamados == [ruta]
    assert dlg._items["otro"].checkState() == Qt.Unchecked
    assert dlg._items["prueba"].checkState() == Qt.Checked
    assert sdk.autorizados() == ()
    QTest.mouseClick(dlg.boton_ok, Qt.LeftButton)
    assert sdk.autorizados() == ("prueba",)
    dlg.close()


@pytest.mark.parametrize("hay_descargas", [True, False])
def test_selector_recuerda_carpeta_y_confirma_en_un_renglon(app_plugins, monkeypatch, tmp_path, hay_descargas):
    descargas = tmp_path / "Descargas"
    if hay_descargas:
        descargas.mkdir()
    monkeypatch.setattr(QStandardPaths, "writableLocation", lambda _: str(descargas))
    monkeypatch.setattr(dialogo_plugins.tempfile, "gettempdir", lambda: str(tmp_path / "temporal"))
    elegida = tmp_path / "Mis plugins"
    elegida.mkdir()
    ruta = rueda(elegida)
    carpetas = []

    def elegir(_padre, titulo, carpeta, _filtro):
        carpetas.append(carpeta)
        return (str(ruta), "") if titulo == "Instalar plugin" else ("", "")

    def confirmar(caja):
        assert caja.aviso.text() == "" and "va a poder" in caja.findChildren(QLabel)[0].text()
        return QDialog.Rejected

    monkeypatch.setattr(QFileDialog, "getOpenFileName", elegir)
    monkeypatch.setattr(DialogoInstalarPlugin, "exec", confirmar)
    dialogo = DialogoPlugins()
    QTest.mouseClick(dialogo.instalar, Qt.LeftButton)
    dialogo.close()
    monkeypatch.setattr(sdk, "plugins_editables", lambda: {"prueba"})
    dialogo = DialogoPlugins()
    dialogo.lista.setCurrentRow(0)
    QTest.mouseClick(dialogo.actualizar, Qt.LeftButton)
    dialogo.close()
    assert carpetas == [str(descargas if hay_descargas else Path.home()), str(elegida)]


def test_selector_no_vuelve_a_una_carpeta_temporal(app_plugins, monkeypatch, tmp_path):
    """Novato P-268: «Instalar plugin…» abría en una carpeta de pytest guardada como «la última»; ahora va a Descargas."""
    descargas = tmp_path / "Descargas"
    descargas.mkdir()
    monkeypatch.setattr(QStandardPaths, "writableLocation", lambda _: str(descargas))
    dialogo_plugins.QSettings().setValue("plugins/ultima_carpeta", str(tmp_path))     # tmp_path vive en el temporal
    carpetas = []
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda _p, _t, carpeta, _f: carpetas.append(carpeta) or ("", ""))
    dlg = DialogoPlugins()
    QTest.mouseClick(dlg.instalar, Qt.LeftButton)
    dlg.close()
    assert carpetas == [str(descargas)]


def test_correr_tarea_cierra_plugins_y_la_abre_la_ventana(app_plugins, monkeypatch, tmp_path):
    """Novato P-268: la tarea se abría arriba de Plugins (modal) y tapaba el resultado; ahora Plugins se cierra antes."""
    from PySide6.QtWidgets import QWidget

    from omnicad.ui import dialogo_tarea_nativa
    from omnicad.ui.ventana import VentanaPrincipal
    monkeypatch.setattr(sdk_gestor_nativo, "disponible", lambda: True)
    sdk_gestor_nativo.instalar(_paquete(tmp_path))
    sdk_gestor_nativo.conceder("motor")
    ventana = QWidget()
    ventana.doc = object()
    abiertas = []
    monkeypatch.setattr(dialogo_tarea_nativa.DialogoTareaNativa, "__init__",
                        lambda self, nombre, doc, padre: abiertas.append((nombre, doc, padre)))
    monkeypatch.setattr(dialogo_tarea_nativa.DialogoTareaNativa, "exec", lambda self: 0)

    def exec_plugins(dlg):
        dlg.show()
        dlg.lista.setCurrentItem(dlg._nativos["motor"])
        assert dlg.correr.isEnabled(), dlg.correr.toolTip()
        QTest.mouseClick(dlg.correr, Qt.LeftButton)
        assert abiertas == [] and not dlg.isVisible()     # cerró Plugins y no abrió nada encima
        return dlg.result()

    monkeypatch.setattr(DialogoPlugins, "exec", exec_plugins)
    VentanaPrincipal.gestionar_plugins(ventana)
    assert abiertas == [("motor", ventana.doc, ventana)]


def test_actualizar_y_eliminar_piden_confirmacion(app_plugins, monkeypatch):
    editables = {"prueba"}
    monkeypatch.setattr(sdk, "plugins_editables", lambda: set(editables))
    monkeypatch.setattr(sdk, "plugins_instalados", lambda: dict.fromkeys(editables, 1))
    llamados = []
    monkeypatch.setattr(sdk, "actualizar_plugin", lambda n, r: llamados.append((n, r)))

    def eliminar(nombre):
        llamados.append(nombre)
        editables.remove(nombre)

    monkeypatch.setattr(sdk, "eliminar_plugin", eliminar)
    dlg = DialogoPlugins()
    dlg.show()
    dlg.lista.setCurrentRow(0)
    assert dlg.actualizar.isEnabled() and _eliminar(dlg).isEnabled()
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a: ("nueva.whl", ""))
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.No)
    QTest.mouseClick(dlg.actualizar, Qt.LeftButton)
    QTest.mouseClick(_eliminar(dlg), Qt.LeftButton)
    assert llamados == []
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)
    dlg._items["prueba"].setCheckState(Qt.Checked)  # tilde sin aceptar: no pasa al código nuevo
    QTest.mouseClick(dlg.actualizar, Qt.LeftButton)
    assert llamados == [("prueba", "nueva.whl")]
    dlg.lista.setCurrentRow(0)
    assert dlg._items["prueba"].checkState() == Qt.Unchecked
    QTest.mouseClick(_eliminar(dlg), Qt.LeftButton)
    assert llamados == [("prueba", "nueva.whl"), "prueba"]
    assert dlg.lista.count() == 0
    assert not dlg.actualizar.isEnabled() and not dlg._tarjetas
    dlg.close()


def test_eliminar_en_uso_da_un_solo_aviso_corto(app_plugins, monkeypatch):
    """B-1225: rueda en uso → un renglón («en uso, se borrará al reiniciar») que entra entero, sin cartel que tape «Cancelar»."""
    editables = {"prueba"}
    monkeypatch.setattr(sdk, "plugins_editables", lambda: set(editables))
    monkeypatch.setattr(sdk, "plugins_instalados", lambda: dict.fromkeys(editables, 1))
    monkeypatch.setattr(sdk, "eliminar_plugin", lambda n: editables.remove(n) or False)    # Windows no la soltó
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)
    dlg = DialogoPlugins()
    dlg.show()
    dlg.lista.setCurrentRow(0)
    QTest.mouseClick(_eliminar(dlg), Qt.LeftButton)
    texto = dlg.estado.text()
    assert "en uso" in texto and "reiniciar" in texto and len(texto) <= 60 and "…" not in texto
    assert dlg.estado.toolTip() == "" and "WinError" not in texto and dlg.lista.count() == 0
    editables.add("prueba")
    dlg._listar(set())
    monkeypatch.setattr(sdk, "eliminar_plugin", lambda n: (_ for _ in ()).throw(ValueError("en uso. Cerralo y probá de nuevo")))
    dlg.lista.setCurrentRow(0)
    QTest.mouseClick(_eliminar(dlg), Qt.LeftButton)
    assert dlg.estado.text() == "⚠ No se pudo eliminar: en uso. Cerralo y probá de nuevo" and dlg.estado.toolTip() == ""
    dlg.close()


def test_no_edita_plugin_externo_o_activo(app_plugins, monkeypatch):
    dlg = DialogoPlugins()
    dlg.lista.setCurrentRow(0)
    assert not dlg.actualizar.isEnabled() and not _eliminar(dlg).isEnabled()
    dlg.close()
    monkeypatch.setenv("OMNICAD_PLUGINS", "prueba")
    dlg = DialogoPlugins()
    dlg.lista.setCurrentRow(0)
    assert not dlg.actualizar.isEnabled() and not _eliminar(dlg).isEnabled()
    dlg.close()


def test_nativo_instala_autoriza_configura_y_quita(app_plugins, monkeypatch, tmp_path):
    """P-268: el .omplugin se instala sin autorizar; la persona ve permisos, topes y licencias y recién ahí autoriza."""
    ruta = str(_paquete(tmp_path))
    filtros = []
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda _p, _t, _c, filtro: filtros.append(filtro) or (ruta, ""))
    dlg = DialogoPlugins()
    dlg.show()
    QTest.mouseClick(dlg.instalar, Qt.LeftButton)
    assert "*.omplugin" in filtros[0]
    assert not sdk_gestor_nativo.concedido("motor")
    item = dlg._nativos["motor"]
    assert item.text() == "motor 1.0.0 (sin autorizar)" and not item.flags() & Qt.ItemIsUserCheckable
    assert dlg.lista.currentItem() is item and dlg.autorizar.isEnabled() and dlg.preferencias.isEnabled()
    orden = lambda: [dlg.acciones.itemAt(i).widget() for i in range(dlg.acciones.count())]  # noqa: E731
    assert orden()[0] is dlg.autorizar
    assert dlg.estado.text() == "✓ Instalado. Autorizalo para usarlo."
    sin_correr = lambda motivo: (not dlg.correr.isEnabled() and dlg.correr.toolTip()  # noqa: E731
                                 == (motivo if sdk_gestor_nativo.disponible() else
                                     sdk_gestor_nativo.motivo_no_disponible()))
    assert sin_correr("No disponible: primero autorizalo")

    tarjeta = DialogoAutorizarNativo("motor", dlg)
    assert "Correr sus programas" in tarjeta.permisos.text() and "mallas" in tarjeta.permisos.text()
    assert "hasta 1 hora, 256 MB de memoria" in tarjeta.tareas.text()      # sin cuentas (UX)
    assert tarjeta.licencias.toPlainText() == "MIT"     # el resumen ya dice «motor (MIT)»: no se repite
    assert tarjeta.licencias.height() < tarjeta.fontMetrics().lineSpacing() * 3     # alto justo, no un cuadro vacío
    QTest.mouseClick(tarjeta.boton_cancelar, Qt.LeftButton)
    assert not sdk_gestor_nativo.concedido("motor")

    def autorizar(self):
        self.confirmar_publicador.setChecked(True)      # P-269: el aviso del publicador se confirma antes de autorizar
        QTest.mouseClick(self.boton_ok, Qt.LeftButton)
        return self.result()

    monkeypatch.setattr(DialogoAutorizarNativo, "exec", autorizar)
    QTest.mouseClick(dlg.autorizar, Qt.LeftButton)
    assert sdk_gestor_nativo.concedido("motor")
    assert dlg._nativos["motor"].text() == "motor 1.0.0 (autorizado)" and dlg.autorizar.text() == "Quitar autorización"
    assert orden()[0] is dlg.correr and orden()[-1] is dlg.autorizar
    assert sin_correr("No disponible: no hay un diseño abierto")          # sin ventana detrás no hay cuerpos

    preferencias = DialogoPreferenciasPlugin("motor", dlg)
    preferencias.controles["precision"].setValue(5)
    QTest.mouseClick(preferencias.boton_ok, Qt.LeftButton)
    assert sdk_gestor_nativo.config("motor") == {"precision": 5, "modo": "rapido"}

    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)
    QTest.mouseClick(dlg.autorizar, Qt.LeftButton)
    assert not sdk_gestor_nativo.concedido("motor")
    ruta = str(_paquete(tmp_path, version="2.0.0"))
    QTest.mouseClick(dlg.actualizar, Qt.LeftButton)
    assert dlg._nativos["motor"].text() == "motor 2.0.0 (sin autorizar)"
    assert sdk_gestor_nativo.config("motor") == {"precision": 5, "modo": "rapido"}
    QTest.mouseClick(_eliminar(dlg), Qt.LeftButton)
    assert sdk_gestor_nativo.instalados() == {} and "motor" not in dlg._nativos
    dlg.close()


def test_nativo_tocado_no_se_autoriza(app_plugins, tmp_path):
    sdk_gestor_nativo.instalar(_paquete(tmp_path))
    (sdk_gestor_nativo.extraccion("motor") / "engines" / "motor.exe").write_bytes(b"otro programa")
    tarjeta = DialogoAutorizarNativo("motor")
    assert not tarjeta.boton_ok.isEnabled() and tarjeta.estado.text().startswith("⚠ No disponible")
    tarjeta.close()


def test_topes_en_unidades_que_se_entienden():
    """La tarjeta Autorizar dice «1 hora» y «4 GB», no «3600 s» ni «4096 MB» (UX, P-268)."""
    from omnicad.ui.dialogo_plugins import _megas, _tiempo
    assert [_tiempo(s) for s in (3600, 7200, 120, 90)] == ["1 hora", "2 horas", "2 min", "90 s"]
    assert [_megas(mb) for mb in (4096, 256, 1500)] == ["4 GB", "256 MB", "1500 MB"]


def test_autorizar_muestra_el_permiso_gpu(app_plugins, monkeypatch):
    """Criterio 4 de P-284: la tarjeta Autorizar explica el permiso GPU y la tarea lo anuncia."""
    tarea = {"engine": "motor", "title": "Calcular", "inputs": {}, "outputs": {},
             "gpu": "cuda", "command": ["calcular", "{device}"]}
    monkeypatch.setattr(sdk_gestor_nativo, "instalados", lambda: {"motor": {"sha256": "a" * 64, "manifest": {
        "id": "motor", "version": "1.0.0", "permissions": ["gpu"], "engines": {"motor": "engines/motor.exe"},
        "tasks": {"calcular": tarea}}}})
    monkeypatch.setattr(sdk_gestor_nativo, "concedido", lambda _: False)
    monkeypatch.setattr(sdk_gestor_nativo, "disponible", lambda: True)
    monkeypatch.setattr(sdk_gestor_nativo, "extraccion", lambda _: (_ for _ in ()).throw(ValueError("sin paquete")))
    tarjeta = DialogoAutorizarNativo("motor")
    assert "Usar GPU CUDA" in tarjeta.permisos.text()
    assert "GPU CUDA opcional" in tarjeta.tareas.text()
    tarjeta.close()


def _esperar_bajada(dlg):
    for _ in range(200):
        if dlg._bajada is None:
            return
        QTest.qWait(25)
    pytest.fail("La bajada no terminó")


def test_instalar_desde_url_pasa_por_el_mismo_dialogo_de_permisos(app_plugins, monkeypatch, tmp_path):
    """P-493: lo bajado se revisa y se confirma como un archivo elegido a mano; sin confirmar no se instala nada."""
    temporal = Path(tempfile.mkdtemp(prefix="omnicad_plugin_"))
    bajado = rueda(temporal, codigo_calculo="import scipy\n")
    pedidas, confirmaciones, llamados = [], [], []

    def descargar(url):
        pedidas.append(url)
        return bajado

    def confirmar(caja):
        confirmaciones.append(caja.aviso.text())
        return QDialog.Rejected if len(confirmaciones) == 1 else QDialog.Accepted

    def instalar(ruta, nombre=None):
        llamados.append(ruta)
        return "prueba"

    url = "https://github.com/a/b/releases/download/v1/x.whl"
    dlg = DialogoPlugins()
    monkeypatch.setattr(dlg, "_pedir_url", lambda: url)
    monkeypatch.setattr(sdk_descarga, "descargar", descargar)
    monkeypatch.setattr(DialogoInstalarPlugin, "exec", confirmar)
    monkeypatch.setattr(sdk, "instalar_plugin", instalar)
    QTest.mouseClick(dlg.desde_url, Qt.LeftButton)
    assert not dlg.desde_url.isEnabled() and dlg.estado.text() == "Bajando…"
    _esperar_bajada(dlg)
    assert pedidas == [url] and len(confirmaciones) == 1 and llamados == []        # dijo que no: nada se instaló
    assert not temporal.exists() and dlg.desde_url.isEnabled() and dlg.instalar.isEnabled()   # y no queda lo bajado
    temporal.mkdir()
    bajado = rueda(temporal)
    QTest.mouseClick(dlg.desde_url, Qt.LeftButton)
    _esperar_bajada(dlg)
    assert llamados == [str(bajado)] and not temporal.exists()
    assert sdk.autorizados() == ()                                       # instalar no activa nada
    dlg.close()
    shutil.rmtree(temporal, ignore_errors=True)


@pytest.mark.parametrize("url", ["http://github.com/a/b/releases/download/v1/x.whl",
                                 "https://evil.com/a/b/releases/download/v1/x.whl", "texto cualquiera"])
def test_instalar_desde_url_rechaza_lo_que_no_es_github_https(app_plugins, monkeypatch, url):
    dlg = DialogoPlugins()
    monkeypatch.setattr(dlg, "_pedir_url", lambda: url)
    monkeypatch.setattr(sdk_descarga, "descargar", lambda *_: pytest.fail("no debía bajar nada"))
    QTest.mouseClick(dlg.desde_url, Qt.LeftButton)
    assert dlg._bajada is None and dlg.estado.text().startswith("⚠") and "\n" not in dlg.estado.text()
    assert dlg.desde_url.isEnabled()
    dlg.close()


def test_instalar_desde_url_si_falla_dice_un_renglon(app_plugins, monkeypatch):
    def descargar(url):
        raise sdk_descarga.ErrorDescarga("El archivo es demasiado grande (tope 16 MB)")

    dlg = DialogoPlugins()
    monkeypatch.setattr(dlg, "_pedir_url", lambda: "https://github.com/a/b/releases/download/v1/x.whl")
    monkeypatch.setattr(sdk_descarga, "descargar", descargar)
    QTest.mouseClick(dlg.desde_url, Qt.LeftButton)
    _esperar_bajada(dlg)
    assert "demasiado grande" in dlg.estado.text() and "\n" not in dlg.estado.text()
    assert dlg.desde_url.isEnabled()
    dlg.close()


def _instaladas(monkeypatch, tmp_path, *nombres):
    """Una rueda local por nombre, instalada y sin aprobar."""
    monkeypatch.setattr(sdk, "entry_points", lambda **_: [])
    (tmp_path / "plugins").mkdir()
    for n in nombres:
        (tmp_path / n).mkdir()      # la rueda de prueba con su nombre en el módulo, el manifiesto y la entrada
        with ZipFile(rueda(tmp_path / n)) as molde, ZipFile(tmp_path / "plugins" / f"{n}.whl", "w") as copia:
            for m in molde.namelist():
                copia.writestr(m.replace("prueba", n), molde.read(m).replace(b"prueba", n.encode()))
    return lambda n: tmp_path / "plugins" / f"{n}.whl"


def _tildar_y_aceptar(monkeypatch, respuestas):
    """Tilda los de `respuestas` ({id: acepta}) y toca Aceptar; devuelve a cuáles se les preguntó."""
    preguntados = []

    def responder(self):
        nombre = self.findChildren(QLabel)[0].text().split("»")[0].lstrip("«")
        preguntados.append(nombre)
        assert self.windowTitle() == "Activar plugin" and self.boton_ok.text() == "Activar" and self.boton_cancelar.isDefault()
        return QDialog.Accepted if respuestas.get(nombre) else QDialog.Rejected
    monkeypatch.setattr(DialogoInstalarPlugin, "exec", responder)
    monkeypatch.setattr(DialogoPlugins, "_confirmar_sin_aislamiento", lambda self, nombres: True)
    dlg = DialogoPlugins()
    for n in respuestas:
        dlg._items[n].setCheckState(Qt.Checked)
    dlg._guardar()
    dlg.close()
    return preguntados


@pytest.mark.parametrize("acepta", [False, True])
def test_b2156_tildar_uno_sin_aprobar_pregunta_antes(app_plugins, monkeypatch, tmp_path, acepta):
    ruta = _instaladas(monkeypatch, tmp_path, "prueba")("prueba")
    assert _tildar_y_aceptar(monkeypatch, {"prueba": acepta}) == ["prueba"]
    assert sdk.autorizados() == (("prueba",) if acepta else ())
    r = sdk_aprobaciones.registro("prueba")
    assert r == ({"sha256": sdk_aprobaciones.huella(ruta), "permisos": sdk_aprobaciones.declarados(ruta)} if acepta else None)


def test_b2156_uno_si_y_otro_no(app_plugins, monkeypatch, tmp_path):
    _instaladas(monkeypatch, tmp_path, "uno", "dos")
    assert _tildar_y_aceptar(monkeypatch, {"uno": True, "dos": False}) == ["dos", "uno"]
    assert sdk.autorizados() == ("uno",) and sdk_aprobaciones.registro("uno") and not sdk_aprobaciones.registro("dos")


def test_b2156_el_ya_aprobado_no_pregunta_ni_gana_permisos(app_plugins, monkeypatch, tmp_path):
    ruta = _instaladas(monkeypatch, tmp_path, "prueba")("prueba")
    previa = sdk_aprobaciones.aprobar("prueba", ruta)
    assert _tildar_y_aceptar(monkeypatch, {"prueba": False}) == []
    assert sdk.autorizados() == ("prueba",) and sdk_aprobaciones.registro("prueba") == previa


def test_b2156_si_la_rueda_cambia_mientras_pregunta_queda_apagado(app_plugins, monkeypatch, tmp_path):
    ruta = _instaladas(monkeypatch, tmp_path, "prueba")("prueba")
    monkeypatch.setattr(DialogoInstalarPlugin, "exec", lambda self: ruta.write_bytes(ruta.read_bytes() + b"x") and QDialog.Accepted)
    monkeypatch.setattr(DialogoPlugins, "_confirmar_sin_aislamiento", lambda self, nombres: True)
    dlg = DialogoPlugins()
    dlg._items["prueba"].setCheckState(Qt.Checked)
    dlg._guardar()
    assert sdk.autorizados() == () and sdk_aprobaciones.registro("prueba") is None and dlg.result() != QDialog.Accepted
