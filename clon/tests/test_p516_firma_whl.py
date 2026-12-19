"""P-516: firma opcional de un plugin .whl (Ed25519 sobre su sha256, en `<rueda>.whl.sig`): válida, alterada, ajena y sin firma."""
import json
import shutil
import sys

import pytest

from omnicad import api, sdk, sdk_fabrica, sdk_firmas_whl
from omnicad.api.sesion import Sesion


@pytest.fixture
def entorno(monkeypatch, tmp_path):
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path / "datos")
    monkeypatch.setattr(sdk, "entry_points", lambda **_: [])
    monkeypatch.delenv("OMNICAD_PLUGINS", raising=False)
    return tmp_path


@pytest.fixture
def rueda(entorno):
    sdk_fabrica.armar_ruedas(entorno / "ruedas")
    return next((entorno / "ruedas").glob("*.whl"))


def _clave(entorno, nombre="firma.pem"):
    return entorno / nombre, sdk_firmas_whl.generar_clave(entorno / nombre)


def test_firma_valida_de_un_firmante_de_confianza(entorno, rueda):
    pem, publica = _clave(entorno)
    sdk_firmas_whl.firmar(rueda, pem, "Ana")
    assert sdk_firmas_whl.estado_de(rueda)["state"] == "untrusted"          # válida, pero nadie confía todavía
    sdk_firmas_whl.confiar(publica, "Ana")
    ok = sdk_firmas_whl.estado_de(rueda)
    assert ok["state"] == "trusted" and ok["name"] == "Ana" and ok["fingerprint"] == sdk_firmas_whl.huella(publica)


def test_un_firmante_sin_nombre_en_la_lista_editada_a_mano_no_confia(entorno, rueda):
    """N3 (revisión de Fable): `confiar` exige 1 a 100 letras; el archivo editado a mano, también."""
    pem, publica = _clave(entorno)
    sdk_firmas_whl.firmar(rueda, pem, "Ana")
    for nombre in ("", "x" * 101):
        archivo = sdk_firmas_whl._archivo_confianza()
        archivo.parent.mkdir(parents=True, exist_ok=True)
        archivo.write_text(json.dumps([{"name": nombre, "public_key": publica}]), encoding="utf-8")
        assert not sdk_firmas_whl.claves_confiables()
        assert sdk_firmas_whl.estado_de(rueda)["state"] == "untrusted"
    sdk_firmas_whl.confiar(publica, "Ana")
    assert sdk_firmas_whl.estado_de(rueda)["state"] == "trusted"


def test_un_paquete_cambiado_despues_de_firmar_es_invalido_y_no_se_instala(entorno, rueda):
    pem, _ = _clave(entorno)
    sdk_firmas_whl.firmar(rueda, pem, "Ana")
    rueda.write_bytes(rueda.read_bytes() + b"x")
    assert sdk_firmas_whl.estado_de(rueda)["state"] == "invalid"
    with pytest.raises(ValueError, match="Firma inválida"):
        sdk.instalar_plugin(rueda)
    assert not sdk.plugins_instalados()


def test_la_firma_de_otra_clave_con_el_mismo_hash_no_vale(entorno, rueda):
    """Ajena: alguien cambia la clave pública del .sig por la suya sin tener la privada."""
    pem, _ = _clave(entorno)
    _otra_pem, otra_publica = _clave(entorno, "otra.pem")
    sdk_firmas_whl.firmar(rueda, pem, "Ana")
    sig = sdk_firmas_whl.ruta_firma(rueda)
    datos = json.loads(sig.read_text(encoding="utf-8"))
    datos["clave"] = otra_publica
    sig.write_text(json.dumps(datos), encoding="utf-8")
    assert sdk_firmas_whl.estado_de(rueda)["state"] == "invalid"


def test_el_publicador_va_firmado_y_un_firmante_de_confianza_se_muestra_con_el_nombre_de_tu_lista(entorno, rueda):
    """S1 (revisión de Fable): cambiar el nombre del .sig no puede hacerse pasar por otro; lo de confianza muestra TU nombre."""
    pem, publica = _clave(entorno)
    sdk_firmas_whl.firmar(rueda, pem, "Ana")
    sig = sdk_firmas_whl.ruta_firma(rueda)
    datos = json.loads(sig.read_text(encoding="utf-8"))
    sig.write_text(json.dumps({**datos, "publicador": "Banco Seguro S.A."}), encoding="utf-8")
    assert sdk_firmas_whl.estado_de(rueda)["state"] == "invalid"
    sig.write_text(json.dumps(datos), encoding="utf-8")
    sdk_firmas_whl.confiar(publica, "Mi amiga Ana")
    assert sdk_firmas_whl.estado_de(rueda)["name"] == "Mi amiga Ana"


def test_sin_firma_se_instala_como_siempre(entorno, rueda):
    assert sdk_firmas_whl.estado_de(rueda)["state"] == "unsigned"
    nombre = sdk.instalar_plugin(rueda)
    assert nombre in sdk.plugins_instalados()
    assert not sdk_firmas_whl.ruta_firma(entorno / "datos" / "plugins" / f"{nombre}.whl").exists()


def test_firmado_se_instala_con_su_firma_y_al_quitarlo_se_va(entorno, rueda):
    pem, publica = _clave(entorno)
    sdk_firmas_whl.firmar(rueda, pem, "Ana")
    sdk_firmas_whl.confiar(publica, "Ana")
    nombre = sdk.instalar_plugin(rueda)
    r = api.llamar(Sesion(), "list_plugins", {})["result"]["plugins"]
    assert next(p for p in r if p["id"] == nombre)["signature"]["state"] == "trusted"
    assert sdk.eliminar_plugin(nombre)
    assert not sdk_firmas_whl.ruta_firma(entorno / "datos" / "plugins" / f"{nombre}.whl").exists()


