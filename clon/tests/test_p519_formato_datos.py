"""P-519 · SDK 1.59: los datos que un plugin guarda en el archivo llevan un número de formato y, al abrir un archivo con
un formato viejo, el plugin los migra en un solo paso de deshacer. Ejemplo: plugins_prueba/formato_de_datos."""
import json

import pytest
from test_sdk_ejemplos import _caja, _llamar, activar  # noqa: F401 (activar es el fixture)

from omnicad import api, sdk
from omnicad.cli import main
from omnicad.io_archivos import proyecto
from omnicad.timeline.documento import Documento, ErrorDocumento, datos_plugins_de
from omnicad.timeline.operaciones import OpPrimitiva

ANOTAR = "plugin_notas__anotar"


def _doc_viejo(tmp_path):
    """Un archivo guardado por la versión 1 del plugin (sin número de formato): la nota del diseño y la de una pieza."""
    sesion = _caja()
    cuerpo = next(iter(sesion.doc.estado_final.cuerpos))
    sesion.doc.fijar_datos_de_plugin("notas", {"nota": "del diseño"})
    sesion.doc.fijar_datos_de_plugin("notas", {"nota": "de la pieza"}, cuerpo)
    ruta = tmp_path / "viejo.omnicad"
    _llamar(sesion, "save_document", path=str(ruta))
    assert "formato" not in sesion.doc.a_dict()["datos_plugins"]["notas"]
    return ruta, cuerpo


# ---------------------------------------------------------------- declarar

@pytest.mark.parametrize("numero", [0, -1, 1.5, "2", True, None])
def test_datos_version_pide_un_entero_desde_1(numero):
    with pytest.raises(ValueError, match="datos_version"):
        sdk.Plugin(2).datos_version(numero)


@pytest.mark.parametrize("desde, hasta", [(0, 1), (2, 2), (3, 2), (1, 2.0), (True, 2), ("1", 2)])
def test_migrar_datos_pide_dos_enteros_en_orden(desde, hasta):
    with pytest.raises(ValueError, match="migrar_datos"):
        sdk.Plugin(2).migrar_datos(desde, hasta)


def test_no_se_repite_el_origen_de_una_migracion():
    plugin = sdk.Plugin(2)
    plugin.migrar_datos(1, 2)(lambda d, c: d)
    with pytest.raises(ValueError, match="ya hay una migración"):
        plugin.migrar_datos(1, 3)


@pytest.mark.parametrize("version, migraciones, mensaje", [
    (3, [(1, 2)], "falta la migración desde el formato 2"),
    (2, [], "falta la migración desde el formato 1"),
    (2, [(1, 3)], "pasa de datos_version"),
    (1, [(1, 2)], "pasa de datos_version"),
])
def test_el_plugin_no_carga_con_migraciones_que_no_cubren_los_formatos(version, migraciones, mensaje):
    plugin = sdk.Plugin(2)
    plugin.datos_version(version)
    for desde, hasta in migraciones:
        plugin.migrar_datos(desde, hasta)(lambda d, c: d)
    with pytest.raises(ValueError, match=mensaje):
        sdk._validar_migraciones(plugin, "p")


def test_salto_directo_y_sin_datos_version_son_validos():
    plugin = sdk.Plugin(2)
    sdk._validar_migraciones(plugin, "p")                       # sin declarar: formato 1 y nada que migrar
    plugin.datos_version(3)
    plugin.migrar_datos(1, 3)(lambda d, c: d)
    sdk._validar_migraciones(plugin, "p")


# ---------------------------------------------------------------- el número viaja con el archivo

def test_el_numero_de_formato_se_lee_se_guarda_y_se_limpia():
    assert datos_plugins_de({"datos_plugins": {"p": {"documento": {"a": 1}, "formato": 3}}}) == \
        {"p": {"documento": {"a": 1}, "formato": 3}}
    for malo in (1, 0, -2, True, "3", 2.5, None):                           # sin número válido es el formato 1
        assert datos_plugins_de({"datos_plugins": {"p": {"documento": {"a": 1}, "formato": malo}}}) == \
            {"p": {"documento": {"a": 1}}}
    assert datos_plugins_de({"datos_plugins": {"p": {"formato": 4}}}) == {}   # un número sin datos no es nada


def test_fijar_con_formato_un_deshacer_y_sin_cambios_no_hace_nada():
    doc = Documento()
    doc.fijar_datos_de_plugin("p", {"a": 1}, formato=2)
    assert doc.formato_de_datos_de_plugin("p") == 2 and doc.a_dict()["datos_plugins"]["p"]["formato"] == 2
    pasos = len(doc._deshacer)
    doc.fijar_datos_de_plugin("p", {"a": 1}, formato=2)                      # igual: ni un paso de deshacer
    doc.fijar_datos_de_plugin("p", {"a": 1})                                 # sin formato conserva el que tenía
    assert len(doc._deshacer) == pasos and doc.formato_de_datos_de_plugin("p") == 2
    doc.fijar_datos_de_plugin("p", {"a": 1}, formato=3)                      # el mismo dato en otro formato sí es un cambio
    assert doc.formato_de_datos_de_plugin("p") == 3 and len(doc._deshacer) == pasos + 1
    doc.deshacer()
    assert doc.formato_de_datos_de_plugin("p") == 2
    doc.fijar_datos_de_plugin("p", {})                                       # borrar los datos borra también el número
    assert "p" not in doc.datos_plugins and doc.formato_de_datos_de_plugin("p") == 1


