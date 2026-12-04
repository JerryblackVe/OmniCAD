//! Geometría de B-splines del boceto (B-111, R5 chica): tangente y curvatura en los extremos de una spline de ajuste.
//! Misma cuenta, en el mismo orden, que `restricciones/boceto.py` (`interpolar_spline`, `_de_boor`, `evaluar_bspline`):
//! el solver la pide miles de veces por jacobiano y en Python cada una cuesta ~100 µs.
use numpy::{PyArray2, PyReadonlyArray2};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

/// Índice del tramo [u_k, u_k+1) que contiene t (fuera del dominio, el tramo extremo).
fn tramo(nudos: &[f64], p: usize, n: usize, t: f64) -> usize {
    if t >= nudos[n + 1] {
        let mut k = n;
        while k > p && nudos[k] >= nudos[n + 1] {
            k -= 1;
        }
        return k;
    }
    // bisect_right - 1
    let k = nudos.partition_point(|&u| u <= t).saturating_sub(1);
    k.max(p).min(n)
}

fn de_boor(ctrl: &[[f64; 3]], nudos: &[f64], p: usize, t: f64) -> [f64; 3] {
    let n = ctrl.len() - 1;
    let k = tramo(nudos, p, n, t);
    let mut d: Vec<[f64; 3]> = (0..=p).map(|j| ctrl[j + k - p]).collect();
    for r in 1..=p {
        for j in (r..=p).rev() {
            let i = j + k - p;
            let den = nudos[i + p - r + 1] - nudos[i];
            let a = if den != 0.0 { (t - nudos[i]) / den } else { 0.0 };
            let (anterior, actual) = (d[j - 1], d[j]);
            d[j] = std::array::from_fn(|c| (1.0 - a) * anterior[c] + a * actual[c]);
        }
    }
    d[p]
}

fn ctrl_derivada(ctrl: &[[f64; 3]], nudos: &[f64], p: usize) -> (Vec<[f64; 3]>, Vec<f64>, usize) {
    let q = (0..ctrl.len() - 1)
        .map(|i| {
            let den = nudos[i + p + 1] - nudos[i + 1];
            let f = if den != 0.0 { p as f64 / den } else { 0.0 };
            std::array::from_fn(|c| f * (ctrl[i + 1][c] - ctrl[i][c]))
        })
        .collect();
    (q, nudos[1..nudos.len() - 1].to_vec(), p - 1)
}

/// (C', C'') de una B-spline no racional en t (los pesos valen 1, como en el camino de Python).
fn derivadas(polos: &[[f64; 2]], nudos: &[f64], grado: usize, t: f64) -> ([f64; 2], [f64; 2]) {
    let [_, c1, c2] = evaluar(polos, nudos, grado, None, t, 2);
    (c1, c2)
}

/// [C, C', C''] (hasta `derivadas`; el resto en 0) de una B-spline, racional con `pesos`: `evaluar_bspline` de
/// `boceto_geometria.py` con las mismas cuentas en el mismo orden (da lo mismo bit a bit).
pub(crate) fn evaluar(polos: &[[f64; 2]], nudos: &[f64], grado: usize, pesos: Option<&[f64]>, t: f64, derivadas: usize) -> [[f64; 2]; 3] {
    let mut c: Vec<[f64; 3]> = match pesos {
        Some(w) => polos.iter().zip(w).map(|(q, &wi)| [q[0] * wi, q[1] * wi, wi]).collect(),
        None => polos.iter().map(|q| [q[0], q[1], 1.0]).collect(),
    };
    let (mut k, mut q) = (nudos.to_vec(), grado as isize);
    let mut hs: Vec<[f64; 3]> = Vec::with_capacity(3);
    for orden in 0..=derivadas {
        hs.push(if q >= 0 && !c.is_empty() {
            de_boor(&c, &k, q as usize, t)
        } else {
            [0.0; 3]
        });
        if orden < derivadas {
            if q <= 0 || c.len() < 2 {
                c.clear();
                q = -1;
            } else {
                let (nc, nk, nq) = ctrl_derivada(&c, &k, q as usize);
                c = nc;
                k = nk;
                q = nq as isize;
            }
        }
    }
    hs.resize(3, [0.0; 3]);
    let (a, a1, a2) = (hs[0], hs[1], hs[2]);
    let ws = if a[2] != 0.0 { a[2] } else { 1e-300 };
    let c0 = [a[0] / ws, a[1] / ws];
    let c1 = [(a1[0] - a1[2] * c0[0]) / ws, (a1[1] - a1[2] * c0[1]) / ws];
    let c2 = [
        (a2[0] - 2.0 * a1[2] * c1[0] - a2[2] * c0[0]) / ws,
        (a2[1] - 2.0 * a1[2] * c1[1] - a2[2] * c0[1]) / ws,
    ];
    [c0, c1, c2]
}

