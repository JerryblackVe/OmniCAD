"""Diario del solver de bocetos: grabar las llamadas reales del solver y reproducirlas (P-22b)."""
from pathlib import Path

from ..restricciones import diario
from .errores import error
from .registro import herramienta


def _ruta_jsonl(path):
    p = Path(path).expanduser()
    if p.suffix != ".jsonl":
        raise error("INVALID_ARGUMENTS", "El diario del solver es un archivo .jsonl.")
    return p


@herramienta("solver_journal_start", "boceto", "Empieza a grabar en un archivo .jsonl cada resolución del solver de "
             "bocetos (el boceto antes de resolver, las cotas, las opciones y el resultado). No graba los arrastres del "
             "ratón. Se detiene solo a las 5000 llamadas. Sirve de corpus para comparar el solver con el de Rust.")
def solver_journal_start(sesion, path: str, append: bool = False, overwrite: bool = False):
    """
    path: archivo .jsonl donde grabar (se crea la carpeta si falta).
    append: true agrega al final de un diario existente.
    overwrite: true permite vaciar un archivo que ya existe (sin append); por defecto un archivo existente da FILE_EXISTS.
    """
    if _ruta_jsonl(path).exists() and not (append or overwrite):
        raise error("FILE_EXISTS", f"Ya existe {path}: pasá append=true para seguir o overwrite=true para vaciarlo.")
    try:
        ruta = diario.iniciar(_ruta_jsonl(path), sobrescribir=not append)
    except OSError as e:
        raise error("FILE_ERROR", f"No se puede escribir el diario: {e}") from e
    return {"path": str(ruta), "recording": True}


@herramienta("solver_journal_stop", "boceto", "Deja de grabar el diario del solver y dice cuántas llamadas quedaron.")
def solver_journal_stop(sesion):
    estado = diario.estado()
    return {"path": estado["ruta"], "calls": diario.detener(),
            "error": estado["error"]}


@herramienta("solver_journal_replay", "boceto", "Vuelve a resolver cada llamada de un diario del solver y la compara "
             "con lo grabado (estado, grados de libertad y residuo). Devuelve cuántas coinciden, las diferencias y los "
             "tiempos. No cambia el documento abierto.")
def solver_journal_replay(sesion, path: str, tolerance: float = diario.TOLERANCIA_REPRODUCIR):
    """
    path: archivo .jsonl grabado con solver_journal_start.
    tolerance: residuo máximo en mm que se acepta al reproducir (por defecto 1e-6).
    """
    ruta = _ruta_jsonl(path)
    if not ruta.is_file():
        raise error("FILE_NOT_FOUND", f"No existe el diario: {ruta}")
    try:
        r = diario.reproducir(ruta, tolerance)
    except (ValueError, KeyError, TypeError) as e:
        raise error("FILE_ERROR", f"El diario no se puede leer ({type(e).__name__}: {e}).") from e
    return {"calls": r["llamadas"], "matching": r["coinciden"], "differences": r["diferencias"],
            "recorded_ms": r["ms_grabado"], "replay_ms": r["ms_ahora"]}
