//! Ejemplos científicos sin crates externos. El SDK valida las entradas antes de invocar el motor.
use std::fmt::Write as _;
use std::io::{BufWriter, Write};
use std::iter::Peekable;
use std::str::Chars;

fn error_io(e: std::io::Error) -> String {
    e.to_string()
}

fn filas(texto: &str) -> Peekable<Chars<'_>> {
    texto.strip_prefix('\u{feff}').unwrap_or(texto).chars().peekable()
}

// Lee una fila lógica, incluyendo comas, CRLF y saltos dentro de campos entre comillas.
fn fila(lector: &mut Peekable<Chars<'_>>) -> Result<Option<Vec<String>>, String> {
    if lector.peek().is_none() {
        return Ok(None);
    }
    let mut salida = Vec::new();
    loop {
        let mut campo = String::new();
        if lector.peek() == Some(&'"') {
            lector.next();
            loop {
                match lector.next() {
                    Some('"') if lector.peek() == Some(&'"') => {
                        lector.next();
                        campo.push('"');
                    }
                    Some('"') => break,
                    Some(c) => campo.push(c),
                    None => return Err("CSV: comillas sin cerrar".into()),
                }
            }
        } else {
            while let Some(&c) = lector.peek() {
                if matches!(c, ',' | '\r' | '\n') {
                    break;
                }
                campo.push(c);
                lector.next();
            }
        }
        salida.push(campo);
        match lector.next() {
            Some(',') => continue,
            Some('\r') => {
                if lector.peek() == Some(&'\n') {
                    lector.next();
                }
            }
            Some('\n') | None => {}
            _ => return Err("CSV: separador inválido".into()),
        }
        return Ok(Some(salida));
    }
}

fn numero(texto: &str) -> Option<f64> {
    texto.trim().parse::<f64>().ok().filter(|v| v.is_finite())
}

#[derive(Clone)]
struct Columna {
    numerica: bool,
    minimo: f64,
    maximo: f64,
    promedio: f64,
}

impl Columna {
    fn nueva() -> Self {
        Self { numerica: true, minimo: f64::INFINITY, maximo: f64::NEG_INFINITY, promedio: 0.0 }
    }

    fn sumar(&mut self, texto: &str, n: usize) {
        if !self.numerica {
            return;
        }
        if let Some(v) = numero(texto) {
            self.minimo = self.minimo.min(v);
            self.maximo = self.maximo.max(v);
            let cantidad = n as f64;
            self.promedio = self.promedio * ((cantidad - 1.0) / cantidad) + v / cantidad;
        } else {
            self.numerica = false;
        }
    }

    fn normalizar(&self, v: f64) -> f64 {
        if self.maximo == self.minimo {
            return 0.0;
        }
        let ancho = self.maximo - self.minimo;
        let r = if ancho.is_finite() {
            (v - self.minimo) / ancho
        } else {
            (v * 0.5 - self.minimo * 0.5) / (self.maximo * 0.5 - self.minimo * 0.5)
        };
        r.clamp(0.0, 1.0)
    }
}

fn cadena_json(texto: &str) -> String {
    let mut salida = String::from("\"");
    for c in texto.chars() {
        match c {
            '"' => salida.push_str("\\\""),
            '\\' => salida.push_str("\\\\"),
            c if c <= '\u{1f}' => { let _ = write!(salida, "\\u{:04x}", c as u32); }
            c => salida.push(c),
        }
    }
    salida.push('"');
    salida
}

fn escribir_fila(destino: &mut impl Write, campos: &[String]) -> Result<(), String> {
    for (i, campo) in campos.iter().enumerate() {
        if i > 0 {
            destino.write_all(b",").map_err(error_io)?;
        }
        if campo.chars().any(|c| matches!(c, '"' | ',' | '\r' | '\n')) {
            write!(destino, "\"{}\"", campo.replace('"', "\"\"")).map_err(error_io)?;
        } else {
            destino.write_all(campo.as_bytes()).map_err(error_io)?;
        }
    }
    destino.write_all(b"\n").map_err(error_io)
}

