//! Unir los vértices idénticos de una malla de triángulos sueltos (P-239, Insertar malla): misma salida que la referencia
//! numpy de `nucleo/malla.py` › `Malla.desde_triangulos` (vértices en orden de primera aparición, -0,0 igual a 0,0).
//! Una tabla hash abierta en vez de ordenar: con 6 M de vértices (STL de 100 MB), ~0,1 s contra 1,9 s del lexsort.
use numpy::{PyArray1, PyReadonlyArray2, PyUntypedArrayMethods};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

/// (vértices soldados, índices) de `unir_vertices`.
type Soldada<'py> = (Bound<'py, PyArray1<f64>>, Bound<'py, PyArray1<i64>>);

const VACIO: u32 = u32::MAX;

fn claves(p: &[f64], i: usize) -> [u64; 3] {
    // `+ 0.0` vuelve -0,0 en 0,0: los dos son el mismo punto, como en la comparación de numpy
    [(p[3 * i] + 0.0).to_bits(), (p[3 * i + 1] + 0.0).to_bits(), (p[3 * i + 2] + 0.0).to_bits()]
}

fn mezclar(k: [u64; 3]) -> u64 {
    let mut h = k[0].wrapping_mul(0x9E37_79B9_7F4A_7C15);
    h = (h ^ k[1]).rotate_left(27).wrapping_mul(0xBF58_476D_1CE4_E5B9);
    h = (h ^ k[2]).rotate_left(31).wrapping_mul(0x94D0_49BB_1331_11EB);
    h ^ (h >> 29)
}

/// (vértices únicos aplanados, índice de cada punto en ellos). `p`: n×3 aplanado.
fn unir(p: &[f64]) -> (Vec<f64>, Vec<i64>) {
    let n = p.len() / 3;
    let mascara = (2 * n).next_power_of_two().max(2) - 1;
    let mut tabla = vec![VACIO; mascara + 1];
    let (mut unicos, mut indices) = (Vec::<f64>::new(), Vec::with_capacity(n));
    let mut claves_unicas = Vec::<[u64; 3]>::new();
    for i in 0..n {
        let k = claves(p, i);
        let mut h = mezclar(k) as usize & mascara;
        let indice = loop {
            let j = tabla[h];
            if j == VACIO {
                let nuevo = claves_unicas.len() as u32;
                tabla[h] = nuevo;
                claves_unicas.push(k);
                unicos.extend_from_slice(&p[3 * i..3 * i + 3]);
                break nuevo;
            }
            if claves_unicas[j as usize] == k {
                break j;
            }
            h = (h + 1) & mascara;
        };
        indices.push(indice as i64);
    }
    (unicos, indices)
}

#[pyfunction]
pub fn unir_vertices<'py>(
    py: Python<'py>,
    puntos: PyReadonlyArray2<'py, f64>,
) -> PyResult<Soldada<'py>> {
    let p = puntos.as_slice().map_err(|_| PyValueError::new_err("Los puntos deben ser un arreglo float64 contiguo."))?;
    if puntos.shape()[1] != 3 || p.len() / 3 >= VACIO as usize {
        return Err(PyValueError::new_err("Los puntos deben ser N×3, con menos de 4.294.967.295 filas."));
    }
    let (unicos, indices) = py.allow_threads(|| unir(p));
    Ok((PyArray1::from_vec(py, unicos), PyArray1::from_vec(py, indices)))
}

#[cfg(test)]
mod pruebas {
    use super::*;

    #[test]
    fn une_en_orden_de_aparicion_y_cero_negativo() {
        let p = [1.0, 2.0, 3.0, 0.0, 0.0, 0.0, 1.0, 2.0, 3.0, -0.0, 0.0, -0.0, 5.0, 5.0, 5.0];
        let (u, i) = unir(&p);
        assert_eq!(u, vec![1.0, 2.0, 3.0, 0.0, 0.0, 0.0, 5.0, 5.0, 5.0]);
        assert_eq!(i, vec![0, 1, 0, 1, 2]);
    }
}
