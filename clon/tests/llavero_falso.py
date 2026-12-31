"""Secret Service de mentira para test_asistente_llavero: corre con el python3 del sistema (python3-dbus) en un bus
privado; no es un test ni toca el llavero de nadie."""
import dbus
import dbus.mainloop.glib
import dbus.service
from gi.repository import GLib
dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
bus = dbus.SessionBus()
ITEMS = {}
class Item(dbus.service.Object):
    def __init__(s, path, attrs, secret):
        super().__init__(bus, path); s.path, s.attrs, s.secret = path, attrs, secret
    @dbus.service.method("org.freedesktop.Secret.Item", "o", "(oayays)")
    def GetSecret(s, session):
        return (session, dbus.ByteArray(b""), dbus.ByteArray(s.secret), "text/plain")
    @dbus.service.method("org.freedesktop.Secret.Item", "", "o")
    def Delete(s):
        ITEMS.pop(s.path); s.remove_from_connection(); return dbus.ObjectPath("/")
class Coll(dbus.service.Object):
    n = 0
    @dbus.service.method("org.freedesktop.Secret.Collection", "a{sv}(oayays)b", "oo", byte_arrays=True)
    def CreateItem(s, props, secret, replace):
        attrs = dict(props["org.freedesktop.Secret.Item.Attributes"])
        for p, it in list(ITEMS.items()):
            if it.attrs == attrs and replace:
                it.secret = bytes(secret[2]); return dbus.ObjectPath(p), dbus.ObjectPath("/")
        Coll.n += 1; p = f"/org/freedesktop/secrets/collection/login/{Coll.n}"
        ITEMS[p] = Item(p, attrs, bytes(secret[2])); return dbus.ObjectPath(p), dbus.ObjectPath("/")
class Serv(dbus.service.Object):
    @dbus.service.method("org.freedesktop.Secret.Service", "sv", "vo")
    def OpenSession(s, alg, inp):
        assert alg == "plain"; return dbus.String("", variant_level=1), dbus.ObjectPath("/org/freedesktop/secrets/session/1")
    @dbus.service.method("org.freedesktop.Secret.Service", "s", "o")
    def ReadAlias(s, name): return dbus.ObjectPath("/org/freedesktop/secrets/collection/login")
    @dbus.service.method("org.freedesktop.Secret.Service", "a{ss}", "aoao")
    def SearchItems(s, attrs):
        found = [p for p, it in ITEMS.items() if all(it.attrs.get(k) == v for k, v in attrs.items())]
        return dbus.Array(found, signature="o"), dbus.Array([], signature="o")
name = dbus.service.BusName("org.freedesktop.secrets", bus)
Serv(bus, "/org/freedesktop/secrets"); Coll(bus, "/org/freedesktop/secrets/collection/login")
print("listo", flush=True)
GLib.MainLoop().run()