fn calcular(texto: &str, destino: &mut impl Write) -> Result<String, String> {
    let mut lector = filas(texto);
    let encabezado = fila(&mut lector)?.ok_or("CSV sin encabezado")?;
    let mut columnas = vec![Columna::nueva(); encabezado.len()];
    let mut n = 0;
    while let Some(campos) = fila(&mut lector)? {
        if campos.len() != columnas.len() {
            return Err("CSV con columnas distintas".into());
        }
        n += 1;
        for (columna, campo) in columnas.iter_mut().zip(&campos) {
            columna.sumar(campo, n);
        }
    }
    let mut resumen = format!("{{\"rows\":{n},\"columns\":[");
    let mut separador = "";
    for (nombre, c) in encabezado.iter().zip(&columnas) {
        if n > 0 && c.numerica {
            if !c.promedio.is_finite() {
                return Err("Promedio fuera de rango".into());
            }
            let _ = write!(resumen, "{separador}{{\"name\":{},\"min\":{},\"max\":{},\"mean\":{}}}",
                           cadena_json(nombre), c.minimo, c.maximo, c.promedio);
            separador = ",";
        }
    }
    resumen.push_str("]}");
    escribir_fila(destino, &encabezado)?;
    let mut lector = filas(texto);
    fila(&mut lector)?;
    while let Some(mut campos) = fila(&mut lector)? {
        for (c, campo) in columnas.iter().zip(&mut campos) {
            if c.numerica {
                let v = numero(campo).ok_or("Columna numérica inválida")?;
                *campo = c.normalizar(v).to_string();
            }
        }
        escribir_fila(destino, &campos)?;
    }
    Ok(resumen)
}

pub fn estadisticas(args: &[String]) -> Result<(), String> {
    if args.len() != 5 {
        return Err("uso: motor estadisticas tabla.csv resumen.json normalizada.csv".into());
    }
    let texto = std::fs::read_to_string(&args[2]).map_err(error_io)?;
    let mut destino = BufWriter::new(std::fs::File::create(&args[4]).map_err(error_io)?);
    let resumen = calcular(&texto, &mut destino)?;
    destino.flush().map_err(error_io)?;
    std::fs::write(&args[3], resumen).map_err(error_io)?;
    println!("PROGRESO 100");
    Ok(())
}

// Lector del objeto concreto que genera OmniCAD (nombre -> {value, unit, expression}).
// Conserva las cadenas JSON originales; nunca interpreta la expresión como código.
struct Caso<'a> {
    resto: &'a str,
}

impl<'a> Caso<'a> {
    fn tomar(&mut self, token: char) -> bool {
        self.resto = self.resto.trim_start();
        if let Some(resto) = self.resto.strip_prefix(token) {
            self.resto = resto;
            true
        } else {
            false
        }
    }

    fn exigir(&mut self, token: char) -> Result<(), String> {
        if self.tomar(token) { Ok(()) } else { Err(format!("Caso JSON: falta {token}")) }
    }

    fn cadena(&mut self) -> Result<&'a str, String> {
        let texto = self.resto.trim_start();
        if !texto.starts_with('"') {
            return Err("Caso JSON: falta cadena".into());
        }
        let mut escape = false;
        for (i, c) in texto.char_indices().skip(1) {
            if escape {
                escape = false;
            } else if c == '\\' {
                escape = true;
            } else if c == '"' {
                self.resto = &texto[i + 1..];
                return Ok(&texto[..i + 1]);
            }
        }
        Err("Caso JSON: cadena sin cerrar".into())
    }

    fn valor(&mut self) -> Result<f64, String> {
        let texto = self.resto.trim_start();
        let fin = texto.find(|c: char| c == ',' || c == '}' || c.is_whitespace()).unwrap_or(texto.len());
        self.resto = &texto[fin..];
        numero(&texto[..fin]).ok_or_else(|| "Caso JSON: valor no numérico".into())
    }
}

