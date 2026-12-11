"""Galería de plugins (P-449): tarjetas de los ejemplos con huella, permisos y un clic para instalar y activar."""
import shutil
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel

from omnicad import api, sdk, sdk_galeria
from omnicad.api import registro
from omnicad.ui.dialogo_galeria import DialogoGaleria
from omnicad.ui.dialogo_plugins import DialogoPlugins

EJEMPLOS = Path(__file__).resolve().parents[2] / "ejemplos" / "plugins"


@pytest.fixture
def datos(monkeypatch, tmp_path):
    """Carpeta de datos vacía y sin plugins del entorno: instalar acá no toca nada de la persona."""
    monkeypatch.delenv("OMNICAD_PLUGINS", raising=False)
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    monkeypatch.setattr(sdk, "entry_points", lambda **_: [])
    return tmp_path


def _copia(tmp_path):
    destino = tmp_path / "ejemplos"
    shutil.copytree(EJEMPLOS, destino, ignore=shutil.ignore_patterns("__pycache__", "dist", "target", "build"))
    return destino


def test_cada_ejemplo_trae_su_tarjeta_y_su_huella_vigente(datos):
    """Si falla: cambió un ejemplo; rehacé el índice con `python -m omnicad.sdk_galeria` (desde clon/)."""
    tarjetas = sdk_galeria.listar()
    assert len(tarjetas) >= 17 and all(t["verified"] for t in tarjetas)
    por_id = {t["id"]: t for t in tarjetas}
    assert {"lee", "eventos"} == {p["key"] for p in por_id["medidas"]["permissions"]}
    assert "archivos" in {p["key"] for p in por_id["off"]["permissions"]}
    assert "datos" in {p["key"] for p in por_id["fichas"]["permissions"]}
    assert all(t["description"] and t["permissions"] and len(t["description"]) <= 90 for t in tarjetas)
    assert not any(t["installed"] or t["active"] for t in tarjetas)


def test_cada_ejemplo_con_tarjeta_trae_su_captura_y_no_cambia_la_huella(datos):
    """P-464: los que declaran comando, acción o panel traen `captura.png` (se rehace con `scripts/capturas_galeria.py`)."""
    for tarjeta in sdk_galeria.listar():
        carpeta = EJEMPLOS / tarjeta["folder"]
        texto = "".join(ruta.read_text(encoding="utf-8") for ruta in carpeta.glob("*.py"))
        con_tarjeta = any(f"@plugin.{m}" in texto or f"plugin.{m}(" in texto for m in ("comando", "accion", "panel"))
        assert bool(tarjeta["screenshot"]) == con_tarjeta, tarjeta["folder"]
        if con_tarjeta:
            assert QImage(tarjeta["screenshot"]).height() > 100, tarjeta["folder"]
    assert all(t["verified"] for t in sdk_galeria.listar())       # la captura no entra en la huella


def test_un_ejemplo_cambiado_se_nota_y_no_se_instala(datos, tmp_path):
    base = _copia(tmp_path)
    modulo = base / "01_simple" / "omnicad_plugin_medidas.py"
    modulo.write_bytes(modulo.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))    # solo los finales de línea
    assert sdk_galeria.listar(base)[0]["verified"] is True
    modulo.write_text(modulo.read_text(encoding="utf-8") + "\nprint('cambio')\n", encoding="utf-8")
    assert sdk_galeria.listar(base)[0]["verified"] is False
    with pytest.raises(ValueError, match="no coincide con su huella"):
        sdk_galeria.instalar("medidas", carpeta_ejemplos=base)
    assert sdk.plugins_instalados() == {}
    (base / sdk_galeria.INDICE).unlink()
    assert sdk_galeria.listar(base)[0]["verified"] is None      # sin índice: se ve, pero no figura como verificado


def test_instalar_con_un_clic_deja_el_plugin_instalado_y_activo(datos):
    assert sdk_galeria.instalar("medidas") == {"id": "medidas", "installed": True, "active": True}
    assert sdk.plugins_instalados() == {"medidas": 1} and sdk.autorizados() == ("medidas",)
    tarjeta = next(t for t in sdk_galeria.listar() if t["id"] == "medidas")
    assert tarjeta["installed"] and tarjeta["active"]
    with pytest.raises(ValueError, match="Ya está instalado"):
        sdk_galeria.instalar("medidas")
    with pytest.raises(ValueError, match="No hay un ejemplo"):
        sdk_galeria.instalar("no_existe")


def test_instalar_sin_activar_no_autoriza(datos):
    sdk_galeria.instalar("placa", activar=False)
    assert sdk.plugins_instalados() == {"placa": 1} and sdk.autorizados() == ()


