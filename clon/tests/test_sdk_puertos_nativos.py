"""P-273: contrato de puertos sin arrancar OmniCAD ni un motor."""
import pytest

from omnicad import sdk_puertos_nativos as p

FORMATOS = {"step": "solidos", "stl": "mallas"}
PERMISOS = {"solidos", "mallas"}


def _tarea():
    return {"inputs": {"a": {"format": "step", "label": "Pieza"},
                       "b": {"format": "stl", "label": "Malla", "required": False, "multiple": True}},
            "outputs": {"union": {"format": "stl", "label": "Unión"},
                        "solo_a": {"format": "step", "label": "Copia", "required": False}}}


def test_puertos_defaults_y_rutas(tmp_path):
    tarea = _tarea()
    entradas, salidas = p.validar_puertos(tarea, PERMISOS, FORMATOS)
    assert entradas["a"] == {"format": "step", "label": "Pieza", "required": True, "multiple": False}
    assert salidas["solo_a"]["required"] is False
    assert "required" not in tarea["inputs"]["a"]
    e, s = p.rutas(tmp_path, tarea, {"step": "step", "stl": "stl"})
    assert e == {"a": tmp_path / "entrada/a.step", "b": tmp_path / "entrada/b.stl"}
    assert s == {"union": tmp_path / "salida/union.stl", "solo_a": tmp_path / "salida/solo_a.step"}
    assert p.resolver_comando(["{a}", "{b}", "{union}", "{solo_a}"], {"a": e["a"], **s}, {"b"}) == [
        str(e["a"]), str(s["union"]), str(s["solo_a"])]


def test_legacy_comando_identico(tmp_path):
    tarea = {"input": "stl", "output": "stl"}
    e, s = p.rutas(tmp_path, tarea, {"stl": "stl"})
    comando = ["{entrada}", "{salida}", "{escala}"]
    assert p.resolver_comando(comando, {**e, **s, "escala": "2.0"}) == [
        str(tmp_path / "entrada.stl"), str(tmp_path / "salida.stl"), "2.0"]
    assert p.puertos(tarea)[0]["entrada"]["multiple"] is True


@pytest.mark.parametrize("caso", ["repetido", "argumento", "reservado", "nueve", "formato", "permiso", "extra",
                                    "bool", "multiple_salida", "ruta", "nombre_largo"])
def test_puerto_invalido(caso):
    tarea = _tarea()
    permisos = PERMISOS.copy()
    if caso == "repetido":
        tarea["outputs"]["a"] = tarea["outputs"].pop("union")
    elif caso == "argumento":
        tarea["args"] = {"a": {}}
    elif caso == "reservado":
        tarea["inputs"]["entrada"] = tarea["inputs"].pop("a")
    elif caso == "nueve":
        tarea["inputs"] = {f"p{i}": tarea["inputs"]["a"] for i in range(9)}
    elif caso == "formato":
        tarea["inputs"]["a"]["format"] = "csv"
    elif caso == "permiso":
        permisos.remove("solidos")
    elif caso == "extra":
        tarea["inputs"]["a"]["path"] = "fuera"
    elif caso == "bool":
        tarea["inputs"]["a"]["required"] = 1
    elif caso == "multiple_salida":
        tarea["outputs"]["union"]["multiple"] = True
    elif caso == "ruta":
        tarea["inputs"]["../a"] = tarea["inputs"].pop("a")
    else:
        tarea["inputs"]["a" * 33] = tarea["inputs"].pop("a")
    with pytest.raises(ValueError):
        p.validar_puertos(tarea, permisos, FORMATOS)


def test_ocho_y_vacio():
    tarea = _tarea()
    tarea["inputs"] = {f"p{i}": tarea["inputs"]["a"] for i in range(8)}
    assert len(p.validar_puertos(tarea, PERMISOS, FORMATOS)[0]) == 8
    assert p.validar_puertos({"inputs": {}, "outputs": {}}, set(), FORMATOS) == ({}, {})


