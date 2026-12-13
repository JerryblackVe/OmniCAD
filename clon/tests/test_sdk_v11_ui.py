"""SDK 1.1 en la interfaz: selección múltiple, panel de texto, motivo de carga y preferencias (P-240)."""
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QCheckBox, QLabel, QLineEdit, QSpinBox

from omnicad import sdk, sdk_gestor_nativo
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import referencias as refs
from omnicad.timeline.documento import Documento
from omnicad.timeline.operaciones import Operacion, OpPrimitiva, TIPOS_OPERACION
from omnicad.ui.comando import ContextoComando, ErrorComando, Personalizado, hit_desde_ref
from omnicad.ui.comandos.plugins import crear_comando


class _Marcas(Operacion):
    TIPO = "plugin_prueba__marcas_v1"
    ETIQUETA = "Marcas"
    PARAMS = {"caras": [], "cuerpos": []}
    EXPRESIONES = ()

    def ejecutar(self, estado, ctx):
        from omnicad.timeline import entidades as ent
        for ref in self.p["caras"]:
            ent.resolver(ref, estado)


def test_seleccion_multiple_ida_y_vuelta(monkeypatch):
    monkeypatch.setitem(TIPOS_OPERACION, _Marcas.TIPO, _Marcas)
    doc = Documento()
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja"))
    cid = next(iter(doc.estado_final.cuerpos))
    forma = doc.estado_final.cuerpos[cid].forma
    caras = [refs.referencia(cid, c, forma) for c in list(refs.subformas(forma, "cara"))[:2]]
    comando = crear_comando(_Marcas.TIPO, (_Marcas, (("caras", "Caras", "caras"), ("cuerpos", "Cuerpos", "cuerpos")),
                                           "caja", "Marcas."))()
    ctx = ContextoComando(doc)
    campos = comando.campos(ctx)
    assert campos[0].filtros == {"cara"} and campos[0].maximo is None and campos[1].filtros == {"cuerpo"}
    cuerpo = [{"ref": {"tipo": "cuerpo", "cuerpo": cid}}]
    with pytest.raises(ErrorComando, match="una cara"):
        comando.construir({"caras": [], "cuerpos": cuerpo}, ctx)
    with pytest.raises(ErrorComando, match="cuerpo"):
        comando.construir({"caras": [hit_desde_ref(caras[0], doc.estado_final)], "cuerpos": []}, ctx)
    op = comando.construir({"caras": [hit_desde_ref(r, doc.estado_final) for r in caras], "cuerpos": cuerpo}, ctx)
    assert op.p == {"caras": caras, "cuerpos": [cid]}
    assert doc.agregar(op).estado == "ok"
    valores = comando.desde_op(op, ContextoComando(doc, op=op))
    assert [h["ref"] for h in valores["caras"]] == caras
    assert [h["ref"]["cuerpo"] for h in valores["cuerpos"]] == [cid]


def test_panel_muestra_texto_o_motivo():
    QApplication.instance() or QApplication([])
    panel = sdk._Panel("Resumen", lambda sesion: f"{len(sesion.doc.operaciones)} pasos")
    comando = crear_comando("plugin_prueba__resumen", (panel, (), "caja", "Resumen."))()
    ctx = ContextoComando(Documento())
    (campo,) = comando.campos(ctx)
    def textos():      # P-430: el panel arma sus textos, tablas y gráficos en la tarjeta
        caja = campo.crear(None)
        return [etiqueta.text() for etiqueta in caja.findChildren(QLabel)]

    assert comando.SIN_OP and isinstance(campo, Personalizado)
    assert textos() == ["0 pasos"]
    panel.funcion = lambda sesion: 1 / 0
    assert textos() == ["⚠ No disponible: division by zero"]
    assert geo.es_valida(geo.caja(1, 1, 1))     # el panel no tocó el núcleo


@pytest.fixture
def app_plugins(monkeypatch, tmp_path):
    from PySide6.QtCore import QSettings

    from omnicad.ui import dialogo_plugins
    app = QApplication.instance() or QApplication([])
    # Sin esto, «Instalar» guardaba la carpeta de pytest en los ajustes reales (novato P-268).
    monkeypatch.setattr(dialogo_plugins, "QSettings", lambda *_: QSettings(str(tmp_path / "prefs.ini"), QSettings.IniFormat))
    monkeypatch.delenv("OMNICAD_PLUGINS", raising=False)
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    monkeypatch.setattr(sdk_gestor_nativo, "carpeta_datos", lambda: tmp_path)     # ni los .omplugin de la PC
    monkeypatch.setattr(sdk, "entry_points", lambda **_: [SimpleNamespace(name="prueba", load=lambda: None),
                                                            SimpleNamespace(name="roto", load=lambda: None)])
    monkeypatch.setattr(sdk, "CARGADOS", {})
    monkeypatch.setattr(sdk, "ERRORES_CARGA", {"roto": "El plugin necesita el SDK 9.0; esta OmniCAD tiene el 1.1"})
    plugin = sdk.Plugin(2, descripcion="Plugin de prueba.")
    for i, (clave, defecto) in enumerate((("avisar", True), ("decimales", 2), ("margen", 1.5), ("prefijo", "P"),
                                          ("tope", 10), ("color", "azul"))):
        plugin.preferencia(clave, f"Opción {i + 1}", defecto, ayuda=f"Ayuda {clave}.")
    plugin.id = "prueba"
    sdk.CARGADOS["prueba"] = plugin
    return app