/// Los polos (n × 2) y los pesos válidos de una spline de Python (`None` si no hay o no cuadran, como B-605).
fn leer_spline(polos: &PyReadonlyArray2<'_, f64>, nudos: &[f64], grado: usize) -> PyResult<Vec<[f64; 2]>> {
    let a = polos.as_array();
    if a.ncols() != 2 || a.nrows() <= grado || grado < 1 || nudos.len() != a.nrows() + grado + 1 {
        return Err(PyValueError::new_err("Spline mal formada (polos n×2 con n > grado, n + grado + 1 nudos)."));
    }
    Ok((0..a.nrows()).map(|i| [a[[i, 0]], a[[i, 1]]]).collect())
}

fn pesos_validos(pesos: &Option<Vec<f64>>, n: usize) -> Option<&[f64]> {
    pesos.as_deref().filter(|w| !w.is_empty() && w.len() == n)
}

/// R5: `evaluar_bspline(polos, nudos, grado, pesos, t, derivadas)` de Python: [C, C', C''][..=derivadas], igual bit a bit.
/// Rechaza (ValueError) lo que Python evalúa con índices negativos (n ≤ grado) o derivadas > 2: ahí sigue Python.
#[pyfunction]
#[pyo3(signature = (polos, nudos, grado, pesos, t, derivadas = 0))]
pub fn bspline_evaluar(
    polos: Vec<(f64, f64)>,
    nudos: Vec<f64>,
    grado: usize,
    pesos: Option<Vec<f64>>,
    t: f64,
    derivadas: usize,
) -> PyResult<Vec<(f64, f64)>> {
    let n = polos.len();
    if n <= grado || grado < 1 || nudos.len() != n + grado + 1 || derivadas > 2 {
        return Err(PyValueError::new_err("Spline mal formada para Rust."));
    }
    let q: Vec<[f64; 2]> = polos.iter().map(|&(x, y)| [x, y]).collect();
    let r = evaluar(&q, &nudos, grado, pesos_validos(&pesos, n), t, derivadas);
    Ok(r[..=derivadas].iter().map(|p| (p[0], p[1])).collect())
}

/// R5: C(t) de una spline en cada t de `ts` (m × 2), como `evaluar_primitiva(prim, t)[0]` uno por uno.
#[pyfunction]
#[pyo3(signature = (polos, nudos, grado, pesos, ts))]
pub fn bspline_puntos<'py>(
    py: Python<'py>,
    polos: PyReadonlyArray2<'_, f64>,
    nudos: Vec<f64>,
    grado: usize,
    pesos: Option<Vec<f64>>,
    ts: Vec<f64>,
) -> PyResult<Bound<'py, PyArray2<f64>>> {
    let q = leer_spline(&polos, &nudos, grado)?;
    let w = pesos_validos(&pesos, q.len());
    let datos: Vec<Vec<f64>> = ts.iter().map(|&t| evaluar(&q, &nudos, grado, w, t, 0)[0].to_vec()).collect();
    Ok(PyArray2::from_vec2(py, &datos)?)
}