def test_migrar_no_cambia_nada_si_una_migracion_falla_o_devuelve_algo_que_no_es_un_dict():
    doc = Documento()
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="10 mm", largo="10 mm", alto="10 mm"))
    doc.fijar_datos_de_plugin("p", {"a": 1})
    doc.fijar_datos_de_plugin("p", {"b": 2}, next(iter(doc.estado_final.cuerpos)))   # el cuerpo tiene que existir (SDK 1.82)
    antes, pasos = json.dumps(doc.datos_plugins, sort_keys=True), len(doc._deshacer)

    def falla_en_la_pieza(datos, cuerpo):
        if cuerpo is not None:
            raise RuntimeError("se rompió")
        return {"nuevo": 1}

    with pytest.raises(RuntimeError):
        doc.migrar_datos_de_plugin("p", falla_en_la_pieza, 2)
    with pytest.raises(ErrorDocumento):
        doc.migrar_datos_de_plugin("p", lambda d, c: [1], 2)
    assert json.dumps(doc.datos_plugins, sort_keys=True) == antes and len(doc._deshacer) == pasos
    assert doc.migrar_datos_de_plugin("otro", lambda d, c: d, 2) is False


# ---------------------------------------------------------------- migrar al abrir

def test_al_abrir_un_archivo_viejo_se_migra_en_un_solo_paso_de_deshacer(activar, tmp_path):  # noqa: F811
    activar("formato_de_datos")
    ruta, cuerpo = _doc_viejo(tmp_path)
    doc = proyecto.abrir(ruta)
    assert doc.datos_de_plugin("notas") == {"texto": "del diseño", "donde": "documento"}
    assert doc.datos_de_plugin("notas", cuerpo) == {"texto": "de la pieza", "donde": cuerpo}
    assert doc.formato_de_datos_de_plugin("notas") == 3 and doc.modificado
    assert len(doc._deshacer) == 1                                            # 1→2 y 2→3, documento y pieza: UN paso
    doc.deshacer()
    assert doc.datos_de_plugin("notas") == {"nota": "del diseño"} and doc.formato_de_datos_de_plugin("notas") == 1
    doc.rehacer()
    assert doc.formato_de_datos_de_plugin("notas") == 3
    proyecto.guardar(doc, ruta)
    guardado = json.loads(json.dumps(doc.a_dict()["datos_plugins"]["notas"]))
    assert guardado["formato"] == 3
    again = proyecto.abrir(ruta)                                              # ya está al día: no vuelve a migrar
    assert not again.modificado and len(again._deshacer) == 0


def test_un_archivo_en_formato_intermedio_hace_solo_lo_que_falta(activar, tmp_path):  # noqa: F811
    activar("formato_de_datos")
    sesion = _caja()
    sesion.doc.fijar_datos_de_plugin("notas", {"texto": "ya en el 2"}, formato=2)
    ruta = tmp_path / "dos.omnicad"
    _llamar(sesion, "save_document", path=str(ruta))
    assert proyecto.abrir(ruta).datos_de_plugin("notas") == {"texto": "ya en el 2", "donde": "documento"}


def test_sin_el_plugin_cargado_los_datos_viejos_quedan_como_estaban(activar, tmp_path):  # noqa: F811
    ruta, _cuerpo = _doc_viejo(tmp_path)                                      # el plugin no está activo
    doc = proyecto.abrir(ruta)
    assert doc.datos_de_plugin("notas") == {"nota": "del diseño"} and not doc.modificado
    assert doc.formato_de_datos_de_plugin("notas") == 1


def test_un_archivo_de_un_formato_mas_nuevo_no_se_toca_y_se_avisa(activar, tmp_path):  # noqa: F811
    activar("formato_de_datos")
    sesion = _caja()
    sesion.doc.fijar_datos_de_plugin("notas", {"x": 1}, formato=9)
    hecho = sdk.migrar_datos_del_documento(sesion.doc)
    assert hecho["notas"]["state"] == "newer" and "formato 9" in hecho["notas"]["message"]
    assert sesion.doc.datos_de_plugin("notas") == {"x": 1} and sesion.doc.formato_de_datos_de_plugin("notas") == 9
    # el plugin no escribe encima de datos que no entiende
    respuesta = api.llamar(sesion, ANOTAR, {"values": {"texto": "hola"}})
    assert not respuesta["ok"] and "formato 9" in json.dumps(respuesta)
    assert sesion.doc.datos_de_plugin("notas") == {"x": 1}


