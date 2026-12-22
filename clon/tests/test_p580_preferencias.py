"""P-580 (revisión de seguridad): `guardar_preferencias` no deja que un plugin rompa el archivo común de preferencias."""
import json

import pytest

from omnicad import sdk, sdk_proceso


@pytest.fixture
def archivo(monkeypatch, tmp_path):
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    p = sdk.Plugin(2, sdk_minimo="1.85", descripcion="x")
    for i in range(100):
        p.preferencia(f"t{i}", "T", "")
    monkeypatch.setitem(sdk.CARGADOS, "p580", p)
    return tmp_path / sdk._PREFERENCIAS


def test_un_archivo_que_no_se_lee_no_se_pisa(archivo):
    archivo.write_text('{"otro": {"clave": "secre', encoding="utf-8")
    with pytest.raises(ValueError, match="no se cambia nada"):
        sdk.guardar_preferencias("p580", {"t0": "a"})
    assert archivo.read_text(encoding="utf-8").endswith("secre")


def test_un_plugin_no_pasa_su_tope_ni_declara_de_mas(archivo):
    archivo.write_text(json.dumps({"otro": {"clave": "secreto"}}), encoding="utf-8")
    with pytest.raises(ValueError, match="KB"):
        sdk.guardar_preferencias("p580", {f"t{i}": "x" * sdk._TOPE_TEXTO for i in range(100)})
    assert json.loads(archivo.read_text(encoding="utf-8")) == {"otro": {"clave": "secreto"}}
    with pytest.raises(ValueError, match="como mucho"):
        sdk.CARGADOS["p580"].preferencia("una_mas", "T", "")


def test_sin_cambios_no_reescribe(archivo, monkeypatch):
    sdk.guardar_preferencias("p580", {"t0": "a"})
    monkeypatch.setattr(sdk, "_escribir_json", lambda *a: pytest.fail("reescribió sin cambios"))
    assert sdk.guardar_preferencias("p580", {"t0": "a"})["t0"] == "a"


@pytest.mark.parametrize("defecto, valor", [(1, 10 ** 12), (1, 10 ** 4000), (1.0, float("nan")), (1.0, float("inf")),
                                            (1.0, 10 ** 4000)], ids=["grande", "enorme", "nan", "inf", "enorme_float"])
def test_un_numero_desmedido_se_rechaza(defecto, valor):
    with pytest.raises(ValueError):
        sdk._valor_preferencia(defecto, valor)
    with pytest.raises(ValueError):      # tampoco como valor por defecto declarado
        sdk.Plugin(2, sdk_minimo="1.85", descripcion="x").preferencia("n", "N", valor if type(valor) is type(defecto) else float("nan"))


def test_un_color_guardado_que_no_es_rrggbb_no_llega_a_la_tarjeta():
    from omnicad.ui.comandos.plugins import _inicial_de_preferencia

    assert _inicial_de_preferencia({"c": "rojo"}, "color", {"inicial_de": "c"}, "#000000") == "#000000"


def test_el_pedido_del_plugin_aislado_exige_el_permiso_datos():
    class SinPermiso:
        nombre = "p580"

        def _exigir(self, permiso, que):
            assert permiso == "datos"
            raise sdk_proceso.PermisoDenegado(que)

    clase = next(c for c in vars(sdk_proceso).values() if isinstance(c, type) and "_servir" in vars(c))
    with pytest.raises(sdk_proceso.PermisoDenegado):
        clase._servir(SinPermiso(), "guardar_preferencias", {"v": {}})


@pytest.mark.parametrize("defecto", [10 ** 12, float("nan"), None], ids=["grande", "nan", "otro_tipo"])
def test_un_manifiesto_con_un_defecto_desmedido_no_carga(defecto):
    class Host:
        clases = []
        manifiesto = {"version_api": 2, "sdk_minimo": "1.85", "descripcion": "x", "clases": [], "vistas": {}, "rapidas": [],
                      "estado": sdk_proceso.codec.codificar({"_preferencias": {"n": ("N", defecto, "")}})}
        _asa = identidad = None

    with pytest.raises(sdk_proceso.ErrorPlugin, match="topes"):
        sdk_proceso.construir_plugin(Host())