/// R5: `mas_cercano(prim, q)` de una spline: (t, distancia, x, y). Muestras en `ts` (las de `_muestras(prim, 128)`),
/// la más cercana y 60 pasos de sección áurea entre sus vecinas, con las mismas cuentas que Python.
#[pyfunction]
#[pyo3(signature = (polos, nudos, grado, pesos, ts, qx, qy))]
#[allow(clippy::too_many_arguments)]
pub fn bspline_mas_cercano(
    polos: PyReadonlyArray2<'_, f64>,
    nudos: Vec<f64>,
    grado: usize,
    pesos: Option<Vec<f64>>,
    ts: Vec<f64>,
    qx: f64,
    qy: f64,
) -> PyResult<(f64, f64, f64, f64)> {
    let q = leer_spline(&polos, &nudos, grado)?;
    if ts.is_empty() {
        return Err(PyValueError::new_err("Sin muestras."));
    }
    let w = pesos_validos(&pesos, q.len());
    let c = |t: f64| evaluar(&q, &nudos, grado, w, t, 0)[0];
    // `**2` de Python llama a pow() de la libm; LLVM cambiaría powf(2.0) por x*x, que en casos raros redondea distinto.
    let dos = std::hint::black_box(2.0);
    let f = |t: f64| {
        let p = c(t);
        (p[0] - qx).powf(dos) + (p[1] - qy).powf(dos)
    };
    let mut i = 0;
    let mut mejor = f64::INFINITY;
    for (k, &t) in ts.iter().enumerate() {
        let v = f(t);
        if v < mejor {
            (i, mejor) = (k, v);
        }
    }
    let (mut a, mut b) = (ts[i.saturating_sub(1)], ts[(i + 1).min(ts.len() - 1)]);
    let g = (5f64.sqrt() - 1.0) / 2.0;
    let (mut cc, mut d) = (b - g * (b - a), a + g * (b - a));
    let (mut fc, mut fd) = (f(cc), f(d));
    for _ in 0..60 {
        if fc < fd {
            (b, d, fd) = (d, cc, fc);
            cc = b - g * (b - a);
            fc = f(cc);
        } else {
            (a, cc, fc) = (cc, d, fd);
            d = a + g * (b - a);
            fd = f(d);
        }
    }
    let t = (a + b) / 2.0;
    let p = c(t);
    Ok((t, crate::solver::hypot(p[0] - qx, p[1] - qy), p[0], p[1]))
}

/// N_{k-p..k,p}(t) (algoritmo A2.2 de Piegl y Tiller).
fn funciones_base(nudos: &[f64], p: usize, t: f64, k: usize) -> Vec<f64> {
    let mut n = vec![0.0; p + 1];
    n[0] = 1.0;
    let (mut izq, mut der) = (vec![0.0; p + 1], vec![0.0; p + 1]);
    for j in 1..=p {
        izq[j] = t - nudos[k + 1 - j];
        der[j] = nudos[k + j] - t;
        let mut salvado = 0.0;
        for r in 0..j {
            let den = der[r + 1] + izq[j - r];
            let temp = if den != 0.0 { n[r] / den } else { 0.0 };
            n[r] = salvado + der[r + 1] * temp;
            salvado = izq[j - r] * temp;
        }
        n[j] = salvado;
    }
    n
}

/// Parámetro 0-1 de cada punto de ajuste (largo de cuerda acumulado).
fn parametros_cuerda(q: &[[f64; 2]]) -> Vec<f64> {
    let m = q.len() - 1;
    let mut cuerdas: Vec<f64> = (1..=m)
        .map(|i| (q[i][0] - q[i - 1][0]).hypot(q[i][1] - q[i - 1][1]))
        .collect();
    let mut total: f64 = cuerdas.iter().sum();
    if total < 1e-12 {
        cuerdas = vec![1.0; m];
        total = m as f64;
    }
    let piso = total * 1e-9;
    cuerdas.iter_mut().for_each(|c| *c = c.max(piso));
    let total: f64 = cuerdas.iter().sum();
    let mut ub = vec![0.0];
    for c in cuerdas {
        ub.push(ub[ub.len() - 1] + c / total);
    }
    *ub.last_mut().unwrap() = 1.0;
    ub
}

