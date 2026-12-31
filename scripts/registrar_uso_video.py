# -*- coding: utf-8 -*-
"""Anota clics, arrastres, rueda y teclas mientras se graba OmniCAD con OBS (P-628), para poner en el montaje
los anillos y flechas solos. Solo Windows; sin instalar nada (Python 3.12 y ctypes). Todo local, sin red.

Uso (desde la raíz del repo, con OBS ya grabando):
    clon\\.venv\\Scripts\\python.exe scripts\\registrar_uso_video.py [--salida archivo.jsonl] [--monitor N]
Se corta con Ctrl+C en esa consola. No se instala ni arranca solo.

PRIVACIDAD: cada evento se anota SOLO si en ese momento la ventana del frente es de OmniCAD (proceso OmniCAD.exe,
o python que corre OmniCAD.py; el título no cuenta) y, en el mouse, si además se apretó sobre una ventana de ese
mismo proceso. Con otra ventana al frente no se guarda ni la tecla ni la posición. Lo que se teclee DENTRO de
OmniCAD (campos, diálogos de archivo, claves en Preferencias) sí queda: no teclear claves mientras graba. Un evento
que le llega al script con más de 0,5 s de atraso se descarta (ya no se sabe en qué ventana cayó).
Si OmniCAD corre como administrador, hay que correr el script igual (Windows no le pasa sus eventos a uno común).

SINCRONÍA: al arrancar suena un pitido (lo toma el audio de escritorio de OBS) y ese es t=0; Ctrl+Shift+F9 con
OmniCAD al frente suena de nuevo y anota una «marca». La primera línea trae la hora exacta del t=0.

FORMATO (JSONL, UTF-8, una línea por evento; ordenar por `t`: un arrastre se escribe al soltar):
    {"t": 0, "orden": "inicio", "x": null, "y": null, "texto": "", "hora": ISO-8601 con zona, "monitor": N,
     "pantalla": [izq, arriba, ancho, alto], "monitores": [{"rect": [...], "principal": bool, "ppp": 96}]}
    t       segundos desde el pitido
    orden   clic | clic_derecho | clic_medio | doble_clic (va además del primer clic) | arrastre | rueda |
            tecla | comando | marca
    x, y    píxeles FÍSICOS (no los escalados por Windows) desde la esquina del monitor grabado (--monitor, por
            defecto el principal); fuera de [0, ancho) o [0, alto) es otro monitor. null en tecla, comando y marca.
            Si OBS graba a otra resolución, escalar con `pantalla`.
    texto   tecla («e», «enter», «ctrl+z»), modificadores de un clic («shift») o el nombre del comando
    extras  arrastre: x2, y2, dur (segundos), boton (izquierdo|derecho|medio); rueda: n (+1 arriba, -1 abajo)
Las líneas «comando» salen del registro de uso de la app (lo que da get_usage_log): solo aparecen si está
prendido en Preferencias › Registro de uso.
"""
import argparse
import json
import os
import queue
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "clon"))

# ---------------------------------------------------------------- lógica pura (se prueba en Linux)

ATRASO_MAXIMO = 0.5      # s; Windows deja de esperar a un gancho a los ~1 s
_ORDEN_CLIC = {"izquierdo": "clic", "derecho": "clic_derecho", "medio": "clic_medio"}


def es_omnicad(exe, argv):
    """¿El proceso es la app? `exe`: ruta del ejecutable; `argv`: su línea de comando ya partida."""
    nombre = exe.replace("\\", "/").rsplit("/", 1)[-1].lower()
    if nombre == "omnicad.exe":
        return True
    if nombre not in ("python.exe", "pythonw.exe"):
        return False
    resto = iter(argv[1:])
    for a in resto:
        if a in ("-m", "-c"):
            return False
        if a in ("-X", "-W"):
            next(resto, None)
        elif not a.startswith("-"):              # el primer argumento suelto es el script que corre
            return a.replace("\\", "/").rsplit("/", 1)[-1].lower() == "omnicad.py"
    return False


def linea(t, orden, x=None, y=None, texto="", **extra):
    return {"t": round(t, 3), "orden": orden, "x": x, "y": y, "texto": texto, **extra}


