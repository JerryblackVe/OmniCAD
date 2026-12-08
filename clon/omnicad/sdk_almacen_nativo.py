"""P-268: almacenamiento inerte; solo se usa desde el gestor local autorizado."""
import hashlib
import os
import shutil
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile

from . import sdk_paquetes_nativos as paquetes
from . import sdk_zip_nativo as zip_nativo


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


def guardar(ruta, carpeta, id_valido, ocupados, *, actualizar=None, preparar=None, **limites):
    """Copia, verifica y publica un ZIP sin ejecutar nada.

    La carpeta es privada del usuario; ocupados() consulta los IDs ajenos.
    preparar(copia, datos, sha256) corre con el cerrojo tomado, antes de publicar: si falla, no se publica nada.
    La usa `sdk_gestor_nativo`, que es la API de instalación.
    """
    ruta, carpeta = Path(ruta), Path(carpeta)
    if ruta.suffix.lower() != ".omplugin":
        raise ValueError("Elegí un paquete .omplugin")
    tope = limites.get("tope_archivo")
    tope = zip_nativo.TOPE_ARCHIVO if tope is None else tope
    if type(tope) is not int or tope <= 0:
        raise ValueError("Límite inválido")
    tope = min(tope, zip_nativo.TOPE_ARCHIVO)
    carpeta.mkdir(parents=True, exist_ok=True)
    temporal = None
    try:
        with _exclusion(carpeta):
            with ruta.open("rb") as origen, NamedTemporaryFile(dir=carpeta, delete=False) as destino:
                temporal = Path(destino.name)
                tamano = os.fstat(origen.fileno()).st_size
                if tamano > tope:
                    raise ValueError("Paquete demasiado grande")
                if shutil.disk_usage(carpeta).free < tamano:
                    raise ValueError("Espacio insuficiente para copiar el paquete")
                suma = hashlib.sha256()
                cantidad = 0
                while bloque := origen.read(paquetes.BLOQUE):
                    cantidad += len(bloque)
                    if cantidad > tope:
                        raise ValueError("Paquete demasiado grande")
                    suma.update(bloque)
                    destino.write(bloque)
                destino.flush()
                os.fsync(destino.fileno())
            datos = paquetes.inspeccionar(temporal, id_valido, **limites)
            nombre = datos["id"]
            final = carpeta / f"{nombre}.omplugin"
            if nombre in ocupados():
                raise ValueError("ID de plugin ocupado")
            if actualizar is None and final.exists():
                raise ValueError(f"El plugin {nombre} ya está instalado: usá Actualizar")
            if actualizar is not None and (actualizar != nombre or not final.is_file()):
                raise ValueError("Plugin distinto o ausente")
            if preparar is not None:
                preparar(temporal, datos, suma.hexdigest())
            if actualizar is None:
                try:  # No reemplaza si alguien publicó antes.
                    os.link(temporal, final)
                except FileExistsError:
                    raise ValueError(f"El plugin {nombre} ya está instalado: usá Actualizar") from None
            else:
                os.replace(temporal, final)
            resultado = {"id": nombre, "sha256": suma.hexdigest(), "version": datos["version"]}
            if "self_tests" in datos:
                pruebas = datos["self_tests"]
                resultado.update(self_tests=pruebas,
                                 diagnostic_state="pending_authorization" if pruebas else "not_declared")
            return resultado
    finally:
        if temporal is not None:
            temporal.unlink(missing_ok=True)
