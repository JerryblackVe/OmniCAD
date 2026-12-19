"""SDK 1.22 · Puntero, teclado y arrastre de la vista y del boceto para plugins, sin Qt.

Un plugin escucha `@plugin.evento("puntero")` o `("tecla")` con `funcion(doc, detalle)` y devuelve True para quedarse con
el evento (OmniCAD no hace entonces lo suyo). Si se queda con un «presionar», el gesto es suyo hasta soltar: solo él
recibe «arrastrar» y «soltar», y Esc le manda «cancelar». La ventana (ui/entrada_plugins.py) y la herramienta
`send_plugin_input` usan este mismo reparto.

SDK 1.42: el detalle lleva `"tarjeta"`: la tarjeta de plugin abierta (`sdk_tarjeta.Tarjeta`) o None."""
import logging

from . import sdk

TIPOS = ("mover", "presionar", "arrastrar", "soltar", "doble_clic", "rueda")     # «cancelar» lo manda OmniCAD
_LOG = logging.getLogger(__name__)


def _llamar(par, evento, doc, detalle, tarjeta=None):
    """True solo si el manejador devolvió True. Uno que falla se anota y no se queda con nada."""
    nombre, funcion = par
    try:
        with sdk.en_evento(nombre, evento):
            return funcion(doc, {**detalle, "tarjeta": tarjeta() if tarjeta else None}) is True
    except Exception:
        _LOG.exception("El plugin %s falló en el evento %s", nombre, evento)
        return False


class Entrada:
    """El reparto de los eventos y quién tiene el gesto en curso."""

    def __init__(self, tarjeta=None):
        self._tarjeta = tarjeta     # función sin argumentos: la tarjeta abierta (sdk_tarjeta.Tarjeta) o None
        self._gesto = None      # (plugin, función) que se quedó con el «presionar»
        self._ultimo = {}       # su último detalle: «cancelar» llega con la misma posición

    @property
    def duenio(self):
        """ID del plugin que tiene el gesto en curso, o None."""
        if self._gesto is not None and self._gesto not in sdk._MANEJADORES["puntero"]:
            self._gesto = None      # se recargó o se quitó
        return self._gesto[0] if self._gesto is not None else None

    def hay_oyentes(self):
        return bool(sdk._MANEJADORES["puntero"] or sdk._MANEJADORES["tecla"])

    def puntero(self, doc, detalle):
        """Reparte un evento de puntero; True si un plugin se lo queda."""
        tipo = detalle["tipo"]
        if self.duenio:
            self._ultimo = detalle
            gesto = self._gesto
            if tipo == "soltar":
                self._gesto = None
            _llamar(gesto, "puntero", doc, detalle, self._tarjeta)
            return True
        for par in list(sdk._MANEJADORES["puntero"]):
            # «arrastrar» y «soltar» de un gesto que ya es de OmniCAD solo se miran
            if _llamar(par, "puntero", doc, detalle, self._tarjeta) and tipo not in ("arrastrar", "soltar"):
                if tipo == "presionar":
                    self._gesto, self._ultimo = par, detalle
                return True
        return False

    def tecla(self, doc, detalle):
        """Reparte una tecla; True si un plugin se la queda. Con un gesto en curso, Esc lo cancela."""
        duenio = self.duenio
        if duenio and detalle["tecla"] == "Esc":
            return self.cancelar(doc)
        for par in list(sdk._MANEJADORES["tecla"]):
            if (not duenio or par[0] == duenio) and _llamar(par, "tecla", doc, detalle, self._tarjeta):
                return True
        return False

    def cancelar(self, doc):
        """Avisa «cancelar» a quien tenga el gesto y lo suelta; False si no había ninguno."""
        if not self.duenio:
            return False
        gesto, self._gesto = self._gesto, None
        _llamar(gesto, "puntero", doc, {**self._ultimo, "tipo": "cancelar"}, self._tarjeta)
        return True
