"""P-511 (SDK 1.57): un formato de plugin que importa con nombres, colores, árbol de componentes e informe, y que exporta
con opciones. Ejemplo: `plugins_prueba/formato_con_informe`."""
import json
import sys
from pathlib import Path

import pytest

from omnicad import api, sdk
from omnicad import sdk_formatos_archivo as formatos
from omnicad.api import registro
from omnicad.nucleo import geometria as geo
from omnicad.timeline import operaciones

EJEMPLO = Path(__file__).resolve().parent / "plugins_prueba" / "formato_con_informe"
# Dos cajas en «Carcasa/Tapas», una en «Carcasa», una sin grupo, un renglón roto y una caja enorme (aviso).
ARCHIVO = ("# piezas\n"
           "Carcasa/Tapas; Tapa; 10; 10; 2; #ff0000\n"
           "Carcasa/Tapas; Base; 10; 10; 4; #00ff00\n"
           "Carcasa; Lateral; 5; 5; 5; #0000ff\n"
           "; Suelta; 2; 2; 2; #ffffff\n"
           "Carcasa; Rota; diez; 1; 1; #000000\n"
           "Medidas; Enorme; 200; 200; 200; #808080\n")
VOLUMEN = 10 * 10 * 2 + 10 * 10 * 4 + 5 ** 3 + 2 ** 3 + 200 ** 3


@pytest.fixture
def piezas(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path / "OmniCAD")
    for nombre, valor in (("COMANDOS_VISUALES", {}), ("UBICACIONES", {}), ("CARGADOS", {}), ("ERRORES_CARGA", {}),
                          ("_MANEJADORES", {e: [] for e in sdk.EVENTOS})):
        monkeypatch.setattr(sdk, nombre, valor)
    monkeypatch.setattr(formatos, "REGISTRADOS", {})
    monkeypatch.delenv("OMNICAD_PLUGINS", raising=False)
    paquete = api.llamar(api.Sesion(), "pack_plugin", {"folder": str(EJEMPLO), "output": str(tmp_path / "dist")})
    assert paquete["ok"], paquete
    sdk.guardar_autorizados([sdk.instalar_plugin(paquete["result"]["path"])])
    sdk._cargar_plugins(registro.herramienta, registro._CATALOGO, operaciones)
    assert sdk.ERRORES_CARGA == {} and "piezas" in sdk.CARGADOS
    (tmp_path / "a.pzs").write_text(ARCHIVO, encoding="utf-8")
    yield tmp_path
    sys.modules.pop("omnicad_plugin_piezas", None)


def _ok(sesion, nombre, **args):
    respuesta = api.llamar(sesion, nombre, args)
    assert respuesta["ok"], respuesta
    return respuesta["result"]


def _error(sesion, nombre, **args):
    respuesta = api.llamar(sesion, nombre, args)
    assert not respuesta["ok"], respuesta
    return respuesta


def test_version_y_capacidades():
    assert sdk._version(sdk.VERSION_SDK) >= sdk._version("1.57")
    assert sdk.ofrece("importar_con_informe") and sdk.ofrece("exportar_con_opciones")


def test_importa_con_nombres_colores_y_arbol(piezas):
    s = api.Sesion()
    r = _ok(s, "insert_file", path=str(piezas / "a.pzs"))
    assert r["report"] == {"error": 1, "aviso": 1, "info": 1} and r["status"] == "aviso"
    cuerpos = list(s.doc.estado_final.cuerpos.values())
    assert [c.nombre for c in cuerpos] == ["Tapa", "Base", "Lateral", "Suelta", "Enorme"]     # «Rota» no entró
    assert cuerpos[0].apariencia == pytest.approx([1.0, 0.0, 0.0])
    assert sum(geo.volumen(c.forma) for c in cuerpos) == pytest.approx(VOLUMEN)
    comps = s.doc.estado_final.componentes
    nombre = {k: c["nombre"] for k, c in comps.items()}
    assert sorted(nombre.values()) == ["Carcasa", "Medidas", "Tapas"]
    tapas = next(k for k, c in comps.items() if c["nombre"] == "Tapas")
    assert nombre[comps[tapas]["padre"]] == "Carcasa" and comps[comps[tapas]["padre"]]["padre"] == ""
    assert {c.nombre for c in cuerpos if c.componente == tapas} == {"Tapa", "Base"}
    assert next(c for c in cuerpos if c.nombre == "Suelta").componente == ""


