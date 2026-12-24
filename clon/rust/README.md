# Cálculos nativos

Un módulo PyO3 opcional (`omnicad._rs`, fuentes en `src/`). Python conserva la escena y OpenCascade; Rust recibe y
devuelve arrays. Sin módulo compilado se usa la referencia Python. `OMNICAD_SIN_RUST=1` la fuerza para comparar.

- **Miniaturas del Explorador** (`miniatura/`, H-112): crate aparte, DLL `IThumbnailProvider` que lee `miniatura.png`
  del `.omnicad` con topes. Se compila con `cargo build --release` dentro de `miniatura/` y se instala con
  `omnicad miniaturas instalar` (HKCU).
- **Render** (`src/lib.rs`): rasterización, sombras y oclusión ambiental para `get_viewport_image` y el render local.
- **Perfiles de un boceto** (`src/perfiles.rs`, BOC-28): `arreglo_planar` calcula intersecciones, grafo planar, lazos y
  regiones de las curvas del boceto (líneas, círculos, arcos y B-splines) y devuelve, por perfil, área, centroide, caja,
  firma, los tramos de curva de su borde y un punto interior seguro (P-183: sin armar ni mallar la cara; NaN si no hay). Python arma la cara exacta de OpenCascade al pedirla
  (`nucleo/perfiles.py` › `_fabrica_caras`), sin `Splitter`. Si no puede certificar el resultado (cruces tangentes, curvas
  superpuestas, autocruces (no la horquilla de una cónica: P-183), elipses, un extremo libre a menos de 1e-4 mm de otra curva) devuelve error y rige el
  `Splitter` de siempre. Equivale al `Splitter` salvo en triples puntos casi concurrentes (< 1e-4 mm), donde éste funde
  con su tolerancia y el arreglo no: `tests/test_boc28_rust.py`. Pruebas de Rust: `cargo test`.
- **Extremos de splines de ajuste** (`src/spline.rs`, R5 y SOLVER-FUSION): `spline_extremos` (cúbica) y
  `spline_quintica_extremos` (la quíntica de Fusion, B-463): tangente y curvatura en las puntas para el jacobiano del
  solver. Sin ellas (módulo viejo) rige Python; paridad en `tests/test_solver_splines.py`.
- **Zstandard del `.f3d`** (`src/zstd.rs`, RS-R1): `zstd_descomprimir(datos, tope)` con el crate `ruzstd`; mismos bytes y errores que
  `io_archivos/zstd_puro.py` (respaldo), con tope de salida contra zip bombs. Lo llama `zstd_puro.descomprimir`.
- **Unir vértices de una malla** (`src/malla.rs`, P-239): `unir_vertices(puntos N×3)` → (vértices distintos en orden de primera
  aparición, índice de cada punto), con una tabla hash abierta; -0,0 cuenta como 0,0. Lo usa `nucleo/malla.py` ›
  `Malla.desde_triangulos` (Insertar malla: STL, OBJ, 3MF, PLY); respaldo numpy `_unir_vertices`. 6 M de puntos: ~0,1 s
  contra 1,9 s (lexsort) y 4,8 s (el `np.unique` de antes). Paridad: `tests/test_p239_apertura_malla.py`.
- **Términos del solver de bocetos** (`src/solver.rs`, P-10b-f, R4): clase `CintaBoceto` con `residuos(x)` y `jacobiano(x, h, out=None)` (con `out`, lo escribe en ese bloque).
  `restricciones/solver.py` describe cada término al armarlo (`_Sistema._c`); si todos están descritos (líneas, puntos,
  círculos, arcos, cotas, patrones), los residuos y el jacobiano salen de Rust con las mismas cuentas y las mismas
  diferencias finitas (`math.hypot` copiado bit a bit); también tangencias (línea–arco, línea–círculo, círculo–círculo)
  y tangencia o curvatura con splines de ajuste abiertas (`TANG`, `CURV`, `extremo`); punto sobre spline, distancia y
  cota de distancia a un círculo o arco (al centro, `DIST` y `DSIG`; al borde, `BORDE`); perpendicular a spline (`SPT`, `SDIST`, `SPERP`: Rust interpola la spline, iguales a Python con tolerancia 1e-6 mm,
  no bit a bit); polígono regular (`ROT` y `TLA`, B-994) y desfases de rectas y arcos (`SEPV`, `SEP2`, `DESL`, `DESC`); elipses (`ELI`, `ELN`,
  `ELT`, `ELA`) y desfases de elipses (`ELD`, `EDES`); punto medio de un arco (`PMA`, la ranura total); lo demás (splines cerradas o con manijas, desfases con madre
  spline, tangencias de contacto general con elipses o splines), Python.
  Arrastrar el polígono de 24: 8,3 → 2,5 ms por evento. Paridad 1e-9 contra la referencia grabada: `tests/test_p10bf_solver_rust.py`.
- **Splines del boceto** (`src/spline.rs`, R5): `bspline_evaluar` (detrás de `evaluar_bspline`: C, C' y C''), `bspline_puntos` y
  `bspline_mas_cercano` (de Boor racional, sección áurea; detrás de `boceto_geometria._con_rust`), igual bit a bit:
  `tests/test_r5_spline_rust.py`.
- **Curva bajo el cursor** (`src/golpe.rs`, R9): `segmentos_cercanos(s, x, y, radio)` filtra y ordena los segmentos en px
  para `_curva_cercana`, con respaldo numpy: `tests/test_r9_hover_rust.py`.
- **BVH de triángulos** (`src/bvh.rs`, RS-R3): clase `Bvh(triángulos)` y `primer_choque(orígenes, direcciones, eps, det_abs,
  det_rel)`: el primer triángulo que corta cada rayo, en lote y sin el GIL. Lo usan `nucleo/revision.py` (`primer_choque`,
  `espesores`) y `ui/visor3d.py` / `ui/render.py` (picking), que guardan un BVH por cuerpo; respaldo numpy. Banco antes/después:
  `scripts/bench_nativo.py`. No se agregó `rayon`: con un hilo, 2000 rayos a 251 k triángulos tardan menos de 5 ms.

Con Rust y maturin **ya autorizados e instalados**, desde esta carpeta:

```powershell
../.venv/Scripts/python.exe -m maturin develop --release
cargo clippy -- -D warnings
cargo test
```

Paridad: desde `clon/`, `.venv/Scripts/python.exe -m pytest tests/test_render_nativo.py -q`.
Las pruebas nativas se saltean si el módulo no está instalado. PyInstaller descubre `omnicad._rs` como
submódulo del paquete y lleva el `.pyd`: la máquina donde se ejecuta la app no necesita Rust ni maturin.
`Cargo.lock` fija las dependencias de compilación; `target/` y el binario quedan fuera de git.

Base y resultados de T-18: `docs/auditorias/informe_tortura_2026-10-17.md`.
