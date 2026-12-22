"""SDK-1630: la ventana de plugins dice cuando esta máquina no aísla un plugin .whl (B-1630) y la prueba de aislamiento no
confunde «sin disco o memoria para probar» con «no puede aislar» (B-1652)."""
import errno
import subprocess
import sys
from types import SimpleNamespace

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QMessageBox
from test_p579_firmantes_ui import _rueda_instalada
from test_sdk1631_sondeo_aislamiento import _plugin, datos, solo_linux  # noqa: F401 — fixtures
from test_sdk_dialogo_plugins import app_plugins  # noqa: F401

from omnicad import sdk, sdk_aislamiento_nativo as aislamiento, sdk_aprobaciones, sdk_proceso
from omnicad import api
from omnicad.ui.dialogo_plugins import DialogoPlugins


def _maquina(monkeypatch, plataforma, estado):
    monkeypatch.setattr(sdk_proceso, "sys", SimpleNamespace(platform=plataforma))
    monkeypatch.setattr(sdk_proceso, "_SONDEOS_LINUX", {})
    monkeypatch.setattr(sdk_proceso, "_carpeta_de_trabajo_no_sirve", lambda: None)
    monkeypatch.setattr(aislamiento, "estado_aislamiento", lambda: {"platform": "x", "notice": None, **estado})
    return sdk_proceso.estado_de_plugins()


# ------------------------------------------------------------------------------------------- B-1630: el estado

def test_linux_que_aisla_no_avisa_nada(monkeypatch):
    assert _maquina(monkeypatch, "linux", {"available": True, "backend": "linux-namespaces", "reason": None}) == {
        "isolated": True, "reason": None, "detail": None, "blocked": None}


def test_linux_sin_namespaces_dice_la_causa_en_un_renglon_y_el_arreglo_aparte(monkeypatch):
    e = _maquina(monkeypatch, "linux", {"available": False, "backend": None, "reason": aislamiento.SIN_APPARMOR})
    assert e["isolated"] is False and e["reason"] == "AppArmor bloquea el aislamiento"
    assert "sysctl kernel.apparmor_restrict_unprivileged_userns=0" in e["detail"]


def test_linux_con_el_interprete_que_no_arranca_adentro_no_dice_que_aisla(monkeypatch):
    monkeypatch.setattr(sdk_proceso, "_SONDEOS_LINUX", {("python", "omnicad"): (1.0, "salió con 1: boom")})
    monkeypatch.setattr(sdk_proceso, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.setattr(sdk_proceso, "_carpeta_de_trabajo_no_sirve", lambda: None)
    monkeypatch.setattr(aislamiento, "estado_aislamiento",
                        lambda: {"available": True, "backend": "linux-namespaces", "reason": None})
    e = sdk_proceso.estado_de_plugins()
    assert e["isolated"] is False and "salió con 1: boom" in e["reason"]


@pytest.mark.parametrize("plataforma, estado, aisla", [
    ("win32", {"available": True, "backend": "appcontainer", "reason": None}, True),
    ("win32", {"available": True, "backend": "job-object", "reason": None, "detail": "sin perfil"}, False),
    ("darwin", {"available": False, "backend": None, "reason": aislamiento.SIN_PLATAFORMA}, False),
])
def test_windows_con_solo_job_object_y_macos_no_aislan(monkeypatch, plataforma, estado, aisla):
    e = _maquina(monkeypatch, plataforma, estado)
    assert e["isolated"] is aisla and (e["reason"] is None) == aisla


def test_sin_disco_para_probar_el_estado_no_dice_disponible_ni_lo_guarda(monkeypatch):
    """B-1652 (y el caso de B-1630): antes quedaba «available» (Windows) o «no aísla» toda la sesión (Linux)."""
    monkeypatch.setattr(aislamiento.paquetes, "plataforma_actual", lambda: "linux-x64")
    aislamiento._estado.cache_clear()
    try:
        def sin_disco():
            raise OSError(errno.ENOSPC, "No space left on device")
        monkeypatch.setattr(aislamiento, "_probar_linux", sin_disco)
        e = aislamiento.estado_aislamiento()
        assert e["available"] is False and e["reason"] == aislamiento.SIN_PRUEBA and "No space" in e["detail"]
        monkeypatch.setattr(aislamiento, "_probar_linux", lambda: True)
        assert aislamiento.estado_aislamiento()["available"] is True          # no se guardó: se volvió a probar
    finally:
        aislamiento._estado.cache_clear()


def test_otro_oserror_de_la_prueba_si_es_no_puede_aislar(monkeypatch):
    monkeypatch.setattr(aislamiento.paquetes, "plataforma_actual", lambda: "linux-x64")
    monkeypatch.setattr(aislamiento, "_causa_linux", lambda: aislamiento.SIN_USERNS)
    aislamiento._estado.cache_clear()
    try:
        monkeypatch.setattr(aislamiento, "_probar_linux", lambda: (_ for _ in ()).throw(OSError(aislamiento.SIN_LINUX)))
        e = aislamiento.estado_aislamiento()
        assert e["available"] is False and e["reason"] == aislamiento.SIN_USERNS
    finally:
        aislamiento._estado.cache_clear()


def test_el_estado_de_plugins_con_sin_prueba_es_desconocido_y_bloqueado(monkeypatch):
    e = _maquina(monkeypatch, "linux", {"available": False, "backend": None, "reason": aislamiento.SIN_PRUEBA,
                                        "detail": "No space left"})
    assert e["isolated"] is None and e["blocked"] == "sin disco o permisos para probar" and e["detail"] == "No space left"


def test_la_carpeta_de_datos_sin_permiso_es_un_bloqueo(monkeypatch, tmp_path):
    """El caso que sumó el maestro: antes el estado decía «disponible» y el plugin no arrancaba."""
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    assert sdk_proceso._carpeta_de_trabajo_no_sirve() is None
    assert not [p for p in (tmp_path / "plugins_trabajo").iterdir()]                        # la prueba no deja nada
    (tmp_path / "otra").write_text("un archivo donde va la carpeta")
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path / "otra")
    assert sdk_proceso._carpeta_de_trabajo_no_sirve() == "no se puede escribir en la carpeta de datos"


