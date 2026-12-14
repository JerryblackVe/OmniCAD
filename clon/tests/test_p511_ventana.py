"""P-511 (SDK 1.56), la parte de la ventana: el informe de importación (Copiar / Guardar… / Cerrar) y las opciones al exportar.
Usa el plugin `plugins_prueba/formato_con_informe` (fixture `piezas`)."""
import os
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QPushButton

from omnicad import api
from omnicad import sdk_formatos_archivo as formatos
from omnicad.io_archivos import abrir_externo
from omnicad.ui import dialogos_formato
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal
from test_p511_formato_informe import piezas  # noqa: F401  (fixture)

INFORME = [{"severidad": "aviso", "mensaje": "Caja enorme", "grupo": "Medidas"},
           {"severidad": "error", "mensaje": "Renglón 6 ilegible", "grupo": "Renglones"},
           {"severidad": "info", "mensaje": "5 cuerpos", "grupo": ""}]


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def ventana(app, tmp_path):
    v = VentanaPrincipal(api.Sesion().doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    yield v
    for p in v._pestanas:
        p.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()


def _captura(dialogo, nombre, tmp_path):
    """La captura de la ventana a 100 %; con OMNICAD_CAPTURAS=<carpeta> también se deja ahí para mirarla (regla 20)."""
    dialogo.show()
    QApplication.processEvents()
    imagen = dialogo.grab()
    assert not imagen.isNull() and imagen.save(str(tmp_path / nombre))
    if carpeta := os.environ.get("OMNICAD_CAPTURAS"):
        imagen.save(str(Path(carpeta) / nombre))
    return imagen


def test_informe_de_importacion_agrupa_copia_y_guarda(app, tmp_path):
    d = dialogos_formato.DialogoInformeImportacion(INFORME, "a.pzs")
    assert d.detalle.isReadOnly() and "[ERROR] Renglón 6 ilegible" in d.detalle.toPlainText()
    assert d.resumen.text() == "⚠ a.pzs: 1 error(es), 1 aviso(s)"
    assert d.boton_cancelar.isHidden() and d.boton_ok.text() == "Cerrar"
    d.boton_copiar.click()
    assert QGuiApplication.clipboard().text() == d.texto and "✓ Copiado" == d.estado.text()
    destino = tmp_path / "informe.txt"
    d.guardar(str(destino))
    assert destino.read_text(encoding="utf-8") == d.texto and d.estado.text().startswith("✓ Guardado")
    d.guardar(str(tmp_path / "no_existe" / "x.txt"))                      # una carpeta que no existe: avisa, no revienta
    assert d.estado.text().startswith("⚠ No se pudo guardar")
    _captura(d, "p511_informe.png", tmp_path)
    d.close()


def test_solo_informacion_no_interrumpe(ventana):
    assert dialogos_formato.mostrar_informe(ventana, [INFORME[2]], "a.pzs") is None
    assert dialogos_formato.mostrar_informe(ventana, [], "a.pzs") is None
    d = dialogos_formato.mostrar_informe(ventana, INFORME, "a.pzs")
    assert d is not None and d.isVisible() and ventana._dialogo_informe is d
    d.close()


def test_insertar_muestra_el_informe_del_paso(piezas, ventana):          # noqa: F811
    op = abrir_externo.operacion_para_insertar(piezas / "a.pzs", "op1")
    ventana._informe_de_importacion([op], "a.pzs")
    d = ventana._dialogo_informe
    assert d.isVisible() and d.informe == op.p["informe"] and "Renglones ilegibles:" in d.texto
    d.close()


def test_abrir_un_archivo_de_plugin_muestra_el_informe(piezas, ventana):    # noqa: F811
    doc, avisos = abrir_externo.documento_desde_archivo(piezas / "a.pzs")
    ventana._dialogo_informe = None
    ventana._externo_abierto(str(piezas / "a.pzs"), doc, avisos)
    assert ventana._dialogo_informe is not None and ventana._dialogo_informe.isVisible()
    ventana._dialogo_informe.close()


def test_opciones_de_exportacion_desde_lo_declarado(piezas, app, tmp_path):   # noqa: F811
    d = dialogos_formato.DialogoOpcionesExportacion(formatos.REGISTRADOS[".pzs"])
    assert d.valores() == {"unidades": "mm", "colores": True}
    assert isinstance(d.campos["unidades"], QComboBox) and isinstance(d.campos["colores"], QCheckBox)
    d.campos["unidades"].setCurrentIndex(d.campos["unidades"].findData("cm"))
    d.campos["colores"].setChecked(False)
    assert d.valores() == {"unidades": "cm", "colores": False}
    assert [b.text() for b in d.findChildren(QPushButton)] == ["?", "Cancelar", "Aceptar"]
    _captura(d, "p511_opciones.png", tmp_path)
    d.close()


def test_mas_de_cinco_opciones_van_en_mas_opciones(app):
    opciones = {f"o{k}": {"etiqueta": f"Opción {k}", "tipo": "entero", "defecto": k, "minimo": 0, "maximo": 9} for k in range(6)}
    opciones["texto"] = {"etiqueta": "Texto", "tipo": "texto", "defecto": "x"}
    opciones["num"] = {"etiqueta": "Número", "tipo": "numero", "defecto": 1.5, "minimo": 0, "maximo": 9}
    formato = formatos.Formato("p", ".zzz", "Zeta", None, lambda c, o: "", opciones)
    d = dialogos_formato.DialogoOpcionesExportacion(formato)
    assert d.valores() == {**{f"o{k}": k for k in range(6)}, "texto": "x", "num": 1.5}
    d.show()
    from omnicad.ui.formulario import Seccion
    mas = d.findChild(Seccion)
    assert mas is not None and not mas.abierta and d.campos["o4"].isVisible() and not d.campos["o5"].isVisible()
    d.close()


def test_exportar_pregunta_las_opciones_y_las_pasa(piezas, ventana, monkeypatch, tmp_path):   # noqa: F811
    s = api.Sesion()
    assert api.llamar(s, "insert_file", {"path": str(piezas / "a.pzs")})["ok"]
    ventana.abrir_en_pestana(s.doc)
    destino = tmp_path / "salida.pzs"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(destino), "Piezas de prueba (*.pzs)")))

    def elegir(self):
        self.campos["unidades"].setCurrentIndex(self.campos["unidades"].findData("cm"))
        self.campos["colores"].setChecked(False)
        return QDialog.Accepted

    monkeypatch.setattr(dialogos_formato.DialogoOpcionesExportacion, "exec", elegir)
    ventana.exportar()
    primeras = destino.read_text(encoding="utf-8").splitlines()
    assert len(primeras) == 5 and primeras[0] == "Exportado; Tapa; 1; 1; 0.2; #cccccc"
    destino.unlink()
    monkeypatch.setattr(dialogos_formato.DialogoOpcionesExportacion, "exec", lambda self: QDialog.Rejected)
    ventana.exportar()
    assert not destino.exists()                                          # Cancelar: no se escribe nada
