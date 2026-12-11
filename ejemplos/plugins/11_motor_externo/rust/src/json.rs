//! Lector de JSON mínimo, para no depender de crates. Con crates se usaría serde_json.

pub enum Json {
    Otro, // texto, null, true, false: este motor no los lee
    Numero(f64),
    Lista(Vec<Json>),
    Objeto(Vec<(String, Json)>),
}

impl Json {
    pub fn campo(&self, clave: &str) -> Result<&Json, String> {
        match self {
            Json::Objeto(campos) => campos.iter().find(|(k, _)| k == clave).map(|(_, v)| v),
            _ => None,
        }
        .ok_or_else(|| format!("falta «{clave}» en el pedido"))
    }

    pub fn numero(&self) -> Result<f64, String> {
        match self {
            Json::Numero(n) => Ok(*n),
            _ => Err("se esperaba un número".into()),
        }
    }

    pub fn lista(&self) -> Result<&[Json], String> {
        match self {
            Json::Lista(l) => Ok(l),
            _ => Err("se esperaba una lista".into()),
        }
    }
}

pub fn leer(texto: &str) -> Result<Json, String> {
    let mut lector = Lector { texto: texto.as_bytes(), pos: 0 };
    let valor = lector.valor(0)?;
    match lector.mirar() {
        None => Ok(valor),
        Some(_) => Err("sobra texto después del JSON".into()),
    }
}

struct Lector<'a> {
    texto: &'a [u8],
    pos: usize,
}

impl Lector<'_> {
    fn mirar(&mut self) -> Option<u8> {
        while self.texto.get(self.pos).is_some_and(u8::is_ascii_whitespace) {
            self.pos += 1;
        }
        self.texto.get(self.pos).copied()
    }

    fn tomar(&mut self, c: u8) -> bool {
        let esta = self.mirar() == Some(c);
        self.pos += usize::from(esta);
        esta
    }

    fn exigir(&mut self, c: u8) -> Result<(), String> {
        if self.tomar(c) {
            Ok(())
        } else {
            Err(format!("JSON: se esperaba «{}» en la posición {}", c as char, self.pos))
        }
    }

    fn valor(&mut self, nivel: u32) -> Result<Json, String> {
        if nivel > 64 {
            return Err("JSON: demasiado anidado".into());
        }
        match self.mirar() {
            Some(b'{') => {
                self.pos += 1;
                let mut campos = Vec::new();
                while !self.tomar(b'}') {
                    if !campos.is_empty() {
                        self.exigir(b',')?;
                    }
                    let clave = self.cadena()?;
                    self.exigir(b':')?;
                    campos.push((clave, self.valor(nivel + 1)?));
                }
                Ok(Json::Objeto(campos))
            }
            Some(b'[') => {
                self.pos += 1;
                let mut lista = Vec::new();
                while !self.tomar(b']') {
                    if !lista.is_empty() {
                        self.exigir(b',')?;
                    }
                    lista.push(self.valor(nivel + 1)?);
                }
                Ok(Json::Lista(lista))
            }
            Some(b'"') => self.cadena().map(|_| Json::Otro),
            _ => self.suelto(),
        }
    }

    fn suelto(&mut self) -> Result<Json, String> {
        let desde = self.pos;
        while self.texto.get(self.pos).is_some_and(|c| c.is_ascii_alphanumeric() || b"+-.".contains(c)) {
            self.pos += 1;
        }
        match &self.texto[desde..self.pos] {
            b"null" | b"true" | b"false" => Ok(Json::Otro),
            s => std::str::from_utf8(s)
                .ok()
                .and_then(|s| s.parse().ok())
                .map(Json::Numero)
                .ok_or_else(|| format!("JSON: valor inválido en la posición {desde}")),
        }
    }

    fn cadena(&mut self) -> Result<String, String> {
        self.exigir(b'"')?;
        let mut bytes = Vec::new();
        loop {
            let c = *self.texto.get(self.pos).ok_or("JSON: texto sin cerrar")?;
            self.pos += 1;
            match c {
                b'"' => return String::from_utf8(bytes).map_err(|_| "JSON: texto que no es UTF-8".into()),
                b'\\' => {
                    let e = *self.texto.get(self.pos).ok_or("JSON: texto sin cerrar")?;
                    self.pos += 1;
                    match e {
                        b'n' => bytes.push(b'\n'),
                        b't' => bytes.push(b'\t'),
                        b'r' => bytes.push(b'\r'),
                        // shortcut: \uXXXX queda como «?»; este motor no lee textos del usuario.
                        b'u' => {
                            self.pos += 4;
                            bytes.push(b'?');
                        }
                        otro => bytes.push(otro),
                    }
                }
                otro => bytes.push(otro),
            }
        }
    }
}
