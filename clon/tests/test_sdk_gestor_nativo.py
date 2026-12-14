"""P-268 etapa 1: gestor local de plugins nativos. Instala, autoriza, actualiza y quita sin ejecutar nada."""
import sys
from pathlib import Path

import pytest
from _omplugin import escribir, manifiesto
from test_sdk_paquetes import rueda

from omnicad import api, sdk
from omnicad import sdk_almacen_nativo as almacen
from omnicad import sdk_gestor_nativo as gestor

_TAREA = {"engine": "motor", "title": "Escalar", "input": "stl", "output": "stl",
          "command": ["{entrada}", "{salida}"], "limits": {"seconds": 99999, "memory_mb": 256}}
_LICENCIA = {"component": "motor", "spdx": "MIT", "notice": "LICENSES/motor.txt"}


@pytest.fixture
def datos(monkeypatch, tmp_path):
    carpeta = tmp_path / "datos"
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: carpeta)
    monkeypatch.setattr(gestor, "carpeta_datos", lambda: carpeta)
    monkeypatch.setattr(sdk, "entry_points", lambda **_: [])
    monkeypatch.delenv("OMNICAD_PLUGINS", raising=False)
    return carpeta


def _paquete(tmp_path, version="1.0.0", contenido=b"motor", nombre="motor", archivos=None, **cambios):
    archivos = archivos or {"engines/motor.exe": contenido, "LICENSES/motor.txt": b"MIT"}
    base = {"permissions": ["motores", "mallas", "aplicar_resultados"], "tasks": {"escalar": _TAREA},
            "config": {"precision": 3, "modo": "rapido"}, "licenses": [_LICENCIA], **cambios}
    return escribir(tmp_path / f"{nombre}-{version}.omplugin", archivos,
                    manifiesto(archivos, nombre=nombre, version=version, **base))


def _versiones(datos, nombre="motor"):
    return sorted(h.name for h in (datos / "plugins_nativos" / nombre).iterdir() if h.is_dir())


def test_instala_sin_autorizar(datos, tmp_path):
    resultado = gestor.instalar(_paquete(tmp_path))
    assert resultado["id"] == "motor"
    assert list(gestor.instalados()) == ["motor"]
    assert not gestor.concedido("motor")
    assert (gestor.extraccion("motor") / "engines" / "motor.exe").read_bytes() == b"motor"
    resumen = gestor.resumen(gestor.instalados()["motor"])
    assert resumen["granted"] is False and resumen["kind"] == "native"
    assert resumen["tasks"][0]["limits"] == {"seconds": 3600, "memory_mb": 256, "disk_mb": 4096}
    assert resumen["licenses"] == [{"component": "motor", "spdx": "MIT"}]
    with pytest.raises(ValueError, match="ya está instalado"):
        gestor.instalar(_paquete(tmp_path, version="2.0.0"))


def test_conceder_y_revocar(datos, tmp_path):
    gestor.instalar(_paquete(tmp_path))
    gestor.conceder("motor")
    assert gestor.concedido("motor")
    gestor.revocar("motor")
    assert not gestor.concedido("motor")
    with pytest.raises(ValueError, match="no está instalado"):
        gestor.conceder("otro")


def test_actualizar_pide_autorizar_y_conserva_config(datos, tmp_path):
    gestor.instalar(_paquete(tmp_path))
    gestor.conceder("motor")
    assert gestor.guardar_config("motor", {"precision": 5}) == {"precision": 5, "modo": "rapido"}
    vieja = _versiones(datos)
    gestor.actualizar("motor", _paquete(tmp_path, "2.0.0", b"motor 2", config={"precision": 3, "nuevo": True}))
    assert not gestor.concedido("motor")
    assert gestor.config("motor") == {"precision": 5, "nuevo": True}
    assert _versiones(datos) != vieja and len(_versiones(datos)) == 1
    assert (gestor.extraccion("motor") / "engines" / "motor.exe").read_bytes() == b"motor 2"
    with pytest.raises(ValueError, match="ya está instalada"):
        gestor.actualizar("motor", tmp_path / "motor-2.0.0.omplugin")


@pytest.mark.parametrize("valores", [{"otra": 1}, {"modo": "C:/Windows"}, {"precision": "mucho"}, []])
def test_config_invalida(datos, tmp_path, valores):
    gestor.instalar(_paquete(tmp_path))
    with pytest.raises(ValueError):
        gestor.guardar_config("motor", valores)
    assert gestor.config("motor") == {"precision": 3, "modo": "rapido"}


