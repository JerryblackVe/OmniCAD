"""P-579: la firma del .whl (P-516) en la tarjeta de cada plugin y la lista de firmantes de confianza (agregar y quitar)."""
import shutil

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox
from test_sdk_dialogo_plugins import app_plugins  # noqa: F401 — fixture de la ventana de plugins

from omnicad import sdk_firmas_whl
from omnicad.ui import preferencias
from omnicad.ui.dialogo_plugins import DialogoPlugins
from omnicad.ui.pagina_firmantes import DialogoAgregarFirmante, PaginaFirmantes


def _rueda_instalada(tmp_path, firmante=None):
    """Una rueda `prueba.whl` en la carpeta de plugins de la app, firmada por `firmante` (nombre) o sin firma."""
    origen = tmp_path / "origen" / "prueba-1.0-py3-none-any.whl"
    origen.parent.mkdir(parents=True, exist_ok=True)
    origen.write_bytes(b"PK rueda de prueba")
    publica = None
    if firmante:
        publica = sdk_firmas_whl.generar_clave(tmp_path / "firma.pem")
        sdk_firmas_whl.firmar(origen, tmp_path / "firma.pem", firmante)
    destino = tmp_path / "plugins" / "prueba.whl"
    destino.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(origen, destino)
    if firmante:
        shutil.copy(sdk_firmas_whl.ruta_firma(origen), sdk_firmas_whl.ruta_firma(destino))
    return publica


def test_la_tarjeta_dice_la_firma_solo_si_el_plugin_viene_de_una_rueda(app_plugins, tmp_path):  # noqa: F811
    assert DialogoPlugins()._tarjetas["prueba"].firma.isHidden()                     # sin .whl: nada que mostrar
    _rueda_instalada(tmp_path)
    assert DialogoPlugins()._tarjetas["prueba"].firma.text() == "Sin firma"


def test_la_tarjeta_pasa_de_firmante_desconocido_a_de_confianza_y_a_invalida(app_plugins, tmp_path):  # noqa: F811
    publica = _rueda_instalada(tmp_path, "Ana")
    dlg = DialogoPlugins()
    dlg.show()
    firma = dlg._tarjetas["prueba"].firma
    assert firma.text() == "Firma: firmante desconocido" and firma.isVisible()        # sin el nombre: lo escribió él
    assert "Dice llamarse: Ana" in firma.toolTip()
    sdk_firmas_whl.confiar(publica, "Ana (taller)")
    dlg._listar(set())
    corta = sdk_firmas_whl.huella(publica)[:8]                      # dos firmantes con el mismo nombre se distinguen por la huella
    assert dlg._tarjetas["prueba"].firma.text() == f"Firma: de confianza (Ana (taller) · {corta})"   # el nombre de TU lista
    assert sdk_firmas_whl.huella(publica) in dlg._tarjetas["prueba"].firma.toolTip()
    (tmp_path / "plugins" / "prueba.whl").write_bytes(b"cambiada")
    dlg._listar(set())
    assert dlg._tarjetas["prueba"].firma.text() == "⚠ Firma inválida"
    dlg.close()


def test_agregar_y_quitar_un_firmante_se_guarda_en_el_acto(app_plugins, tmp_path, monkeypatch):  # noqa: F811
    pagina = PaginaFirmantes()
    assert pagina.lista.count() == 0 and not pagina.quitar.isEnabled()
    publica = sdk_firmas_whl.generar_clave(tmp_path / "otra.pem")
    dialogo = DialogoAgregarFirmante()
    dialogo.nombre.setText("Ana")
    dialogo.clave.setText("no es una clave")
    dialogo.boton_ok.click()
    assert dialogo.result() == 0 and dialogo.estado.text() == "⚠ La clave tiene 64 letras y números (a-f, 0-9)."   # a la vista
    dialogo.nombre.setText("   ")
    dialogo.boton_ok.click()
    assert dialogo.result() == 0 and "nombre" in dialogo.estado.text()
    dialogo.nombre.setText("Ana")
    dialogo.clave.setText(f"  {publica.upper()} ")                    # pegada con espacios y en mayúsculas
    dialogo.boton_ok.click()
    assert dialogo.result() == 1
    pagina.refrescar()
    assert pagina.lista.count() == 1 and pagina.lista.item(0).text().startswith("Ana · huella ")
    assert [c["name"] for c in sdk_firmas_whl.claves_confiables()] == ["Ana"]
    pagina.lista.setCurrentRow(0)
    monkeypatch.setattr(QMessageBox, "exec", lambda self: QMessageBox.No)               # «No» (el de por defecto): no quita
    QTest.mouseClick(pagina.quitar, Qt.LeftButton)
    assert pagina.lista.count() == 1 and sdk_firmas_whl.claves_confiables()
    monkeypatch.setattr(QMessageBox, "exec", lambda self: QMessageBox.Yes)
    QTest.mouseClick(pagina.quitar, Qt.LeftButton)
    assert pagina.lista.count() == 0 and not sdk_firmas_whl.claves_confiables()


def test_preferencias_trae_la_pagina_de_firmantes():
    assert any(p[0] == "firmantes" and p[4] == [(None, "Firmantes de confianza", "firmantes", None)] for p in preferencias.PAGINAS)


def test_el_boton_firmantes_de_plugins_actualiza_las_tarjetas(app_plugins, tmp_path, monkeypatch):  # noqa: F811
    publica = _rueda_instalada(tmp_path, "Ana")
    from omnicad.ui import pagina_firmantes
    dlg = DialogoPlugins()
    assert "desconocido" in dlg._tarjetas["prueba"].firma.text()
    assert "Ana" not in dlg._tarjetas["prueba"].firma.text()
    monkeypatch.setattr(pagina_firmantes.DialogoFirmantes, "exec", lambda self: sdk_firmas_whl.confiar(publica, "Ana"))
    dlg.firmantes.click()
    assert dlg._tarjetas["prueba"].firma.text().startswith("Firma: de confianza (Ana · ")


def test_quitar_muestra_el_nombre_como_texto_plano_y_con_la_huella(app_plugins, tmp_path, monkeypatch):  # noqa: F811
    publica = sdk_firmas_whl.generar_clave(tmp_path / "k.pem")
    sdk_firmas_whl.confiar(publica, "<b>Ana</b>")
    pagina = PaginaFirmantes()
    pagina.lista.setCurrentRow(0)
    visto = {}

    def _ver(caja):
        visto.update(texto=caja.text(), formato=caja.textFormat())
        return QMessageBox.No
    monkeypatch.setattr(QMessageBox, "exec", _ver)
    QTest.mouseClick(pagina.quitar, Qt.LeftButton)
    assert visto["formato"] == Qt.PlainText and "<b>Ana</b>" in visto["texto"] and sdk_firmas_whl.huella(publica)[:8] in visto["texto"]
    assert sdk_firmas_whl.claves_confiables()
