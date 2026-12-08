"""P-269: confirmación de procedencia en la tarjeta local."""
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
from _omplugin import manifiesto

from omnicad import sdk_firmas_nativas as firmas
from omnicad.ui import dialogo_plugins as ui


@pytest.mark.parametrize("estado", ["valid", "unsigned", "invalid", "unavailable"])
def test_tarjeta_publicador(tmp_path, monkeypatch, estado):
    app = QApplication.instance() or QApplication([])
    m = manifiesto({"engines/motor.exe": b"motor"}, format=5)
    if estado != "unsigned":
        m = firmas.firmar(m, "<b>Publicador</b>", ec.generate_private_key(ec.SECP256R1()))
    if estado == "invalid":
        m["publisher"]["name"] = "Modificado"
    if estado == "unavailable":
        def falta():
            raise ImportError("cryptography")
        monkeypatch.setattr(firmas, "_biblioteca", falta)
    registro = {"sha256": "a" * 64, "manifest": m}
    monkeypatch.setattr(ui.sdk_gestor_nativo, "instalados", lambda: {"motor": registro})
    monkeypatch.setattr(ui.sdk_gestor_nativo, "concedido", lambda _: False)
    monkeypatch.setattr(ui.sdk_gestor_nativo, "extraccion", lambda _: tmp_path)
    dlg = ui.DialogoAutorizarNativo("motor")
    llamadas = []
    monkeypatch.setattr(ui.sdk_gestor_nativo, "conceder", lambda nombre, **kw: llamadas.append((nombre, kw)))
    try:
        assert dlg.publicador.textFormat() == Qt.PlainText
        assert firmas.estado_firma(m)["message"] in dlg.publicador.text()
        if estado == "valid":
            assert "<b>Publicador</b>" in dlg.publicador.text()
            assert firmas.estado_firma(m)["fingerprint"] in dlg.publicador.text()
        assert not dlg.boton_ok.isEnabled()
        dlg._guardar()
        assert not llamadas
        dlg.confirmar_publicador.setChecked(True)
        assert dlg.boton_ok.isEnabled() == (estado in ("valid", "unsigned"))
        dlg._guardar()
        assert llamadas == ([("motor", {"sha_esperado": registro["sha256"]})]
                            if estado in ("valid", "unsigned") else [])
        app.processEvents()
    finally:
        dlg.close()
