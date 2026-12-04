//! P-10b-f (R4): términos del solver de bocetos y su jacobiano. `restricciones/solver.py` describe cada término que
//! sabe pasar (`_Sistema._c`) y acá se evalúa con las MISMAS cuentas, en el mismo orden. El jacobiano es el mismo de
//! `_jacobiano` (diferencias finitas hacia adelante con el paso h), así los resultados no cambian: lo que cambia es que
//! no se llama a una función de Python por término y por columna. Un término sin descripción deja el sistema en Python.
use numpy::ndarray::Array2;
use numpy::{IntoPyArray, PyArray1, PyArray2, PyReadonlyArray1};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

// Mismos códigos que `solver.py` (_DIF, _DIST, ...).
const DIF: u8 = 0; // s·(a − b) − v
const DIST: u8 = 1; // |p1 − p2| − v
const DIST2: u8 = 2; // |p1 − p2| − |p3 − p4|
const DSIG: u8 = 3; // s·(distancia con signo de p a la recta ab) − v
const PARPERP: u8 = 4; // paralela (k=1) o perpendicular (k=0), en mm
const MEDIO: u8 = 5; // q − (a + b)/2
const SIMET: u8 = 6; // 2 filas: el medio de a–c sobre la recta, a–c perpendicular a ella
const ROT: u8 = 7; // 2 filas: p girado (cos, sen) alrededor de o, menos q
const RK: u8 = 8; // k·R − v
const RDIF: u8 = 9; // R1 − R2
const PCIRC: u8 = 10; // |p − c| − R
const ANG: u8 = 11; // (ángulo entre las dos líneas − v)·escala
const TANG: u8 = 12; // tangentes paralelas en dos extremos de línea, arco o spline de ajuste (G1)
const CURV: u8 = 13; // 2 filas: G1 y curvaturas opuestas en esos extremos (G2)
const TPERP: u8 = 14; // la línea ab perpendicular al radio o–q
const TLA: u8 = 15; // s·(distancia con signo del centro a la recta) − R
const TLC: u8 = 16; // 2 filas: contacto Q(u) sobre el tramo de la línea, en el círculo y perpendicular al radio
const CC: u8 = 17; // |c1 − c2| − (R1 + R2) o − s·(R1 − R2) (tangencia interior)
const MAX_OPS: usize = 12;
const ESCALA_TANGENTE: f64 = 10.0; // `_ESCALA_TANGENTE`
const ESCALA_CURVATURA: f64 = 100.0; // `_ESCALA_CURVATURA`

/// (operandos, constantes, filas) de cada código.
fn forma(tipo: u8) -> Option<(usize, usize, usize)> {
    Some(match tipo {
        DIF => (2, 2, 1),
        DIST => (4, 1, 1),
        DIST2 => (8, 0, 1),
        DSIG => (6, 2, 1),
        PARPERP => (8, 1, 1),
        MEDIO => (3, 0, 1),
        SIMET => (8, 0, 2),
        ROT => (6, 2, 2),
        RK => (4, 3, 1),
        RDIF => (8, 2, 1),
        PCIRC => (8, 1, 1),
        ANG => (8, 4, 1),
        TANG => (0, 6, 1), // operandos: los de cada lado, contados en sus constantes (ver `extremo`)
        CURV => (0, 6, 2),
        TPERP => (8, 0, 1),
        TLA => (10, 2, 1),
        TLC => (11, 1, 2),
        CC => (12, 4, 1),
        _ => return None,
    })
}

