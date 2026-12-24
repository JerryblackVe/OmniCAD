"""SDK-1630: la ventana de plugins dice cuando esta máquina no aísla un plugin .whl (B-1630) y la prueba de aislamiento no
confunde «sin disco o memoria para probar» con «no puede aislar» (B-1652)."""
import errno
import subprocess
import sys
from types import SimpleNamespace
from zipfile import BadZipFile

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QMessageBox
from test_p579_firmantes_ui import _rueda_instalada
from test_sdk1631_sondeo_aislamiento import _plugin, datos, solo_linux  # noqa: F401 — fixtures
from test_sdk_dialogo_plugins import app_plugins  # noqa: F401

from omnicad import sdk, sdk_aislamiento_nativo as aislamiento, sdk_aprobaciones, sdk_proceso
from omnicad import api
from omnicad.ui.dialogo_instalar_plugin import DialogoInstalarPlugin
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
@pytest.mark.parametrize("texto", ["No disponible: aislamiento Linux (raíz, errno 1 EPERM)",
                                   "No disponible: aislamiento Linux (privilegios)",
                                   "unshare: unshare failed: Operation not permitted",
                                   "unshare: unshare failed: No space left on device",       # tope de namespaces, no disco
                                   "unshare: write failed /proc/self/uid_map: Operation not permitted",
                                   "unshare: cannot open /proc/self/setgroups: Permission denied",
                                   "python: error while loading shared libraries: libz.so.1: cannot open shared object file: "
                                   "No such file or directory"])
def test_un_sondeo_con_causa_conocida_sigue_siendo_no_puede_aislar(datos, monkeypatch, texto):  # noqa: F811
    _sondeo_que_sale(monkeypatch, texto)
    _, confinar = _plugin(datos, "uno")
    with pytest.raises(sdk_proceso.SinAislamiento, match="salió con 1"):
        sdk_proceso._arranque_linux([sys.executable], confinar)


@solo_linux
@pytest.mark.parametrize("texto", ["unshare: fork failed: Cannot allocate memory",       # B-1750: sin memoria o procesos
                                   "unshare: unshare failed: Resource temporarily unavailable",
                                   "No disponible: aislamiento Linux (raíz, errno 16 EBUSY)",
                                   "Fatal Python error: algo que no conocemos", "carga lenta",
                                   "python: error while loading shared libraries: libz.so.1: failed to map segment from shared "
                                   "object",                                      # B-1750: el cargador sin memoria no es «falta la biblioteca»
                                   "python: error while loading shared libraries: libz.so.1: cannot open shared object file: "
                                   "Cannot allocate memory"])
def test_un_sondeo_con_causa_desconocida_no_suelta_ni_se_guarda(datos, monkeypatch, texto):  # noqa: F811
    _sondeo_que_sale(monkeypatch, texto)
    _, confinar = _plugin(datos, "uno")
    with pytest.raises(OSError, match="no se suelta") as exc:
        sdk_proceso._arranque_linux([sys.executable], confinar)
    assert not isinstance(exc.value, sdk_proceso.SinAislamiento) and sdk_proceso._SONDEOS_LINUX == {}


@solo_linux
@pytest.mark.parametrize("texto", ["No disponible: aislamiento Linux (raíz, errno 13 EACCES)",
                                   "No disponible: aislamiento Linux (raíz, errno 2 ENOENT)"])
def test_un_errno_de_carpeta_solo_suelta_si_el_kernel_tampoco_crea_espacios_de_usuario(datos, monkeypatch, texto):  # noqa: F811
    """B-1750: EACCES/ENOENT los da una máquina que no aísla, pero también la carpeta o la rueda de ese plugin."""
    pruebas = []
    monkeypatch.setattr(aislamiento, "_corre", lambda argv: pruebas.append(argv) or True)       # `unshare --user` anda: aísla
    _sondeo_que_sale(monkeypatch, texto)
    _, confinar = _plugin(datos, "uno")
    with pytest.raises(OSError, match="sí crea espacios de usuario") as exc:
        sdk_proceso._arranque_linux([sys.executable], confinar)
    assert not isinstance(exc.value, sdk_proceso.SinAislamiento) and sdk_proceso._SONDEOS_LINUX == {}
    assert pruebas == [aislamiento.PRUEBA_USERNS]
    monkeypatch.setattr(aislamiento, "_corre", lambda argv: False)                              # tampoco crea: ahora sí es la máquina
    with pytest.raises(sdk_proceso.SinAislamiento):
        sdk_proceso._arranque_linux([sys.executable], confinar)