/// Resuelve A·X = B (2 columnas) por eliminación con pivoteo parcial; None si A es singular.
fn resolver(mut a: Vec<Vec<f64>>, mut b: Vec<[f64; 2]>) -> Option<Vec<[f64; 2]>> {
    let n = a.len();
    for col in 0..n {
        let mut piv = col;
        for f in col + 1..n {
            if a[f][col].abs() > a[piv][col].abs() {
                piv = f;
            }
        }
        if a[piv][col] == 0.0 {
            return None;
        }
        a.swap(col, piv);
        b.swap(col, piv);
        for f in col + 1..n {
            let m = a[f][col] / a[col][col];
            if m != 0.0 {
                let (arriba, abajo) = a.split_at_mut(f);
                for (x, y) in abajo[0][col..n].iter_mut().zip(&arriba[col][col..n]) {
                    *x -= m * y;
                }
                b[f][0] -= m * b[col][0];
                b[f][1] -= m * b[col][1];
            }
        }
    }
    for f in (0..n).rev() {
        for c in f + 1..n {
            let (x, y) = (b[c][0], b[c][1]);
            b[f][0] -= a[f][c] * x;
            b[f][1] -= a[f][c] * y;
        }
        b[f][0] /= a[f][f];
        b[f][1] /= a[f][f];
    }
    Some(b)
}

/// Spline de ajuste ABIERTA (sin manijas) por los puntos `pts` (m+1 × 2): devuelve (C', C'') al inicio y (C', C'') al
/// final, respecto del parámetro 0-1: (d1x, d1y, d2x, d2y, d1x, d1y, d2x, d2y). Error si el sistema es singular (Python
/// resuelve entonces por mínimos cuadrados).
#[pyfunction]
pub fn spline_extremos(
    pts: PyReadonlyArray2<'_, f64>,
    grado: usize,
) -> PyResult<Extremos> {
    let a = pts.as_array();
    if a.ncols() != 2 || a.nrows() < 2 || grado < 1 {
        return Err(PyValueError::new_err("Una spline necesita 2+ puntos (m×2) y grado ≥ 1."));
    }
    let q: Vec<[f64; 2]> = (0..a.nrows()).map(|i| [a[[i, 0]], a[[i, 1]]]).collect();
    let d = extremos(&q, grado).ok_or_else(|| PyValueError::new_err("Sistema singular."))?;
    Ok((d[0], d[1], d[2], d[3], d[4], d[5], d[6], d[7]))
}

/// `spline_extremos` sin Python: None si el sistema es singular.
fn extremos(q: &[[f64; 2]], grado: usize) -> Option<[f64; 8]> {
    let (polos, nudos, p) = interpolar(q, grado, &[])?;
    Some(extremos_de(&polos, &nudos, p))
}

/// (C', C'') al inicio y al final del dominio de una B-spline no racional.
pub(crate) fn extremos_de(polos: &[[f64; 2]], nudos: &[f64], p: usize) -> [f64; 8] {
    let (t0, t1) = (nudos[p], nudos[nudos.len() - p - 1]);
    let (a1, a2) = derivadas(polos, nudos, p, t0);
    let (b1, b2) = derivadas(polos, nudos, p, t1);
    [a1[0], a1[1], a2[0], a2[1], b1[0], b1[1], b2[0], b2[1]]
}

/// Condición exacta en un punto de ajuste (manija): (índice, C', C'' o nada), respecto del parámetro 0-1.
type Derivada = (usize, [f64; 2], Option<[f64; 2]>);

