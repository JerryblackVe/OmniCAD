"""Exclusión entre procesos para almacenamiento y cola de motores."""
import os
import stat
from contextlib import contextmanager


def _comprobar_archivo(info):
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or getattr(info, "st_file_attributes", 0) & 0x400):
        raise ValueError("Cerrojo inseguro")


@contextmanager
def _exclusion(carpeta):
    """Exclusión entre procesos; el SO libera el cerrojo si uno cae."""
    ruta = carpeta / ".cerrojo"
    try:
        _comprobar_archivo(ruta.lstat())
    except FileNotFoundError:
        pass
    banderas = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(ruta, banderas, 0o600), "r+b") as archivo:
        info = os.fstat(archivo.fileno())
        actual = ruta.lstat()
        _comprobar_archivo(info)
        _comprobar_archivo(actual)
        if not os.path.samestat(info, actual):
            raise ValueError("Cerrojo inseguro")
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