class Agrupador:
    """Eventos crudos (de a uno, con `al_frente` medido en ese instante) → líneas del JSONL."""

    def __init__(self, t0, origen=(0, 0), umbral=(4, 4), doble_s=0.5, doble_px=(4, 4)):
        self.t0, self.origen, self.umbral, self.doble_s, self.doble_px = t0, origen, umbral, doble_s, doble_px
        self.abajo = {}                          # botón → (t, x, y, mods) de una pulsación aceptada
        self.ultimo = None                       # (botón, t, x, y) del último clic, para el doble clic

    def evento(self, tipo, t, al_frente, x=0, y=0, boton="", texto="", n=0):
        """tipo: abajo | arriba | rueda | tecla | comando | marca. Devuelve la línea o None."""
        x, y, t = x - self.origen[0], y - self.origen[1], t - self.t0
        if tipo == "arriba":
            previo = self.abajo.pop(boton, None)
            if previo is None or not al_frente:
                return None
            return self._soltar(boton, t, x, y, *previo)
        if tipo == "abajo":
            self.abajo.pop(boton, None)
            if al_frente:
                self.abajo[boton] = (t, x, y, texto)
            return None
        if not al_frente:
            return None
        if tipo == "rueda":
            return linea(t, "rueda", x, y, texto, n=n)
        return linea(t, tipo, texto=texto)

    def _soltar(self, boton, t, x, y, t1, x1, y1, mods):
        if abs(x - x1) > self.umbral[0] or abs(y - y1) > self.umbral[1]:
            self.ultimo = None
            return linea(t1, "arrastre", x1, y1, mods, x2=x, y2=y, dur=round(t - t1, 3), boton=boton)
        u, orden = self.ultimo, _ORDEN_CLIC[boton]
        if (boton == "izquierdo" and u and u[0] == boton and t1 - u[1] <= self.doble_s
                and abs(x1 - u[2]) <= self.doble_px[0] and abs(y1 - u[3]) <= self.doble_px[1]):
            orden, self.ultimo = "doble_clic", None
        else:
            self.ultimo = (boton, t1, x1, y1)
        return linea(t1, orden, x1, y1, mods)


def comando_de(evento):
    """Nombre del comando de un evento del registro de uso de la app, o "" si no es de un comando."""
    datos = evento.get("datos") or {}
    if evento.get("tipo") in ("boton_cinta", "menu_item", "atajo"):
        clave = datos.get("accion") or ""
    else:
        clave = datos.get("comando") or "" if evento.get("tipo") == "comando_resultado" else ""
    return "" if clave == "sin_clave" else str(clave)


class Seguidor:
    """Lee lo que se va agregando a las sesiones del registro de uso (solo desde que arranca)."""

    def __init__(self, carpeta):
        self.carpeta = Path(carpeta)
        self.leido = {r: r.stat().st_size for r in self.carpeta.glob("sesion_*.jsonl")}

    def nuevos(self):
        for ruta in self.carpeta.glob("sesion_*.jsonl"):
            try:
                if ruta.stat().st_size <= self.leido.get(ruta, 0):
                    continue
                with open(ruta, "rb") as f:
                    f.seek(self.leido.get(ruta, 0))
                    for cruda in f:
                        if not cruda.endswith(b"\n"):        # línea a medio escribir: la próxima vuelta
                            break
                        self.leido[ruta] = self.leido.get(ruta, 0) + len(cruda)
                        try:
                            ev = json.loads(cruda)
                            yield datetime.fromisoformat(ev["ts"]).timestamp(), comando_de(ev)
                        except (ValueError, KeyError, TypeError, AttributeError):
                            continue
            except OSError:
                continue


# ---------------------------------------------------------------- Windows: gancho mínimo y bucle