@solo_linux
def test_un_errno_de_permiso_del_kernel_no_pregunta_por_la_carpeta(datos, monkeypatch):  # noqa: F811
    monkeypatch.setattr(aislamiento, "_corre", lambda argv: pytest.fail("EPERM no es de la carpeta"))
    _sondeo_que_sale(monkeypatch, "No disponible: aislamiento Linux (raíz, errno 1 EPERM)")
    with pytest.raises(sdk_proceso.SinAislamiento):
        sdk_proceso._arranque_linux([sys.executable], _plugin(datos, "uno")[1])


@solo_linux
def test_el_sondeo_corre_en_ingles_para_que_sus_textos_se_reconozcan(datos, monkeypatch):  # noqa: F811
    vistos = []
    real = subprocess.run

    def run(comando, *a, **kw):
        if "import omnicad.sdk_anfitrion" in comando:
            vistos.append(kw.get("env"))
        return real(comando, *a, **kw)
    monkeypatch.setenv("LC_ALL", "es_AR.UTF-8")
    monkeypatch.setenv("LANGUAGE", "es")
    monkeypatch.setattr(sdk_proceso.subprocess, "run", run)
    sdk_proceso._arranque_linux([sys.executable], _plugin(datos, "uno")[1])
    assert vistos and vistos[0]["LC_ALL"] == "C" and "PATH" in vistos[0]


@solo_linux
def test_un_sondeo_que_tarda_mas_de_30_s_no_suelta_ni_se_guarda(datos, monkeypatch):  # noqa: F811
    def lento(comando, *a, **kw):
        raise subprocess.TimeoutExpired(comando, 30)
    monkeypatch.setattr(sdk_proceso.subprocess, "run", lento)
    _, confinar = _plugin(datos, "uno")
    with pytest.raises(OSError, match="tardó más de 30 s") as exc:
        sdk_proceso._arranque_linux([sys.executable], confinar)
    assert not isinstance(exc.value, sdk_proceso.SinAislamiento) and sdk_proceso._SONDEOS_LINUX == {}


@solo_linux
@pytest.mark.parametrize("error", [PermissionError(errno.EACCES, "Permission denied"),
                                   OSError(errno.ENOMEM, "Cannot allocate memory"), BlockingIOError(errno.EAGAIN, "sin procesos")])
def test_si_no_se_puede_ni_correr_el_sondeo_solo_suelta_lo_conocido(datos, monkeypatch, error):  # noqa: F811
    def run(*a, **kw):
        raise error
    monkeypatch.setattr(sdk_proceso.subprocess, "run", run)
    _, confinar = _plugin(datos, "uno")
    conocido = error.errno == errno.EACCES
    with pytest.raises(sdk_proceso.SinAislamiento if conocido else OSError) as exc:
        sdk_proceso._arranque_linux([sys.executable], confinar)
    assert isinstance(exc.value, sdk_proceso.SinAislamiento) is conocido


