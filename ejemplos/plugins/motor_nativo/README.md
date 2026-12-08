# motor_nativo: ejemplo de plugin nativo para OmniCAD

Un motor para Windows y Linux escrito en Rust, sin dependencias: `motor` carga su propia biblioteca (`calculo.dll` en
Windows, `libcalculo.so` en Linux) por ruta completa, lee un recurso (`resources/aviso.txt`) y la configuración del
plugin (`config.json`), y escala una malla STL binaria.
Guía de plugins nativos: [docs/plugins/README.md](../../../docs/plugins/README.md) › «Plugins nativos».

## Compilar (sin red)

En Windows hace falta Rust con el destino `x86_64-pc-windows-msvc` y las herramientas de compilación de Visual C++;
en Linux, Rust con `x86_64-unknown-linux-gnu` y un enlazador de C (`cc`). Se compila en la plataforma de destino.

```
cargo build --release --offline
python empaquetar.py
```

Deja `target/motor_nativo.omplugin`, de la plataforma donde se compiló (`win-amd64` o `linux-x64`). En Windows el CRT
va dentro del EXE y de la DLL (`.cargo/config.toml`), así que corre en una PC limpia sin instalar nada: solo importa
DLL de Windows (`KERNEL32`, `ntdll`). En Linux usa la `libc` del sistema (glibc).

## Instalar y probar

En OmniCAD: Archivo › Plugins › Instalar plugin…, elegí el `.omplugin` y autorizalo. La tarea «Escalar malla»
recibe una copia de la malla y su `escala` (0,01 a 100).

A mano, sin OmniCAD: `target/release/motor entrada.stl salida.stl 2` (`motor.exe` en Windows; desde una carpeta con
`config.json` si querés `"centrar": true`; el recurso se busca en `../resources/` respecto del motor, como queda
instalado).


El empaquetador genera formato 2. La tarea «Unir mallas» recibe A y B y devuelve union (concatenación de
triángulos, no unión booleana) y solo_a (copia). Desde la CLI, con el plugin autorizado:

```
omnicad plugin-task motor_nativo unir_mallas --doc pieza.omnicad --input a=c1 --input b=c2 --apply union
```

Para probar la compatibilidad con el formato 1, desde la carpeta del ejemplo:

```
python -c "from empaquetar import empaquetar; print(empaquetar(formato=1))"
```

## Archivos

| Archivo | Qué es |
|---|---|
| `src/main.rs` | El motor: argumentos, carga de la biblioteca (Windows o Linux), recurso, configuración, progreso y STL |
| `src/lib.rs` | La biblioteca: solo funciones con tipos de C (`escalar`, `version_calculo`) |
| `empaquetar.py` | Arma el `.omplugin` de la plataforma donde se compiló, con su `manifest.json` (hashes, tarea, límites, licencia) |
| `LICENSE` | MIT; va en el paquete como aviso de licencia |
