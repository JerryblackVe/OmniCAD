"""La clave de API en el llavero del sistema (B-2535 / P-677). Es el ÚNICO lugar donde OmniCAD la guarda.

- Windows: Administrador de credenciales (CredWriteW / CredReadW / CredDeleteW, con ctypes).
- macOS: llavero de inicio de sesión (Security.framework, con ctypes).
- Linux: Secret Service (GNOME Keyring, KWallet…) por D-Bus, con el QtDBus que ya trae PySide6.

Sin llavero (o bloqueado) no se guarda en ningún otro lado: queda en memoria hasta cerrar la app y `guardar` devuelve
False para avisarlo. Acá no se escribe en archivos, no se arman líneas de comandos, no se registra nada y ningún
mensaje de error lleva la clave. `OMNICAD_LLAVERO=0` apaga el llavero del sistema (las pruebas no tocan el de nadie).
"""
import ctypes
import os
import sys

CUENTAS = ("anthropic", "openai", "openrouter")
_PREFIJO = "OmniCAD/asistente/"
_sesion = {}      # las que no se pudieron guardar: viven lo que viva la app
_leidas = {}      # cuenta → lo que dio el llavero (también None): la pantalla pregunta seguido


def limpia(clave):
    """La clave sin espacios ni saltos alrededor; None si no puede ser una clave (vacía, con espacios adentro, con
    caracteres que no van en un encabezado o fuera de medida)."""
    clave = (clave or "").strip()
    ok = 8 <= len(clave) <= 512 and all("!" <= c <= "~" for c in clave)
    return clave if ok else None


def leer(cuenta):
    """La clave guardada en la app (no la de la variable de entorno), o None."""
    if cuenta in _sesion:
        return _sesion[cuenta]
    if cuenta not in _leidas:
        sistema = _sistema()
        try:
            _leidas[cuenta] = sistema.leer(cuenta) if sistema else None
        except Exception:  # noqa: BLE001 — un llavero roto o ausente no rompe la app
            _leidas[cuenta] = None
    return _leidas[cuenta]


def origen(cuenta):
    """«sesion», «llavero» o None: dónde está la clave guardada en la app."""
    if cuenta in _sesion:
        return "sesion"
    return "llavero" if leer(cuenta) else None


def guardar(cuenta, clave):
    """Guarda la clave. True si quedó en el llavero del sistema; False si solo en memoria hasta cerrar la app.
    ValueError si no parece una clave (el mensaje no la repite)."""
    buena = limpia(clave)
    if cuenta not in CUENTAS or buena is None:
        raise ValueError("Eso no parece una clave: pegala entera, sin espacios.")
    sistema = _sistema()
    try:
        if sistema is None:
            raise OSError
        sistema.guardar(cuenta, buena)
        if sistema.leer(cuenta) != buena:
            raise OSError
    except Exception:  # noqa: BLE001
        _sesion[cuenta] = buena
        return False
    _sesion.pop(cuenta, None)
    _leidas[cuenta] = buena
    return True


def borrar(cuenta):
    """La saca de la memoria y del llavero. False si el llavero la sigue teniendo."""
    _sesion.pop(cuenta, None)
    _leidas.pop(cuenta, None)
    sistema = _sistema()
    if sistema is None:
        return True
    try:
        sistema.borrar(cuenta)
        return sistema.leer(cuenta) is None
    except Exception:  # noqa: BLE001
        return False


def olvidar():
    """Vuelve a preguntarle al llavero la próxima vez («Buscar de nuevo»). Las de solo memoria se conservan."""
    _leidas.clear()


def _sistema():
    if os.environ.get("OMNICAD_LLAVERO") == "0":
        return None
    if os.name == "nt":
        return _Windows
    return _Mac if sys.platform == "darwin" else _SecretService