def test_windows_sin_memoria_o_con_un_error_raro_no_cae_al_job_object_ni_se_guarda(monkeypatch):
    """B-1750: antes un `MemoryError` quedaba en la caché como «solo Job Object» (sin AppContainer) toda la sesión."""
    from omnicad import sdk_contenedor_windows as contenedor
    monkeypatch.setattr(aislamiento.paquetes, "plataforma_actual", lambda: "win-amd64")
    monkeypatch.setattr(sys, "platform", "win32")
    aislamiento._estado.cache_clear()
    try:
        for error in (MemoryError(), RuntimeError("raro"), contenedor.ErrorAislamiento("sin memoria")):
            if isinstance(error, contenedor.ErrorAislamiento):
                error.errno = errno.EAGAIN
            monkeypatch.setattr(contenedor, "comprobar", lambda error=error: (_ for _ in ()).throw(error))
            e = aislamiento.estado_aislamiento()
            assert e["reason"] == aislamiento.SIN_PRUEBA and e["backend"] == "appcontainer" and e["notice"] is None
        monkeypatch.setattr(contenedor, "comprobar", lambda: (_ for _ in ()).throw(contenedor.ErrorAislamiento("Windows no puede")))
        e = aislamiento.estado_aislamiento()                     # lo conocido sí cae al Job con el aviso, y se guarda
        assert e["backend"] == "job-object" and e["notice"] and "Windows no puede" in e["detail"]
        monkeypatch.setattr(contenedor, "comprobar", lambda: None)
        assert aislamiento.estado_aislamiento()["backend"] == "job-object"
    finally:
        aislamiento._estado.cache_clear()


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
    (["lee"], False, True),                         # B-1751: lo que el análisis declara no decide: se pregunta por toda rueda nueva
    (BadZipFile("ilegible"), False, True),          # B-1751: ni una rueda que no se puede leer se salta la pregunta
    (["lee", "red"], True, True),                   # B-1751: aísla, pero en Linux con red o programas corre suelto: también se avisa
    (["lee", "programas"], True, True), (["lee"], True, False), (BadZipFile("ilegible"), True, False),
    (["lee", "red"], None, False)])
def test_activar_una_rueda_nueva_sin_aislamiento_pide_confirmar(app_plugins, monkeypatch, tmp_path,  # noqa: F811
                                                               declara, aisla, pregunta):
    dlg = _dialogo(monkeypatch, tmp_path, isolated=aisla)
    monkeypatch.setattr(sdk_proceso, "sueltos_con", lambda p: tuple(x for x in ("red", "programas") if x in p))   # la regla de Linux

    def declarados(ruta):
        if isinstance(declara, Exception):
            raise declara
        return declara
    monkeypatch.setattr(sdk_aprobaciones, "declarados", declarados)
    hechas = _preguntas(monkeypatch, QMessageBox.No)
    assert dlg._confirmar_sin_aislamiento(["prueba"]) is (not pregunta)
    assert bool(hechas) is pregunta and (not pregunta or "prueba" in hechas[0] and (
        "podrá usar la red" in hechas[0] if aisla is False else "sin confinar" in hechas[0] and "tus archivos" in hechas[0]))
    hechas = _preguntas(monkeypatch, QMessageBox.Yes)
    assert dlg._confirmar_sin_aislamiento(["prueba"]) is True


def test_un_paquete_de_pip_sin_rueda_no_pregunta_por_aislamiento(app_plugins, monkeypatch, tmp_path):  # noqa: F811
    dlg = _dialogo(monkeypatch, tmp_path, isolated=False)
    (tmp_path / "plugins" / "prueba.whl").unlink()
    assert _preguntas(monkeypatch, QMessageBox.No) == [] and dlg._confirmar_sin_aislamiento(["prueba"]) is True