def test_actualizacion_fallida_conserva_anterior(datos, tmp_path, monkeypatch):
    origen = _paquete(tmp_path)
    gestor.instalar(origen)
    gestor.conceder("motor")
    antes = gestor.instalados()["motor"], _versiones(datos)

    def falla(*_):
        raise RuntimeError("corte a mitad de la extracción")

    monkeypatch.setattr(gestor, "_extraer", falla)
    with pytest.raises(RuntimeError):
        gestor.actualizar("motor", _paquete(tmp_path, "2.0.0", b"motor 2"))
    assert (gestor.instalados()["motor"], _versiones(datos)) == antes
    assert gestor.concedido("motor")
    assert not (datos / "plugins_nativos" / "motor.omplugin").exists()     # B-1091: no hay segunda copia
    assert (gestor.extraccion("motor") / "engines" / "motor.exe").read_bytes() == b"motor"


def test_desinstalar_solo_lo_suyo(datos, tmp_path):
    gestor.instalar(_paquete(tmp_path))
    gestor.instalar(_paquete(tmp_path, nombre="otro"))
    gestor.conceder("motor")
    gestor.conceder("otro")
    ajeno = datos / "plugins_nativos" / "notas.txt"
    ajeno.write_text("de la persona")
    gestor.desinstalar("motor")
    assert list(gestor.instalados()) == ["otro"] and gestor.concedido("otro")
    assert ajeno.exists() and not (datos / "plugins_nativos" / "motor.omplugin").exists()
    with pytest.raises(ValueError, match="no está instalado"):
        gestor.desinstalar("motor")


def test_desinstalar_en_uso_avisa_corto_y_no_pierde_la_concesion(datos, tmp_path, monkeypatch):
    """B-1225: un archivo que Windows no suelta no deja un error con rutas: PluginOcupado, y se puede reintentar."""
    gestor.instalar(_paquete(tmp_path))
    gestor.conceder("motor")
    rmtree = gestor.shutil.rmtree
    monkeypatch.setattr(gestor.time, "sleep", lambda _s: None)
    monkeypatch.setattr(gestor.shutil, "rmtree", lambda *a, **k: (_ for _ in ()).throw(PermissionError(32, "en uso")))
    with pytest.raises(gestor.PluginOcupado, match="en uso") as error:
        gestor.desinstalar("motor")
    assert "WinError" not in str(error.value) and str(datos) not in str(error.value)
    assert gestor.concedido("motor")
    monkeypatch.setattr(gestor.shutil, "rmtree", rmtree)
    gestor.desinstalar("motor")
    assert "motor" not in gestor.instalados()


def test_ids_no_chocan_con_ruedas(datos, tmp_path):
    assert sdk.instalar_plugin(rueda(tmp_path)) == "prueba"
    with pytest.raises(ValueError):
        gestor.instalar(_paquete(tmp_path, nombre="prueba"))
    assert "prueba" not in gestor.ids()
    sdk.eliminar_plugin("prueba")
    gestor.instalar(_paquete(tmp_path, nombre="prueba"))
    with pytest.raises(ValueError):
        sdk.instalar_plugin(rueda(tmp_path))
    assert not (datos / "plugins" / "prueba.whl").exists()


def test_variable_de_entorno_no_autoriza(datos, tmp_path, monkeypatch):
    monkeypatch.setenv("OMNICAD_PLUGINS", "motor")
    gestor.instalar(_paquete(tmp_path))
    assert not gestor.concedido("motor")
    assert gestor.resumen(gestor.instalados()["motor"])["granted"] is False


def test_ningun_modulo_del_catalogo_concede():
    """La autorización es una decisión de la persona en la ventana: ni el MCP ni la CLI pueden darla."""
    raiz = Path(gestor.__file__).parent
    culpables = [str(r.relative_to(raiz)) for r in raiz.rglob("*.py")
                 if r.name != "sdk_gestor_nativo.py" and "ui" not in r.relative_to(raiz).parts
                 and "conceder(" in r.read_text(encoding="utf-8")]
    assert culpables == []