@pytest.mark.skipif(sys.platform == "win32", reason="los permisos de archivo POSIX")
def test_una_carpeta_que_no_admite_permisos_es_un_bloqueo(monkeypatch, tmp_path):
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    monkeypatch.setattr(sdk_proceso, "stat", SimpleNamespace(S_IMODE=lambda modo: 0o777))     # vfat, drvfs: todo 777
    assert sdk_proceso._carpeta_de_trabajo_no_sirve() == "la carpeta de datos no admite permisos"


def test_la_herramienta_del_mcp_devuelve_el_estado(monkeypatch):
    esperado = {"isolated": False, "reason": "x", "detail": None, "blocked": None}
    monkeypatch.setattr(sdk_proceso, "estado_de_plugins", lambda: esperado)
    r = api.llamar(api.Sesion(), "get_plugin_isolation_status", {})
    assert r["ok"] and r["result"] == esperado


# ------------------------------------------------------------------------------------------- B-1652: el sondeo del intérprete

def _sondeo_que_sale(monkeypatch, stderr):
    real = subprocess.run

    def run(comando, *a, **kw):
        if "import omnicad.sdk_anfitrion" in comando:
            return SimpleNamespace(returncode=1, stderr=stderr.encode(), stdout=b"")
        return real(comando, *a, **kw)
    monkeypatch.setattr(sdk_proceso.subprocess, "run", run)


@solo_linux
@pytest.mark.parametrize("errno_", ["errno 28 ENOSPC", "errno 12 ENOMEM", "errno 24 EMFILE"])
def test_un_sondeo_que_falla_por_disco_o_memoria_ni_suelta_ni_se_guarda(datos, monkeypatch, errno_):  # noqa: F811
    _sondeo_que_sale(monkeypatch, f"No disponible: aislamiento Linux (raíz, {errno_})")
    _, confinar = _plugin(datos, "uno")
    with pytest.raises(OSError) as exc:
        sdk_proceso._arranque_linux([sys.executable], confinar)
    assert not isinstance(exc.value, sdk_proceso.SinAislamiento) and sdk_proceso._SONDEOS_LINUX == {}


@solo_linux
def test_un_sondeo_que_falla_por_otra_cosa_sigue_siendo_no_puede_aislar(datos, monkeypatch):  # noqa: F811
    _sondeo_que_sale(monkeypatch, "No disponible: aislamiento Linux (raíz, errno 1 EPERM)")
    _, confinar = _plugin(datos, "uno")
    with pytest.raises(sdk_proceso.SinAislamiento, match="EPERM"):
        sdk_proceso._arranque_linux([sys.executable], confinar)


# ------------------------------------------------------------------------------------------- B-1630: la ventana

def _dialogo(monkeypatch, tmp_path, **estado):
    _rueda_instalada(tmp_path)
    base = {"isolated": True, "reason": None, "detail": None, "blocked": None}
    monkeypatch.setattr(sdk_proceso, "estado_de_plugins", lambda: {**base, **estado})
    return DialogoPlugins()