def test_get_import_report_json_texto_y_guardar(piezas):
    s = api.Sesion()
    paso = _ok(s, "insert_file", path=str(piezas / "a.pzs"))["id"]
    r = _ok(s, "get_import_report", step=paso)
    assert r["summary"] == {"error": 1, "aviso": 1, "info": 1}
    assert {e["severidad"] for e in r["items"]} == {"error", "aviso", "info"}
    destino = piezas / "carpeta" / "informe.txt"
    t = _ok(s, "get_import_report", step=paso, format="text", save_to=str(destino))
    assert t["saved_to"] == str(destino.resolve()) and destino.read_text(encoding="utf-8") == t["text"]
    # Agrupado: «Renglones ilegibles» (error), «Medidas» (aviso) y «General» (info), en el orden en que aparecen.
    assert t["text"].index("Renglones ilegibles:") < t["text"].index("Medidas:") < t["text"].index("General:")
    assert "[ERROR] Renglón 6" in t["text"] and "1 error(es), 1 aviso(s), 1 información." in t["text"]
    assert _error(s, "get_import_report", step=paso, save_to=str(destino))["error_kind"] == "FILE_EXISTS"
    _ok(s, "get_import_report", step=paso, save_to=str(destino), overwrite=True)


def test_informe_roto_de_un_archivo_ajeno_no_rompe(piezas):
    s = api.Sesion()
    paso = _ok(s, "insert_file", path=str(piezas / "a.pzs"))["id"]
    s.doc.operaciones[0].p["informe"] = [{"severidad": "grave", "mensaje": "x"}, {"mensaje": "sin severidad"}, 7,
                                         {"severidad": "aviso"}, {"severidad": "error", "mensaje": "ok", "grupo": None}]
    r = _ok(s, "get_import_report", step=paso, format="text")
    assert "1 error(es), 1 aviso(s), 0 información." in r["text"] and "[ERROR] ok" in r["text"]
    s.doc.operaciones[0].p["informe"] = "no es una lista"
    assert _ok(s, "get_import_report", step=paso)["items"] == []


def test_get_import_report_de_un_paso_comun(piezas):
    s = api.Sesion()
    s.doc.agregar(operaciones.OpPrimitiva(s.doc.nuevo_id(), "Caja", forma="caja", largo="10", ancho="10", alto="10"))
    assert _error(s, "get_import_report", step="op1")["error_kind"] == "INVALID_ARGUMENTS"


def test_abrir_conserva_el_informe_en_la_receta(piezas):
    s = api.Sesion()
    _ok(s, "open_document", path=str(piezas / "a.pzs"))
    op = s.doc.operaciones[0]
    assert op.TIPO == "operacion_base" and len(op.p["informe"]) == 3
    assert json.loads(json.dumps(op.a_dict()))["params"]["informe"] == op.p["informe"]   # va a la receta tal cual
    assert _ok(s, "get_import_report", step=op.id)["summary"]["error"] == 1


def test_importa_en_el_proceso_aparte(piezas):
    from omnicad.io_archivos import abrir_externo
    op = abrir_externo.operacion_para_insertar(piezas / "a.pzs", "op1", esperar=lambda _s: None)
    assert len(op.p["cuerpos"]) == 5 and len(op.p["componentes"]) == 3
    assert {e["severidad"] for e in op.p["informe"]} == {"error", "aviso", "info"}


def test_exportar_con_opciones(piezas):
    s = api.Sesion()
    _ok(s, "insert_file", path=str(piezas / "a.pzs"))
    base = _ok(s, "export", path=str(piezas / "x.pzs"), bodies=["op1.c2"])
    assert base["format"] == "pzs"
    assert (piezas / "x.pzs").read_text(encoding="utf-8") == "Exportado; Base; 10; 10; 4; #00ff00\n"
    _ok(s, "export", path=str(piezas / "y.pzs"), bodies=["op1.c2"], options={"unidades": "cm", "colores": False})
    assert (piezas / "y.pzs").read_text(encoding="utf-8") == "Exportado; Base; 1; 1; 0.4; #cccccc\n"


def test_exportar_con_opciones_malas(piezas):
    s = api.Sesion()
    _ok(s, "insert_file", path=str(piezas / "a.pzs"))
    for opciones in ({"unidades": "km"}, {"colores": "si"}, {"inventada": 1}):
        r = _error(s, "export", path=str(piezas / "z.pzs"), bodies=["op1.c2"], options=opciones)
        assert r["error_kind"] == "INVALID_ARGUMENTS", r
        assert not (piezas / "z.pzs").exists()
    r = _error(s, "export", path=str(piezas / "w.stl"), bodies=["op1.c2"], options={"unidades": "cm"})
    assert r["error_kind"] == "INVALID_ARGUMENTS" and "no tiene opciones" in r["mensaje"]