def test_herramienta_instala_sin_autorizar(datos, tmp_path):
    paquete = _paquete(tmp_path)
    en_seco = api.llamar(api.Sesion(), "check_plugin_package", {"path": str(paquete)})["result"]
    respuesta = api.llamar(api.Sesion(), "install_native_plugin", {"path": str(paquete), "sha256": en_seco["sha256"]})
    assert respuesta["ok"], respuesta
    assert respuesta["result"]["sha256"] == en_seco["sha256"]
    nativos = api.llamar(api.Sesion(), "list_plugins", {})["result"]["native_plugins"]
    assert [(p["id"], p["granted"]) for p in nativos] == [("motor", False)]
    ajuste = api.llamar(api.Sesion(), "set_plugin_settings", {"plugin": "motor", "values": {"precision": 4}})
    assert {s["key"]: s["value"] for s in ajuste["result"]["settings"]} == {"precision": 4, "modo": "rapido"}
    revision = api.llamar(api.Sesion(), "check_plugin_package", {"path": str(_paquete(tmp_path, "2.0.0"))})
    assert revision["result"]["kind"] == "native" and revision["result"]["tasks"] == ["escalar"]
    falta = api.llamar(api.Sesion(), "install_native_plugin", {"path": str(tmp_path / "no.omplugin"), "sha256": "0" * 64})
    assert falta["error_kind"] == "FILE_NOT_FOUND"
    assert api.llamar(api.Sesion(), "uninstall_native_plugin", {"plugin": "motor"})["ok"]
    assert api.llamar(api.Sesion(), "list_plugins", {})["result"]["native_plugins"] == []


def test_instalar_exige_el_hash_de_la_revision_en_seco(datos, tmp_path):
    """P-518: sin hash, con hash mal escrito o de otro archivo, no se instala ni se actualiza nada."""
    sesion = api.Sesion()
    v1, v2 = _paquete(tmp_path), _paquete(tmp_path, "2.0.0")
    hash1 = api.llamar(sesion, "check_plugin_package", {"path": str(v1)})["result"]["sha256"]
    hash2 = api.llamar(sesion, "check_plugin_package", {"path": str(v2)})["result"]["sha256"]
    assert hash1 != hash2 and len(hash1) == 64
    sin_hash = api.llamar(sesion, "install_native_plugin", {"path": str(v1)})
    assert sin_hash["error_kind"] == "INVALID_ARGUMENTS"
    mal_escrito = api.llamar(sesion, "install_native_plugin", {"path": str(v1), "sha256": "abc"})
    assert mal_escrito["error_kind"] == "INVALID_ARGUMENTS"
    cambiado = api.llamar(sesion, "install_native_plugin", {"path": str(v1), "sha256": hash2})
    assert cambiado["error_kind"] == "PACKAGE_CHANGED"
    assert api.llamar(sesion, "list_plugins", {})["result"]["native_plugins"] == []
    assert api.llamar(sesion, "install_native_plugin", {"path": str(v1), "sha256": hash1.upper()})["ok"]
    viejo = api.llamar(sesion, "update_native_plugin", {"plugin": "motor", "path": str(v2), "sha256": hash1})
    assert viejo["error_kind"] == "PACKAGE_CHANGED"
    assert gestor.instalados()["motor"]["manifest"]["version"] == "1.0.0"
    assert api.llamar(sesion, "update_native_plugin", {"plugin": "motor", "path": str(v2), "sha256": hash2})["ok"]
    assert gestor.instalados()["motor"]["manifest"]["version"] == "2.0.0"


def test_extraccion_detecta_cambio(datos, tmp_path):
    gestor.instalar(_paquete(tmp_path))
    exe = gestor.extraccion("motor") / "engines" / "motor.exe"
    exe.write_bytes(b"troyano")
    with pytest.raises(ValueError, match="cambiaron"):
        gestor.extraccion("motor")


def test_limpiar_restos_y_respeta_cerrojo(datos, tmp_path):
    gestor.instalar(_paquete(tmp_path))
    base = datos / "plugins_nativos"
    restos = [base / "tmp_corte", base / "huerfano.omplugin", base / "medio" / "x", base / "motor" / "viejo" / "y",
              base / "motor" / "tmp_registro"]
    for resto in restos:
        resto.parent.mkdir(parents=True, exist_ok=True)
        resto.write_bytes(b"resto")
    with almacen._exclusion(base):
        gestor.limpiar()     # otro OmniCAD instalando: no toca nada
    assert all(r.exists() for r in restos)
    sdk._cargar_plugins(lambda *_: None, {})     # el arranque limpia
    assert not any(r.exists() for r in restos) and not (base / "medio").exists()
    assert (gestor.extraccion("motor") / "engines" / "motor.exe").read_bytes() == b"motor"


