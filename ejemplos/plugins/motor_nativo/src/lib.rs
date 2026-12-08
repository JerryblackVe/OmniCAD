//! calculo.dll: la parte "pesada" del motor de ejemplo. Solo cruza la frontera de la DLL con tipos de C.

/// Escala `cantidad` floats (x, y, z, x, y, z...) alrededor del centro (cx, cy, cz).
///
/// # Safety
/// `valores` apunta a `cantidad` floats válidos y escribibles.
#[no_mangle]
pub unsafe extern "system" fn escalar(valores: *mut f32, cantidad: u32, factor: f32, cx: f32, cy: f32, cz: f32) {
    let datos = std::slice::from_raw_parts_mut(valores, cantidad as usize);
    for punto in datos.chunks_exact_mut(3) {
        punto[0] = cx + (punto[0] - cx) * factor;
        punto[1] = cy + (punto[1] - cy) * factor;
        punto[2] = cz + (punto[2] - cz) * factor;
    }
}

/// Versión de la interfaz: el EXE se niega a usar una DLL de otra versión.
#[no_mangle]
pub extern "system" fn version_calculo() -> u32 {
    1
}