/// (polos, nudos, grado) de la spline de ajuste abierta por `q` (`interpolar_spline`), con las condiciones `der` de sus
/// manijas; None si el sistema es singular. La usan `extremos` y la cinta del solver.
pub(crate) fn interpolar(q: &[[f64; 2]], grado: usize, der: &[Derivada]) -> Option<(Vec<[f64; 2]>, Vec<f64>, usize)> {
    let m = q.len() - 1;
    let ub = parametros_cuerda(q);
    let extra: Vec<(f64, usize, [f64; 2])> = der
        .iter()
        .filter(|d| d.0 <= m)
        .flat_map(|&(i, d1, d2)| [Some((ub[i], 1, d1)), d2.map(|v| (ub[i], 2, v))])
        .flatten()
        .collect();
    let n = m + extra.len();
    let p = grado.min(n);
    let mut ua = ub.clone();
    ua.extend(extra.iter().map(|e| e.0));
    ua.sort_by(f64::total_cmp);
    let mut nudos = vec![0.0; p + 1];
    nudos.extend((1..=n - p).map(|j| ua[j..j + p].iter().sum::<f64>() / p as f64));
    nudos.extend(vec![1.0; p + 1]);
    let mut matriz = vec![vec![0.0; n + 1]; n + 1];
    let filas = ub.iter().map(|&u| (u, 0)).chain(extra.iter().map(|e| (e.0, e.1)));
    for (fila, (u, orden)) in filas.enumerate() {
        let k = tramo(&nudos, p, n, u);
        for (j, v) in base_derivada(&nudos, p, u, k, orden).into_iter().enumerate() {
            matriz[fila][k - p + j] = v;
        }
    }
    let mut b = q.to_vec();
    b.extend(extra.iter().map(|e| e.2));
    let polos = resolver(matriz, b)?;
    Some((polos, nudos, p))
}

/// La cúbica de ajuste cerrada por `q` (que ya repite el primero al final): C1 en la costura (`interpolar_spline`).
fn interpolar_cerrada(q: &[[f64; 2]]) -> Option<(Vec<[f64; 2]>, Vec<f64>, usize)> {
    let m = q.len() - 1;
    let ub = parametros_cuerda(q);
    let (p, n) = (3usize, m + 2);
    let mut nudos = vec![0.0; 4];
    nudos.extend_from_slice(&ub[1..m]);
    nudos.extend([1.0; 4]);
    let (mut a, mut b) = (vec![vec![0.0; n + 1]; n + 1], vec![[0.0; 2]; n + 1]);
    for (fila, (&u, punto)) in ub.iter().zip(q).enumerate() {
        let k = tramo(&nudos, p, n, u);
        for (j, v) in funciones_base(&nudos, p, u, k).into_iter().enumerate() {
            a[fila][k - p + j] = v;
        }
        b[fila] = *punto;
    }
    let den = ub[1] + 1.0 - ub[m - 1];
    let d = [(q[1][0] - q[m - 1][0]) / den, (q[1][1] - q[m - 1][1]) / den];
    let (f0, f1) = (p as f64 / nudos[p + 1], p as f64 / (1.0 - nudos[n]));
    (a[m + 1][0], a[m + 1][1], b[m + 1]) = (-f0, f0, d);
    (a[m + 2][n - 1], a[m + 2][n], b[m + 2]) = (-f1, f1, d);
    Some((resolver(a, b)?, nudos, p))
}

/// RS-R4: (polos, nudos, grado) de la spline de ajuste que describe la cinta del solver (`_Sistema._ospline`). `tipo`:
/// 2 cúbica o 3 quíntica, +4 cerrada, +8 con manijas. `o`: con manijas, primero cuántas; después los puntos (x, y) y,
/// por manija, (punta x, punta y, índice del punto, 1 si tiene curvatura, curvatura). Lo mismo que `primitivas_entidad`
/// con `_derivadas_manijas`. None si el sistema es singular o la descripción no cierra.
pub(crate) fn interpolar_lado(tipo: u32, o: &[f64]) -> Option<(Vec<[f64; 2]>, Vec<f64>, usize)> {
    let (quintica, cerrada, con_manijas) = (tipo & 3 == 3, tipo & 4 != 0, tipo & 8 != 0);
    let (nm, o) = if con_manijas { (*o.first()? as usize, &o[1..]) } else { (0, o) };
    let np = o.len().checked_sub(5 * nm)?;
    if np < 4 || np % 2 != 0 {
        return None;
    }
    let mut q: Vec<[f64; 2]> = o[..np].as_chunks::<2>().0.to_vec();
    let mut der: Vec<Derivada> = Vec::new();
    for h in o[np..].as_chunks::<5>().0 {
        let i = h[2] as usize;
        let [fx, fy] = *q.get(i)?;
        let (ex, ey) = (h[0], h[1]);
        let largo = crate::solver::hypot(ex - fx, ey - fy);
        if largo < 1e-12 {
            continue;
        }
        let f = escala_manija(&q, i, [(ex - fx) / largo, (ey - fy) / largo], quintica)?;
        let d1 = [(ex - fx) * f, (ey - fy) * f];
        let largo = largo * f;
        let d2 = (h[3] != 0.0).then(|| [-h[4] * largo * d1[1], h[4] * largo * d1[0]]);
        der.retain(|d| d.0 != i); // como el dict de Python: la última manija de un punto manda
        der.push((i, d1, d2));
    }
    der.sort_by_key(|d| d.0);
    let cerrar = cerrada && q.len() >= 3;
    if cerrar {
        q.push(q[0]);
    }
    match (quintica, cerrar) {
        (true, _) => interpolar_quintica(&q, cerrar, &der),
        (false, true) => interpolar_cerrada(&q),
        (false, false) => interpolar(&q, 3, &der),
    }
}

