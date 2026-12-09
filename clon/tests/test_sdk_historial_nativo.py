"""P-279: disco real, cerrojos y copias, sin motor ni OCC."""
import json

import pytest

from omnicad import sdk_historial_nativo as h

TAREA = {"engine": "motor", "title": "Datos", "inputs": {"tabla": {"format": "csv", "label": "Tabla",
         "source": "file"}}, "outputs": {"informe": {"format": "json", "label": "Informe"},
         "extra": {"format": "csv", "label": "Extra", "required": False}}, "command": ["{tabla}", "{informe}"]}


@pytest.fixture
def trabajo(tmp_path):
    raiz = tmp_path / "trabajos" / "abcdef012345"
    (raiz / "entrada").mkdir(parents=True)
    (raiz / "salida").mkdir()
    (raiz / "entrada/tabla.csv").write_bytes(b"a\n5\n")
    (raiz / "salida/informe.json").write_bytes(b'{"media":5}')
    return raiz


def crear(trabajo):
    return h.Archivo(trabajo, "motor", "datos", TAREA, "a" * 64, {}, {"precision": 3})


def test_listo_recuperado(trabajo):
    a = crear(trabajo)
    try:
        a.copiar_salidas(trabajo)
        a.finalizar("listo", "", "fin")
    finally:
        a.cerrar()
    r = h.recuperar(a.carpeta)
    assert r["state"] == "listo" and r["engine_output"] == "fin"
    assert h.verificar(a.carpeta, r, 0)["tabla"].read_bytes() == b"a\n5\n"
    assert h.verificar(a.carpeta, r, 1)["informe"].read_bytes() == b'{"media":5}'
    assert set(r["outputs"]) == {"informe"}


def test_otro_proceso_y_caida(trabajo):
    a = crear(trabajo)
    try:
        assert h.recuperar(a.carpeta)["state"] == "corriendo"
        a.copiar_salidas(trabajo)
    finally:
        a.cerrar()
    r = h.recuperar(a.carpeta)
    assert r["state"] == "interrumpido" and r["message"] == h.INTERRUMPIDO
    assert not r["outputs"] and h.verificar(a.carpeta, r, 0)["tabla"].is_file()
    assert (a.carpeta / "salida/informe.json").is_file()


@pytest.mark.parametrize("caso", ["contenido", "ausente", "enlace"])
def test_resultado_danado(trabajo, caso):
    a = crear(trabajo)
    try:
        a.copiar_salidas(trabajo)
        a.finalizar("listo", "", "")
    finally:
        a.cerrar()
    ruta = a.carpeta / "salida/informe.json"
    if caso == "contenido":
        ruta.write_bytes(b'{"media":9}')
    else:
        ruta.unlink()
        if caso == "enlace":
            try:
                ruta.symlink_to(trabajo / "salida/informe.json")
            except OSError:
                pytest.skip("Sistema sin enlaces simbólicos")
    with pytest.raises((ValueError, OSError)):
        h.verificar(a.carpeta, h.recuperar(a.carpeta), 1)
    assert (a.carpeta / "registro.json").exists()


def test_ruta_manipulada(trabajo):
    a = crear(trabajo)
    a.cerrar()
    r = a.registro
    r["declaration"] = {**TAREA, "outputs": {"../fuera": {"format": "json", "label": "X"}}}
    (a.carpeta / "registro.json").write_text(json.dumps(r))
    with pytest.raises(ValueError):
        h.recuperar(a.carpeta)


def test_fallo_publicacion_conserva_copia(trabajo, monkeypatch):
    a = crear(trabajo)
    try:
        a.copiar_salidas(trabajo)
        def falla(*args):
            raise OSError("disco lleno")
        monkeypatch.setattr(h, "_guardar", falla)
        with pytest.raises(OSError):
            a.finalizar("listo", "", "")
        assert (a.carpeta / "salida/informe.json").is_file()
        assert a.registro["state"] == "corriendo"
    finally:
        a.cerrar()


def _hijo(trabajo, listo, espera, terminado):
    a = crear(trabajo)
    if terminado:
        a.copiar_salidas(trabajo)
        a.finalizar("listo", "", "fin")
    listo.set()
    espera.wait(30)
    a.cerrar()


@pytest.mark.parametrize("terminado", [False, True])
def test_caida_proceso_real(trabajo, terminado):
    import multiprocessing

    contexto = multiprocessing.get_context("spawn")
    listo, espera = contexto.Event(), contexto.Event()
    hijo = contexto.Process(target=_hijo, args=(trabajo, listo, espera, terminado))
    hijo.start()
    carpeta = h.raiz(trabajo.parent) / trabajo.name
    try:
        assert listo.wait(10)
        assert h.recuperar(carpeta)["state"] == ("listo" if terminado else "corriendo")
    finally:
        hijo.terminate()
        hijo.join(10)
    assert not hijo.is_alive()
    r = h.recuperar(carpeta)
    assert r["state"] == ("listo" if terminado else "interrumpido")
    assert h.verificar(carpeta, r, 0)["tabla"].read_bytes() == b"a\n5\n"
    if terminado:
        assert h.verificar(carpeta, r, 1)["informe"].read_bytes() == b'{"media":5}'