fn escalar(texto: &str, factor: f64) -> Result<String, String> {
    if !factor.is_finite() {
        return Err("Factor no finito".into());
    }
    let mut caso = Caso { resto: texto };
    let mut salida = String::from("{");
    caso.exigir('{')?;
    if !caso.tomar('}') {
        loop {
            let nombre = caso.cadena()?;
            caso.exigir(':')?;
            caso.exigir('{')?;
            let mut valor = None;
            let (mut unidad, mut expresion) = (false, false);
            loop {
                let campo = caso.cadena()?;
                caso.exigir(':')?;
                match campo {
                    "\"value\"" if valor.is_none() => valor = Some(caso.valor()?),
                    "\"unit\"" if !unidad => { caso.cadena()?; unidad = true; }
                    "\"expression\"" if !expresion => { caso.cadena()?; expresion = true; }
                    _ => return Err("Caso JSON: campo desconocido o repetido".into()),
                }
                if caso.tomar('}') {
                    break;
                }
                caso.exigir(',')?;
            }
            if !unidad || !expresion {
                return Err("Caso JSON: faltan datos del parámetro".into());
            }
            let nuevo = valor.ok_or("Caso JSON: falta value")? * factor;
            if !nuevo.is_finite() {
                return Err("Resultado no finito".into());
            }
            if salida.len() > 1 {
                salida.push(',');
            }
            let _ = write!(salida, "{nombre}:{nuevo}");
            if caso.tomar('}') {
                break;
            }
            caso.exigir(',')?;
        }
    }
    if !caso.resto.trim().is_empty() {
        return Err("Caso JSON: datos sobrantes".into());
    }
    salida.push('}');
    Ok(salida)
}

pub fn escalar_parametros(args: &[String]) -> Result<(), String> {
    if args.len() != 5 {
        return Err("uso: motor escalar_parametros caso.json nuevos.json factor".into());
    }
    let factor = numero(&args[4]).ok_or("Factor no numérico")?;
    let texto = std::fs::read_to_string(&args[2]).map_err(error_io)?;
    std::fs::write(&args[3], escalar(&texto, factor)?).map_err(error_io)?;
    println!("PROGRESO 100");
    Ok(())
}

#[cfg(test)]
mod pruebas {
    use super::*;

    #[test]
    fn tabla_con_comillas_y_constante() {
        let mut salida = Vec::new();
        let r = calcular("\u{feff}a,b,c\r\n1,7,\"uno,dos\"\r\n3,7,\"a\nb\"\r\n", &mut salida).unwrap();
        assert_eq!(r, "{\"rows\":2,\"columns\":[{\"name\":\"a\",\"min\":1,\"max\":3,\"mean\":2},{\"name\":\"b\",\"min\":7,\"max\":7,\"mean\":7}]}");
        assert_eq!(String::from_utf8(salida).unwrap(), "a,b,c\n0,0,\"uno,dos\"\n1,0,\"a\nb\"\n");
        assert!(calcular("a,b\n1\n", &mut Vec::new()).is_err());
    }

    #[test]
    fn tabla_vacia_y_extremos() {
        let mut salida = Vec::new();
        assert_eq!(calcular("a,b\n", &mut salida).unwrap(), "{\"rows\":0,\"columns\":[]}");
        assert_eq!(salida, b"a,b\n");
        let c = Columna { numerica: true, minimo: -f64::MAX, maximo: f64::MAX, promedio: 0.0 };
        assert_eq!(c.normalizar(0.0), 0.5);
    }

    #[test]
    fn caso_con_texto_escapado() {
        let caso = r#"{"largo":{"value":10.0,"unit":"mm","expression":"10 mm"},"á\"ngulo":{"value":-2,"unit":"deg","expression":"a\\b"}} "#;
        assert_eq!(escalar(caso, 2.0).unwrap(), r#"{"largo":20,"á\"ngulo":-4}"#);
        assert_eq!(escalar("{}", 2.0).unwrap(), "{}");
        assert!(escalar(r#"{"x":{"value":1e308,"unit":"","expression":"1e308"}}"#, 2.0).is_err());
    }
}