def test_la_tarjeta_de_una_rueda_dice_sin_aislamiento_en_un_renglon(app_plugins, monkeypatch, tmp_path):  # noqa: F811
    dlg = _dialogo(monkeypatch, tmp_path, isolated=False, reason="AppArmor bloquea el aislamiento", detail="sudo sysctl x=0")
    dlg.show()
    aviso = dlg._tarjetas["prueba"].aislamiento
    assert aviso.isVisible() and aviso.text() == "⚠ Sin aislamiento: AppArmor bloquea el aislamiento"
    assert "sudo sysctl x=0" in aviso.toolTip() and "red y tus archivos" in aviso.toolTip()
    dlg.close()


def test_la_tarjeta_dice_no_arranca_si_la_carpeta_de_datos_no_sirve(app_plugins, monkeypatch, tmp_path):  # noqa: F811
    dlg = _dialogo(monkeypatch, tmp_path, blocked="la carpeta de datos no admite permisos")
    assert dlg._tarjetas["prueba"].aislamiento.text() == "⚠ No arranca: la carpeta de datos no admite permisos"
    dlg._tarjetas["prueba"].poner_aislamiento({"blocked": None, "isolated": False, "reason": "x" * 100, "detail": None})
    assert len(dlg._tarjetas["prueba"].aislamiento.text()) <= 60 and "x" * 100 in dlg._tarjetas["prueba"].aislamiento.toolTip()


def test_si_aisla_o_no_es_una_rueda_no_hay_renglon(app_plugins, monkeypatch, tmp_path):  # noqa: F811
    assert _dialogo(monkeypatch, tmp_path)._tarjetas["prueba"].aislamiento.isHidden()                  # aísla
    sin_rueda = DialogoPlugins()                                                                  # el de pip: no hay rueda
    (tmp_path / "plugins" / "prueba.whl").unlink()
    sin_rueda._listar(set())
    monkeypatch.setattr(sdk_proceso, "estado_de_plugins", lambda: {"isolated": False, "reason": "x", "detail": None, "blocked": None})
    sin_rueda._listar(set())
    assert sin_rueda._tarjetas["prueba"].aislamiento.isHidden()


def _preguntas(monkeypatch, respuesta):
    hechas = []

    def question(*a, **kw):
        hechas.append(a[2])
        return respuesta
    monkeypatch.setattr(QMessageBox, "question", question)
    return hechas


@pytest.mark.parametrize("declara, aisla, pregunta", [
    (["lee", "red"], False, True), (["lee", "programas"], False, True),
    (["lee"], False, False), (["lee", "red"], True, False), (["lee", "red"], None, False)])
def test_activar_una_rueda_que_pide_red_sin_aislamiento_pide_confirmar(app_plugins, monkeypatch, tmp_path,  # noqa: F811
                                                                      declara, aisla, pregunta):
    dlg = _dialogo(monkeypatch, tmp_path, isolated=aisla)
    monkeypatch.setattr(sdk_aprobaciones, "declarados", lambda ruta: declara)
    hechas = _preguntas(monkeypatch, QMessageBox.No)
    assert dlg._confirmar_sin_aislamiento(["prueba"]) is (not pregunta)
    assert bool(hechas) is pregunta and (not pregunta or "prueba" in hechas[0] and "red o programas" in hechas[0])
    hechas = _preguntas(monkeypatch, QMessageBox.Yes)
    assert dlg._confirmar_sin_aislamiento(["prueba"]) is True


def test_decir_que_no_deja_el_plugin_sin_activar(app_plugins, monkeypatch, tmp_path):  # noqa: F811
    dlg = _dialogo(monkeypatch, tmp_path, isolated=False)
    monkeypatch.setattr(sdk_aprobaciones, "declarados", lambda ruta: ["lee", "red"])
    dlg._items["prueba"].setCheckState(Qt.Checked)
    _preguntas(monkeypatch, QMessageBox.No)
    dlg._guardar()
    assert sdk.autorizados() == () and dlg.result() != QDialog.Accepted
    _preguntas(monkeypatch, QMessageBox.Yes)
    dlg._guardar()
    assert sdk.autorizados() == ("prueba",)


def test_uno_ya_activo_no_vuelve_a_preguntar(app_plugins, monkeypatch, tmp_path):  # noqa: F811
    sdk.guardar_autorizados(["prueba"])
    dlg = _dialogo(monkeypatch, tmp_path, isolated=False)
    monkeypatch.setattr(sdk_aprobaciones, "declarados", lambda ruta: ["lee", "red"])
    assert _preguntas(monkeypatch, QMessageBox.No) == [] and dlg._confirmar_sin_aislamiento(["prueba"]) is True
