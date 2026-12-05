# Plan: B-1056, dibujar en 3D enganchado a cualquier punto del modelo (como Fusion)

Pedido de Gerardo (5/12), con 2 videos. Para OpenCode, con un modelo gratis. La fila está en
`docs/seguimiento/bugs.md`. Este archivo es la especificación: no lleva estados.

## 0. Antes de empezar (obligatorio)

1. Invocá con la herramienta Skill las skills de [docs/brief.md](brief.md), punto 1: al empezar `plan-then-do`,
   `tool-calling-guard`, `fable-method` y `ponytail`; antes de cerrar, `ponytail-review`.
2. Leé `AGENTS.md` y [docs/protocolo_ux.md](protocolo_ux.md). Antes de arreglar, leé la ayuda de Fusion (regla 6):
   `scripts/fusion_docs.py buscar "3D sketch"`, `"Line"` y `"Loft centerline"`.
3. Los archivos que vas a mirar:
   - `clon/omnicad/restricciones/inferencia.py`: puntos de enganche. Hoy solo usa los del boceto activo (línea 87).
   - `clon/omnicad/restricciones/boceto3d.py` y `clon/omnicad/api/herramientas_boceto3d.py`: `draw_line_3d` e
     `infer_sketch_snap_3d`.
   - `clon/omnicad/ui/editor_boceto_proyeccion.py` y `clon/omnicad/ui/modo_boceto.py`: la casilla «Boceto 3D» de la
     paleta y la capa `boceto3d`.
   - `clon/omnicad/api/herramientas_solido.py:617`: `loft`, con `center_line` y `rails`.
4. No instales paquetes. Pruebas con eventos simulados, nunca con el cursor real (`omnicad-test`, sección 4b).

## 1. Qué tiene que poder hacer el usuario (copiado del video de Fusion)

El video usa dos centros de círculos, pero el ejemplo no es el límite: la Línea (y toda herramienta de dibujo
del boceto) se engancha a **cualquier punto de referencia** visible del modelo, sea del boceto que sea:
- de otros bocetos: puntos sueltos, extremos y puntos medios de líneas y arcos, centros de círculos, arcos y
  elipses, puntos de spline y el centro de un polígono;
- de los cuerpos: vértices, puntos medios de aristas y centros de aristas circulares (agujeros, bordes);
- de construcción: el origen, los puntos de construcción y los ejes, y los puntos de un plano;
- también **sobre** una curva o una cara (un punto que queda apoyado sobre ella), como en Fusion.

Cuál de estos engancha Fusion en un boceto 3D, y con qué prioridad cuando hay varios cerca, se saca de su ayuda
(sección 0, punto 2): no lo inventes. Lo que Fusion no engancha, no se agrega.


1. Hay dos círculos, cada uno en su boceto y en planos distintos.
2. Crea un boceto nuevo y marca «Boceto 3D» en la paleta.
3. Con Línea, hace clic en el centro del primer círculo: el punto **se resalta** y la línea se engancha. Hace clic
   en un punto intermedio y después en el centro del otro círculo, que también se engancha. Lo mismo con cualquier
   punto de la lista de arriba.
4. Termina el boceto y queda una polilínea 3D unida a los dos centros. Si un círculo se mueve, la línea lo sigue.
5. Solevación entre los dos círculos, con esa línea como guía (`center_line`), da **un sólido válido**.

**Sin «Boceto 3D»:** dos clics nunca dejan el boceto vacío. Si el punto de otro boceto no está en el plano, se
proyecta, como en Fusion con la proyección automática; si no, el segmento se dibuja en el plano donde cae el clic.
Lo que hace Fusion, leelo en su ayuda: no lo inventes.

## 2. Pasos, cada uno con su test antes del siguiente

1. **Reproducir por API:**
   - círculo de radio 20 en XY, en el origen;
   - plano de desfase a Z = 100 y círculo de radio 20 en (100, 0);
   - un tercer boceto con `infer_sketch_snap_3d` cerca de cada centro.
   Hoy no devuelve los centros de los otros bocetos: el test tiene que fallar antes del arreglo.
2. **Enganche en 3D:** en «Boceto 3D», los candidatos suman **todos los puntos de la lista de la sección 1**, de
   los bocetos, cuerpos y elementos de construcción visibles, en coordenadas del mundo. Un test por familia: un
   punto de otro boceto, un vértice de cuerpo, el centro de un agujero y el origen. El punto enganchado queda ligado a su
   origen, igual que una geometría incluida (`include_3d_geometry`), para que siga los cambios.
3. **Los dos clics del video:** reproducí con eventos simulados dos clics de Línea sobre esos centros en un boceto
   2D sobre YZ. Encontrá por qué no queda ningún segmento y arreglalo en la causa.
4. **Resaltado:** al pasar el cursor, cualquier punto de la lista se resalta (con su tipo: «Centro», «Extremo»,
   «Vértice», «Punto medio»), igual que los del boceto activo.
5. **Solevación con la línea como guía:** test de punta a punta con la polilínea del paso 2. Tiene que dar 1 sólido,
   `geo.es_valida`, un volumen en rango y la caja que esperás. Si `loft` no toma una polilínea 3D como
   `center_line`, ese es el arreglo de este paso.
6. **MCP y CLI (regla 10):** lo nuevo sale por `infer_sketch_snap_3d`, `draw_line_3d` y `loft`; documentá los
   parámetros nuevos y regenerá la doc con `omnicad tools --markdown --output docs/agentes/herramientas.md`.

## 3. Verificar y cerrar

1. Desde `clon/`: `ruff check .` y `../scripts/tests_afectados.py --correr` en verde. Pegá la salida real. Si elige
   más de 15 grupos, corré los tests del ítem y los de los archivos que importan directo lo que tocaste (regla 4).
2. Lista de control de `docs/protocolo_ux.md` con evidencia. Una captura en Windows a 100 % del resaltado del centro
   y del tubo de la Solevación, comparadas con los videos de Gerardo:
   - `C:/Users/mosos/Videos/2026-12-05 10-12-59.mp4` (OmniCAD hoy);
   - `C:/Users/mosos/Videos/2026-12-05 10-16-44.mp4` (Fusion).
   Decí en 1 línea qué se parece y qué no.
3. La fila B-1056 se borra si quedó todo. Una entrada en el Registro de `PROJECT_LOG.md` (300 caracteres como
   mucho) y una línea en `CHANGELOG.md` › «No publicada».
4. Sin commit y sin push: entregá `git diff > evidencias/B-1056.patch` y un informe de 10 líneas con los hallazgos
   de `ponytail-review`.
5. Tope: 6 iteraciones por paso. Si un paso no sale, la fila sigue abierta y dice qué falta.