def test_una_firma_rota_o_gigante_no_se_instala(entorno, rueda):
    sig = sdk_firmas_whl.ruta_firma(rueda)
    sig.write_text("{no es json", encoding="utf-8")
    with pytest.raises(ValueError, match="Firma inválida"):
        sdk.instalar_plugin(rueda)
    sig.write_bytes(b"x" * (sdk_firmas_whl.TOPE_FIRMA + 1))
    with pytest.raises(ValueError, match="demasiado grande"):
        sdk.instalar_plugin(rueda)


def test_un_sig_gigante_no_rompe_el_estado_ni_list_plugins(entorno, rueda):
    """S6 (revisión de Fable): estado_de solo atajaba OSError y el tope de leer_firma levanta ValueError."""
    sdk_firmas_whl.ruta_firma(rueda).write_bytes(b"x" * (sdk_firmas_whl.TOPE_FIRMA + 1))
    assert sdk_firmas_whl.estado_de(rueda)["state"] == "invalid"


def test_la_clave_privada_no_se_pisa(entorno):
    pem, _ = _clave(entorno)
    antes = pem.read_bytes()
    with pytest.raises(FileExistsError):
        sdk_firmas_whl.generar_clave(pem)
    assert pem.read_bytes() == antes
    if sys.platform != "win32":              # Windows no tiene modos POSIX (0o600): ahí vale la ACL de la carpeta del usuario
        assert (pem.stat().st_mode & 0o077) == 0


def test_la_lista_de_confianza_rechaza_claves_mal_formadas_y_se_puede_quitar(entorno):
    for mala in ("abc", "g" * 64, None):
        with pytest.raises(ValueError):
            sdk_firmas_whl.confiar(mala, "X")
    _pem, publica = _clave(entorno)
    sdk_firmas_whl.confiar(publica, "Ana")
    assert [c["name"] for c in sdk_firmas_whl.claves_confiables()] == ["Ana"]
    assert sdk_firmas_whl.olvidar(sdk_firmas_whl.huella(publica)) and not sdk_firmas_whl.claves_confiables()
    assert not sdk_firmas_whl.olvidar("0" * 64)


def test_las_herramientas_de_punta_a_punta(entorno, rueda):
    s = Sesion()
    clave = api.llamar(s, "create_plugin_signing_key", {"output": str(entorno / "k.pem")})["result"]
    assert api.llamar(s, "create_plugin_signing_key", {"output": str(entorno / "k.pem")})["error_kind"] == "INVALID_ARGUMENTS"
    firmada = api.llamar(s, "sign_plugin", {"path": str(rueda), "key": str(entorno / "k.pem"), "publisher": "Ana"})["result"]
    assert firmada["public_key"] == clave["public_key"]
    assert api.llamar(s, "verify_plugin_signature", {"path": str(rueda)})["result"]["state"] == "untrusted"
    sdk_firmas_whl.confiar(clave["public_key"], "Ana")                      # lo hace la persona, en la pantalla
    assert api.llamar(s, "verify_plugin_signature", {"path": str(rueda)})["result"]["state"] == "trusted"
    assert api.llamar(s, "list_plugin_signers", {})["result"]["signers"][0]["name"] == "Ana"
    assert sdk_firmas_whl.olvidar(clave["fingerprint"])
    assert api.llamar(s, "verify_plugin_signature", {"path": str(entorno / "no.whl")})["error_kind"] == "FILE_NOT_FOUND"


def test_el_instalador_firma_las_ruedas_de_fabrica_si_hay_clave(entorno):
    pem, publica = _clave(entorno)
    ruedas = sdk_fabrica.armar_ruedas(entorno / "firmadas", clave_firma=pem)
    assert all(sdk_firmas_whl.estado(r.read_bytes(), sdk_firmas_whl.ruta_firma(r).read_bytes(), [publica])["state"] == "trusted" for r in ruedas)
    sin = sdk_fabrica.armar_ruedas(entorno / "sin")
    assert not any(sdk_firmas_whl.ruta_firma(r).exists() for r in sin)
    shutil.rmtree(entorno / "firmadas")


def test_un_agente_no_cambia_en_quien_confia_la_pc(entorno, rueda):
    """P-578: trust/untrust por API no tocan la lista y la rueda de un desconocido sigue «untrusted»."""
    s = Sesion()
    clave = api.llamar(s, "create_plugin_signing_key", {"output": str(entorno / "k.pem")})["result"]
    api.llamar(s, "sign_plugin", {"path": str(rueda), "key": str(entorno / "k.pem"), "publisher": "OmniCAD"})
    r = api.llamar(s, "trust_plugin_signer", {"public_key": clave["public_key"], "name": "OmniCAD"})
    assert not r["ok"] and r["error_kind"] == "USER_ACTION_REQUIRED" and "Preferencias" in r["mensaje"]
    assert api.llamar(s, "list_plugin_signers", {})["result"]["signers"] == []
    assert api.llamar(s, "verify_plugin_signature", {"path": str(rueda)})["result"]["state"] == "untrusted"
    sdk_firmas_whl.confiar(clave["public_key"], "Ana")
    r = api.llamar(s, "untrust_plugin_signer", {"fingerprint": clave["fingerprint"]})
    assert r["error_kind"] == "USER_ACTION_REQUIRED"
    assert len(sdk_firmas_whl.claves_confiables()) == 1                      # la lista quedó como estaba
