"""P-280: verificación del historial y preparación de puertos sin Qt ni ejecutor."""
import hashlib
import json
from threading import Event

import pytest

from omnicad import sdk_historial_nativo as historial
from omnicad import sdk_paquetes_nativos as paquetes
from omnicad import sdk_puertos_nativos as puertos

A = "abcdef012345"
D = "abcdef012346"
B = "abcdef012347"
C = "abcdef012348"


def _productor(trabajos, job, contenido, formato="json"):
    carpeta = trabajos / job
    (carpeta / "salida").mkdir(parents=True)
    tarea = {"engine": "motor", "title": "Producir", "inputs": {},
             "outputs": {"informe": {"format": formato, "label": "Informe"}}, "command": ["{informe}"]}
    (carpeta / f"salida/informe.{formato}").write_bytes(contenido)
    archivo = historial.Archivo(carpeta, "motor", "producir", tarea, "a" * 64, {}, {})
    try:
        archivo.copiar_salidas(carpeta)
        archivo.finalizar("listo", "", "")
    finally:
        archivo.cerrar()
    return archivo.carpeta


def test_dos_origenes_distintos_y_entrada_manual(tmp_path):
    trabajos = tmp_path / "trabajos"
    a = _productor(trabajos, A, b'{"valor": 5}\n')
    d = _productor(trabajos, D, b"valor\n7\n", "csv")
    manual = tmp_path / "manual.json"
    manual.write_bytes(b'{"valor": 2}')
    referencias = {"uno": {"job": A, "output": "informe"}, "dos": {"job": D, "output": "informe"}}
    tarea = {"engine": "motor", "title": "Analizar", "inputs": {
        "uno": {"format": "json", "label": "Uno", "source": "file"},
        "dos": {"format": "csv", "label": "Dos", "source": "file"},
        "manual": {"format": "json", "label": "Manual", "source": "file"}},
        "outputs": {"informe": {"format": "json", "label": "Informe"}},
        "command": ["{uno}", "{dos}", "{manual}", "{informe}"]}
    declarados, _ = puertos.puertos(tarea)
    elegidos = puertos.validar_seleccion(declarados, seleccion={**referencias, "manual": {"file": str(manual)}})

    def fuente(nombre):
        return lambda ruta: historial.copiar_salida(a.parent, elegidos[nombre], ruta, declarados[nombre]["format"])

    carpeta = trabajos / B
    carpeta.mkdir()
    argv, salidas = puertos.preparar_archivos(carpeta, tarea, paquetes.EXTENSIONES,
                                             {"uno": fuente("uno"), "dos": fuente("dos"), "manual": manual}, {})
    assert argv[:3] == [str(carpeta / "entrada" / nombre) for nombre in ("uno.json", "dos.csv", "manual.json")]
    assert (carpeta / "entrada/uno.json").read_bytes() == b'{"valor": 5}\n'
    assert (carpeta / "entrada/dos.csv").read_bytes() == b"valor\n7\n"
    assert (carpeta / "entrada/manual.json").read_bytes() == manual.read_bytes()
    salidas["informe"].write_bytes(b'{"valor":14}')
    archivo = historial.Archivo(carpeta, "otro", "analizar", tarea, "b" * 64, {}, {}, origenes=referencias)
    try:
        archivo.copiar_salidas(carpeta)
        archivo.finalizar("listo", "", "")
    finally:
        archivo.cerrar()
    r = historial.recuperar(archivo.carpeta)
    assert r["links"] == referencias
    assert r["inputs"]["uno"] == [len(b'{"valor": 5}\n'), hashlib.sha256(b'{"valor": 5}\n').hexdigest()]
    assert r["inputs"]["dos"] == historial.recuperar(d)["outputs"]["informe"]
    destino = trabajos / C / "entrada/valor.json"
    historial.copiar_salida(a.parent, {"job": B, "output": "informe"}, destino, "json")
    assert json.loads(destino.read_bytes()) == {"valor": 14}
    assert (a / "salida/informe.json").read_bytes() == b'{"valor": 5}\n'
    (a / "salida/informe.json").unlink()
    historial.copiar_entrada_guardada(archivo.carpeta, r, "uno", tmp_path / "repetida.json")
    assert (tmp_path / "repetida.json").read_bytes() == b'{"valor": 5}\n'
    historial.verificar(archivo.carpeta, r, 0)
    # Cambio del mismo tamaño DESPUÉS de la verificación previa de repetir().
    (archivo.carpeta / "entrada/uno.json").write_bytes(b'{"valor": 9}\n')
    with pytest.raises(ValueError, match="No se recuperó"):
        historial.copiar_entrada_guardada(archivo.carpeta, r, "uno", tmp_path / "alterada.json")


@pytest.mark.parametrize("formato", ["step", "stl", "3mf", "brep", "gcode", "vtk", "vtu"])
def test_formatos_copia_sin_conversion(tmp_path, formato):
    # Bytes sintéticos: este test verifica formato e inventario, no el lector geométrico.
    trabajos = tmp_path / "trabajos"
    a = _productor(trabajos, A, b"bytes de prueba", formato)
    ref = {"job": A, "output": "informe"}
    destino = tmp_path / "copia"
    historial.copiar_salida(a.parent, ref, destino, formato)
    assert destino.read_bytes() == b"bytes de prueba"
    with pytest.raises(ValueError, match="formatos"):
        historial.copiar_salida(a.parent, ref, tmp_path / "invalida", "json")


def test_activo_cancelacion_y_cambio_durante_copia(tmp_path, monkeypatch):
    a = _productor(tmp_path / "trabajos", A, b'{"valor":5}')
    ref = {"job": A, "output": "informe"}
    r = historial.recuperar(a)
    historial._guardar(a, {**r, "state": "corriendo"})
    with historial.almacen._exclusion(a), pytest.raises(ValueError, match="no está listo"):
        historial.copiar_salida(a.parent, ref, tmp_path / "activo", "json")
    historial._guardar(a, r)
    cancelar = Event()
    cancelar.set()
    with pytest.raises(InterruptedError):
        historial.copiar_salida(a.parent, ref, tmp_path / "cancelado", "json", cancelar)
    assert not (tmp_path / "cancelado").exists()
    original = historial._copiar

    def cambiar(origen, destino, cantidad, cancelacion=None):
        origen.write_bytes(b'{"valor":9}')
        return original(origen, destino, cantidad, cancelacion)

    monkeypatch.setattr(historial, "_copiar", cambiar)
    with pytest.raises(ValueError, match="No se pudo copiar"):
        historial.copiar_salida(a.parent, ref, tmp_path / "cambio", "json")