def test_la_herramienta_lista_pero_no_instala(datos):
    respuesta = api.llamar(api.Sesion(), "list_plugin_gallery", {})
    assert respuesta["ok"], respuesta
    assert len(respuesta["result"]["plugins"]) == len(sdk_galeria.listar()) and "lee" in respuesta["result"]["permission_names"]
    assert sdk.plugins_instalados() == {}
    assert not [n for n in registro._CATALOGO if "gallery" in n and n != "list_plugin_gallery"]


def test_la_ventana_muestra_tarjetas_y_un_clic_instala(datos):
    app = QApplication.instance() or QApplication([])
    dlg = DialogoGaleria()
    dlg.show()
    assert len(dlg.botones) == len(sdk_galeria.listar()) and all(b.isEnabled() for b in dlg.botones.values())
    assert any(e.text() == "✔ Verificado" for e in dlg.findChildren(QLabel))
    QTest.mouseClick(dlg.botones["medidas"], Qt.LeftButton)
    app.processEvents()
    assert sdk.autorizados() == ("medidas",)
    assert dlg.botones["medidas"].text() == "Instalado" and not dlg.botones["medidas"].isEnabled()
    assert dlg.estado.text().startswith("✓ Instalado")
    dlg.close()


def test_la_ventana_dice_el_error_en_un_renglon(datos, monkeypatch):
    QApplication.instance() or QApplication([])
    monkeypatch.setattr(sdk_galeria, "instalar", lambda *a, **k: (_ for _ in ()).throw(ValueError("x" * 200)))
    dlg = DialogoGaleria()
    dlg.show()
    QTest.mouseClick(dlg.botones["medidas"], Qt.LeftButton)
    assert dlg.estado.text().startswith("⚠") and len(dlg.estado.text()) <= 61
    dlg.close()


def test_sin_ejemplos_lo_dice_y_no_rompe(datos, tmp_path):
    QApplication.instance() or QApplication([])
    dlg = DialogoGaleria(carpeta_ejemplos=tmp_path / "nada")
    assert dlg.botones == {} and any("No disponible" in e.text() for e in dlg.findChildren(QLabel))
    dlg.close()


def test_el_gestor_de_plugins_abre_la_galeria(datos, monkeypatch):
    QApplication.instance() or QApplication([])
    abierta = []
    monkeypatch.setattr(DialogoGaleria, "exec", lambda self: abierta.append(self) or sdk_galeria.instalar("medidas"))
    dlg = DialogoPlugins()
    assert dlg.galeria.isEnabled()
    dlg.galeria.click()
    assert abierta and dlg._items["medidas"].checkState() == Qt.Checked      # el gestor se refresca con lo instalado
    dlg.close()
    monkeypatch.setenv("OMNICAD_PLUGINS", "")
    assert not DialogoPlugins().galeria.isEnabled()


def test_en_la_app_instalada_los_ejemplos_salen_de_su_carpeta(monkeypatch, tmp_path):
    import importlib
    monkeypatch.setattr("sys.frozen", True, raising=False)
    monkeypatch.setattr("sys._MEIPASS", str(tmp_path), raising=False)
    try:
        assert importlib.reload(sdk_galeria).CARPETA_EJEMPLOS == tmp_path / "ejemplos_plugins"
    finally:
        monkeypatch.undo()
        importlib.reload(sdk_galeria)


# ---------------------------------------------------------------- lo que toca un .whl de otra persona (P-465)
def test_un_whl_dice_lo_que_toca_leyendo_su_codigo(tmp_path):
    from test_sdk_paquetes import rueda
    claves = lambda ruta: [p["key"] for p in sdk_galeria.permisos_paquete(ruta)]    # noqa: E731
    assert claves(rueda(tmp_path)) == ["lee"]                       # solo una herramienta que lee
    otra = tmp_path / "otra"
    otra.mkdir()
    ruta = rueda(otra, codigo_calculo="import urllib.request\nfrom subprocess import run\n")
    assert claves(ruta) == ["lee", "red", "programas"]
    tercera = tmp_path / "tercera"
    tercera.mkdir()
    assert "programas" in claves(rueda(tercera, codigo_calculo="import os\ndef f():\n    os.system('x')\n"))
    quinta = tmp_path / "quinta"
    quinta.mkdir()
    assert "programas" in claves(rueda(quinta, codigo_calculo="from os import system\n"))
    cuarta = tmp_path / "cuarta"
    cuarta.mkdir()
    assert claves(rueda(cuarta, codigo_calculo="def (:\n")) == ["lee"]          # código que no se lee: no rompe ni inventa


def test_la_herramienta_de_revision_dice_lo_que_toca(tmp_path):
    from test_sdk_paquetes import rueda
    ruta = rueda(tmp_path, codigo_calculo="import socket\n")
    revision = api.llamar(api.Sesion(), "check_plugin_package", {"path": str(ruta)})
    assert revision["ok"], revision
    assert [p["key"] for p in revision["result"]["touches"]] == ["lee", "red"]
