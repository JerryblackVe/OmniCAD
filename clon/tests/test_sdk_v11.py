"""SDK 1.1: campos nuevos, errores legibles, versión, eventos, preferencias, paneles y empaquetado (P-240)."""
import hashlib
import json
import logging
from pathlib import Path
from types import SimpleNamespace

import pytest

from omnicad import api, sdk, sdk_paquetes

EJEMPLOS = Path(__file__).resolve().parents[2] / "clon" / "tests" / "plugins_prueba"


class _Operacion:
    def ejecutar(self, estado, ctx):
        raise NotImplementedError


class _Pieza(_Operacion):
    TIPO = "plugin_prueba__pieza_v1"
    ETIQUETA = "Pieza"
    PARAMS = {"lado": "10 mm", "n": 3, "modo": "a", "caras": [], "cuerpos": [], "nota": "", "activo": True}
    EXPRESIONES = ("lado",)

    def ejecutar(self, estado, ctx):
        return None


@pytest.fixture
def entorno(monkeypatch, tmp_path):
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    for nombre, valor in (("COMANDOS_VISUALES", {}), ("CARGADOS", {}), ("ERRORES_CARGA", {}),
                          ("_MANEJADORES", {e: [] for e in sdk.EVENTOS})):
        monkeypatch.setattr(sdk, nombre, valor)
    monkeypatch.setenv("OMNICAD_PLUGINS", "prueba")
    operaciones = SimpleNamespace(Operacion=_Operacion, TIPOS_OPERACION={})
    catalogo = {}

    def registrar(nombre, *_args, **_kwargs):
        def agregar(funcion):
            if nombre in catalogo:
                raise ValueError(f"Herramienta repetida: {nombre}")
            catalogo[nombre] = funcion
            return funcion
        return agregar

    def cargar(plugin):
        monkeypatch.setattr(sdk, "entry_points", lambda **_: [SimpleNamespace(name="prueba", load=lambda: plugin)])
        sdk._cargar_plugins(registrar, catalogo, operaciones)

    return operaciones, catalogo, cargar


_CAMPOS = [("lado", "Lado", "longitud"), ("n", "Cantidad", "entero", {"minimo": 1, "maximo": 9}),
           ("modo", "Modo", "opciones", {"opciones": {"a": "A", "b": "B"}}), ("caras", "Caras", "caras"),
           ("cuerpos", "Cuerpos", "cuerpos"), ("nota", "Nota", "texto", {"ayuda": "Texto libre."}),
           ("activo", "Activo", "casilla")]


def _con_comando(campos):
    plugin = sdk.Plugin(2)
    plugin.operacion(_Pieza)
    plugin.comando(_Pieza, campos, icono="caja", ayuda="Pieza.")
    return plugin


def test_campos_nuevos_y_mas_de_cinco(entorno):
    operaciones, _, cargar = entorno
    cargar(_con_comando(_CAMPOS))
    assert sdk.ERRORES_CARGA == {}
    assert sdk.COMANDOS_VISUALES[_Pieza.TIPO][1] == tuple(_CAMPOS)
    assert operaciones.TIPOS_OPERACION[_Pieza.TIPO] is _Pieza


@pytest.mark.parametrize("campo, texto", [
    (("n", "Cantidad", "entero", {"minimo": 5}), "campo «n»"),
    (("modo", "Modo", "opciones", {"opciones": {"x": "X"}}), "campo «modo»"),
    (("modo", "Modo", "opciones"), "campo «modo»"),
    (("caras", "Caras", "cara"), "campo «caras»"),
    (("lado", "Lado", "entero"), "EXPRESIONES"),
    (("lado", "Lado", "longitud", {"color": 1}), "extras admitidos"),
    (("lado", "Lado", "rueda"), "tipos: longitud"),
    (("falta", "Falta", "texto"), "no está en PARAMS"),
])
def test_error_dice_que_corregir(entorno, campo, texto):
    operaciones, _, cargar = entorno
    cargar(_con_comando([campo]))
    assert texto in sdk.ERRORES_CARGA["prueba"]
    assert not operaciones.TIPOS_OPERACION and not sdk.COMANDOS_VISUALES and not sdk.CARGADOS


def test_tope_de_campos(entorno):
    _, _, cargar = entorno
    cargar(_con_comando([("lado", "Lado", "longitud")] * 16))
    assert "entre 1 y 15 campos" in sdk.ERRORES_CARGA["prueba"]