def test_seleccion():
    entradas, _ = p.puertos(_tarea())
    assert p.validar_seleccion(entradas, seleccion={"a": ["c1"], "b": ["c1", "c2"]}) == {
        "a": ["c1"], "b": ["c1", "c2"]}
    assert p.validar_seleccion(entradas, seleccion={"a": ["c1"]}) == {"a": ["c1"]}
    assert p.validar_seleccion({"a": entradas["a"]}, cuerpos=["c1"]) == {"a": ["c1"]}


@pytest.mark.parametrize("seleccion,cuerpos", [({}, None), ({"a": []}, None), ({"a": ["c1", "c2"]}, None),
                                                ({"a": ["c1"], "x": []}, None), ({"a": "c1"}, None),
                                                ({"a": ["c1"]}, ["c1"]), (None, ["c1"])])
def test_seleccion_invalida(seleccion, cuerpos):
    with pytest.raises(ValueError):
        p.validar_seleccion(p.puertos(_tarea())[0], cuerpos, seleccion)


def test_multiple_obligatorio_vacio():
    tarea = _tarea()
    tarea["inputs"]["b"]["required"] = True
    with pytest.raises(ValueError, match="obligatoria"):
        p.validar_seleccion(p.puertos(tarea)[0], seleccion={"a": ["c1"], "b": []})


@pytest.mark.parametrize("token", ["{fantasma}", "--file={a}", "{a", "a}"])
def test_marcador_invalido(token):
    with pytest.raises(ValueError):
        p.resolver_comando([token], {"a": "archivo"})


def test_salida_falta_opcional_y_caja(tmp_path):
    _, salidas = p.puertos(_tarea())
    carpeta = tmp_path / "salida"
    carpeta.mkdir()
    (carpeta / "Union.STL").write_bytes(b"x")
    with pytest.raises(ValueError, match="La tarea no devolvió «Unión»"):
        p.comprobar_salida(tmp_path, carpeta / "union.stl", salidas["union"], 100)
    assert p.comprobar_salida(tmp_path, carpeta / "solo_a.step", salidas["solo_a"], 100) is None


def test_salida_tamano_y_tipo(tmp_path):
    _, salidas = p.puertos(_tarea())
    ruta = tmp_path / "union.stl"
    ruta.write_bytes(b"12345")
    assert p.comprobar_salida(tmp_path, ruta, salidas["union"], 5) == 5
    with pytest.raises(ValueError, match="tamaño"):
        p.comprobar_salida(tmp_path, ruta, salidas["union"], 4)
    ruta.unlink()
    ruta.mkdir()
    with pytest.raises(ValueError, match="inseguro"):
        p.comprobar_salida(tmp_path, ruta, salidas["union"], 5)


def test_salida_enlaces(tmp_path):
    _, salidas = p.puertos(_tarea())
    externo = tmp_path / "externo"
    externo.write_bytes(b"x")
    ruta = tmp_path / "union.stl"
    try:
        ruta.symlink_to(externo)
    except OSError:
        pytest.skip("El sistema no permite enlaces simbólicos")
    with pytest.raises(ValueError, match="inseguro"):
        p.comprobar_salida(tmp_path, ruta, salidas["union"], 5)
    ruta.unlink()
    ruta.hardlink_to(externo)
    with pytest.raises(ValueError, match="inseguro"):
        p.comprobar_salida(tmp_path, ruta, salidas["union"], 5)


@pytest.mark.parametrize("nombre", ["con", "aux", "nul", "com1", "lpt9"])
def test_nombre_dispositivo(nombre):
    tarea = _tarea()
    tarea["inputs"][nombre] = tarea["inputs"].pop("a")
    with pytest.raises(ValueError, match="Nombre de puerto"):
        p.validar_puertos(tarea, PERMISOS, FORMATOS)


def test_carpeta_salida_ausente(tmp_path):
    _, salidas = p.puertos(_tarea())
    assert p.comprobar_salida(tmp_path, tmp_path / "salida/solo_a.step", salidas["solo_a"], 100) is None
    with pytest.raises(ValueError, match="La tarea no devolvió «Unión»"):
        p.comprobar_salida(tmp_path, tmp_path / "salida/union.stl", salidas["union"], 100)


