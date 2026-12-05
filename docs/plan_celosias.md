# Plan: Relleno de celosía (Gyroid, Schwarz, Diamond, Spinodoid, Delaunay, Honeycomb deformado)

Pedido de Gerardo (4/12). Para hacerlo con OpenCode (modelo «Sol») después de la versión 0.4.0. Prioridad 2.
Fila en `docs/seguimiento/faltantes.md` (P-263). Este archivo es la especificación: no lleva estados.

## 0. Antes de empezar (obligatorio)

1. Invocá estas skills con la herramienta Skill, no alcanza con nombrarlas:
   - al empezar: `plan-then-do`, `tool-calling-guard`, `fable-method` y `ponytail`;
   - antes de cerrar: `ponytail-review`.
   La lista vive en [docs/brief.md](brief.md), punto 1.
2. Leé `AGENTS.md`, sobre todo las recetas A, B y C, y [docs/protocolo_ux.md](protocolo_ux.md).
3. Leé entero el modelo a copiar: `clon/omnicad/nucleo/voronoi_organico.py` (función `cascara_organica`).
   - Ya resuelve el campo de distancia (SDF) dentro de cualquier sólido, el paso de grilla y su tope (`_TOPE_GRILLA`).
   - También el mínimo suave (`_min_suave`), el redondeo (`_redondear`) y la malla estanca con `manifold3d.Manifold.level_set`, suavizada con `smooth_out(...).refine(...)`.
   - **Reusá esas piezas; no armes otro motor.**
4. Mirá también `clon/omnicad/timeline/ops_voronoi.py`, `clon/omnicad/api/herramientas_voronoi.py`
   (`create_voronoi`, `create_organic_voronoi`) y `clon/omnicad/ui/comandos/voronoi.py`: la celosía va con la misma
   forma.
5. No instales paquetes: alcanza con `numpy`, `scipy` y `manifold3d`, que ya están en `clon/requirements.txt`.

## 0b. Un solo lugar para todas las celosías (Gerardo, 4/12)

Voronoi 3D (barras, H-120) y Voronoi orgánico (P-262) pasan a ser dos patrones más del mismo comando. Hay **un solo
botón «Celosía»** en Sólido › Crear, en lugar de tres.
- La lista Patrón queda: Voronoi (barras), Voronoi orgánico, Gyroid, Schwarz P, Diamond, Spinodoid, Delaunay y
  Honeycomb deformado.
- Los campos propios de cada patrón van en «Más opciones», con `visible_si=`:
  - Voronoi (barras): puntos, puntos a mano y regularidad;
  - Voronoi orgánico: celdas, tamaño de agujero (%) y suavidad.
- Compatibilidad, sin romper nada:
  - los `.omnicad` viejos con pasos de Voronoi se siguen abriendo y editando (mismo `TIPO` de operación o alias en
    `POR_TIPO`);
  - las herramientas MCP `create_voronoi` y `create_organic_voronoi` siguen andando y llaman a la nueva por dentro;
  - `create_lattice_infill` es la nueva y acepta todos los patrones.
- El código de cada patrón se queda en su archivo: `voronoi.py`, `voronoi_organico.py` y `celosias.py`. Solo se unen
  la tarjeta, la operación y la herramienta.
- Test: un paso de Voronoi guardado con la versión 0.4.0 se abre y recalcula igual con la tarjeta nueva.

## 1. Qué tiene que hacer el usuario

Sólido › Crear › **Celosía**: elige un cuerpo, elige el patrón y la herramienta llena el cuerpo con esa
celosía. Opcionalmente le deja una piel exterior. El resultado es una malla estanca, lista para imprimir, en el
componente del cuerpo, igual que el Voronoi orgánico.

Tarjeta (UX-1…UX-20: máximo 5 campos visibles):