@pytest.mark.skipif(sys.platform != "win32", reason="El límite de 260 caracteres es de Windows")
def test_ruta_larga(datos, tmp_path):
    interna = "resources/" + "/".join(["c" * 50] * 4) + "/datos.bin"
    archivos = {"engines/motor.exe": b"motor", "LICENSES/motor.txt": b"MIT", interna: b"datos"}
    gestor.instalar(_paquete(tmp_path, archivos=archivos))
    destino = gestor.extraccion("motor").joinpath(*interna.split("/"))
    assert len(str(destino)) > 260 and destino.read_bytes() == b"datos"


def test_plataforma_incompatible_queda_en_gris(datos, tmp_path, monkeypatch):
    gestor.instalar(_paquete(tmp_path))
    monkeypatch.setattr(gestor.paquetes, "plataforma_actual", lambda: None)
    resumen = gestor.resumen(gestor.instalados()["motor"])
    assert resumen["available"] is False and resumen["unavailable_reason"] == "No disponible: plataforma incompatible"


def test_paquete_de_17_mib_se_instala_por_bloques(datos, tmp_path):
    """Un .omplugin de más de 16 MiB comprimido (os.urandom: no se comprime) se copia, revisa y extrae de a bloques de
    1 MiB: el pico de memoria de Python queda muy por debajo del tamaño del paquete (P-268, criterio 3)."""
    import hashlib
    import os
    import tracemalloc
    grande = os.urandom(17 * 1024**2)
    ruta = _paquete(tmp_path, archivos={"engines/motor.exe": b"motor", "LICENSES/motor.txt": b"MIT",
                                        "resources/datos.bin": grande}, resources=["resources/datos.bin"])
    assert ruta.stat().st_size > 16 * 1024**2
    huella = hashlib.sha256(grande).hexdigest()
    del grande
    tracemalloc.start()
    try:
        gestor.instalar(ruta)
        _, pico = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    print(f"pico de memoria al instalar {ruta.stat().st_size / 1024**2:.1f} MiB: {pico / 1024**2:.2f} MiB")
    assert pico < 6 * 1024**2      # medido 2026-12-07 (Windows): 4,12 MiB con 17 y con 40 MiB: no crece con el paquete
    extraido = gestor.extraccion("motor") / "resources" / "datos.bin"
    assert hashlib.sha256(extraido.read_bytes()).hexdigest() == huella


def test_p276_instalar_y_actualizar_no_ejecutan(datos, tmp_path, monkeypatch):
    from omnicad import sdk_diagnostico_nativo as diag
    from omnicad import sdk_ejecutor_nativo as ejecutor

    monkeypatch.setattr(gestor.paquetes, "plataforma_actual", lambda: "win-amd64")

    def no_ejecutar(*args, **kwargs):
        pytest.fail("No se puede ejecutar antes de autorizar")

    monkeypatch.setattr(ejecutor, "iniciar_tarea", no_ejecutar)
    tarea = {"engine": "motor", "title": "Prueba", "inputs": {},
             "outputs": {"report": {"format": "json", "label": "Informe"}},
             "command": ["autoprueba", "{report}"], "limits": gestor.paquetes.LIMITES_AUTOPRUEBA}
    cambios = {"format": 5, "permissions": ["motores", "datos"], "tasks": {"prueba": tarea},
               "self_tests": {"motor": "prueba"}}
    ruta = _paquete(tmp_path, **cambios)
    revision = api.llamar(api.Sesion(), "check_plugin_package", {"path": str(ruta)})
    assert revision["ok"] and revision["result"]["self_tests"] == cambios["self_tests"]
    r = gestor.instalar(ruta)
    resumen = api.llamar(api.Sesion(), "list_plugins", {})["result"]["native_plugins"]
    assert resumen[0]["self_tests"] == cambios["self_tests"]
    assert r["diagnostic_state"] == "pending_authorization"
    assert r["self_tests"] == cambios["self_tests"] and not gestor.concedido("motor")
    assert diag.diagnosticar("motor")["motors"][0]["state"] == "not_granted"
    assert diag.diagnosticar("motor", ejecutar=False)["motors"][0]["state"] == "not_run"
    gestor.conceder("motor")
    r2 = gestor.actualizar("motor", _paquete(tmp_path, "2.0.0", b"nuevo", **cambios))
    assert r2["sha256"] != r["sha256"] and not gestor.concedido("motor")
    assert r2["diagnostic_state"] == "pending_authorization"
    with pytest.raises(ValueError, match="Cambió la versión"):
        gestor.conceder("motor", sha_esperado=r["sha256"])
    assert not gestor.concedido("motor")