/// `math.hypot(a, b)` y `math.dist` de Python 3.12, bit a bit (`vector_norm` de `Modules/mathmodule.c`: escala
/// exacta, cuadrados y suma sin error, raíz y una corrección). El `hypot` de libm difiere en 1 ulp en ~0,6 % de los
/// casos, y eso dividido por el paso del jacobiano movía el resultado 3e-9 mm.
pub(crate) fn hypot(a: f64, b: f64) -> f64 {
    let (a, b) = (a.abs(), b.abs());
    let max = a.max(b);
    if max.is_infinite() {
        return max;
    }
    if a.is_nan() || b.is_nan() {
        return f64::NAN;
    }
    if max == 0.0 {
        return 0.0;
    }
    let e = ((max.to_bits() >> 52) & 0x7ff) as i32 - 1022; // frexp(max): max = m·2^e, m en [0,5, 1)
    if e <= -1022 || e > 1021 {
        // shortcut: subnormales o cerca del desborde van por libm (± 1 ulp); un boceto nunca llega ahí
        return a.hypot(b);
    }
    let escala = f64::from_bits(((1023 - e) as u64) << 52); // 2^-e
    let (mut csum, mut frac1, mut frac2) = (1.0f64, 0.0f64, 0.0f64);
    for v in [a, b] {
        let x = v * escala;
        let (hi, lo) = (x * x, x.mul_add(x, -(x * x)));
        let suma = csum + hi;
        frac2 += (csum - suma) + hi;
        csum = suma;
        frac1 += lo;
    }
    let mut h = (csum - 1.0 + (frac1 + frac2)).sqrt();
    let (hi, lo) = (-h * h, (-h).mul_add(h, h * h));
    let suma = csum + hi;
    frac2 += (csum - suma) + hi;
    csum = suma;
    frac1 += lo;
    let x = csum - 1.0 + (frac1 + frac2);
    h += x / (2.0 * h);
    h / escala
}

/// `math.hypot(a, b) or 1e-12` de Python.
fn norma(a: f64, b: f64) -> f64 {
    let n = hypot(a, b);
    if n == 0.0 {
        1e-12
    } else {
        n
    }
}

fn dist_signada(px: f64, py: f64, ax: f64, ay: f64, bx: f64, by: f64) -> f64 {
    let n = norma(bx - ax, by - ay);
    ((bx - ax) * (py - ay) - (by - ay) * (px - ax)) / n
}

/// `_Sistema.R`: el radio guardado (bandera 0) o |inicio − centro| de un arco (bandera 1, operandos cx cy sx sy).
fn radio(bandera: f64, o: &[f64]) -> f64 {
    if bandera == 0.0 {
        o[0]
    } else {
        hypot(o[2] - o[0], o[3] - o[1])
    }
}

/// `_unitario` de Python.
fn unitario(a: f64, b: f64) -> (f64, f64) {
    let n = norma(a, b);
    (a / n, b / n)
}

/// `(a1 − a0) % 2π or 2π` (`boceto_geometria._barrido`): el módulo de Python, con el signo del divisor.
fn barrido(a0: f64, a1: f64) -> f64 {
    let m = (a1 - a0).rem_euclid(std::f64::consts::TAU);
    if m == 0.0 {
        std::f64::consts::TAU
    } else {
        m
    }
}

/// `_Sistema.extremo` de una línea (k[0] = 0; o: p1 p2), un arco (k[0] = 1; o: centro inicio fin) o una spline de
/// ajuste abierta sin manijas, cúbica (k[0] = 2) o quíntica (k[0] = 3; o: sus puntos), en su extremo inicial (k[1] = 1) o final; k[2]:
/// cuántos operandos. Da (tangente unitaria alejándose del extremo, curvatura con signo), con las mismas cuentas que
/// `primitivas_entidad`, `evaluar_primitiva`, `_extremo_spline` (la misma `spline::extremos`) y `_normalizar`.
fn extremo(k: &[f64], o: &[f64]) -> (f64, f64, f64) {
    let ini = k[1] != 0.0;
    let (d1, d2) = if k[0] == 0.0 {
        ((o[2] - o[0], o[3] - o[1]), (0.0, 0.0))
    } else if k[0] >= 2.0 {
        let q: Vec<[f64; 2]> = o.chunks_exact(2).map(|p| [p[0], p[1]]).collect();
        // shortcut: con el sistema singular (puntos repetidos) Python resuelve por mínimos cuadrados y acá sale NaN;
        // solo pasa al encimar dos puntos de ajuste: si molesta, copiar ese camino.
        let d = if k[0] == 2.0 { crate::spline::extremos(&q, 3) } else { crate::spline::extremos_quintica(&q) };
        let d = d.unwrap_or([f64::NAN; 8]);
        if ini {
            ((d[0], d[1]), (d[2], d[3]))
        } else {
            ((d[4], d[5]), (d[6], d[7]))
        }
    } else {
        let (cx, cy) = (o[0], o[1]);
        let r = hypot(o[2] - cx, o[3] - cy);
        let a0 = (o[3] - cy).atan2(o[2] - cx);
        let t = if ini { 0.0 } else { barrido(a0, (o[5] - cy).atan2(o[4] - cx)) };
        let a = t + a0;
        let (c, s) = (a.cos(), a.sin());
        ((-r * s, r * c), (-r * c, -r * s))
    };
    let s = if ini { 1.0 } else { -1.0 };
    let n = norma(d1.0, d1.1);
    (s * d1.0 / n, s * d1.1 / n, s * (d1.0 * d2.1 - d1.1 * d2.0) / n.powf(3.0))
}