| Campo visible | Tipo | Por defecto |
|---|---|---|
| Cuerpo | Selección | — |
| Patrón | Opciones: Voronoi (barras), Voronoi orgánico, Gyroid, Schwarz P, Diamond, Spinodoid, Delaunay, Honeycomb deformado | Gyroid |
| Tamaño de celda (mm) | Expresión | 10 |
| Espesor (mm) | Expresión | 1,2 |
| Piel exterior (mm) | Expresión (0 = sin piel) | 0 |

«Más opciones»:
- Tipo: Lámina (sheet) o Red (network). Solo en Gyroid, Schwarz P y Diamond.
- Densidad (%), solo en Spinodoid.
- Ángulos del cono θ1, θ2 y θ3, solo en Spinodoid.
- Puntos, solo en Delaunay.
- Amplitud y largo de onda de la deformación, solo en Honeycomb.
- Semilla.
- Suavidad.
- Espesor mínimo imprimible: por defecto, la preferencia `impresion/pared_min_mm` si existe; si no, 0,8.

Cada campo de «Más opciones» se muestra solo con su patrón (`visible_si=`).

## 2. Las fórmulas (SDF con signo: negativo = material)

Coordenadas normalizadas: `X = 2π·x/L`, `Y = 2π·y/L` y `Z = 2π·z/L`, con `L` el tamaño de celda.

| Patrón | Campo `f(X,Y,Z)` |
|---|---|
| Gyroid | `sin X·cos Y + sin Y·cos Z + sin Z·cos X` |
| Schwarz P | `cos X + cos Y + cos Z` |
| Diamond | `sin X·sin Y·sin Z + sin X·cos Y·cos Z + cos X·sin Y·cos Z + cos X·cos Y·sin Z` |

- **Lámina:** `g = |f| − t`. **Red:** `g = f − t`.
- `t` sale del espesor. Para pasar de «espesor en mm» a `t`, dividí el campo por su gradiente:
  `g_mm ≈ g / |∇f| · L/(2π)`. Con eso, `|g_mm| ≤ espesor/2` da una pared de ese espesor.
- Las derivadas de cada `f` son analíticas: escribilas, no uses diferencias finitas.

**Spinodoid** (campo gaussiano al azar):
- `f(x) = √(2/N) · Σᵢ cos(k·nᵢ·x + φᵢ)`, con N ≈ 1000 ondas, `k = 2π/L` y fases φᵢ al azar.
- Cada dirección `nᵢ` se sortea dentro de conos de ángulo θ1, θ2 y θ3 alrededor de los ejes X, Y y Z.
- Con θ = 0 en un eje, ese eje no aporta direcciones.
- Material donde `f ≤ c`, con `c` el cuantil de la densidad pedida sobre la grilla.
- El campo se evalúa por bloques, para no pasar de 1 GB de RAM.

**Delaunay:**
- `scipy.spatial.Delaunay` sobre puntos al azar adentro del cuerpo, con semilla. Se toman las aristas únicas.
- SDF: la distancia a la cápsula más cercana menos `espesor/2`.
- Usá un `cKDTree` sobre los puntos medios de las aristas para mirar solo las aristas cercanas a cada punto.

**Honeycomb deformado:**
- SDF de un panal hexagonal en XY extruido en Z: paredes de espesor `espesor`, distancia al borde del hexágono.
- Antes de evaluar, deformá las coordenadas: `x' = x + A·sin(2π·y/λ)` y `y' = y + A·sin(2π·x/λ)`.

**Combinar con el cuerpo:**
- `celosía ∩ cuerpo`: `max(g, sdf_cuerpo)`.
- Con piel: `min(lo anterior, cáscara de espesor «Piel»)`, igual que la cáscara de `cascara_organica`.
- Usá el mínimo y el máximo suaves de `voronoi_organico.py` (parámetro Suavidad) para que las uniones queden lisas.

## 3. Código (un archivo por capa, como el Voronoi)

