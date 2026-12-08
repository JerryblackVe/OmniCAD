"""Exclusión entre procesos para almacenamiento y cola de motores."""
import os
from contextlib import contextmanager


@contextmanager
def _exclusion(carpeta):
    """Exclusión entre procesos; el SO libera el cerrojo si uno cae."""
    with (carpeta / ".cerrojo").open("a+b") as archivo:
        if os.name == "nt":
            import msvcrt

            archivo.seek(0)
            msvcrt.locking(archivo.fileno(), msvcrt.LK_NBLCK, 1)
            try:
                yield
            finally:
                archivo.seek(0)
                msvcrt.locking(archivo.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(archivo, fcntl.LOCK_EX | fcntl.LOCK_NB)
            try:
                yield
            finally:
                fcntl.flock(archivo, fcntl.LOCK_UN)
