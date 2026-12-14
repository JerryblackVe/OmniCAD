"""P-535: al abrir un archivo cuyos datos de un plugin se pasaron de formato (P-519), o quedaron como estaban porque el
plugin es más viejo o su migración falló, la persona lo ve en la ventana (1 renglón con ícono) y un agente lo recibe en
`avisos` de open_document. Ejemplo: plugins_prueba/formato_de_datos."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402
from test_p519_formato_datos import _doc_viejo  # noqa: E402
from test_sdk_ejemplos import _caja, _llamar, activar  # noqa: E402,F401 (activar es el fixture)

from omnicad.io_archivos import proyecto  # noqa: E402
from omnicad.timeline.documento import Documento  # noqa: E402
from omnicad.ui.preferencias import Preferencias  # noqa: E402
from omnicad.ui.ventana import VentanaPrincipal  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def ventana(qapp, tmp_path):
    v = VentanaPrincipal(Documento(), prefs=Preferencias(QSettings(str(tmp_path / "a.ini"), QSettings.IniFormat)))
    v.resize(1500, 900)
    v.show()
    qapp.processEvents()
    yield v
    for p in v._pestanas:
        p.doc.modificado = False
    v.close()
    v.deleteLater()
    qapp.processEvents()


def test_abrir_un_archivo_migrado_deja_un_aviso_corto_y_pide_guardar(activar, tmp_path):  # noqa: F811
    activar("formato_de_datos")
    ruta, _ = _doc_viejo(tmp_path)
    doc = proyecto.abrir(ruta)
    assert doc.avisos_apertura == ["⚠ «notas»: datos pasados al formato 3. Guardá el archivo."] and doc.avisos_plugins == []
    assert all(len(a) <= 60 for a in doc.avisos_apertura)


def test_un_formato_mas_nuevo_avisa_sin_marcar_el_archivo_como_cambiado(activar, tmp_path):  # noqa: F811
    activar("formato_de_datos")
    sesion = _caja()
    sesion.doc.fijar_datos_de_plugin("notas", {"x": 1}, formato=9)
    ruta = tmp_path / "nuevo.omnicad"
    _llamar(sesion, "save_document", path=str(ruta))
    doc = proyecto.abrir(ruta)
    assert doc.avisos_plugins == ["⚠ «notas» es más viejo que el archivo: actualizalo."] and not doc.avisos_apertura


def test_open_document_entrega_el_aviso_al_agente(activar, tmp_path):  # noqa: F811
    activar("formato_de_datos")
    ruta, _ = _doc_viejo(tmp_path)
    sesion = _caja()
    sesion.doc.modificado = False
    resultado = _llamar(sesion, "open_document", path=str(ruta), discard=True)
    assert any("«notas»: datos pasados al formato 3" in a for a in sesion.avisos), (sesion.avisos, resultado)


def test_la_ventana_muestra_el_aviso_al_abrir(activar, ventana, tmp_path):  # noqa: F811
    activar("formato_de_datos")
    ruta, _ = _doc_viejo(tmp_path)
    ventana._abierto(proyecto.abrir(ruta), ruta, ruta, None)
    assert "«notas»: datos pasados al formato 3" in ventana.timeline.estado.toolTip()
    assert "…" not in ventana.timeline.estado.text()            # cabe entero en 1 renglon, sin recortar
    assert ventana.doc.modificado                         # hay que guardar para que quede el formato nuevo
