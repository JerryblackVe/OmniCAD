"""Tipo visual de los cuerpos, compartido por el navegador y las tarjetas."""
from weakref import WeakKeyDictionary

from ..nucleo.cierre_superficie import superficie_cerrada as _superficie_cerrada


ICONOS_CUERPO = {"solido": "cuerpo", "superficie": "cuerpo_superficie", "malla": "cuerpo_malla"}
_CIERRES = WeakKeyDictionary()


def icono_cuerpo(tipo):
    return ICONOS_CUERPO.get(tipo, "cuerpo")


def superficie_cerrada(forma):
    """Calcula una vez por forma viva; reemplazar la forma invalida el dato."""
    try:
        return _CIERRES[forma]
    except KeyError:
        pass
    except TypeError:
        return _superficie_cerrada(forma)
    cerrado = _superficie_cerrada(forma)
    try:
        _CIERRES[forma] = cerrado
    except TypeError:
        pass
    return cerrado


def detalle_cuerpo(cuerpo):
    if cuerpo.tipo == "superficie":
        return "Superficie cerrada" if superficie_cerrada(cuerpo.forma) else "Superficie abierta"
    if cuerpo.tipo == "malla":
        n = len(cuerpo.forma.caras)
        return f"Malla · {n} {'triángulo' if n == 1 else 'triángulos'}"
    return "Cuerpo sólido" if cuerpo.tipo == "solido" else "Cuerpo"
