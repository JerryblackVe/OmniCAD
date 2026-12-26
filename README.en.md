# OmniCAD

> **OmniCAD is in active development.** It is inspired by Fusion 360, but with its own features: it is not a copy, it is its own program, written from scratch in Python.

**Free and open parametric 3D CAD, written in Python and built for 3D printing.** You design with a history of steps
(timeline) that recomputes itself when you change a dimension, like professional CAD tools. **Most important: you create
your own tools with plugins**: OmniCAD ships the base and everyone builds the rest. And **AI agents** (Claude Code,
OpenCode, Cursor, Codex…) can drive it through MCP or the command line.

> **Language:** the application is currently available in Spanish only (there are no other translations yet). This page is in English for reference only.

<div align="center">

## ☕ If OmniCAD helps you, support it

**OmniCAD is free and open.** It is built by one person, in their spare time.<br>
If it is useful to you, a donation helps keep it going.

<a href="https://ko-fi.com/jerryblackve"><img src="https://ko-fi.com/img/githubbutton_sm.svg" alt="Support me on Ko-fi"></a>

</div>

[Versión en español](README.md) · License [GPL-3.0](LICENSE) · Status: **alpha** (tested on Windows and on Ubuntu 24.04 under WSL2)

![OmniCAD](docs/img/omnicad.png)

> The program and most of the documentation are in **Spanish** today. Full English support (UI, messages, tools and
> docs) is on the roadmap. Contributions in English are welcome.

## Features

- **Parametric design:** parameters with units and expressions (`ancho / 2 + 3 mm`), editable timeline, undo and redo.
- **2D sketches:** lines, arcs, circles, polygons, splines, dimensions and constraints.
- **Text and vectors:** every installed font, text on a curve, a Character panel, layered SVG and image tracing.
- **Solids:** extrude, revolve, sweep, loft, fillet, chamfer, shell, holes, threads, patterns, booleans,
  print-ready lattices (Voronoi, Gyroid and 6 more), and more.