/// `escala_manija`: |C'| por mm de manija en el punto i, con la manija en `dir` (unitaria). None si la quíntica sin
/// manijas (la de la caja) es singular.
fn escala_manija(q: &[[f64; 2]], i: usize, dir: [f64; 2], quintica: bool) -> Option<f64> {
    let m = q.len() - 1;
    if !quintica {
        return Some(m as f64);
    }
    let t = parametros_quintica(q);
    let (mut largo, mut suma, mut dt) = (0.0, [0.0; 2], 0.0);
    for a in [i as isize - 1, i as isize] {
        if 0 <= a && (a as usize) < m {
            let a = a as usize;
            let d = [q[a + 1][0] - q[a][0], q[a + 1][1] - q[a][1]];
            largo += 3.0 * crate::solver::hypot(d[0], d[1]);
            suma = [suma[0] + d[0], suma[1] + d[1]];
            dt += t[a + 1] - t[a];
        }
    }
    let polos = interpolar_quintica(q, false, &[])?.0;
    let (mut lo, mut hi) = ([f64::INFINITY; 2], [f64::NEG_INFINITY; 2]);
    for p in &polos {
        for c in 0..2 {
            lo[c] = lo[c].min(p[c]);
            hi[c] = hi[c].max(p[c]);
        }
    }
    let (ancho, alto) = (hi[0] - lo[0], hi[1] - lo[1]);
    let caja = crate::solver::hypot(ancho, alto).max(C_SUMA_CAJA * (ancho + alto)); // `_caja_natural`
    if caja < 1e-12 {
        return Some(m as f64);
    }
    Some(K_MANIJA / caja * (largo - (suma[0] * dir[0] + suma[1] * dir[1])) / dt)
}

const K_MANIJA: f64 = 4.8023; // `_K_MANIJA` de `boceto_geometria.py`
const C_SUMA_CAJA: f64 = 0.8042; // `_C_SUMA_CAJA`

/// Derivada d-ésima de N_{k-p..k,p}(t) (como `_base_derivada` de `boceto_geometria.py`).
fn base_derivada(nudos: &[f64], p: usize, t: f64, k: usize, d: usize) -> Vec<f64> {
    if d == 0 {
        return funciones_base(nudos, p, t, k);
    }
    if d > p {
        return vec![0.0; p + 1];
    }
    let mut baja = vec![0.0];
    baja.extend(base_derivada(nudos, p - 1, t, k, d - 1));
    baja.push(0.0);
    (0..=p)
        .map(|j| {
            let i = k - p + j;
            let (d1, d2) = (nudos[i + p] - nudos[i], nudos[i + p + 1] - nudos[i + 1]);
            let a = if d1 != 0.0 { baja[j] / d1 } else { 0.0 };
            let b = if d2 != 0.0 { baja[j + 1] / d2 } else { 0.0 };
            p as f64 * (a - b)
        })
        .collect()
}

