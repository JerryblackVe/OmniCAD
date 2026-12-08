"""P-274: contrato de datos, sin motor ni OCC."""
import pytest

from omnicad import sdk_datos_nativos as datos
from omnicad import sdk_paquetes_nativos as paquetes
from omnicad import sdk_puertos_nativos as puertos


def _tarea():
    return {"engine": "motor", "title": "Datos", "inputs": {
        "tabla": {"format": "csv", "label": "Tabla", "source": "file"},
        "caso": {"format": "json", "label": "Caso", "source": "parameters", "required": False},
        "pieza": {"format": "step", "label": "Pieza", "required": False}},
        "outputs": {"resumen": {"format": "json", "label": "Resumen", "apply": "parameters"},
                    "normalizada": {"format": "csv", "label": "Normalizada", "required": False}},
        "command": ["{tabla}", "{caso}", "{pieza}", "{resumen}", "{normalizada}"]}


def _validar(tarea, version=3, permisos=("motores", "datos", "solidos")):
    paquetes._tarea("datos", tarea, {"motor": "engines/motor.exe"}, permisos, lambda _: True, version)


def test_registro_y_contrato():
    _validar(_tarea())
    for formato, tope in (("json", 64 * 2**20), ("csv", 256 * 2**20)):
        fila = paquetes.REGISTRO_FORMATOS[formato]
        assert fila["extension"] == formato and fila["permiso"] == "datos"
        assert fila["tope_bytes"] == tope and fila["aplicable"] is False
    with pytest.raises(ValueError, match="Formato"):
        _validar(_tarea(), 2)
    with pytest.raises(ValueError, match="permiso"):
        _validar(_tarea(), permisos=("motores", "solidos"))


@pytest.mark.parametrize("caso", ["csv_parametros", "sin_fuente", "multiple", "fuente_geometria", "apply_csv",
                                   "apply_invalido", "source_salida"])
def test_contrato_invalido(caso):
    tarea = _tarea()
    if caso == "csv_parametros":
        tarea["inputs"]["tabla"]["source"] = "parameters"
    elif caso == "sin_fuente":
        del tarea["inputs"]["tabla"]["source"]
    elif caso == "multiple":
        tarea["inputs"]["tabla"]["multiple"] = True
    elif caso == "fuente_geometria":
        tarea["inputs"]["pieza"]["source"] = "file"
    elif caso == "apply_csv":
        tarea["outputs"]["normalizada"]["apply"] = "parameters"
    elif caso == "apply_invalido":
        tarea["outputs"]["resumen"]["apply"] = "cualquier_cosa"
    else:
        tarea["outputs"]["resumen"]["source"] = "file"
    with pytest.raises(ValueError):
        _validar(tarea)


def test_seleccion_mixta():
    entradas, _ = puertos.puertos(_tarea())
    seleccion = {"tabla": {"file": "medición.csv"}, "caso": {"parameters": True}, "pieza": ["c1"]}
    assert puertos.validar_seleccion(entradas, seleccion=seleccion) == seleccion
    assert puertos.validar_seleccion(entradas, seleccion={"tabla": seleccion["tabla"]}) == {
        "tabla": seleccion["tabla"]}


@pytest.mark.parametrize("seleccion", [{}, {"tabla": ["c1"]}, {"tabla": {"file": ""}},
    {"tabla": {"file": "x", "parameters": True}}, {"tabla": {"file": "x"}, "caso": {"parameters": 1}},
    {"tabla": {"file": "x"}, "pieza": {"file": "x"}}])
def test_seleccion_invalida(seleccion):
    with pytest.raises(ValueError):
        puertos.validar_seleccion(puertos.puertos(_tarea())[0], seleccion=seleccion)


def test_copia_y_resultado_validado(tmp_path):
    trabajo = tmp_path / "trabajo"
    trabajo.mkdir()
    origen = tmp_path / "medición.csv"
    origen.write_bytes(b"a,b\n1,2\n")
    argv, salidas = puertos.preparar_archivos(trabajo, _tarea(), paquetes.EXTENSIONES,
                                            {"tabla": origen}, {})
    assert argv == [str(trabajo / "entrada/tabla.csv"), str(salidas["resumen"]), str(salidas["normalizada"])]
    assert (trabajo / "entrada/tabla.csv").read_bytes() == origen.read_bytes()
    salidas["resumen"].write_bytes(b'{"media":1.5}')
    resultados = puertos.leer_salidas(trabajo, _tarea(), paquetes.EXTENSIONES,
        {"json": datos.TOPE_JSON, "csv": datos.TOPE_CSV}, datos.leer_datos)
    assert resultados["resumen"]["resultado"].leer() == {"media": 1.5}
    salidas["normalizada"].write_bytes(b"a,b\n1\n")
    with pytest.raises(ValueError, match="normalizada:.*fila 2"):
        puertos.leer_salidas(trabajo, _tarea(), paquetes.EXTENSIONES,
            {"json": datos.TOPE_JSON, "csv": datos.TOPE_CSV}, datos.leer_datos)


def test_copia_invalida_no_deja_entrada(tmp_path):
    origen = tmp_path / "mal.csv"
    origen.write_bytes(b"a,b\n1\n")
    with pytest.raises(ValueError, match="tabla:.*fila 2"):
        puertos.preparar_archivos(tmp_path / "trabajo", _tarea(), paquetes.EXTENSIONES, {"tabla": origen}, {})
    assert not (tmp_path / "trabajo/entrada/tabla.csv").exists()
    origen.unlink()
    with pytest.raises(ValueError, match="tabla: No se encuentra"):
        puertos.preparar_archivos(tmp_path / "trabajo", _tarea(), paquetes.EXTENSIONES, {"tabla": origen}, {})


def test_copia_parametros_vacia(tmp_path):
    origen = tmp_path / "tabla.csv"
    origen.write_bytes(b"a\n")
    trabajo = tmp_path / "trabajo"
    argv, _ = puertos.preparar_archivos(trabajo, _tarea(), paquetes.EXTENSIONES,
        {"tabla": origen, "caso": lambda ruta: ruta.write_bytes(b"{}")}, {})
    assert argv[1] == str(trabajo / "entrada/caso.json")
    assert datos.leer_datos(trabajo / "entrada/caso.json", "json").leer() == {}
