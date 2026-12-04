//! R9: la curva bajo el cursor del boceto (`editor_boceto_base._curva_cercana`). Los segmentos de todas las curvas ya
//! están en píxeles (guardados por vista); acá se mide cada uno contra el cursor sin armar arrays intermedios.
use numpy::{PyArray1, PyReadonlyArray2};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

/// (índices, distancias) de los segmentos cercanos.
type Golpe<'py> = (Bound<'py, PyArray1<i64>>, Bound<'py, PyArray1<f64>>);

/// (índices, distancias) de los segmentos `s` (n × 4: ax ay bx by, en píxeles) a menos de `radio` del punto (x, y),
/// ordenados por distancia y, a igual distancia, por índice (lo que elegiría `np.argmin`). Mismas cuentas que la
/// versión numpy de `_segmentos_cercanos`.
#[pyfunction]
pub fn segmentos_cercanos<'py>(
    py: Python<'py>,
    s: PyReadonlyArray2<'_, f64>,
    x: f64,
    y: f64,
    radio: f64,
) -> PyResult<Golpe<'py>> {
    if s.as_array().ncols() != 4 {
        return Err(PyValueError::new_err("Los segmentos van en un array n × 4."));
    }
    let tope = 4.0 * radio * radio; // descarte barato antes del `hypot` (lo que pesa): de sobra para cualquier redondeo
    let mut cerca: Vec<(f64, i64)> = Vec::new();
    for (i, f) in s.as_slice()?.as_chunks::<4>().0.iter().enumerate() {
        let (ax, ay, dx, dy) = (f[0], f[1], f[2] - f[0], f[3] - f[1]);
        let l2 = (dx * dx + dy * dy).max(1e-18);
        let t = (((x - ax) * dx + (y - ay) * dy) / l2).clamp(0.0, 1.0);
        let (ex, ey) = (x - ax - t * dx, y - ay - t * dy);
        let d2 = ex * ex + ey * ey;
        if d2.is_nan() || d2 >= tope {
            continue;
        }
        let d = ex.hypot(ey);
        if d < radio {
            cerca.push((d, i as i64));
        }
    }
    cerca.sort_by(|p, q| p.0.total_cmp(&q.0).then(p.1.cmp(&q.1)));
    let (d, i): (Vec<f64>, Vec<i64>) = cerca.into_iter().unzip();
    Ok((PyArray1::from_vec(py, i), PyArray1::from_vec(py, d)))
}