/// Las filas de un término. `o`: valores de sus operandos; `k`: sus constantes.
fn evaluar(tipo: u8, o: &[f64], k: &[f64], f: &mut [f64]) {
    match tipo {
        DIF => f[0] = k[0] * (o[0] - o[1]) - k[1],
        DIST => f[0] = hypot(o[0] - o[2], o[1] - o[3]) - k[0],
        DIST2 => f[0] = hypot(o[0] - o[2], o[1] - o[3]) - hypot(o[4] - o[6], o[5] - o[7]),
        DSIG => f[0] = k[0] * dist_signada(o[0], o[1], o[2], o[3], o[4], o[5]) - k[1],
        PARPERP => {
            let (u0, u1) = (o[2] - o[0], o[3] - o[1]);
            let (v0, v1) = (o[6] - o[4], o[7] - o[5]);
            let (nu, nv) = (norma(u0, u1), norma(v0, v1));
            let escala = (nu + nv) / 2.0;
            f[0] = if k[0] != 0.0 {
                (u0 * v1 - u1 * v0) / (nu * nv) * escala
            } else {
                (u0 * v0 + u1 * v1) / (nu * nv) * escala
            };
        }
        MEDIO => f[0] = o[0] - (o[1] + o[2]) / 2.0,
        SIMET => {
            let (pa0, pa1, pc0, pc1) = (o[0], o[1], o[2], o[3]);
            let (ax, ay, bx, by) = (o[4], o[5], o[6], o[7]);
            let (dx, dy) = (bx - ax, by - ay);
            let n = norma(dx, dy);
            let (m0, m1) = ((pa0 + pc0) / 2.0, (pa1 + pc1) / 2.0);
            f[0] = dist_signada(m0, m1, ax, ay, bx, by);
            f[1] = ((pc0 - pa0) * dx + (pc1 - pa1) * dy) / n;
        }
        ROT => {
            let (px, py, qx, qy, ox, oy) = (o[0], o[1], o[2], o[3], o[4], o[5]);
            let (ca, sa) = (k[0], k[1]);
            f[0] = ox + ca * (px - ox) - sa * (py - oy) - qx;
            f[1] = oy + sa * (px - ox) + ca * (py - oy) - qy;
        }
        RK => f[0] = k[1] * radio(k[0], o) - k[2],
        RDIF => f[0] = radio(k[0], &o[..4]) - radio(k[1], &o[4..]),
        PCIRC => f[0] = hypot(o[0] - o[2], o[1] - o[3]) - radio(k[0], &o[4..]),
        ANG => {
            let (s0, s1, v, escala) = (k[0], k[1], k[2], k[3]);
            let (u0, u1) = (s0 * (o[2] - o[0]), s0 * (o[3] - o[1]));
            let (w0, w1) = (s1 * (o[6] - o[4]), s1 * (o[7] - o[5]));
            f[0] = (((u0 * w1 - u1 * w0).abs()).atan2(u0 * w0 + u1 * w1) - v) * escala;
        }
        TANG | CURV => {
            let na = k[2] as usize;
            let (ta0, ta1, ka) = extremo(&k[..3], &o[..na]);
            let (tb0, tb1, kb) = extremo(&k[3..], &o[na..]);
            f[0] = (ta0 * tb1 - ta1 * tb0) * ESCALA_TANGENTE;
            if tipo == CURV {
                f[1] = (ka + kb) * ESCALA_CURVATURA;
            }
        }
        TPERP => {
            let (u0, u1) = unitario(o[2] - o[0], o[3] - o[1]);
            let (v0, v1) = unitario(o[4] - o[6], o[5] - o[7]);
            f[0] = (u0 * v0 + u1 * v1) * ESCALA_TANGENTE;
        }
        TLA => f[0] = k[0] * dist_signada(o[0], o[1], o[2], o[3], o[4], o[5]) - radio(k[1], &o[6..]),
        TLC => {
            let (ax, ay, bx, by, ox, oy) = (o[0], o[1], o[2], o[3], o[4], o[5]);
            let u = if 0.0 > o[6] { 0.0 } else { o[6] }; // min(max(x[j], 0.0), 1.0) de Python
            let u = if 1.0 < u { 1.0 } else { u };
            let (q0, q1) = (ax + u * (bx - ax) - ox, ay + u * (by - ay) - oy);
            let (d0, d1) = unitario(bx - ax, by - ay);
            f[0] = hypot(q0, q1) - radio(k[0], &o[7..]);
            f[1] = q0 * d0 + q1 * d1;
        }
        CC => {
            let d = hypot(o[0] - o[2], o[1] - o[3]);
            let (r1, r2) = (radio(k[0], &o[4..8]), radio(k[1], &o[8..]));
            f[0] = if k[2] != 0.0 { d - k[3] * (r1 - r2) } else { d - (r1 + r2) };
        }
        _ => unreachable!("código validado al armar la cinta"),
    }
}

