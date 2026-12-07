# motor_nativo: ejemplo de plugin nativo para OmniCAD

Un motor de Windows escrito en Rust, sin dependencias: `motor.exe` carga su propia `calculo.dll`, lee un recurso
(`resources/aviso.txt`) y la configuración del plugin (`config.json`), y escala una malla STL binaria.
Guía de plugins nativos: [docs/plugins/README.md](../../../docs/plugins/README.md) › «Plugins nativos».

## Compilar (sin red)

Hace falta Rust con el destino `x86_64-pc-windows-msvc` y las herramientas de compilación de Visual C++.

```
cargo build --release --offline
python empaquetar.py
```

Deja `target/motor_nativo.omplugin`. El CRT va dentro del EXE y de la DLL (`.cargo/config.toml`), así que corre en una
PC limpia sin instalar nada: solo importa DLL de Windows (`KERNEL32`, `ntdll`).

## Instalar y probar

En OmniCAD: Archivo › Plugins › Instalar plugin…, elegí el `.omplugin` y autorizalo. La tarea «Escalar malla»
recibe una copia de la malla y su `escala` (0,01 a 100).

A mano, sin OmniCAD: `target\release\motor.exe entrada.stl salida.stl 2` (desde una carpeta con `config.json` si querés
`"centrar": true`; el recurso se busca en `..\resources\` respecto del EXE, como queda instalado).

## Archivos

| Archivo | Qué es |
|---|---|
| `src/main.rs` | El EXE: argumentos, recurso, configuración, progreso y STL |
| `src/lib.rs` | La DLL: solo funciones con tipos de C (`escalar`, `version_calculo`) |
| `empaquetar.py` | Arma el `.omplugin` con su `manifest.json` (hashes, tarea, límites, licencia) |
| `LICENSE` | MIT; va en el paquete como aviso de licencia |
