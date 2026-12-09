"""P-278: directorio ZIP/ZIP64 acotado antes de cargar ZipFile."""
import os
import struct

TOPE_ARCHIVO = 8 * 1024**3
TOPE_CONTENIDO = 16 * 1024**3
TOPE_MIEMBROS = 32768
TOPE_MANIFIESTO = 8 * 1024**2
TOPE_DIRECTORIO = 32 * 1024**2
TOPE_REGISTRO = 32 * 1024**2


def directorio(origen, tamano, tope_miembros, tope_directorio):
    """Un disco, sin comentario; devuelve si usó ZIP64 y bytes del directorio."""
    if tamano < 22:
        raise ValueError("ZIP truncado")
    fin = tamano - 22
    origen.seek(fin)
    firma, disco, inicio_disco, n_disco, n, longitud, inicio, comentario = struct.unpack("<4s4H2IH", origen.read(22))
    if firma != b"PK\x05\x06" or disco or inicio_disco or n_disco != n or comentario:
        raise ValueError("Directorio ZIP no admitido")
    zip64 = False
    if fin >= 20:
        origen.seek(fin - 20)
        locator = origen.read(20)
        if locator[:4] == b"PK\x06\x07":
            _, disco64, offset, discos = struct.unpack("<4sIQI", locator)
            if disco64 or discos != 1 or offset != fin - 76 or offset < 0:
                raise ValueError("Directorio ZIP64 no admitido")
            origen.seek(offset)
            firma64, largo, _, _, d1, d2, n1, n2, largo64, inicio64 = struct.unpack("<4sQ2H2I4Q", origen.read(56))
            if (firma64 != b"PK\x06\x06" or largo != 44 or d1 or d2 or n1 != n2
                    or n not in (65535, n2) or longitud not in (0xffffffff, largo64)
                    or inicio not in (0xffffffff, inicio64)):
                raise ValueError("Directorio ZIP64 inválido")
            n, longitud, inicio, fin = n2, largo64, inicio64, offset
            zip64 = True
    if (not zip64 and (n == 65535 or longitud == 0xffffffff or inicio == 0xffffffff)
            or inicio + longitud != fin):
        raise ValueError("Directorio ZIP no admitido")
    if n > tope_miembros or longitud > tope_directorio:
        raise ValueError("Directorio ZIP demasiado grande")
    origen.seek(inicio)
    for _ in range(n):
        cabecera = origen.read(46)
        if len(cabecera) != 46 or cabecera[:4] != b"PK\x01\x02":
            raise ValueError("Directorio ZIP inválido")
        nombre, extra, comentario, disco = struct.unpack_from("<4H", cabecera, 28)
        if disco or origen.tell() + nombre + extra + comentario > fin:
            raise ValueError("Directorio ZIP inválido")
        origen.seek(nombre + extra + comentario, os.SEEK_CUR)
    if origen.tell() != fin:
        raise ValueError("Cantidad ZIP incorrecta")
    return zip64, longitud