def test_aprobar_una_rueda_cambiada_sin_aislamiento_lo_dice_en_la_pregunta(app_plugins, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(sdk_proceso, "sueltos_con", lambda p: tuple(x for x in ("red", "programas") if x in p))
    for aisla, declara, dice in ((False, ["lee"], "no aísla plugins"), (True, ["lee"], None),
                                 (True, ["lee", "red"], "corre sin confinar")):          # B-1751: aísla, pero con red corre suelto
        dlg = _dialogo(monkeypatch, tmp_path, isolated=aisla)
        monkeypatch.setattr(sdk_aprobaciones, "declarados", lambda ruta, declara=declara: declara)
        dlg._cambiadas = {"prueba": ["red"]}
        dlg.lista.setCurrentItem(dlg._items["prueba"])
        hechas = _preguntas(monkeypatch, QMessageBox.No)
        dlg._aprobar_rueda()
        assert len(hechas) == 1 and (dice is None and "no aísla" not in hechas[0] and "sin confinar" not in hechas[0]
                                     or dice is not None and dice in hechas[0])


def test_la_tarjeta_dice_sin_aislamiento_si_en_linux_tiene_red_aprobada_aunque_la_maquina_aisle(app_plugins, monkeypatch, tmp_path):  # noqa: F811
    """B-1751: en Linux el filtro es todo o nada; antes la tarjeta no decía nada y el plugin corría suelto."""
    monkeypatch.setattr(sdk_proceso, "suelto_por_permisos", lambda nombre, ruta: ("red", "programas"))
    dlg = _dialogo(monkeypatch, tmp_path, isolated=True)
    dlg.show()
    aviso = dlg._tarjetas["prueba"].aislamiento
    assert aviso.isVisible() and aviso.text() == "⚠ Sin aislamiento: red o programas aprobados"
    assert "también puede usar tus archivos" in aviso.toolTip()
    dlg.close()


@solo_linux
def test_suelto_por_permisos_lee_lo_aprobado_de_la_rueda_actual(app_plugins, monkeypatch, tmp_path):  # noqa: F811
    _rueda_instalada(tmp_path)               # `app_plugins` apunta la carpeta de datos a `tmp_path`: la aprobación no toca la real
    ruta = tmp_path / "plugins" / "prueba.whl"
    assert sdk_proceso.suelto_por_permisos("prueba", ruta) == ()                                  # sin aprobar: nada
    sdk_aprobaciones.aprobar("prueba", ruta, ["lee", "red"])
    assert sdk_proceso.suelto_por_permisos("prueba", ruta) == ("red",)
    sdk_aprobaciones.aprobar("prueba", ruta, ["lee"])
    assert sdk_proceso.suelto_por_permisos("prueba", ruta) == ()                                  # sin red ni programas: confinado
    sdk_aprobaciones.aprobar("prueba", ruta, ["lee", "programas"])
    ruta.write_bytes(ruta.read_bytes() + b"x")                                                    # la rueda cambió: ya no vale
    assert sdk_proceso.suelto_por_permisos("prueba", ruta) == ()


def test_el_tooltip_de_la_tarjeta_muestra_el_texto_de_un_plugin_sin_dibujarlo_como_html(app_plugins, monkeypatch, tmp_path):  # noqa: F811
    dlg = _dialogo(monkeypatch, tmp_path)
    tarjeta = dlg._tarjetas["prueba"]
    tarjeta.poner_aislamiento({"blocked": None, "isolated": False, "reason": "<b>negrita</b><img src=x>", "detail": None})
    assert "<b>" not in tarjeta.aislamiento.toolTip() and "&lt;b&gt;negrita" in tarjeta.aislamiento.toolTip()
    tarjeta.poner_firma({"state": "untrusted", "message": "<i>firma</i>", "fingerprint": "", "name": "<u>Ana</u>"})
    assert "<i>" not in tarjeta.firma.toolTip() and "&lt;u&gt;Ana" in tarjeta.firma.toolTip()


def test_decir_que_no_deja_el_plugin_sin_activar(app_plugins, monkeypatch, tmp_path):  # noqa: F811
    dlg = _dialogo(monkeypatch, tmp_path, isolated=False)
    monkeypatch.setattr(sdk_aprobaciones, "declarados", lambda ruta: ["lee", "red"])
    monkeypatch.setattr(DialogoInstalarPlugin, "exec", lambda self: QDialog.Accepted)      # B-2156: la de los permisos va antes
    dlg._items["prueba"].setCheckState(Qt.Checked)
    _preguntas(monkeypatch, QMessageBox.No)
    dlg._guardar()
    assert sdk.autorizados() == () and dlg.result() != QDialog.Accepted and sdk_aprobaciones.registro("prueba") is None
    _preguntas(monkeypatch, QMessageBox.Yes)
    dlg._guardar()
    assert sdk.autorizados() == ("prueba",)


def test_uno_ya_activo_no_vuelve_a_preguntar(app_plugins, monkeypatch, tmp_path):  # noqa: F811
    sdk.guardar_autorizados(["prueba"])
    dlg = _dialogo(monkeypatch, tmp_path, isolated=False)
    monkeypatch.setattr(sdk_aprobaciones, "declarados", lambda ruta: ["lee", "red"])
    assert _preguntas(monkeypatch, QMessageBox.No) == [] and dlg._confirmar_sin_aislamiento(["prueba"]) is True
