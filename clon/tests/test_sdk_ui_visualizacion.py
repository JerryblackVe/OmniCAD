"""Vista científica en la tarjeta (P-283): controles grises con motivo y gráfico a pedido, sin Qt en el cálculo."""
from types import SimpleNamespace

import numpy as np
from PySide6.QtWidgets import QApplication

from omnicad import sdk_datos_nativos as datos
from omnicad import sdk_formatos_ciencia as ciencia
from omnicad.ui import visualizacion_cientifica as vista


def _app():
    return QApplication.instance() or QApplication([])


def _csv(tmp_path, bruto):
    ruta = tmp_path / "d.csv"
    ruta.write_bytes(bruto)
    return datos.leer_datos(ruta, "csv")


def test_sin_campos_escalares_queda_en_gris():
    _app()
    r = ciencia.Rejilla(np.zeros((1, 3)), np.array([], dtype=int), np.array([0]), np.array([], dtype=int),
                        {"v": ciencia.Campo("point", np.zeros((1, 3)))})
    v = vista.VistaCientifica(datos.Datos("vtk", b"", r.resumen(), r))
    try:
        assert not v.selector_a.isEnabled() and not v.selector_b.isEnabled() and not v.boton.isEnabled()
        assert "Sin campos escalares" in v.estado.text()
    finally:
        v.deleteLater()


def test_csv_sin_filas_queda_en_gris(tmp_path):
    _app()
    v = vista.VistaCientifica(_csv(tmp_path, b"x,y\n"))
    try:
        assert not v.selector_a.isEnabled() and not v.boton.isEnabled()
        assert "Sin filas de datos" in v.estado.text()
    finally:
        v.deleteLater()


def test_ver_grafico_muestra_el_svg(tmp_path, monkeypatch):
    _app()
    v = vista.VistaCientifica(_csv(tmp_path, b"x,y\n1,4\n2,8\n"))

    class Inmediato:
        def __init__(self, target, daemon=None):
            self._target = target

        def start(self):
            self._target()

    monkeypatch.setattr(vista, "threading", SimpleNamespace(Thread=Inmediato))
    try:
        v._preparar()
        assert not v.boton.isEnabled()
        v._recibir()
        assert v.estado.text() == "" and v.boton.isEnabled()
        assert not v.imagen.isHidden() and v.imagen.renderer().isValid()

        # P-390: se guarda lo que se ve; con el gráfico viejo no hay botón.
        destino = {}
        monkeypatch.setattr(vista.QFileDialog, "getSaveFileName", lambda *a: (destino["ruta"], ""))
        destino["ruta"] = str(tmp_path / "grafico")
        v.guardar.click()
        assert (tmp_path / "grafico.svg").read_bytes().lstrip().startswith(b"<?xml")
        assert v.estado.text() == "Vista guardada"
        v.guardar.click()      # el diálogo no confirmó «grafico.svg»: no se pisa
        assert v.estado.text() == "No se pudo guardar: ya existe ese archivo"
        destino["ruta"] = str(tmp_path / "grafico.svg")
        v.guardar.click()      # este nombre sí lo confirmó el diálogo
        assert v.estado.text() == "Vista guardada"
        v.selector_a.setCurrentIndex(1)
        assert v.guardar.isHidden() and v.imagen.isHidden()
    finally:
        v.deleteLater()