- **Surfaces and meshes:** patch, trim, stitch, thicken; repair and remesh meshes.
- **Basic assemblies:** components, joints, rigid groups and fasteners.
- **Rebuild solid:** turns an STL, OBJ or 3MF into a part with history, without AI.
- **Files:** open `.omnicad` format; exports STL, OBJ, 3MF, PLY, STEP, IGES and BREP; imports STEP, DXF, SVG and Fusion `.f3d`.
- **Inspection:** volume, mass, distances, interference, draft, zebra, curvature, section and center of mass.
- **AI assistant:** a chat that designs the part, with an API key or your Claude Code, Codex or OpenCode (found automatically).
- **Plugins:** install, enable or remove plugins (`.whl`) from File › Manage plugins ([docs/plugins](docs/plugins/README.md)).
- **Interface:** Home screen, document tabs, 9 themes plus your own, simple and expert modes.
- **Kernel:** [OpenCascade](https://dev.opencascade.org/) (B-rep), the same kind of kernel commercial CAD tools use.

## Examples of what has been built

A **1:1 turbofan engine** (3.86 m) designed by an AI agent in the open app: 86 bodies and 174 parametric steps.

![1:1 turbofan engine, front view](docs/img/motor_reaccion_frente.png)
![1:1 turbofan engine, rear view](docs/img/motor_reaccion_atras.png)

A **76 mm drone** ready to 3D print: 31 bodies, 73 steps and one `holgura` (clearance) parameter that sets every fit.

![A1 76 mm drone, isometric view](docs/img/dron_a1_iso.png)

## For AI agents

OmniCAD ships an **MCP server** and a **CLI** (`omnicad`) with the same tools. An agent can create parts, measure
them, look at an image and export them, also **live** on the open window.

```
omnicad setup --cliente todos --aplicar  # connects Claude Code, OpenCode and Cline CLI (with a .bak copy)
```

Details: [docs/agentes/](docs/agentes/README.md) (Spanish).

## What's new in 0.5.0

Much more reliable Shell and Loft, sketching on curved faces, a rebuilt Move/Copy, more powerful plugins with several included, and a new look.
Full detail in the [CHANGELOG](CHANGELOG.md) (Spanish) and on the [release page](https://github.com/JerryblackVe/OmniCAD/releases/latest).

## Download (no coding needed)

Get the installer from the [latest release](https://github.com/JerryblackVe/OmniCAD/releases/latest):

| System | File | How |
|---|---|---|
| Windows 10/11 | `OmniCAD-…-windows-instalador.exe` | Run it and follow the steps. No admin needed. |
| Linux (Ubuntu 22.04 or newer) | `OmniCAD-…-x86_64.AppImage` | Make it executable (`chmod +x`) and run it. |

⚠ Windows may say "Windows protected your PC" (the installer is not signed): "More info" › "Run anyway".

## Run from source

You need [Python 3.12](https://www.python.org/downloads/) and Git.

```
git clone https://github.com/JerryblackVe/OmniCAD.git
cd OmniCAD/clon
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m pip install -e .
.venv\Scripts\python.exe OmniCAD.py --ejemplo
```

On Linux, the same with `python3` and `.venv/bin/python`, after the libraries Qt needs:

```
sudo apt install python3-venv libgl1 libegl1 libxkbcommon0 libxkbcommon-x11-0 libxcb-cursor0 libxcb-icccm4 \
  libxcb-keysyms1 libxcb-image0 libxcb-render-util0 libxcb-xinerama0 libxcb-shape0 libxcb-randr0 \
  libfontconfig1 libdbus-1-3 libglib2.0-0t64 fonts-dejavu-core
```

- `pip install -e .` adds the `omnicad` (CLI) and `omnicad-mcp` (MCP server) commands.
- Linux: tested on Ubuntu 24.04 under WSL2; it uses X11 (on native Wayland, pop-up menus fail). On WSL2,
  `export GALLIUM_DRIVER=d3d12` draws with the graphics card.

## Contributing and roadmap

Start with [CONTRIBUTING.md](CONTRIBUTING.md) and [AGENTS.md](AGENTS.md) (architecture, rules and recipes). Bugs and ideas:
[Issues](https://github.com/JerryblackVe/OmniCAD/issues). **Want to help? Pick any of these topics:**

- **More platforms:** native Linux, macOS, and the Windows installer tested on a clean PC.
- **3D printing:** split with connectors, molds, multicolor 3MF, supports, printer and material profiles.
- **Gears of every kind:** a gallery to create gears and mechanisms.
- **Language:** Spanish and English everywhere; guided first launch.
- **Integration:** two-way Blender and more AI agents.
- **AI assistant:** streaming replies and Ollama.
- **Rebuild solid:** results with dimensioned sketches, free-form surfaces and oblique cuts.
- **Phone scanning:** film a part and rebuild it in OmniCAD.
- **Rendering, assemblies and plastics:** materials and lights, animation and motion, snap fits and fasteners.
- **FORM workspace** (T-spline surfaces): the biggest missing piece.
- **Fusion 360:** missing context menus and opening `.f3d` with its history.
- **Performance:** more Rust and C++ for meshes and big sketches.

Known bugs, improvements and missing features, checked against the code: [docs/seguimiento/](docs/seguimiento/README.md) (Spanish).

## Disclaimer and license

OmniCAD is an independent project: it takes the **workflow** of Fusion 360, Blender and Rhino as a reference, but it
**contains no code, text or assets** from them and is not affiliated with their companies. Fusion 360 is a trademark of
Autodesk, Inc.; Rhinoceros and Grasshopper, of Robert McNeel & Associates.

License [GNU GPL v3.0 or later](LICENSE): you can use, study, change and share it; a modified version you distribute
must stay free.
