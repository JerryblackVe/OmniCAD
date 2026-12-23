# -*- coding: utf-8 -*-
"""Mouse y teclado de verdad en un Windows de prueba (VM de QEMU), por su pantalla VNC en 127.0.0.1. No toca la PC de nadie.
Uso: vm_mouse.py [--puerto 5902] orden [orden …], en fila y en una sola conexión:
  mover X Y | clic X Y | derecho X Y | doble X Y | arrastrar X1 Y1 X2 Y2 | rueda X Y N (N<0 baja)
  tecla ctrl+z | escribir "texto" | esperar S | foto archivo.png [X Y ANCHO ALTO]"""
import socket
import struct
import sys
import time

TECLAS = {"enter": 0xFF0D, "esc": 0xFF1B, "tab": 0xFF09, "supr": 0xFFFF, "borrar": 0xFF08, "ctrl": 0xFFE3, "shift": 0xFFE1,
          "alt": 0xFFE9, "win": 0xFFEB, "izq": 0xFF51, "arriba": 0xFF52, "der": 0xFF53, "abajo": 0xFF54, "inicio": 0xFF50,
          "fin": 0xFF57, "espacio": 0x20, **{f"f{i}": 0xFFBD + i for i in range(1, 13)}}
IZQ, MEDIO, DER, SUBE, BAJA = 1, 2, 4, 8, 16


class Pantalla:
    def __init__(self, puerto):
        self.s = socket.create_connection(("127.0.0.1", puerto), 10)
        self.leer(12)
        self.s.sendall(b"RFB 003.008\n")
        self.leer(self.leer(1)[0])              # tipos de seguridad: sin clave (solo escucha en 127.0.0.1)
        self.s.sendall(b"\x01")
        if self.leer(4) != b"\0\0\0\0":
            raise SystemExit("la pantalla rechazó la conexión")
        self.s.sendall(b"\x01")
        self.ancho, self.alto = struct.unpack(">HH", self.leer(4))
        self.leer(16)
        self.leer(struct.unpack(">I", self.leer(4))[0])
        self.s.sendall(struct.pack(">BxxxBBBBHHHBBBxxx", 0, 32, 24, 0, 1, 255, 255, 255, 16, 8, 0))   # BGRX
        self.s.sendall(struct.pack(">BxHi", 2, 1, 0))                                                 # sin comprimir
        self.x = self.y = 0

    def leer(self, n):
        b = bytearray()
        while len(b) < n:
            trozo = self.s.recv(min(n - len(b), 1 << 20))
            if not trozo:
                raise SystemExit("se cortó la pantalla")
            b += trozo
        return bytes(b)

    def puntero(self, x, y, boton=0, pausa=0.05):
        self.x, self.y = int(x), int(y)
        self.s.sendall(struct.pack(">BBHH", 5, boton, self.x, self.y))
        time.sleep(pausa)

    def mover(self, x, y, boton=0, pasos=12):
        """De a pasos, como una mano: el sobrevuelo de la app necesita ver el camino."""
        x0, y0, x, y = self.x, self.y, int(x), int(y)
        for i in range(1, pasos + 1):
            self.puntero(x0 + (x - x0) * i // pasos, y0 + (y - y0) * i // pasos, boton, 0.015)
        time.sleep(0.08)

    def clic(self, x, y, boton=IZQ, veces=1):
        self.mover(x, y)
        for _ in range(veces):
            self.puntero(x, y, boton)
            self.puntero(x, y, 0)

    def arrastrar(self, x1, y1, x2, y2):
        self.mover(x1, y1)
        self.puntero(x1, y1, IZQ, 0.15)
        self.mover(x2, y2, IZQ, 25)
        self.puntero(x2, y2, 0)

    def rueda(self, x, y, n):
        self.mover(x, y)
        for _ in range(abs(int(n))):
            self.puntero(x, y, SUBE if int(n) > 0 else BAJA)
            self.puntero(x, y, 0)

    def _tecla(self, codigo, baja):
        self.s.sendall(struct.pack(">BBxxI", 4, baja, codigo))
        time.sleep(0.03)

    def tecla(self, combinacion):
        codigos = [TECLAS.get(t.lower()) or ord(t) for t in combinacion.split("+")]
        for c in codigos:
            self._tecla(c, 1)
        for c in reversed(codigos):
            self._tecla(c, 0)

    def escribir(self, texto):
        for c in texto:
            self._tecla(ord(c), 1)
            self._tecla(ord(c), 0)

    def foto(self, archivo, x=0, y=0, ancho=None, alto=None):
        from PIL import Image
        x, y = int(x), int(y)
        ancho, alto = int(ancho or self.ancho - x), int(alto or self.alto - y)
        self.s.sendall(struct.pack(">BBHHHH", 3, 0, x, y, ancho, alto))
        imagen, falta = Image.new("RGB", (ancho, alto)), ancho * alto
        while falta > 0:
            tipo = self.leer(1)[0]
            if tipo == 2:                       # campana
                continue
            if tipo == 3:                       # portapapeles
                self.leer(3)
                self.leer(struct.unpack(">I", self.leer(4))[0])
                continue
            for _ in range(struct.unpack(">xH", self.leer(3))[0]):
                rx, ry, ra, rh, _cod = struct.unpack(">HHHHi", self.leer(12))
                imagen.paste(Image.frombytes("RGB", (ra, rh), self.leer(ra * rh * 4), "raw", "BGRX"), (rx - x, ry - y))
                falta -= ra * rh
        imagen.save(archivo)
        print(archivo, f"{ancho}x{alto}")


ORDENES = {"mover": 2, "clic": 2, "derecho": 2, "doble": 2, "arrastrar": 4, "rueda": 3, "tecla": 1, "escribir": 1, "esperar": 1}


def main(args):
    puerto = 5902
    if args[:1] == ["--puerto"]:
        puerto, args = int(args[1]), args[2:]
    if not args:
        raise SystemExit(__doc__)
    p = Pantalla(puerto)
    while args:
        orden, args = args[0], args[1:]
        if orden == "foto":
            n = 1
            while n < 5 and n < len(args) and args[n].isdigit():
                n += 1
            p.foto(*args[:n])
        elif orden in ORDENES:
            n = ORDENES[orden]
            v = args[:n]
            if orden == "derecho":
                p.clic(int(v[0]), int(v[1]), DER)
            elif orden == "doble":
                p.clic(int(v[0]), int(v[1]), veces=2)
            elif orden == "esperar":
                time.sleep(float(v[0]))
            elif orden in ("tecla", "escribir"):
                getattr(p, orden)(v[0])
            else:
                getattr(p, orden)(*map(int, v))
        else:
            raise SystemExit(f"orden desconocida: {orden}\n{__doc__}")
        args = args[n:]
    time.sleep(0.1)


if __name__ == "__main__":
    main(sys.argv[1:])