1. `clon/omnicad/nucleo/celosias.py`: funciones puras, sin Qt y sin timeline.
   - `campo_tpms(patron, puntos, L)`, `campo_spinodoid(...)`, `campo_delaunay(...)`, `campo_honeycomb(...)`.
   - `relleno_celosia(forma, patron, celda, espesor, piel, **opciones)`, que devuelve la malla estanca.
   - Errores: `raise geo.ErrorGeometria("mensaje claro en español")`.
   - El docstring dice a qué equivale; Fusion no tiene este comando: nTopology y Grasshopper (Dendro o Axolotl) sí.
2. `clon/omnicad/timeline/ops_celosia.py`: `OpCelosia` (receta A), sumada al import del pie de `timeline/operaciones.py`.
3. `clon/omnicad/api/herramientas_celosia.py`: `create_lattice_infill` (receta C).
   - Nombres en inglés, textos en español.
   - Después regenerá la doc: `omnicad tools --markdown --output docs/agentes/herramientas.md`.
4. `clon/omnicad/ui/comandos/celosia.py`: comando con la tarjeta de la sección 1 (receta B).
   - Sumalo a `ui/comandos/__init__.py`.
   - Botón en la cinta, Sólido › Crear, al lado del Voronoi.
   - Ícono en `ui/iconos_extra.py`.
   - Regenerá `scripts/claves_comandos.py`.
5. Si un patrón no anda, queda en gris («No disponible: <motivo>») en `deshabilitado.py`, solo esa opción.

## 4. Tests (`clon/tests/test_celosias.py`, cada uno en menos de 3 s)

Con el cubo de 40 mm, cada patrón:
- da **1 pieza estanca** (manifold válido);
- tiene un volumen en rango: lámina de 1,2 mm con celda de 16 mm → entre 10 % y 35 % del cubo (con 10 mm, Diamond da
  39 %: es el patrón con más superficie, no un error);
- llega a las 6 caras;
- con piel > 0, el volumen sube y las caras quedan cerradas.

Además:
- **Gyroid:** el valor del campo en (0,0,0) y en (L/4, 0, 0) contra la fórmula, con números.
- **Spinodoid:** la densidad pedida del 30 % da entre 25 % y 35 %, y la misma semilla da el mismo volumen.
- **Delaunay:** la cantidad de aristas es la de scipy.
- **Cualquier forma:** una esfera Ø40 y un cilindro Ø30×40 con Gyroid dan 1 pieza estanca.
- **Velocidad:** el cubo de 40 con los valores por defecto tarda ≤ 3 s en la VPS (márcalo `lento` si pasa).
- **API:** `create_lattice_infill` con un patrón inválido da `ok: false` con un mensaje en español.

## 5. Verificar y cerrar

1. Desde `clon/`: `ruff check .` y `../scripts/tests_afectados.py --correr` en verde. Pegá la salida real.
2. Una captura iso de cada patrón, con xvfb en la VPS, en `evidencias/celosias/`. Miralas como un usuario: ¿se ve la
   celosía? ¿Algo encimado o cortado? Comparalas con imágenes de referencia de cada patrón y decí en 1 línea qué se
   parece y qué no.
3. Pegá la lista de control de `docs/protocolo_ux.md` con su evidencia.
4. `PROJECT_LOG.md › Registro`: una entrada de 300 caracteres como mucho. La fila P-263 se borra si quedó todo; si
   no, queda Parcial con lo que falta.
5. Sin commit y sin push: entregá un parche (`git diff > evidencias/P-263.patch`) y un informe de 10 líneas, con los
   hallazgos de `ponytail-review`.
6. Tope: 6 iteraciones por patrón. Si un patrón no sale, queda en gris con su motivo y seguís con el resto.

## 6. Orden sugerido

Gyroid → Schwarz P → Diamond (comparten código) → Delaunay → Honeycomb deformado → Spinodoid.
Cerrá cada patrón con su test antes de pasar al siguiente.
