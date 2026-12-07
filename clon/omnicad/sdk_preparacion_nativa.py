"""P-268: identidad y extracción temporal de paquetes; no ejecuta código."""
import hashlib
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from . import sdk_paquetes_nativos as paquetes


@contextmanager
def _copia_validada(ruta, carpeta, id_valido, **limites):
    """Trabaja con una copia privada, no con la ruta mutable del proveedor."""
    tope = limites.get("tope_archivo", paquetes.TOPE_ARCHIVO)
    if type(tope) is not int or tope <= 0:
        raise ValueError("Límite inválido")
    with TemporaryDirectory(prefix="nativo-", dir=carpeta) as temporal:
        raiz = Path(temporal)
        copia = raiz / "paquete.omplugin"
        suma = hashlib.sha256()
        cantidad = 0
        with Path(ruta).open("rb") as origen, copia.open("xb") as destino:
            while bloque := origen.read(paquetes.BLOQUE):
                cantidad += len(bloque)
                if cantidad > tope:
                    raise ValueError("Paquete demasiado grande")
                suma.update(bloque)
                destino.write(bloque)
        datos = paquetes.inspeccionar(copia, id_valido, **limites)
        identidad = {"id": datos["id"], "version": datos["version"], "platform": datos["platform"],
                     "sha256": suma.hexdigest(), "permissions": sorted(datos["permissions"])}
        yield raiz, copia, datos, identidad


def identidad(ruta, carpeta, id_valido, **limites):
    """Datos para mostrar al usuario antes de pedir autorización local."""
    with _copia_validada(ruta, carpeta, id_valido, **limites) as (_, _, _, datos):
        return datos


def _comprobar_concesion(datos, concesion, permiso):
    # La concesión debe provenir del gestor local, nunca de argumentos del agente.
    if (not isinstance(concesion, dict) or concesion != datos
            or permiso not in datos["permissions"]):
        raise PermissionError("Falta autorización para este paquete")


@contextmanager
def preparar(ruta, carpeta, id_valido, concesion, permiso, **limites):
    """Extrae únicamente tras validar una concesión exacta.

    carpeta debe pertenecer al gestor local y no ser escribible por motores.
    No concede permisos, no ejecuta procesos y no constituye un sandbox.
    El consumidor debe terminar todo proceso antes de salir del contexto.
    """
    with _copia_validada(ruta, carpeta, id_valido, **limites) as (raiz, copia, datos, actual):
        _comprobar_concesion(actual, concesion, permiso)
        destino = raiz / "contenido"
        destino.mkdir()
        with ZipFile(copia) as paquete:
            for nombre, esperado in datos["files"].items():
                info = paquete.getinfo(nombre)
                archivo = destino.joinpath(*nombre.split("/"))
                archivo.parent.mkdir(parents=True, exist_ok=True)
                suma = hashlib.sha256()
                cantidad = 0
                with paquete.open(info) as origen, archivo.open("xb") as salida:
                    while bloque := origen.read(paquetes.BLOQUE):
                        cantidad += len(bloque)
                        if cantidad > info.file_size:
                            raise ValueError("Contenido demasiado grande")
                        suma.update(bloque)
                        salida.write(bloque)
                if cantidad != info.file_size or suma.hexdigest() != esperado:
                    raise ValueError("Integridad de archivo incorrecta")
        yield destino, datos