def test_versiones(entorno):
    _, _, cargar = entorno
    with pytest.raises(ValueError, match="1.1"):
        sdk.Plugin(2, sdk_minimo="uno")
    plugin = sdk.Plugin(2, sdk_minimo="9.0")
    plugin.herramienta("medir", "Mide")(lambda sesion: None)
    cargar(plugin)
    assert sdk.ERRORES_CARGA["prueba"] == f"El plugin necesita el SDK 9.0; esta OmniCAD tiene el {sdk.VERSION_SDK}"
    plugin = sdk.Plugin(1)
    plugin.herramienta("medir", "Mide")(lambda sesion: None)
    cargar(plugin)
    assert "API 2" in sdk.ERRORES_CARGA["prueba"]
    plugin = sdk.Plugin(2, sdk_minimo=sdk.VERSION_SDK)
    plugin.herramienta("medir", "Mide")(lambda sesion: None)
    cargar(plugin)
    assert "prueba" not in sdk.ERRORES_CARGA and sdk.CARGADOS["prueba"] is plugin and plugin.id == "prueba"


def test_eventos_avisan_y_no_cortan(entorno, monkeypatch, caplog):
    _, _, cargar = entorno
    with pytest.raises(ValueError, match="Evento desconocido"):
        sdk.Plugin(2).evento("al_dormir")
    plugin = sdk.Plugin(2)
    recibidos = []
    plugin.evento("paso_agregado")(lambda doc, op: recibidos.append((doc, op)))
    plugin.evento("paso_agregado")(lambda doc, op: 1 / 0)
    cargar(plugin)
    with caplog.at_level(logging.ERROR):
        sdk.emitir("paso_agregado", "doc", "op")
    assert recibidos == [("doc", "op")]
    assert "falló en el evento paso_agregado" in caplog.text
    from omnicad.nucleo import aislado
    monkeypatch.setattr(aislado, "EN_HIJO", True)
    sdk.emitir("paso_agregado", "doc", "otro")
    assert len(recibidos) == 1


def test_eventos_del_documento_y_del_archivo(entorno, tmp_path):
    from omnicad.io_archivos import proyecto
    from omnicad.timeline.documento import Documento
    from omnicad.timeline.operaciones import OpPrimitiva

    _, _, cargar = entorno
    plugin = sdk.Plugin(2)
    vistos = []
    for evento in sdk.EVENTOS[:sdk.EVENTOS.index("arranque")]:       # los de 1.48 en adelante: tests/test_p508_eventos_ciclo.py
        plugin.evento(evento)(lambda doc, detalle, evento=evento: vistos.append((evento, detalle)))
    cargar(plugin)
    doc = Documento()
    op = OpPrimitiva(doc.nuevo_id(), forma="caja")
    doc.agregar(op)
    nueva = OpPrimitiva(op.id, forma="caja", alto="10 mm")
    doc.reemplazar(op.id, nueva)
    ruta = tmp_path / "a.omnicad"
    proyecto.autoguardar(doc)
    alta = [("paso_agregado", op), *(("parametro_cambiado", n) for n in ("d1", "d2", "d3"))]      # los valores del paso
    edicion = [("paso_editado", nueva), ("parametro_cambiado", "d3")]                             # solo cambió el alto
    assert vistos == [*alta, *edicion]
    final = proyecto.guardar(doc, ruta)
    abierto = proyecto.abrir(ruta)
    assert vistos == [*alta, *edicion, ("documento_guardado", str(final)), ("documento_abierto", str(ruta))]
    assert len(abierto.operaciones) == 1


def test_preferencias(entorno, tmp_path):
    _, _, cargar = entorno
    plugin = sdk.Plugin(2)
    plugin.preferencia("decimales", "Decimales", 2)
    plugin.preferencia("margen", "Margen", 1.5)
    plugin.preferencia("avisar", "Avisar", True)
    plugin.preferencia("prefijo", "Prefijo", "P")
    with pytest.raises(ValueError):
        plugin.preferencia("decimales", "Otra vez", 1)
    with pytest.raises(ValueError):
        plugin.preferencia("lista", "Lista", [1])
    plugin.herramienta("medir", "Mide")(lambda sesion: None)
    assert plugin.preferencias == {"decimales": 2, "margen": 1.5, "avisar": True, "prefijo": "P"}
    cargar(plugin)
    assert sdk.guardar_preferencias("prueba", {"decimales": 4, "margen": 3}) == {
        "decimales": 4, "margen": 3.0, "avisar": True, "prefijo": "P"}
    assert plugin.preferencias["margen"] == 3.0
    for malo in ({"decimales": 1.5}, {"avisar": 1}, {"margen": True}, {"prefijo": "x" * 1001}, {"otra": 1}):
        with pytest.raises(ValueError):
            sdk.guardar_preferencias("prueba", malo)
    datos = json.loads((tmp_path / "plugins_preferencias.json").read_text(encoding="utf-8"))
    assert datos == {"prueba": {"decimales": 4, "margen": 3.0, "avisar": True, "prefijo": "P"}}
    (tmp_path / "plugins_preferencias.json").write_text('{"prueba": {"decimales": "roto"}}', encoding="utf-8")
    assert plugin.preferencias["decimales"] == 2
    with pytest.raises(ValueError, match="no está activo"):
        sdk.preferencias_de("otro")


