"""P-293 (prueba del novato SDK 2.1): la tarjeta de tarea crece también a lo ancho, el gráfico avisa que ya se ve y la
tarjeta de optimización muestra todas sus columnas. Sin motor: solo la parte de Qt."""
from types import SimpleNamespace

import numpy as np
from PySide6.QtCore import QSize
from PySide6.QtWidgets import QApplication, QDialog, QScrollArea, QVBoxLayout, QWidget

from omnicad import sdk_datos_nativos as datos
from omnicad.ui import dialogo_tarea_nativa as tarjeta
from omnicad.ui import visualizacion_cientifica as vista


def _app():
    return QApplication.instance() or QApplication([])


def test_crecer_ensancha_la_tarjeta_hasta_ver_el_contenido():
    _app()
    dlg = QDialog()
    dlg.resize(300, 200)
    cuerpo, hijo = QWidget(), QWidget()
    hijo.setMinimumSize(QSize(500, 150))          # más ancho que la tarjeta: antes quedaba tras una barra horizontal
    QVBoxLayout(cuerpo).addWidget(hijo)
    dlg.scroll = QScrollArea(widgetResizable=True)
    dlg.scroll.setWidget(cuerpo)
    QVBoxLayout(dlg).addWidget(dlg.scroll)
    dlg.show()
    tarjeta.DialogoTareaNativa._crecer(dlg)
    QApplication.processEvents()
    assert dlg.width() >= 500 and dlg.scroll.viewport().width() >= 500
    assert dlg.height() >= 200
    dlg.close()


def test_el_grafico_avisa_cuando_ya_se_ve(tmp_path, monkeypatch):
    _app()
    ruta = tmp_path / "d.csv"
    ruta.write_bytes(b"x,y\n1,4\n2,8\n")
    v = vista.VistaCientifica(datos.leer_datos(ruta, "csv"))
    avisos = []
    v.graficado.connect(lambda: avisos.append(1))

    class Inmediato:
        def __init__(self, target, daemon=None):
            self._target = target

        def start(self):
            self._target()

    monkeypatch.setattr(vista, "threading", SimpleNamespace(Thread=Inmediato))
    v._preparar()
    v._recibir()
    assert avisos == [1]
    v.deleteLater()


def test_la_tabla_de_campos_muestra_minimo_y_maximo():
    _app()
    resumen = {"point_fields": [{"name": "altura", "components": 1, "min": 0.0, "max": 10.0}],
               "cell_fields": [{"name": "area", "components": 1, "min": 50.0, "max": 50.0}]}
    tabla = tarjeta._tabla_campos(SimpleNamespace(resumen=resumen))
    assert tabla.minimumWidth() >= tabla.horizontalHeader().length()
    assert np.isclose(float(tabla.item(0, 4).text()), 10.0)


def test_la_optimizacion_no_esconde_estado_y_valor(monkeypatch):
    from omnicad.ui.dialogo_optimizacion_nativa import DialogoOptimizacionNativa
    app = _app()
    tarea = {"args": {"factor": {"type": "float", "label": "Factor", "default": 2.0}},
             "inputs": {}, "outputs": {"nuevos": {"format": "json", "label": "Nuevos valores"}}}
    dlg = DialogoOptimizacionNativa("abc123", tarea)
    assert dlg.minimumWidth() >= dlg.fontMetrics().averageCharWidth() * 70
    assert dlg.estado.minimumHeight() >= 3 * dlg.fontMetrics().lineSpacing()
    dlg.deleteLater()
    app.processEvents()