/// Los términos de un sistema del solver. Operando j ≥ 0: la incógnita x[j]; j < 0: la constante `fijos[-j-1]`.
#[pyclass(frozen)]
pub struct CintaBoceto {
    tipos: Vec<u8>,
    ops: Vec<i64>,
    ini_ops: Vec<usize>,
    ks: Vec<f64>,
    ini_ks: Vec<usize>,
    fila: Vec<usize>,
    filas: usize,
    n: usize,
    fijos: Vec<f64>,
    por_columna: Vec<Vec<usize>>, // términos que leen cada incógnita
}

impl CintaBoceto {
    fn termino(&self, t: usize, x: &[f64], f: &mut [f64]) {
        let ops = &self.ops[self.ini_ops[t]..self.ini_ops[t + 1]];
        let (mut corto, mut largo) = ([0.0; MAX_OPS], Vec::new());
        let o: &mut [f64] = if ops.len() <= MAX_OPS {
            &mut corto[..ops.len()]
        } else {
            largo.resize(ops.len(), 0.0);
            &mut largo
        };
        for (v, &j) in o.iter_mut().zip(ops) {
            *v = if j >= 0 { x[j as usize] } else { self.fijos[(-j - 1) as usize] };
        }
        let filas = forma(self.tipos[t]).map_or(0, |(_, _, r)| r);
        evaluar(self.tipos[t], o, &self.ks[self.ini_ks[t]..self.ini_ks[t + 1]],
                &mut f[self.fila[t]..self.fila[t] + filas]);
    }

    fn todos(&self, x: &[f64]) -> Vec<f64> {
        let mut f = vec![0.0; self.filas];
        for t in 0..self.tipos.len() {
            self.termino(t, x, &mut f);
        }
        f
    }

    fn x<'a>(&self, x: &'a PyReadonlyArray1<'_, f64>) -> PyResult<&'a [f64]> {
        let x = x.as_slice()?;
        if x.len() != self.n {
            return Err(PyValueError::new_err("La cinta del solver espera otro número de incógnitas."));
        }
        Ok(x)
    }
}

