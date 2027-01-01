# Instaladores de OmniCAD

Para que cualquiera instale OmniCAD sin terminal ni Python: un instalador `.exe` para Windows y un AppImage para Linux.
Los dos llevan adentro Python, Qt y OpenCascade (unos 600 MB instalado).

| Sistema | Archivo | Qué hace |
|---|---|---|
| Windows 10/11 (64 bits) | `OmniCAD-<versión>-windows-instalador.exe` | Instala para el usuario sin pedir administrador (o para todos), acceso directo en el menú Inicio, abre los `.omnicad` y trae desinstalador. Tarea opcional: conectar los agentes de IA (`omnicad-cli setup`). |
| Linux x86_64 | `OmniCAD-<versión>-x86_64.AppImage` | Un solo archivo: darle permiso de ejecución y abrirlo. Funciona en distribuciones con glibc 2.35 o más nueva (Ubuntu 22.04 en adelante). |

## Lo que trae la app instalada

| Programa | Para qué |
|---|---|
| `OmniCAD` | la aplicación |
| `omnicad-cli` | la CLI (lo mismo que `omnicad` instalado con pip; en Windows no puede llamarse `omnicad` porque pisaría a `OmniCAD.exe`) |
| `omnicad-mcp` | el servidor MCP para agentes de IA |

- Conectar los agentes: `omnicad-cli setup --cliente todos --aplicar` (en el AppImage: `OmniCAD-….AppImage cli setup …`).
  Registra el `omnicad-mcp` instalado (en el AppImage, el propio `.AppImage` con el argumento `mcp`) y copia la skill.
- Las herramientas de desarrollo (`run_checks`, `app_screenshot`, `run_bench`) necesitan el código fuente: en la app
  instalada devuelven el error `DEV_ONLY`.

## Armarlos en una PC

Hacen falta las dependencias del proyecto, PyInstaller y maturin (`requisitos.txt`) en el venv, y Rust
([rustup](https://rustup.rs)): `armar.py` compila `clon/rust` antes de congelar y no empaqueta sin el módulo.
En Windows, cerrá antes OmniCAD y los agentes (`omnicad-mcp`): con el módulo abierto no se puede reemplazar.

```
clon/.venv/Scripts/python.exe -m pip install -r instalador/requisitos.txt
clon/.venv/Scripts/python.exe instalador/armar.py
```

- Windows: además, Inno Setup 6 (`winget install JRSoftware.InnoSetup`). Sale `instalador/dist/OmniCAD-<versión>-windows-instalador.exe`.
- Linux: lo mismo con `clon/.venv/bin/python`. `armar_appimage.sh` baja appimagetool la primera vez. Sale `instalador/dist/OmniCAD-<versión>-x86_64.AppImage`.
- Los plugins de fábrica (`plugins_de_fabrica/`, lista en `sdk_fabrica.DE_FABRICA`, con la versión exacta de cada rueda) se arman como ruedas en `clon/omnicad/recursos/plugins_de_fabrica/` antes de congelar (no van a git); `armar.py` no empaqueta si falta la rueda exacta en la carpeta congelada. Al subir la versión de un plugin de fábrica se cambia también en `DE_FABRICA` (un test lo exige).
- `--sin-pyinstaller` reusa la carpeta congelada y solo vuelve a empaquetar.
- `instalador/build/` y `instalador/dist/` no se suben al repo (ocupan ~1,5 GB).

## Archivos

| Archivo | Qué es |
|---|---|
| `armar.py` | arma todo para el sistema donde corre |
| `omnicad.spec` | receta de PyInstaller: los tres programas en una carpeta, con el ícono, los datos del paquete y la skill |
| `lanzadores/` | entradas de `omnicad-cli` y `omnicad-mcp` |
| `windows/omnicad.iss` | instalador de Windows (Inno Setup); las imágenes del asistente salen de la portada y del ícono |
| `linux/` | `armar_appimage.sh`, `AppRun` (abre la app, o `cli`/`mcp`), `omnicad.desktop` y el tipo MIME de los `.omnicad` |
| `../.github/workflows/instaladores.yml` | GitHub Actions: arma los dos con cada etiqueta `v*` y los publica en Releases |

## Publicar una versión

1. Subir el número en `clon/omnicad/__init__.py` (`VERSION`, lo leen la app y los instaladores) y en `clon/pyproject.toml`
   (`tests/test_recursos.py` falla si no coinciden; `pyproject` no puede leerlo de `omnicad` porque en Windows setuptools
   encuentra `OmniCAD.py`).
2. Que no falte nada: `git log --oneline v<anterior>..HEAD` contra la sección «No publicada» de `CHANGELOG.md`. Lo
   que el usuario note y no esté se agrega con las reglas de AGENTS.md › «Novedades». Así se perdieron los plugins
   en la 0.4.0.
3. En `CHANGELOG.md`, «No publicada» pasa a `## [<versión>] — AAAA-MM-DD`, y arriba queda una «No publicada» vacía.
   `tests/test_notas_version.py` falla si `VERSION` no tiene su sección.
4. README y `README.en.md`, «Novedades de la <versión>»: una línea con los temas grandes y el enlace al CHANGELOG.
   La lista no se copia.
5. Ver cómo queda la nota: `python scripts/notas_version.py <versión>`.
6. Con el «sí» de Gerardo: `git tag v<versión>` y `git push origin v<versión>`. GitHub Actions arma los dos
   instaladores y publica la Release con esa nota. Si la sección falta, la CI no publica.
7. Si después falta algo en la nota, no se edita en GitHub. Se corrige el CHANGELOG, se commitea y se reemplaza la nota:
   `python scripts/notas_version.py <versión> > notas.md` y `gh release edit v<versión> --notes-file notas.md`.
8. **Obligatorio: la página web** (`evidencias/landing_demo/omnicad/`, solo en la PC de Gerardo). Apenas la Release
   queda publicada: en `index.html`, número, fecha y enlaces de descarga; mirar si algún texto o foto quedó viejo;
   `vercel deploy --prod --yes` desde esa carpeta; abrir https://omnicad.vercel.app y comprobar el número. Número,
   fecha y enlaces no piden otro «sí»; un cambio de texto, fotos o diseño se le muestra antes.
