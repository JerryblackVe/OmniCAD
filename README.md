<div align="center">

# OmniCAD

**CAD 3D paramétrico, libre y gratis, pensado para la impresión 3D**

Diseñás con un historial de pasos que se recalcula solo, armás tus propias herramientas con plugins<br>
y, si querés, un agente de IA lo maneja por vos.

**[⬇ Descargar para Windows o Linux](https://github.com/JerryblackVe/OmniCAD/releases/latest)** · [English version](README.en.md) · Licencia [GPL-3.0](LICENSE)

![La ventana de OmniCAD con un brazo robótico de 6 ejes moviéndose](docs/img/portada_brazo.gif)

<sub>Brazo robótico de 6 ejes hecho en OmniCAD: 351 cuerpos y 902 pasos. Se mueve por sus uniones, en la ventana real del programa.</sub>

</div>

> **OmniCAD sigue en desarrollo activo.** Está inspirado en Fusion 360, pero con sus características propias: no es una copia, es un programa propio, escrito desde cero en Python.

Diseñás con un historial de
pasos (timeline) que se recalcula solo cuando cambiás una medida, como en los CAD profesionales. **Lo más importante:
vos creás tus propias herramientas con plugins**: OmniCAD trae la base y cada uno arma el resto. Y además lo pueden
manejar **agentes de IA** (Claude Code, OpenCode, Cursor, Codex…) por MCP o por línea de comandos.

> **Idioma:** por ahora la aplicación está solo en español (no hay otras traducciones).

Estado: **alfa** (probado en Windows y en Ubuntu 24.04 sobre WSL2)

## Qué tiene

- **Diseño paramétrico:** parámetros con unidades y expresiones (`ancho / 2 + 3 mm`), timeline editable, deshacer y rehacer.
- **Bocetos 2D:** líneas, arcos, círculos, polígonos, splines, cotas y restricciones.
- **Texto y vectores:** todas las fuentes instaladas, texto sobre una curva, panel Carácter, SVG por capas y vectorizar imágenes.
- **Sólidos:** extruir, revolución, barrido, solevación, empalme, chaflán, vaciado, agujeros, roscas, patrones, booleanas,
  celosías para imprimir (Voronoi, Gyroid y 6 más), y más.
- **Superficies y mallas:** parches, recortar, coser, engrosar; reparar y remallar mallas.
- **Ensamblaje básico:** componentes, uniones, grupos rígidos y tornillería.
- **Reconstruir sólido:** convierte un STL, OBJ o 3MF en una pieza con historial, sin IA.
- **Archivos:** proyecto `.omnicad` abierto; exporta STL, OBJ, 3MF, PLY, STEP, IGES y BREP; importa STEP, DXF, SVG y `.f3d` de Fusion.
- **Inspección:** volumen, masa, distancias, interferencias, desmoldeo, cebra, curvatura, sección y centro de masa.
- **Asistente IA:** un chat que diseña la pieza, con API o con tu Claude Code, Codex u OpenCode (los detecta solo).
- **Plugins:** instalá, activá o borrá plugins (`.whl`) en Archivo › Administrar plugins ([docs/plugins](docs/plugins/README.md)).
- **Interfaz:** pantalla de Inicio, pestañas de documento, 9 temas y temas propios, modo simple y experto.
- **Kernel:** [OpenCascade](https://dev.opencascade.org/) (B-rep), el mismo tipo de núcleo que usan los CAD comerciales.

## Ejemplos de lo que se hizo

Un **brazo robótico de 6 ejes** (el de la animación de arriba): 351 cuerpos, 902 pasos y 23 uniones; los cuatro dedos de la pinza siguen a un solo pistón.

Un **dron de 76 mm** listo para imprimir: 31 cuerpos, 81 pasos (con las uniones que hacen girar las hélices) y un parámetro `holgura` que ajusta todos los encastres.

![La ventana de OmniCAD con un dron de 76 mm y sus cuatro hélices girando](docs/img/dron_helices.gif)

<div align="center">

## ☕ Si OmniCAD te sirve, apoyalo

**OmniCAD es libre y gratis.** Lo hace una sola persona, en su tiempo.<br>
Si te ayuda, una donación me ayuda a seguir.

<a href="https://ko-fi.com/jerryblackve"><img src="https://ko-fi.com/img/githubbutton_sm.svg" alt="Apoyame en Ko-fi"></a>

</div>

## Para agentes de IA

OmniCAD trae un **servidor MCP** y una **CLI** (`omnicad`) con las mismas herramientas. Un agente puede crear piezas,
medirlas, ver una imagen y exportarlas, también **en vivo** sobre la ventana abierta.

```
omnicad setup --cliente todos --aplicar  # conecta Claude Code, OpenCode y Cline CLI (con copia .bak)
```

Detalle: [docs/agentes/](docs/agentes/README.md).

## Novedades de la 0.5.0

Vaciado y Solevación mucho más confiables, bocetos sobre caras curvas, Mover/copiar renovado, plugins más capaces con varios ya incluidos y un aspecto nuevo.
Todo el detalle está en el [CHANGELOG](CHANGELOG.md) y en la [página de la versión](https://github.com/JerryblackVe/OmniCAD/releases/latest).

## Descargar (sin programar)

Bajá el instalador de la [última versión](https://github.com/JerryblackVe/OmniCAD/releases/latest):

| Sistema | Archivo | Cómo |
|---|---|---|
| Windows 10/11 | `OmniCAD-…-windows-instalador.exe` | Abrilo y seguí los pasos. No pide administrador. |
| Linux (Ubuntu 22.04 o más nuevo) | `OmniCAD-…-x86_64.AppImage` | Dale permiso de ejecución (`chmod +x`) y abrilo. |

⚠ Windows puede avisar «Windows protegió su PC» (el instalador no está firmado): «Más información» › «Ejecutar de todas formas».

## Correrlo desde el código

Necesitás [Python 3.12](https://www.python.org/downloads/) y Git.

```
git clone https://github.com/JerryblackVe/OmniCAD.git
cd OmniCAD/clon
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m pip install -e .
.venv\Scripts\python.exe OmniCAD.py --ejemplo
```

En Linux, lo mismo con `python3` y `.venv/bin/python`, y antes las librerías que pide Qt:

```
sudo apt install python3-venv libgl1 libegl1 libxkbcommon0 libxkbcommon-x11-0 libxcb-cursor0 libxcb-icccm4 \
  libxcb-keysyms1 libxcb-image0 libxcb-render-util0 libxcb-xinerama0 libxcb-shape0 libxcb-randr0 \
  libfontconfig1 libdbus-1-3 libglib2.0-0t64 fonts-dejavu-core
```

- `pip install -e .` deja los comandos `omnicad` (CLI) y `omnicad-mcp` (servidor MCP).
- Linux: probado en Ubuntu 24.04 sobre WSL2; usa X11 (con Wayland nativo los menús emergentes fallan). En WSL2,
  `export GALLIUM_DRIVER=d3d12` dibuja con la placa de video.

## Contribuir y hoja de ruta

Empezá por [CONTRIBUTING.md](CONTRIBUTING.md) y [AGENTS.md](AGENTS.md) (arquitectura, reglas y recetas). Errores e ideas:
[Issues](https://github.com/JerryblackVe/OmniCAD/issues). **¿Querés ayudar? Tomá cualquiera de estos temas:**

- **Más plataformas:** Linux nativo, macOS y el instalador de Windows probado en una PC limpia.
- **Impresión 3D:** dividir con conectores, moldes, 3MF multicolor, soportes, perfiles de impresora y material.
- **Engranajes de todo tipo:** una galería para crear engranajes y mecanismos.
- **Idioma:** español e inglés en todo; primer arranque guiado.
- **Integración:** Blender en los dos sentidos y más agentes de IA.
- **Asistente IA:** respuesta en streaming y Ollama.
- **Reconstruir sólido:** resultado con bocetos acotados, superficies libres y cortes oblicuos.
- **Escanear con el celular:** filmar una pieza y reconstruirla en OmniCAD.
- **Render, ensamblajes y plástico:** materiales y luces, animación y movimiento, encajes a presión y fijadores.
- **Espacio FORMA** (superficies T-spline): el pendiente más grande.
- **Fusion 360:** menús contextuales que faltan y abrir `.f3d` con su historial.
- **Rendimiento:** más Rust y C++ en mallas y bocetos grandes.

Errores conocidos, mejoras y faltantes, verificados contra el código: [docs/seguimiento/](docs/seguimiento/README.md).

## Aviso y licencia

OmniCAD es un proyecto independiente: toma como referencia el **flujo de trabajo** de Fusion 360, Blender y Rhino, pero
**no contiene código, textos ni recursos** de ellos, ni está afiliado a sus empresas. Fusion 360 es marca de Autodesk, Inc.;
Rhinoceros y Grasshopper, de Robert McNeel & Associates.

Licencia [GNU GPL v3.0 o posterior](LICENSE): podés usarlo, estudiarlo, modificarlo y compartirlo; una versión modificada
que distribuyas tiene que seguir siendo libre.