#[pymethods]
impl CintaBoceto {
    #[new]
    fn nueva(tipos: Vec<u8>, ops: Vec<i64>, ks: Vec<f64>, fijos: Vec<f64>, n: usize) -> PyResult<Self> {
        let (mut ini_ops, mut ini_ks, mut fila) = (vec![0], vec![0], Vec::with_capacity(tipos.len()));
        let mut filas = 0;
        let mut por_columna = vec![Vec::new(); n];
        for (t, &tipo) in tipos.iter().enumerate() {
            let (mut no, nk, nf) = forma(tipo).ok_or_else(|| PyValueError::new_err("Término del solver desconocido."))?;
            if ini_ks[t] + nk > ks.len() {
                return Err(PyValueError::new_err("Cinta del solver incompleta."));
            }
            if no == 0 {
                // TANG y CURV: cada lado dice su tipo y cuántos operandos lee (línea 4, arco 6, spline 2 por punto)
                let k = &ks[ini_ks[t]..ini_ks[t] + nk];
                for lado in [&k[..3], &k[3..]] {
                    let ok = match lado[0] as u8 {
                        0 => lado[2] == 4.0,
                        1 => lado[2] == 6.0,
                        2 | 3 => lado[2] >= 4.0 && lado[2] % 2.0 == 0.0,
                        _ => false,
                    };
                    if !ok || lado[0].fract() != 0.0 {
                        return Err(PyValueError::new_err("Extremo del solver mal descrito."));
                    }
                }
                no = (k[2] + k[5]) as usize;
            }
            let (a, b) = (ini_ops[t], ini_ops[t] + no);
            if b > ops.len() {
                return Err(PyValueError::new_err("Cinta del solver incompleta."));
            }
            for &j in &ops[a..b] {
                if j >= n as i64 || (j < 0 && (-j - 1) as usize >= fijos.len()) {
                    return Err(PyValueError::new_err("Operando del solver fuera de rango."));
                }
                if j >= 0 && por_columna[j as usize].last() != Some(&t) {
                    por_columna[j as usize].push(t);
                }
            }
            ini_ops.push(b);
            ini_ks.push(ini_ks[t] + nk);
            fila.push(filas);
            filas += nf;
        }
        if ini_ops[tipos.len()] != ops.len() || ini_ks[tipos.len()] != ks.len() {
            return Err(PyValueError::new_err("Cinta del solver con datos de más."));
        }
        Ok(CintaBoceto { tipos, ops, ini_ops, ks, ini_ks, fila, filas, n, fijos, por_columna })
    }

    /// Los residuos en x (las filas de `_Sistema.residuos`).
    fn residuos<'py>(&self, py: Python<'py>, x: PyReadonlyArray1<'_, f64>) -> PyResult<Bound<'py, PyArray1<f64>>> {
        let x = self.x(&x)?;
        Ok(PyArray1::from_vec(py, self.todos(x)))
    }

    /// El jacobiano de `_jacobiano(sis, x, h)`: (f(x + h·e_j) − f(x)) / h, solo en las filas que leen la columna j.
    fn jacobiano<'py>(&self, py: Python<'py>, x: PyReadonlyArray1<'_, f64>, h: f64) -> PyResult<Bound<'py, PyArray2<f64>>> {
        let x = self.x(&x)?;
        let f0 = self.todos(x);
        let (m, n) = (self.filas, self.n);
        let mut j = vec![0.0; m * n];
        let mut xp = x.to_vec();
        let mut f = f0.clone();
        for c in 0..n {
            xp[c] = x[c] + h;
            for &t in &self.por_columna[c] {
                self.termino(t, &xp, &mut f);
                let r = forma(self.tipos[t]).map_or(0, |(_, _, r)| r);
                for fi in self.fila[t]..self.fila[t] + r {
                    j[fi * n + c] = (f[fi] - f0[fi]) / h;
                    f[fi] = f0[fi];
                }
            }
            xp[c] = x[c];
        }
        let j = Array2::from_shape_vec((m, n), j).map_err(|e| PyValueError::new_err(e.to_string()))?;
        Ok(j.into_pyarray(py))
    }

    #[getter]
    fn filas(&self) -> usize {
        self.filas
    }
}

#[cfg(test)]
mod pruebas {
    use super::*;

    #[test]
    fn dist_signada_y_norma_como_python() {
        assert_eq!(norma(0.0, 0.0), 1e-12);
        assert_eq!(dist_signada(0.0, 1.0, 0.0, 0.0, 2.0, 0.0), 1.0);
        let mut f = [0.0];
        evaluar(DIST, &[0.0, 0.0, 3.0, 4.0], &[5.0], &mut f);
        assert_eq!(f[0], 0.0);
        evaluar(PARPERP, &[0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0], &[0.0], &mut f);
        assert_eq!(f[0], 0.0);
    }
}