def test_gestor_muestra_motivo_y_abre_preferencias(app_plugins, monkeypatch, tmp_path):
    from omnicad.ui import dialogo_plugins

    dlg = dialogo_plugins.DialogoPlugins()
    dlg.show()
    textos = [dlg.lista.item(i).text() for i in range(dlg.lista.count())]
    assert textos == ["prueba", "roto (no cargó)"]
    assert dlg._tarjetas["roto"].toolTip() == "No disponible: El plugin necesita el SDK 9.0; esta OmniCAD tiene el 1.1"
    assert dlg._tarjetas["prueba"].toolTip() == "Plugin de prueba."   # P-492: el aviso va en la tarjeta
    dlg.lista.setCurrentRow(1)
    assert not dlg.preferencias.isEnabled() and dlg.preferencias.toolTip().startswith("No disponible:")
    assert dlg.estado.text().startswith("⚠ No cargó: ") and len(dlg.estado.text()) <= 60
    assert dlg.estado.toolTip() == "No cargó: El plugin necesita el SDK 9.0; esta OmniCAD tiene el 1.1"
    dlg.lista.setCurrentRow(0)
    assert dlg.preferencias.isEnabled()
    abiertos = []
    monkeypatch.setattr(dialogo_plugins.DialogoPreferenciasPlugin, "exec", lambda self: abiertos.append(self.nombre))
    QTest.mouseClick(dlg.preferencias, Qt.LeftButton)
    assert abiertos == ["prueba"]
    malo = tmp_path / "x-py3-none-any.whl"
    malo.write_bytes(b"no es zip")
    monkeypatch.setattr(dialogo_plugins.QFileDialog, "getOpenFileName", lambda *a, **k: (str(malo), ""))
    monkeypatch.setattr(dialogo_plugins.QMessageBox, "question", lambda *a, **k: dialogo_plugins.QMessageBox.Yes)
    QTest.mouseClick(dlg.instalar, Qt.LeftButton)
    assert dlg.estado.text() == "⚠ No se pudo instalar: no es un plugin válido"
    assert dlg.estado.toolTip() == "No se pudo instalar: no es un plugin válido"
    dlg.close()


def test_preferencias_cinco_a_la_vista_y_guardan(app_plugins):
    from omnicad.ui.dialogo_plugins import DialogoPreferenciasPlugin
    from omnicad.ui.formulario import NumeroDecimal

    sdk.guardar_preferencias("prueba", {"color": "verde"})
    dlg = DialogoPreferenciasPlugin("prueba")
    dlg.show()
    seccion = dlg.mas.parent()
    assert seccion.resumen.isVisible() and seccion.resumen.text() == "Opción 6: verde"
    controles = dlg.controles
    assert [type(c) for c in controles.values()] == [QCheckBox, QSpinBox, NumeroDecimal, QLineEdit, QSpinBox,
                                                    QLineEdit]
    assert all(c.isVisible() for c in list(controles.values())[:5]) and not controles["color"].isVisible()
    assert controles["margen"].toolTip() == "Ayuda margen."
    QTest.mouseClick(dlg.mas, Qt.LeftButton)
    assert controles["color"].isVisible()
    x = {c.mapTo(dlg, QPoint(0, 0)).x() for c in controles.values()}
    assert len(x) == 1, x        # los campos de «Más opciones» alineados con los de arriba
    controles["decimales"].setValue(4)
    controles["avisar"].setChecked(False)
    controles["color"].selectAll()
    QTest.keyClicks(controles["color"], "rojo")
    QTest.mouseClick(dlg.boton_ok, Qt.LeftButton)
    assert dlg.result() == dlg.DialogCode.Accepted
    assert sdk.preferencias_de("prueba") == {"avisar": False, "decimales": 4, "margen": 1.5, "prefijo": "P",
                                             "tope": 10, "color": "rojo"}


def test_preferencias_del_plugin_recuerdan_mas_opciones_en_experto(app_plugins, tmp_path):
    """UX-16: abierto desde el gestor de una ventana en modo experto, «Más opciones» queda como se dejó."""
    from types import SimpleNamespace

    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QWidget

    from omnicad.ui.dialogo_plugins import DialogoPlugins, DialogoPreferenciasPlugin

    ventana = QWidget()
    ventana.prefs = SimpleNamespace(q=QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat))
    gestor = DialogoPlugins(ventana)
    for modo, esperado in (("simple", False), ("experto", True)):
        ventana.prefs.q.setValue("interfaz/modo", modo)
        dlg = DialogoPreferenciasPlugin("prueba", gestor)
        assert not dlg.mas.isChecked()
        dlg.mas.click()
        assert DialogoPreferenciasPlugin("prueba", gestor).mas.isChecked() is esperado, modo