def test_una_migracion_que_falla_deja_el_archivo_como_estaba(activar, tmp_path):  # noqa: F811
    plugin = activar("formato_de_datos")
    ruta, _cuerpo = _doc_viejo(tmp_path)

    def rota(datos, cuerpo):
        raise RuntimeError("se rompió")

    plugin._migraciones[:] = [(1, 2, rota), *[m for m in plugin._migraciones if m[0] != 1]]
    doc = proyecto.abrir(ruta)                                                # abrir no falla
    assert doc.datos_de_plugin("notas") == {"nota": "del diseño"} and not doc.modificado
    assert sdk.migrar_datos_del_documento(doc)["notas"]["state"] == "error"


def test_si_falta_el_paso_del_medio_dice_cual(activar, tmp_path):  # noqa: F811
    plugin = activar("formato_de_datos")
    ruta, _cuerpo = _doc_viejo(tmp_path)
    plugin._migraciones[:] = [m for m in plugin._migraciones if m[0] != 2]
    info = sdk.migrar_datos_del_documento(proyecto.abrir(ruta))["notas"]
    assert info["state"] == "error" and "del formato 2 al 3" in info["message"]


# ---------------------------------------------------------------- guardar y las herramientas

def test_guardar_datos_anota_el_formato_actual_y_migra_antes_lo_viejo(activar, tmp_path):  # noqa: F811
    activar("formato_de_datos")
    sesion = _caja()
    cuerpo = next(iter(sesion.doc.estado_final.cuerpos))
    sesion.doc.fijar_datos_de_plugin("notas", {"nota": "vieja de la pieza"}, cuerpo)    # datos del formato 1 en el diseño
    _llamar(sesion, ANOTAR, values={"texto": "nueva del diseño"})
    assert sesion.doc.formato_de_datos_de_plugin("notas") == 3
    assert sesion.doc.datos_de_plugin("notas") == {"texto": "nueva del diseño", "donde": "documento"}
    assert sesion.doc.datos_de_plugin("notas", cuerpo) == {"texto": "vieja de la pieza", "donde": cuerpo}   # no quedó mezclado


def test_las_herramientas_dicen_el_formato_y_migran(activar):  # noqa: F811
    activar("formato_de_datos")
    sesion = _caja()
    sesion.doc.fijar_datos_de_plugin("notas", {"nota": "hola"})
    leido = _llamar(sesion, "get_plugin_data", plugin="notas")
    assert leido["version"] == 1 and leido["current_version"] == 3 and leido["data"] == {"nota": "hola"}
    pasos = len(sesion.doc._deshacer)
    hecho = _llamar(sesion, "migrate_plugin_data", plugin="notas")
    assert hecho["migrated"] == ["notas"] and hecho["plugins"]["notas"] == {"from": 1, "to": 3, "state": "migrated"}
    assert len(sesion.doc._deshacer) == pasos + 1
    leido = _llamar(sesion, "get_plugin_data", plugin="notas")
    assert leido["version"] == 3 and leido["data"] == {"texto": "hola", "donde": "documento"}
    assert _llamar(sesion, "migrate_plugin_data") == {"plugins": {}, "migrated": []}      # ya está al día
    _llamar(sesion, "undo")
    assert _llamar(sesion, "get_plugin_data", plugin="notas")["version"] == 1


def test_set_plugin_data_de_un_plugin_cargado_usa_su_formato_y_sin_cargar_no_lo_toca(activar):  # noqa: F811
    sesion = _caja()
    _llamar(sesion, "set_plugin_data", plugin="notas", data={"nota": "sin el plugin"})
    assert _llamar(sesion, "get_plugin_data", plugin="notas") == {
        "plugin": "notas", "body": None, "data": {"nota": "sin el plugin"}, "bodies_with_data": [],
        "version": 1, "current_version": None}
    activar("formato_de_datos")
    _llamar(sesion, "set_plugin_data", plugin="notas", data={"texto": "con el plugin", "donde": "documento"})
    leido = _llamar(sesion, "get_plugin_data", plugin="notas")
    assert leido["version"] == 3 and leido["data"]["texto"] == "con el plugin"


def test_por_la_cli(tmp_path, capsys):
    ruta = str(tmp_path / "cli.omnicad")
    assert main(["new", ruta]) == 0
    assert main(["call", "set_plugin_data", "--doc", ruta, "--args", '{"plugin": "notas", "data": {"nota": "CLI"}}']) == 0
    capsys.readouterr()
    assert main(["call", "migrate_plugin_data", "--doc", ruta, "plugin=notas"]) == 0      # sin el plugin: nada que hacer
    assert '"migrated": []' in capsys.readouterr().out.replace('"migrated":[]', '"migrated": []')
    assert main(["call", "get_plugin_data", "--doc", ruta, "plugin=notas"]) == 0
    assert '"version": 1' in capsys.readouterr().out.replace('"version":1', '"version": 1')


def test_unir_un_archivo_con_datos_de_formato_nuevo_conserva_el_numero(tmp_path):
    receta = {"operaciones": [], "datos_plugins": {"notas": {"documento": {"texto": "x"}, "formato": 3}}}
    assert Documento.desde_dict(receta).formato_de_datos_de_plugin("notas") == 3