class _Windows:
    """Credenciales genéricas de esta PC (no viajan con el perfil a otras). El valor va en UTF-16, como lo guarda
    el propio Windows."""
    GENERICA, DE_ESTA_PC, NO_ESTA = 1, 2, 1168

    @staticmethod
    def _api():
        from ctypes import wintypes as w

        class Credencial(ctypes.Structure):
            _fields_ = [("Flags", w.DWORD), ("Type", w.DWORD), ("TargetName", w.LPWSTR), ("Comment", w.LPWSTR),
                        ("LastWritten", w.FILETIME), ("CredentialBlobSize", w.DWORD),
                        ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)), ("Persist", w.DWORD),
                        ("AttributeCount", w.DWORD), ("Attributes", ctypes.c_void_p), ("TargetAlias", w.LPWSTR),
                        ("UserName", w.LPWSTR)]

        dll = ctypes.WinDLL("advapi32", use_last_error=True)
        dll.CredWriteW.argtypes = [ctypes.POINTER(Credencial), w.DWORD]
        dll.CredReadW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, ctypes.POINTER(ctypes.POINTER(Credencial))]
        dll.CredDeleteW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD]
        dll.CredFree.argtypes = [ctypes.c_void_p]
        dll.CredFree.restype = None
        for funcion in (dll.CredWriteW, dll.CredReadW, dll.CredDeleteW):
            funcion.restype = w.BOOL
        return dll, Credencial

    @classmethod
    def guardar(cls, cuenta, clave):
        dll, Credencial = cls._api()
        datos = clave.encode("utf-16-le")
        blob = (ctypes.c_ubyte * len(datos)).from_buffer_copy(datos)
        c = Credencial(Type=cls.GENERICA, TargetName=_PREFIJO + cuenta, CredentialBlobSize=len(datos),
                       CredentialBlob=ctypes.cast(blob, ctypes.POINTER(ctypes.c_ubyte)), Persist=cls.DE_ESTA_PC,
                       UserName="OmniCAD")
        if not dll.CredWriteW(ctypes.byref(c), 0):
            raise ctypes.WinError(ctypes.get_last_error())

    @classmethod
    def leer(cls, cuenta):
        dll, Credencial = cls._api()
        puntero = ctypes.POINTER(Credencial)()
        if not dll.CredReadW(_PREFIJO + cuenta, cls.GENERICA, 0, ctypes.byref(puntero)):
            if ctypes.get_last_error() == cls.NO_ESTA:
                return None
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            c = puntero.contents
            return ctypes.string_at(c.CredentialBlob, c.CredentialBlobSize).decode("utf-16-le")
        finally:
            dll.CredFree(puntero)

    @classmethod
    def borrar(cls, cuenta):
        dll, _ = cls._api()
        if not dll.CredDeleteW(_PREFIJO + cuenta, cls.GENERICA, 0) and ctypes.get_last_error() != cls.NO_ESTA:
            raise ctypes.WinError(ctypes.get_last_error())


class _Mac:
    """Llavero de inicio de sesión. La orden `security` no sirve: pondría la clave en los argumentos."""
    NO_ESTA = -25300
    SERVICIO = b"OmniCAD Asistente"

    @staticmethod
    def _api():
        sec = ctypes.CDLL("/System/Library/Frameworks/Security.framework/Security")
        nucleo = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        p, u, s = ctypes.c_void_p, ctypes.c_uint32, ctypes.c_char_p
        pp, pu = ctypes.POINTER(p), ctypes.POINTER(u)
        sec.SecKeychainAddGenericPassword.argtypes = [p, u, s, u, s, u, s, pp]
        sec.SecKeychainFindGenericPassword.argtypes = [p, u, s, u, s, pu, pp, pp]
        sec.SecKeychainItemFreeContent.argtypes = [p, p]
        sec.SecKeychainItemDelete.argtypes = [p]
        nucleo.CFRelease.argtypes = [p]
        nucleo.CFRelease.restype = None
        return sec, nucleo

    @classmethod
    def _buscar(cls, cuenta):
        """(clave, ítem) o (None, None). El ítem se suelta con CFRelease."""
        sec, _ = cls._api()
        c = cuenta.encode()
        largo, datos, item = ctypes.c_uint32(), ctypes.c_void_p(), ctypes.c_void_p()
        estado = sec.SecKeychainFindGenericPassword(None, len(cls.SERVICIO), cls.SERVICIO, len(c), c,
                                                    ctypes.byref(largo), ctypes.byref(datos), ctypes.byref(item))
        if estado == cls.NO_ESTA:
            return None, None
        if estado:
            raise OSError(f"llavero: estado {estado}")
        try:
            return ctypes.string_at(datos, largo.value).decode("utf-8"), item
        finally:
            sec.SecKeychainItemFreeContent(None, datos)

    @classmethod
    def leer(cls, cuenta):
        clave, item = cls._buscar(cuenta)
        if item is not None:
            cls._api()[1].CFRelease(item)
        return clave

    @classmethod
    def borrar(cls, cuenta):
        _clave, item = cls._buscar(cuenta)
        if item is None:
            return
        sec, nucleo = cls._api()
        try:
            if estado := sec.SecKeychainItemDelete(item):
                raise OSError(f"llavero: estado {estado}")
        finally:
            nucleo.CFRelease(item)

    @classmethod
    def guardar(cls, cuenta, clave):
        cls.borrar(cuenta)
        sec, _ = cls._api()
        c, v = cuenta.encode(), clave.encode()
        if estado := sec.SecKeychainAddGenericPassword(None, len(cls.SERVICIO), cls.SERVICIO, len(c), c, len(v), v,
                                                       None):
            raise OSError(f"llavero: estado {estado}")


