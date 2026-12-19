"""«¿Quisiste decir…?» sin costo desmedido: el mismo tope de letras para la API, el grafo y la CLI."""
import difflib

TOPE_BUSCAR_PARECIDOS = 200      # letras: de más largo no se buscan parecidos (difflib: 60 MB tardaban 6 s y pedían 3 GB)


def cercanos(texto, opciones, n=3, cutoff=0.6):
    """Las `opciones` que más se parecen a `texto` (para «¿Quisiste decir…?»); nada si el texto es largo."""
    texto = str(texto)
    return difflib.get_close_matches(texto, opciones, n, cutoff) if len(texto) <= TOPE_BUSCAR_PARECIDOS else []