/// Gauss-Legendre de 6 puntos (exacta para |C^(k)|² de una quíntica), como `np.polynomial.legendre.leggauss(6)`.
const GAUSS: [(f64, f64); 6] = [
    (-0.932_469_514_203_152, 0.171_324_492_379_170_3),
    (-0.661_209_386_466_264_5, 0.360_761_573_048_138_6),
    (-0.238_619_186_083_196_9, 0.467_913_934_572_691),
    (0.238_619_186_083_196_9, 0.467_913_934_572_691),
    (0.661_209_386_466_264_5, 0.360_761_573_048_138_6),
    (0.932_469_514_203_152, 0.171_324_492_379_170_3),
];
const PESOS_ENERGIA: [f64; 4] = [0.0, 1.0, 0.039_062_497_620_798_24, 0.008];

/// (nudos, 2H) de la energía de la quíntica.
type Energia = (Vec<f64>, Vec<Vec<f64>>);

/// (C' y C'' al inicio, C' y C'' al final) de una spline, como tupla para Python.
type Extremos = (f64, f64, f64, f64, f64, f64, f64, f64);

thread_local! {
    /// (nudos, 2H) por cantidad de segmentos: solo dependen de m (como el `lru_cache` de Python).
    static ENERGIA: std::cell::RefCell<std::collections::HashMap<usize, Energia>> = Default::default();
}

/// (nudos uniformes con 5 tramos por segmento, 2H = gradiente de Σ w_k ∫|C^(k)|²), como `_energia_quintica`.
fn energia_quintica(m: usize) -> (Vec<f64>, Vec<Vec<f64>>) {
    let (p, tramos) = (5usize, 5 * m);
    let mut nudos = vec![0.0; p];
    nudos.extend((0..tramos).map(|j| j as f64 / tramos as f64));
    nudos.extend(vec![1.0; p + 1]);
    let n = nudos.len() - p - 1;
    let mut h = vec![vec![0.0; n]; n];
    for s in 0..tramos {
        let (a0, a1) = (nudos[p + s], nudos[p + s + 1]);
        for &(x, w) in &GAUSS {
            let (u, jac) = (0.5 * (a0 + a1 + (a1 - a0) * x), 0.5 * (a1 - a0) * w);
            for (orden, &peso) in PESOS_ENERGIA.iter().enumerate().skip(1) {
                let b = base_derivada(&nudos, p, u, p + s, orden);
                for i in 0..=p {
                    for j in 0..=p {
                        h[s + i][s + j] += 2.0 * peso * jac * b[i] * b[j];
                    }
                }
            }
        }
    }
    (nudos, h)
}

/// SOLVER-FUSION: como `spline_extremos`, para la spline de ajuste quíntica de Fusion (B-463, `_quintica_fusion` de
/// `boceto_geometria.py`, método de BauhausCM10.dll): abierta y sin manijas. Nombre aparte: un módulo viejo no la trae y el
/// solver cae a Python (con `spline_extremos(pts, 5)` haría una spline de interpolación de otro grado, sin avisar).
/// Resuelve denso: el solver la usa solo hasta `PUNTOS_QUINTICA_RUST` puntos; con más, rige la dispersa de Python.
#[pyfunction]
pub fn spline_quintica_extremos(pts: PyReadonlyArray2<'_, f64>) -> PyResult<Extremos> {
    let a = pts.as_array();
    if a.ncols() != 2 || a.nrows() < 2 {
        return Err(PyValueError::new_err("Una spline necesita 2+ puntos (m×2)."));
    }
    let q: Vec<[f64; 2]> = (0..a.nrows()).map(|i| [a[[i, 0]], a[[i, 1]]]).collect();
    let d = extremos_quintica(&q).ok_or_else(|| PyValueError::new_err("Sistema singular."))?;
    Ok((d[0], d[1], d[2], d[3], d[4], d[5], d[6], d[7]))
}

/// `spline_quintica_extremos` sin Python (la usa también la cinta del solver): None si el sistema es singular.
fn extremos_quintica(q: &[[f64; 2]]) -> Option<[f64; 8]> {
    let (polos, nudos, p) = interpolar_quintica(q, false, &[])?;
    Some(extremos_de(&polos, &nudos, p))
}