class _SecretService:
    """org.freedesktop.Secret por el bus de la sesión (GNOME Keyring, KWallet ≥ 5.97, KeePassXC…).

    La sesión es «plain»: la clave cruza el bus propio del usuario sin cifrar (la norma lo permite).
    shortcut: un llavero bloqueado que pide contraseña no se desbloquea desde acá (haría falta esperar el diálogo del
    sistema): se avisa y la clave queda solo en memoria.
    """
    DESTINO, RAIZ = "org.freedesktop.secrets", "/org/freedesktop/secrets"
    ESPERA_MS = 3000

    @classmethod
    def _llamar(cls, ruta, interfaz, metodo, *args):
        from PySide6.QtDBus import QDBus, QDBusConnection, QDBusMessage
        mensaje = QDBusMessage.createMethodCall(cls.DESTINO, ruta, f"org.freedesktop.Secret.{interfaz}", metodo)
        mensaje.setArguments(list(args))
        r = QDBusConnection.sessionBus().call(mensaje, QDBus.CallMode.Block, cls.ESPERA_MS)
        if r.type() != QDBusMessage.MessageType.ReplyMessage:
            raise OSError(f"llavero: {r.errorName()}")          # solo el nombre del error: nunca el mensaje entero
        return r.arguments()

    @staticmethod
    def _mapa(datos):
        from PySide6.QtCore import QMetaType
        from PySide6.QtDBus import QDBusArgument
        a = QDBusArgument()
        texto = QMetaType(QMetaType.Type.QString)
        a.beginMap(texto, texto)
        for k, v in datos.items():
            a.beginMapEntry()
            a.appendVariant(k)
            a.appendVariant(v)
            a.endMapEntry()
        a.endMap()
        return a

    @staticmethod
    def _lista(valor):
        """Un arreglo de la respuesta (llega como lista o como QDBusArgument según la versión). `beginArray` sin
        argumentos es la de lectura y también entra en una estructura (PySide no expone la de lectura de esas)."""
        if isinstance(valor, (list, tuple)):
            return list(valor)
        salida = []
        valor.beginArray()
        while not valor.atEnd():
            salida.append(valor.asVariant())
        valor.endArray()
        return salida

    @staticmethod
    def _atributos(cuenta):
        return {"application": "OmniCAD", "cuenta": cuenta}

    @classmethod
    def _sesion(cls):
        from PySide6.QtDBus import QDBusVariant
        return cls._llamar(cls.RAIZ, "Service", "OpenSession", "plain", QDBusVariant(""))[1]

    @classmethod
    def _items(cls, cuenta):
        """Las rutas de los ítems desbloqueados de la cuenta; OSError si el que hay está bloqueado."""
        libres, trabados = cls._llamar(cls.RAIZ, "Service", "SearchItems", cls._mapa(cls._atributos(cuenta)))
        libres = [o.path() for o in cls._lista(libres)]
        if not libres and cls._lista(trabados):
            raise OSError("llavero bloqueado")
        return libres

    @classmethod
    def leer(cls, cuenta):
        items = cls._items(cuenta)
        if not items:
            return None
        partes = cls._lista(cls._llamar(items[0], "Item", "GetSecret", cls._sesion())[0])
        return bytes(partes[2].data()).decode("utf-8")

    @classmethod
    def borrar(cls, cuenta):
        for ruta in cls._items(cuenta):
            cls._llamar(ruta, "Item", "Delete")

    @classmethod
    def guardar(cls, cuenta, clave):
        from PySide6.QtCore import QByteArray, QMetaType
        from PySide6.QtDBus import QDBusArgument, QDBusVariant
        coleccion = cls._llamar(cls.RAIZ, "Service", "ReadAlias", "default")[0].path()
        if coleccion == "/":
            raise OSError("no hay un llavero por defecto")
        datos = QDBusArgument()
        datos.beginMap(QMetaType(QMetaType.Type.QString), QMetaType.fromName(b"QDBusVariant"))
        for k, v in (("org.freedesktop.Secret.Item.Label", f"OmniCAD: clave de {cuenta}"),
                     ("org.freedesktop.Secret.Item.Attributes", cls._mapa(cls._atributos(cuenta)))):
            datos.beginMapEntry()
            datos.appendVariant(k)
            datos.appendVariant(QDBusVariant(v))
            datos.endMapEntry()
        datos.endMap()
        secreto = QDBusArgument()
        secreto.beginStructure()
        for v in (cls._sesion(), QByteArray(), QByteArray(clave.encode()), "text/plain; charset=utf8"):
            secreto.appendVariant(v)
        secreto.endStructure()
        _item, aviso = cls._llamar(coleccion, "Collection", "CreateItem", datos, secreto, True)
        if aviso.path() != "/":
            raise OSError("llavero bloqueado")
