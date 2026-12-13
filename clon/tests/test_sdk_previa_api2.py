"""P-528 · SDK 1.45: `ctx.previa_aproximada` se puede leer desde un plugin aislado (API 2). Antes la receta del README,
`getattr(ctx, "previa_aproximada", False)`, lanzaba RuntimeError (no AttributeError) y el plugin calculaba siempre exacto."""
from pathlib import Path

import pytest

from omnicad import api, sdk, sdk_aprobaciones
from omnicad.api import registro
from omnicad.nucleo import geometria as geo
from omnicad.timeline import operaciones
from omnicad.timeline.documento import Documento

NOMBRE, TIPO = "previa", "plugin_previa__caja_v1"
CARPETA = Path(__file__).parent / "plugins_prueba" / "previa_aproximada"


@pytest.fixture
def activo(monkeypatch, tmp_path):
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    for nombre, valor in (("COMANDOS_VISUALES", {}), ("UBICACIONES", {}), ("CARGADOS", {}), ("ERRORES_CARGA", {}),
                          ("_MANEJADORES", {e: [] for e in sdk.EVENTOS})):
        monkeypatch.setattr(sdk, nombre, valor)
    monkeypatch.delenv("OMNICAD_PLUGINS", raising=False)
    r = api.llamar(api.Sesion(), "pack_plugin", {"folder": str(CARPETA), "output": str(tmp_path / "dist")})
    assert r["ok"], r
    sdk.instalar_plugin(r["result"]["path"])
    sdk.guardar_autorizados([NOMBRE])
    sdk_aprobaciones.aprobar(NOMBRE, tmp_path / "plugins" / f"{NOMBRE}.whl", ["lee", "cambia"])
    sdk._cargar_plugins(registro.herramienta, registro._CATALOGO, operaciones)
    assert sdk.ERRORES_CARGA == {} and TIPO in operaciones.TIPOS_OPERACION, sdk.ERRORES_CARGA
    yield
    for cargado in list(sdk.CARGADOS.values()):
        host = getattr(cargado, "_anfitrion", None)
        if host is not None:
            host.cerrar()
    operaciones.TIPOS_OPERACION.pop(TIPO, None)


def _volumen(estado):
    (cuerpo,) = estado.cuerpos.values()
    assert geo.es_valida(cuerpo.forma)
    return geo.volumen(cuerpo.forma)


def test_el_plugin_aislado_lee_previa_aproximada_y_aceptar_sigue_exacto(activo):
    doc = Documento()
    previa, _ = doc.previsualizar(operaciones.TIPOS_OPERACION[TIPO](doc.nuevo_id()), en_vivo=True, aproximada=True)
    assert _volumen(previa) == pytest.approx(1)                 # la rama barata: el plugin vio previa_aproximada=True
    exacta, _ = doc.previsualizar(operaciones.TIPOS_OPERACION[TIPO](doc.nuevo_id()), en_vivo=True)
    assert _volumen(exacta) == pytest.approx(8)
    assert doc.agregar(operaciones.TIPOS_OPERACION[TIPO](doc.nuevo_id())).estado == "ok"
    assert _volumen(doc.estado_final) == pytest.approx(8)       # al aceptar, siempre exacto


def test_otros_atributos_del_contexto_siguen_cerrados(activo):
    from omnicad import sdk_proceso
    assert sdk_proceso.LECTURAS["Contexto"] == {"previa_aproximada": "lee"}
    assert "revisar_autointersecciones" not in sdk_proceso.LECTURAS["Contexto"]