def test_panel_registra_herramienta_y_tarjeta(entorno):
    _, catalogo, cargar = entorno
    plugin = sdk.Plugin(2)
    plugin.panel("resumen", "Resumen", ayuda="Resumen.")(lambda sesion: f"hola {sesion}")
    cargar(plugin)
    clave = "plugin_prueba__resumen"
    assert catalogo[clave]("s") == {"text": "hola s"}
    declaracion = sdk.COMANDOS_VISUALES[clave]
    assert isinstance(declaracion[0], sdk._Panel) and declaracion[0].ETIQUETA == "Resumen"
    atajos, secciones = {}, {"UTILIDADES/COMPLEMENTOS": []}
    sdk._publicar_comandos(atajos, secciones)
    assert atajos[clave] == ("Resumen", "") and secciones["UTILIDADES/COMPLEMENTOS"] == [clave]


def test_panel_no_pisa_una_operacion(entorno):
    _, _, cargar = entorno
    plugin = _con_comando([("lado", "Lado", "longitud")])
    plugin.panel("pieza_v1", "Pieza", ayuda="Choca.")(lambda sesion: "")
    cargar(plugin)
    assert "ya lo usa una operación" in sdk.ERRORES_CARGA["prueba"]
    assert not sdk.COMANDOS_VISUALES


def test_empaquetar_revisar_e_instalar(monkeypatch, tmp_path):
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path / "datos")
    monkeypatch.delenv("OMNICAD_PLUGINS", raising=False)
    sesion = api.Sesion()
    respuesta = api.llamar(sesion, "pack_plugin", {"folder": str(EJEMPLOS / "02_dialogo"),
                                                   "output": str(tmp_path / "dist")})
    assert respuesta["ok"], respuesta
    ruta = Path(respuesta["result"]["path"])
    assert ruta.name == "omnicad_plugin_placa-1.0.0-py3-none-any.whl" and respuesta["result"]["id"] == "placa"
    revision = api.llamar(sesion, "check_plugin_package", {"path": str(ruta)})
    assert {k: v for k, v in revision["result"].items() if k not in ("touches", "sha256")} == {"id": "placa", "entry_point": "omnicad_plugin_placa:plugin", "valid": True}     # `touches`: P-465 (test_sdk_permisos)
    assert revision["result"]["sha256"] == hashlib.sha256(ruta.read_bytes()).hexdigest()     # P-518
    assert sdk.instalar_plugin(ruta) == "placa"
    assert sdk.plugins_instalados() == {"placa": 1}
    (tmp_path / "vacia").mkdir()
    sin = api.llamar(sesion, "pack_plugin", {"folder": str(tmp_path / "vacia")})
    assert sin["error_kind"] == "INVALID_PLUGIN_PACKAGE" and "pyproject.toml" in sin["mensaje"]
    roto = tmp_path / "roto.whl"
    roto.write_bytes(b"no es zip")
    assert api.llamar(sesion, "check_plugin_package", {"path": str(roto)})["error_kind"] == "INVALID_PLUGIN_PACKAGE"


def test_empaquetar_pide_un_solo_plugin(tmp_path):
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "x"\nversion = "1.0"\n[project.entry-points."omnicad.plugins"]\n'
        'a = "omnicad_plugin_a:plugin"\nb = "omnicad_plugin_b:plugin"\n', encoding="utf-8")
    with pytest.raises(ValueError, match="un solo plugin"):
        sdk_paquetes.empaquetar(tmp_path, tmp_path / "dist", sdk.GRUPO_ENTRADA, sdk._id_valido)


@pytest.mark.parametrize("texto", ['project = 3\n', '[project]\nname = "x"\nversion = "1.0"\nentry-points = 2\n'])
def test_empaquetar_pyproject_mal_armado(tmp_path, texto):
    (tmp_path / "pyproject.toml").write_text(texto, encoding="utf-8")
    with pytest.raises(ValueError, match=r"\[project\]|un solo plugin"):
        sdk_paquetes.empaquetar(tmp_path, tmp_path / "dist", sdk.GRUPO_ENTRADA, sdk._id_valido)


def test_herramientas_de_preferencias_sin_plugin():
    sesion = api.Sesion()
    respuesta = api.llamar(sesion, "get_plugin_settings", {"plugin": "no_existe"})
    assert respuesta["error_kind"] == "PLUGIN_NOT_LOADED"
    lista = api.llamar(sesion, "list_plugins", {})["result"]
    assert lista["sdk_version"] == sdk.VERSION_SDK and "caras" in lista["field_types"]