def grabar(salida, n_monitor):
    import ctypes
    import winsound
    from ctypes import wintypes as w

    from omnicad.registro_uso import carpeta

    u, k, nt = (ctypes.WinDLL(n, use_last_error=True) for n in ("user32", "kernel32", "ntdll"))
    LRESULT = ctypes.c_ssize_t
    PROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, w.WPARAM, w.LPARAM)
    MONPROC = ctypes.WINFUNCTYPE(w.BOOL, w.HMONITOR, w.HDC, ctypes.POINTER(w.RECT), w.LPARAM)
    for f, res, args in (
            (u.SetWindowsHookExW, w.HHOOK, (ctypes.c_int, PROC, w.HINSTANCE, w.DWORD)),
            (u.CallNextHookEx, LRESULT, (w.HHOOK, ctypes.c_int, w.WPARAM, w.LPARAM)),
            (u.UnhookWindowsHookEx, w.BOOL, (w.HHOOK,)),
            (u.GetForegroundWindow, w.HWND, ()),
            (u.WindowFromPoint, w.HWND, (w.POINT,)),
            (u.GetWindowThreadProcessId, w.DWORD, (w.HWND, ctypes.POINTER(w.DWORD))),
            (u.GetClassNameW, ctypes.c_int, (w.HWND, w.LPWSTR, ctypes.c_int)),
            (u.GetAsyncKeyState, ctypes.c_short, (ctypes.c_int,)),
            (u.MapVirtualKeyW, w.UINT, (w.UINT, w.UINT)),
            (u.GetMonitorInfoW, w.BOOL, (w.HMONITOR, ctypes.c_void_p)),
            (u.EnumDisplayMonitors, w.BOOL, (w.HDC, ctypes.c_void_p, MONPROC, w.LPARAM)),
            (u.SetProcessDpiAwarenessContext, w.BOOL, (ctypes.c_void_p,)),
            (k.GetModuleHandleW, w.HMODULE, (w.LPCWSTR,)),
            (k.OpenProcess, w.HANDLE, (w.DWORD, w.BOOL, w.DWORD)),
            (k.CloseHandle, w.BOOL, (w.HANDLE,)),
            (k.QueryFullProcessImageNameW, w.BOOL, (w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD))),
            (nt.NtQueryInformationProcess, ctypes.c_long,
             (w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.ULONG, ctypes.POINTER(w.ULONG)))):
        f.restype, f.argtypes = res, args
    shell = ctypes.WinDLL("shell32")
    shell.CommandLineToArgvW.restype = ctypes.POINTER(w.LPWSTR)
    shell.CommandLineToArgvW.argtypes = (w.LPCWSTR, ctypes.POINTER(ctypes.c_int))
    k.LocalFree.argtypes = (ctypes.c_void_p,)

    u.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))     # por monitor v2: todo en píxeles físicos

    def proceso_es_omnicad(pid):
        h = k.OpenProcess(0x1000, False, pid)                # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        try:
            exe, n = ctypes.create_unicode_buffer(32768), w.DWORD(32768)
            if not k.QueryFullProcessImageNameW(h, 0, exe, ctypes.byref(n)):
                return False
            argv = []
            buf, largo = ctypes.create_string_buffer(65536), w.ULONG()
            # clase 60 = ProcessCommandLineInformation: un UNICODE_STRING seguido del texto
            if nt.NtQueryInformationProcess(h, 60, buf, len(buf), ctypes.byref(largo)) == 0:
                largo_b = ctypes.c_ushort.from_buffer(buf).value
                puntero = ctypes.c_void_p.from_buffer(buf, ctypes.sizeof(ctypes.c_void_p)).value
                if largo_b and puntero:
                    cuenta = ctypes.c_int()
                    p = shell.CommandLineToArgvW(ctypes.wstring_at(puntero, largo_b // 2), ctypes.byref(cuenta))
                    if p:
                        argv = [p[i] for i in range(cuenta.value)]
                        k.LocalFree(p)
            return es_omnicad(exe.value, argv)
        finally:
            k.CloseHandle(h)

    conocidos = {}                                           # pid → (cuándo se miró, es la app)

    def pid_de(hwnd):
        pid = w.DWORD()
        if hwnd:
            u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return pid.value

    def al_frente(punto=None):
        """¿La ventana del frente (y, con `punto`, la de abajo del puntero) es de OmniCAD?"""
        hwnd = u.GetForegroundWindow()
        pid = pid_de(hwnd)
        if not pid or (punto is not None and pid_de(u.WindowFromPoint(punto)) != pid):
            return False
        clase = ctypes.create_unicode_buffer(64)
        u.GetClassNameW(hwnd, clase, 64)
        if clase.value == "ConsoleWindowClass":              # la consola declara el PID de su programa
            return False
        visto = conocidos.get(pid)
        if visto is None or time.monotonic() - visto[0] > 2:     # Windows reusa los PID
            visto = conocidos[pid] = (time.monotonic(), proceso_es_omnicad(pid))
        return visto[1]

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("largo", w.DWORD), ("rect", w.RECT), ("trabajo", w.RECT), ("flags", w.DWORD)]

    monitores = []

    def anotar_monitor(h, _dc, _rect, _dato):
        m, ppp, ppp_y = MONITORINFO(), w.UINT(96), w.UINT(96)
        m.largo = ctypes.sizeof(m)
        u.GetMonitorInfoW(h, ctypes.byref(m))
        ctypes.WinDLL("shcore").GetDpiForMonitor(w.HMONITOR(h), 0, ctypes.byref(ppp), ctypes.byref(ppp_y))
        r = m.rect
        monitores.append({"rect": [r.left, r.top, r.right - r.left, r.bottom - r.top],
                          "principal": bool(m.flags & 1), "ppp": ppp.value})
        return True

    u.EnumDisplayMonitors(None, None, MONPROC(anotar_monitor), 0)
    if n_monitor is None:
        n_monitor = next((i for i, m in enumerate(monitores, 1) if m["principal"]), 1)
    if not 1 <= n_monitor <= len(monitores):
        raise SystemExit(f"No hay monitor {n_monitor}: hay {len(monitores)}.")
    pantalla = monitores[n_monitor - 1]["rect"]

    salida = Path(salida)
    salida.parent.mkdir(parents=True, exist_ok=True)
    archivo = open(salida, "x", encoding="utf-8")            # nunca pisa una grabación anterior
    seguidor = Seguidor(carpeta())
    metrica = u.GetSystemMetrics
    cola = queue.SimpleQueue()

    def pitar():
        threading.Thread(target=winsound.Beep, args=(1500, 200), daemon=True).start()

    pitar()
    t0 = time.time()
    agrupador = Agrupador(t0, pantalla[:2], (metrica(68), metrica(69)), u.GetDoubleClickTime() / 1000,
                          (metrica(36) // 2, metrica(37) // 2))
    cuantos = [0]

    def escribir(d):
        archivo.write(json.dumps(d, ensure_ascii=False) + "\n")
        archivo.flush()

    def escritor():
        ultima_mirada = 0.0
        while True:
            try:
                crudo = cola.get(timeout=0.2)
            except queue.Empty:
                crudo = ()
            if crudo is None:
                return
            if isinstance(crudo, str):   # el gancho no imprime: una consola con texto seleccionado lo frenaría
                print(f"\n{crudo}", flush=True)
            elif crudo:
                d = agrupador.evento(*crudo[0], **crudo[1])
                if d:
                    escribir(d)
                    cuantos[0] += 1
                    print(f"\rGrabando ({cuantos[0]} eventos). Ctrl+C para cortar.", end="", flush=True)
            if time.time() - ultima_mirada > 0.2:
                ultima_mirada = time.time()
                frente = None
                for ts, nombre in seguidor.nuevos():
                    if nombre and ts >= t0:
                        frente = al_frente() if frente is None else frente
                        d = agrupador.evento("comando", ts, frente, texto=nombre)
                        if d:
                            escribir(d)
                            cuantos[0] += 1

    escribir(linea(0, "inicio", hora=datetime.fromtimestamp(t0).astimezone().isoformat(timespec="milliseconds"),
                   monitor=n_monitor, pantalla=pantalla, monitores=monitores))

    especiales = {8: "borrar", 9: "tab", 13: "enter", 27: "esc", 32: "espacio", 33: "repag", 34: "avpag", 35: "fin",
                  36: "inicio", 37: "izq", 38: "arriba", 39: "der", 40: "abajo", 45: "insert", 46: "supr",
                  106: "*", 107: "+", 109: "-", 110: ".", 111: "/",
                  **{96 + i: str(i) for i in range(10)}, **{111 + i: f"f{i}" for i in range(1, 13)}}
    modificadoras = {16, 17, 18, 91, 92, 160, 161, 162, 163, 164, 165}

    def mods():
        return [n for n, vks in (("ctrl", (17,)), ("alt", (18,)), ("shift", (16,)), ("win", (91, 92)))
                if any(u.GetAsyncKeyState(v) & 0x8000 for v in vks)]

    def cuando(ms):
        """Hora en que se generó el evento (`ms`: el reloj de la estructura del gancho) y si todavía vale. Si el
        gancho llegó tarde, Windows ya pudo entregar la tecla y cambiar de ventana: no se puede saber dónde cayó."""
        atraso = ((k.GetTickCount() - ms) & 0xFFFFFFFF) / 1000
        if atraso > ATRASO_MAXIMO:
            cola.put(f"Evento descartado: llegó {atraso:.1f} s tarde.")
        return time.time() - atraso, atraso <= ATRASO_MAXIMO

    botones = {0x201: ("abajo", "izquierdo"), 0x202: ("arriba", "izquierdo"), 0x204: ("abajo", "derecho"),
               0x205: ("arriba", "derecho"), 0x207: ("abajo", "medio"), 0x208: ("arriba", "medio")}

    class MOUSE(ctypes.Structure):
        _fields_ = [("pt", w.POINT), ("dato", w.DWORD), ("flags", w.DWORD), ("ms", w.DWORD)]

    def raton(codigo, wp, lp):
        # El movimiento (0x200) no se mira: sale enseguida, el puntero no se frena.
        if codigo == 0 and (wp in botones or wp == 0x20A):
            try:
                m = MOUSE.from_address(lp)
                x, y = m.pt.x, m.pt.y
                t, vale = cuando(m.ms)
                if wp == 0x20A:
                    n = 1 if ctypes.c_short(m.dato >> 16).value > 0 else -1
                    cola.put((("rueda", t, vale and al_frente(m.pt)),
                              {"x": x, "y": y, "n": n, "texto": "+".join(mods())}))
                else:
                    tipo, boton = botones[wp]
                    frente = vale and al_frente(m.pt if tipo == "abajo" else None)
                    cola.put(((tipo, t, frente),
                              {"x": x, "y": y, "boton": boton, "texto": "+".join(mods()) if frente else ""}))
            except Exception as e:                           # noqa: BLE001 — nunca romper el mouse de la PC
                cola.put(f"No se anotó un evento: {e}")
        return u.CallNextHookEx(None, codigo, wp, lp)

    apretadas = set()                                        # para no repetir una tecla sostenida

    def teclado(codigo, wp, lp):
        if codigo == 0:
            try:
                vk = w.DWORD.from_address(lp).value
                if wp in (0x101, 0x105):
                    apretadas.discard(vk)
                elif vk not in apretadas and vk not in modificadoras:
                    apretadas.add(vk)
                    t, vale = cuando(w.DWORD.from_address(lp + 12).value)
                    if vale and al_frente():
                        nombre = especiales.get(vk) or chr(u.MapVirtualKeyW(vk, 2) & 0xFFFF).lower()
                        activos = mods()
                        if vk == 120 and {"ctrl", "shift"} <= set(activos):        # Ctrl+Shift+F9
                            pitar()
                            cola.put((("marca", t, True), {}))
                        elif nombre != "\0":
                            cola.put((("tecla", t, True), {"texto": "+".join([*activos, nombre])}))
            except Exception as e:                           # noqa: BLE001 — nunca romper el teclado de la PC
                cola.put(f"No se anotó un evento: {e}")
        return u.CallNextHookEx(None, codigo, wp, lp)

    ganchos, funciones = [], (PROC(raton), PROC(teclado))    # las referencias viven mientras dura el bucle
    hilo = threading.Thread(target=escritor, daemon=True)
    hilo.start()
    try:
        for idgancho, funcion in zip((14, 13), funciones, strict=True):   # WH_MOUSE_LL, WH_KEYBOARD_LL
            h = u.SetWindowsHookExW(idgancho, funcion, k.GetModuleHandleW(None), 0)
            if not h:
                raise ctypes.WinError(ctypes.get_last_error())
            ganchos.append(h)
        print(f"Anotando en {salida}", flush=True)
        if not list(Path(carpeta()).glob("sesion_*.jsonl")):
            print("Sin nombres de comandos: prendé Preferencias › Registro de uso en OmniCAD.")
        print("Grabando (0 eventos). Ctrl+C para cortar.", end="", flush=True)
        msg = w.MSG()
        while True:                                          # los ganchos necesitan que este hilo atienda mensajes
            u.MsgWaitForMultipleObjects(0, None, False, 100, 0x04FF)
            while u.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                pass
    except KeyboardInterrupt:
        pass
    finally:
        for h in ganchos:
            u.UnhookWindowsHookEx(h)
        cola.put(None)
        hilo.join(5)
        archivo.close()
    print(f"\nListo: {cuantos[0]} eventos en {salida}")


def main(argv=None):
    p = argparse.ArgumentParser(description="Anota clics y teclas sobre OmniCAD para el montaje del video.")
    p.add_argument("--salida", default=os.path.join(Path.home(), "Videos", "omnicad_uso",
                                                    f"uso_{datetime.now():%Y%m%d_%H%M%S}.jsonl"))
    p.add_argument("--monitor", type=int, help="número del monitor que graba OBS (por defecto, el principal)")
    a = p.parse_args(argv)
    if sys.platform != "win32":
        raise SystemExit("Solo funciona en Windows.")
    grabar(a.salida, a.monitor)


if __name__ == "__main__":
    main()