def test_caida_en_preparando(trabajo):
    """P-385: un proceso que cae antes de copiar las entradas deja «preparando»; se recupera como interrumpido."""
    a = crear(trabajo)
    a.cerrar()
    registro = {**a.registro, "state": "preparando", "inputs": {}, "inputs_complete": False}
    (a.carpeta / "registro.json").write_text(json.dumps(registro))
    r = h.recuperar(a.carpeta)
    assert r["state"] == "interrumpido" and r["message"] == h.INTERRUMPIDO
    assert "\n" not in r["message"] and not r["inputs"] and not r["outputs"]
    assert h.recuperar(a.carpeta)["state"] == "interrumpido"        # recuperar de nuevo no cambia nada


@pytest.mark.parametrize("corte", ["mitad", "vacio", "no_json"])
def test_registro_truncado(trabajo, corte):
    """P-385: un registro.json cortado, vacío o que no es JSON no se recupera."""
    a = crear(trabajo)
    a.cerrar()
    ruta = a.carpeta / "registro.json"
    crudo = ruta.read_bytes()
    ruta.write_bytes({"mitad": crudo[:len(crudo) // 2], "vacio": b"", "no_json": b"\xff\xfe basura"}[corte])
    with pytest.raises(ValueError):
        h.recuperar(a.carpeta)


def test_registro_gigante_no_se_recupera(trabajo):
    a = crear(trabajo)
    a.cerrar()
    (a.carpeta / "registro.json").write_bytes(b"{" + b" " * h.TOPE_REGISTRO + b"}")
    with pytest.raises((ValueError, OSError)):
        h.recuperar(a.carpeta)


@pytest.mark.parametrize("formato", ["step", "stl"])
def test_historial_con_entrada_step_o_stl(tmp_path, formato):
    """P-385: el historial copia los bytes de cualquier formato y los entrega intactos al recuperar."""
    tarea = {"engine": "motor", "title": "Malla", "inputs": {"pieza": {"format": formato, "label": "Pieza"}}, "outputs": {"informe": {"format": "json", "label": "Informe"}},
             "command": ["{pieza}", "{informe}"]}
    carga = b"ISO-10303-21;\nEND-ISO-10303-21;\n" if formato == "step" else b"solid x\nendsolid x\n"
    raiz = tmp_path / "trabajos" / "abcdef012345"
    (raiz / "entrada").mkdir(parents=True)
    (raiz / "salida").mkdir()
    (raiz / f"entrada/pieza.{formato}").write_bytes(carga)
    (raiz / "salida/informe.json").write_bytes(b"{}")
    a = h.Archivo(raiz, "motor", "malla", tarea, "a" * 64, {"escala": 2.5, "nombre": "x"}, {})
    try:
        a.copiar_salidas(raiz)
        a.finalizar("listo", "", "")
    finally:
        a.cerrar()
    r = h.recuperar(a.carpeta)
    assert r["state"] == "listo" and r["args"] == {"escala": 2.5, "nombre": "x"}
    assert h.verificar(a.carpeta, r, 0)["pieza"].read_bytes() == carga


def test_dispositivo_en_el_registro(trabajo):
    """P-292: `device` y `device_message` se guardan juntos y vuelven al recuperar."""
    gpu = {**TAREA, "gpu": "cuda", "command": ["{tabla}", "{informe}", "{device}"]}
    a = h.Archivo(trabajo, "motor", "datos", gpu, "a" * 64, {}, {})
    try:
        a.dispositivo("cpu", "Sin GPU: se usa la CPU")
        a.copiar_salidas(trabajo)
        a.finalizar("listo", "", "")
    finally:
        a.cerrar()
    r = h.recuperar(a.carpeta)
    assert (r["device"], r["device_message"]) == ("cpu", "Sin GPU: se usa la CPU")
    base = {k: v for k, v in r.items() if k not in ("device", "device_message")}
    for malo in ({"device": "tpu", "device_message": ""}, {"device": "cpu"}, {"device_message": "x"},
                 {"device": "cpu", "device_message": 5}):
        (a.carpeta / "registro.json").write_text(json.dumps({**base, **malo}))
        with pytest.raises(ValueError):
            h.recuperar(a.carpeta)
    # una tarea sin recurso GPU no puede traer dispositivo
    (a.carpeta / "registro.json").write_text(json.dumps({**base, "declaration": TAREA, "device": "cpu",
                                                         "device_message": ""}))
    with pytest.raises(ValueError):
        h.recuperar(a.carpeta)