/// Parámetros centrípetos regularizados de la quíntica (`parametros_cuerda(Q, 5)`).
fn parametros_quintica(q: &[[f64; 2]]) -> Vec<f64> {
    let m = q.len() - 1;
    let mut cuerdas: Vec<f64> = (1..=m)
        .map(|i| ((q[i][0] - q[i - 1][0]).hypot(q[i][1] - q[i - 1][1]) / 10.0 + 1.1 / (5 * m) as f64).sqrt())
        .collect();
    let mut total: f64 = cuerdas.iter().sum();
    if total < 1e-12 {
        cuerdas = vec![1.0; m];
        total = m as f64;
    }
    let piso = total * 1e-9;
    cuerdas.iter_mut().for_each(|c| *c = c.max(piso));
    let total: f64 = cuerdas.iter().sum();
    let mut ub = vec![0.0];
    for c in &cuerdas {
        ub.push(ub[ub.len() - 1] + c / total);
    }
    *ub.last_mut().unwrap() = 1.0;
    ub
}

/// (polos, nudos, 5) de la quíntica de ajuste de Fusion por `q` (`_quintica_fusion`), resuelta densa; None si es
/// singular. `cerrar`: `q` ya repite el primero al final y la costura lleva las derivadas 1.ª a 4.ª iguales; `der`: las
/// condiciones de las manijas.
pub(crate) fn interpolar_quintica(q: &[[f64; 2]], cerrar: bool, der: &[Derivada]) -> Option<(Vec<[f64; 2]>, Vec<f64>, usize)> {
    let (m, p) = (q.len() - 1, 5usize);
    let ub = parametros_quintica(q);
    let (nudos, h2) = ENERGIA.with(|c| c.borrow_mut().entry(m).or_insert_with(|| energia_quintica(m)).clone());
    let n = nudos.len() - p - 1;
    // filas de A (n columnas) y de B: los puntos, las manijas y la costura
    let mut filas: Vec<(Vec<f64>, [f64; 2])> = Vec::new();
    let condiciones = ub.iter().zip(q).map(|(&u, &v)| (u, 0, v))
        .chain(der.iter().filter(|d| d.0 <= m).flat_map(|&(i, d1, d2)| [Some((ub[i], 1, d1)), d2.map(|v| (ub[i], 2, v))]).flatten());
    for (u, orden, v) in condiciones {
        let k = tramo(&nudos, p, n - 1, u);
        let mut a = vec![0.0; n];
        a[k - p..=k].copy_from_slice(&base_derivada(&nudos, p, u, k, orden));
        filas.push((a, v));
    }
    if cerrar {
        for orden in 1..=4 {
            let mut a = vec![0.0; n];
            a[..=p].copy_from_slice(&base_derivada(&nudos, p, 0.0, p, orden));
            for (c, v) in base_derivada(&nudos, p, 1.0, n - 1, orden).into_iter().enumerate() {
                a[n - p - 1 + c] -= v;
            }
            filas.push((a, [0.0; 2]));
        }
    }
    let tam = n + filas.len();
    let mut k_mat = vec![vec![0.0; tam]; tam];
    for (fila, h) in k_mat.iter_mut().zip(&h2) {
        fila[..n].copy_from_slice(h);
    }
    let h_max = h2.iter().flatten().fold(0.0f64, |acc, v| acc.max(v.abs()));
    let mut d = vec![[0.0; 2]; tam];
    for (f, (a, v)) in filas.into_iter().enumerate() {
        let escala = h_max / a.iter().fold(0.0f64, |acc, v| acc.max(v.abs())); // filas a la escala de H
        for (j, x) in a.into_iter().enumerate() {
            if x != 0.0 {
                k_mat[n + f][j] = x * escala;
                k_mat[j][n + f] = x * escala;
            }
        }
        d[n + f] = [v[0] * escala, v[1] * escala];
    }
    let mut sol = resolver(k_mat, d)?;
    sol.truncate(n);
    Some((sol, nudos, p))
}