def test_carpeta_salida_enlace(tmp_path):
    _, salidas = p.puertos(_tarea())
    fuera = tmp_path / "fuera"
    fuera.mkdir()
    (fuera / "union.stl").write_bytes(b"x")
    trabajo = tmp_path / "trabajo"
    trabajo.mkdir()
    try:
        (trabajo / "salida").symlink_to(fuera, target_is_directory=True)
    except OSError:
        pytest.skip("El sistema no permite enlaces simbólicos")
    with pytest.raises(ValueError, match="Carpeta de salida insegura"):
        p.comprobar_salida(trabajo, trabajo / "salida/union.stl", salidas["union"], 100)


def test_preparar_archivos_y_salidas(tmp_path):
    tarea = _tarea()
    tarea["command"] = ["{a}", "{b}", "{union}", "{solo_a}", "{escala}"]
    fuente = tmp_path / "original.step"
    fuente.write_bytes(b"pieza")
    trabajo = tmp_path / "trabajo"
    trabajo.mkdir()
    extensiones = {"step": "step", "stl": "stl"}
    argv, salidas = p.preparar_archivos(trabajo, tarea, extensiones, {"a": fuente}, {"escala": "2"})
    assert argv == [str(trabajo / "entrada/a.step"), str(salidas["union"]), str(salidas["solo_a"]), "2"]
    assert (trabajo / "entrada/a.step").read_bytes() == b"pieza"
    assert fuente.read_bytes() == b"pieza"
    salidas["union"].write_bytes(b"malla")
    (trabajo / "salida/ignorado.stl").write_bytes(b"otro")
    resultados = p.leer_salidas(trabajo, tarea, extensiones, {"step": 100, "stl": 100},
                                lambda ruta, formato: ruta.read_bytes())
    assert resultados == {"union": {"format": "stl", "label": "Unión", "bytes": 5, "resultado": b"malla"}}


def test_preparar_dos_copias_y_legacy(tmp_path):
    tarea = _tarea()
    tarea["command"] = ["{a}", "{b}", "{union}", "{solo_a}"]
    fuente = tmp_path / "original"
    fuente.write_bytes(b"cuerpo")
    trabajo = tmp_path / "trabajo"
    trabajo.mkdir()
    extensiones = {"step": "step", "stl": "stl"}
    argv, _ = p.preparar_archivos(trabajo, tarea, extensiones, {"a": fuente, "b": fuente}, {})
    assert argv[:2] == [str(trabajo / "entrada/a.step"), str(trabajo / "entrada/b.stl")]
    assert all((trabajo / ruta).read_bytes() == b"cuerpo" for ruta in ("entrada/a.step", "entrada/b.stl"))
    antigua = {"input": "stl", "output": "stl", "command": ["{entrada}", "{salida}", "{escala}"]}
    argv, salidas = p.preparar_archivos(trabajo, antigua, extensiones,
                                      {"entrada": lambda ruta: ruta.write_bytes(b"copia")}, {"escala": "2.0"})
    assert argv == [str(trabajo / "entrada.stl"), str(trabajo / "salida.stl"), "2.0"]
    assert salidas == {"salida": trabajo / "salida.stl"}
    assert (trabajo / "entrada.stl").read_bytes() == b"copia"


def test_preparar_rechaza_antes_de_copiar(tmp_path):
    tarea = _tarea()
    tarea["command"] = []
    with pytest.raises(ValueError, match="obligatoria"):
        p.preparar_archivos(tmp_path, tarea, {}, {"b": lambda ruta: pytest.fail("No debe copiar")}, {})
    assert not list(tmp_path.iterdir())


def test_leer_salidas_falla_si_falta_obligatoria(tmp_path):
    tarea = _tarea()
    tarea["outputs"]["solo_a"]["required"] = True
    carpeta = tmp_path / "salida"
    carpeta.mkdir()
    (carpeta / "union.stl").write_bytes(b"malla")
    with pytest.raises(ValueError, match="La tarea no devolvió «Copia»"):
        p.leer_salidas(tmp_path, tarea, {"step": "step", "stl": "stl"}, {"step": 100, "stl": 100},
                       lambda ruta, formato: ruta.read_bytes())