def test_list_plugins_muestra_las_opciones(piezas):
    plugins = _ok(api.Sesion(), "list_plugins")["plugins"]
    formato = next(p for p in plugins if p["id"] == "piezas")["formats"][0]
    assert formato["extension"] == ".pzs" and set(formato["export_options"]) == {"unidades", "colores"}


# ---------------------------------------------------------------- el módulo, sin plugin
def test_declarar_revisa_las_opciones():
    def f(cuerpos, opciones):
        return b"x"
    bien = {"n": {"etiqueta": "N", "tipo": "entero", "defecto": 2, "minimo": 1, "maximo": 3}}
    assert formatos.declarar(".nx", "Nx", None, f, bien)[4] == bien
    for mal in ({"n": {"etiqueta": "N", "tipo": "entero", "defecto": 9, "minimo": 1, "maximo": 3}},   # defecto fuera
                {"n": {"etiqueta": "N", "tipo": "casilla", "defecto": 1}},
                {"N": {"etiqueta": "N", "tipo": "casilla", "defecto": True}},                           # clave en mayúscula
                {"n": {"etiqueta": "N", "tipo": "opciones", "opciones": {"a": "A"}, "defecto": "b"}},
                {"n": {"etiqueta": "N", "tipo": "raro", "defecto": 1}},
                {"n": {"etiqueta": "N", "tipo": "casilla", "defecto": True, "extra": 1}},
                {}):
        with pytest.raises(ValueError):
            formatos.declarar(".nx", "Nx", None, f, mal)
    with pytest.raises(ValueError, match="va con exportar"):
        formatos.declarar(".nx", "Nx", lambda d: [], None, bien)


def test_informe_se_revisa_y_se_corta():
    assert formatos.normalizar_informe([{"severidad": "aviso", "mensaje": "  dos   espacios "}]) == [
        {"severidad": "aviso", "mensaje": "dos espacios", "grupo": ""}]
    for mal in ([{"severidad": "grave", "mensaje": "x"}], [{"severidad": "info"}],
                [{"severidad": "info", "mensaje": "x", "otro": 1}], "texto"):
        with pytest.raises(ValueError):
            formatos.normalizar_informe(mal)
    largo = formatos.normalizar_informe([{"severidad": "info", "mensaje": "m" * 900}] * 600)
    assert len(largo) == 500 and len(largo[0]["mensaje"]) == 300 and "600 renglones" in largo[-1]["mensaje"]


def test_informe_a_texto_ordena_por_severidad_dentro_del_grupo():
    texto = formatos.informe_a_texto([{"severidad": "info", "mensaje": "uno", "grupo": "G"},
                                      {"severidad": "error", "mensaje": "dos", "grupo": "G"},
                                      {"severidad": "aviso", "mensaje": "tres", "grupo": ""}], "Título")
    assert texto == ("Título\n1 error(es), 1 aviso(s), 1 información.\n\nG:\n  [ERROR] dos\n  [INFO] uno\n\n"
                     "General:\n  [AVISO] tres\n")


def test_cuerpo_invalido_se_omite_y_se_informa():
    leido = formatos._importado({"cuerpos": [{"forma": geo.caja(1, 2, 3), "nombre": "Buena"},
                                              {"forma": "no es una forma", "nombre": "Mala"}]})
    assert [p[2] for p in leido.partes] == ["Buena"]
    assert [(e["severidad"], e["grupo"]) for e in leido.informe] == [("aviso", "Cuerpos omitidos")]
    assert "«Mala» no se importó" in leido.informe[0]["mensaje"]
    with pytest.raises(ValueError, match="ningún cuerpo"):
        formatos._importado({"cuerpos": [{"forma": 3}]})
    for mal in ({"cuerpos": []}, {"cuerpos": [{"forma": geo.caja(1, 1, 1), "color": (2, 0, 0)}]},
                {"cuerpos": [{"forma": geo.caja(1, 1, 1), "grupo": "/".join("g" * 5 for _ in range(9))}]},
                {"cuerpos": [{"nombre": "sin forma"}]}, {"cuerpos": [], "otra": 1}):
        with pytest.raises(ValueError):
            formatos._importado(mal)