def test_limpiar_no_borra_un_plugin_que_empieza_con_tmp(datos, tmp_path):
    """B-1089: un plugin cuyo id empieza con «tmp» no se confunde con un temporal."""
    gestor.instalar(_paquete(tmp_path, nombre="tmpmotor"))
    gestor.limpiar()
    assert "tmpmotor" in gestor.instalados() and gestor.extraccion("tmpmotor").is_dir()


def test_limpiar_borra_la_copia_vieja_del_paquete(datos, tmp_path):
    """B-1091: las versiones anteriores guardaban `<id>.omplugin`; nadie la lee y se libera el disco."""
    gestor.instalar(_paquete(tmp_path))
    vieja = datos / "plugins_nativos" / "motor.omplugin"
    vieja.write_bytes(b"copia de una version anterior")
    assert gestor.ids() == {"motor"}
    gestor.limpiar()
    assert not vieja.exists() and "motor" in gestor.instalados()
    gestor.actualizar("motor", _paquete(tmp_path, "2.0.0", b"motor 2"))
    gestor.desinstalar("motor")
    assert not gestor.ids()


def test_actualizar_algo_que_se_desinstalo_en_el_medio_no_lo_reinstala(datos, tmp_path):
    """B-1091: sin la copia, «ausente» lo decide el registro dentro del cerrojo."""
    ruta = _paquete(tmp_path)
    datos_paquete = almacen.paquetes.inspeccionar(ruta, sdk._id_valido)
    with pytest.raises(ValueError, match="ausente"):
        gestor._preparar(ruta, datos_paquete, "0" * 64, True)


def test_falla_al_activar_una_instalacion_no_deja_el_paquete(datos, tmp_path, monkeypatch):
    """B-1088: si no se puede escribir el registro, no queda nada que diga «ya está instalado»."""
    def falla(*_):
        raise OSError("disco lleno")

    with monkeypatch.context() as m:
        m.setattr(sdk, "_escribir_json", falla)
        with pytest.raises(OSError):
            gestor.instalar(_paquete(tmp_path))
    assert not gestor.instalados()
    assert gestor.instalar(_paquete(tmp_path))["id"] == "motor"


class _Trabajo:
    def __init__(self, plugin, estado):
        self.plugin, self.estado = plugin, estado


@pytest.mark.parametrize("accion", ["actualizar", "desinstalar"])
def test_no_se_actualiza_ni_se_desinstala_con_un_trabajo_activo(datos, tmp_path, monkeypatch, accion):
    from omnicad import sdk_tareas_nativas as tareas
    gestor.instalar(_paquete(tmp_path))
    antes = gestor.instalados()
    nuevo = _paquete(tmp_path, "2.0.0", b"motor 2")
    monkeypatch.setitem(tareas._TRABAJOS, "a", _Trabajo("motor", "corriendo"))
    monkeypatch.setitem(tareas._TRABAJOS, "b", _Trabajo("otro", "corriendo"))
    llamar = (lambda: gestor.actualizar("motor", nuevo)) if accion == "actualizar" else (lambda: gestor.desinstalar("motor"))
    with pytest.raises(gestor.PluginOcupado, match="trabajos en curso"):
        llamar()
    assert gestor.instalados() == antes and (gestor.extraccion("motor") / "engines" / "motor.exe").exists()
    # La herramienta MCP lo informa como plugin ocupado, no como paquete inválido.
    respuesta = api.llamar(api.Sesion(), "uninstall_native_plugin", {"plugin": "motor"})
    assert respuesta["ok"] is False and respuesta["error_kind"] == "PLUGIN_BUSY"
    # Un trabajo terminado no lo frena.
    tareas._TRABAJOS["a"].estado = "listo"
    llamar()
    assert ("motor" in gestor.instalados()) == (accion == "actualizar")
