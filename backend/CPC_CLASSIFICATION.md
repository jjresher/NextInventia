# Clasificación CPC local

Este documento describe la feature que recomienda códigos CPC a partir de una
descripción de invención. Está pensado como contexto técnico para otro agente o
desarrollador que necesite mantenerla, depurarla o extenderla.

## Objetivo

El usuario envía una descripción técnica en español o inglés. El backend:

1. Recupera localmente los códigos CPC semánticamente más cercanos.
2. Envía solo esos candidatos a Gemini.
3. Valida que Gemini no invente códigos.
4. Devuelve códigos recomendados, razones, confianza, jerarquía CPC, palabras
   clave y una ecuación para Google Patents.

Supabase no participa en esta feature. El catálogo y los embeddings viven en
archivos locales.

## Flujo general

```text
titles.csv
    │
    │ index_cpc_codes.py (una sola vez)
    ▼
cpc_embeddings.npy + manifest.json
    │
    │ ClassificationService
    ▼
embedding de consulta → similitud coseno → top 40 candidatos
    │
    ▼
Gemini selecciona y explica → validación backend → respuesta JSON
    │
    └── si Gemini falla: fallback con los mejores candidatos locales
```

## Archivos principales

| Archivo | Responsabilidad |
| --- | --- |
| `app/services/cpc_catalog.py` | Valida y carga `titles.csv`, interpreta niveles CPC, crea rutas jerárquicas y textos semánticos. |
| `exel/index_cpc_codes.py` | Genera offline la matriz completa de embeddings y el manifest. |
| `app/services/classification_service.py` | Carga el índice, recupera candidatos, consulta Gemini, valida y genera el fallback. |
| `app/services/gemini_client.py` | Ejecuta la cascada de modelos Gemini y lleva los límites RPM/RPD en memoria. |
| `app/models/classification.py` | Contratos Pydantic de request y response. |
| `app/routes/classification.py` | Endpoint HTTP y conversión de errores de índice en respuesta 503. |
| `tests/unit/test_cpc_indexer.py` | Pruebas del catálogo y del indexador. |
| `tests/unit/test_classification_service.py` | Pruebas de recuperación, validación y fallback. |

## Dataset y artefactos

El CSV fuente debe tener exactamente estas columnas mínimas:

```text
code,title,section,class,subclass,group,main_group
```

El indexador guarda:

```text
backend/data/cpc_index/
├── titles.csv
├── cpc_embeddings.npy
└── manifest.json
```

- `titles.csv`: copia exacta del catálogo utilizado al indexar.
- `cpc_embeddings.npy`: matriz `float32` normalizada, una fila por cada fila del
  CSV y 384 columnas.
- `manifest.json`: versión del índice, hash SHA-256 del CSV, modelo, dimensión,
  dtype y cantidad de filas.

El orden de las filas es un contrato crítico:

```text
fila N de titles.csv == fila N de cpc_embeddings.npy
```

No se debe ordenar, filtrar o modificar uno de los archivos sin reconstruir el
índice completo. `ClassificationService` valida hash, modelo, filas, forma y
tipo antes de usarlo.

El directorio `data/cpc_index/` está ignorado por Git porque la matriz completa
ocupa aproximadamente 400 MB.

## Generación del índice

Desde `backend/`, con el entorno virtual activo:

```powershell
python exel\index_cpc_codes.py `
  --input "C:\ruta\a\titles.csv" `
  --output data\cpc_index `
  --batch-size 128
```

El script:

1. Valida columnas, títulos vacíos y códigos duplicados.
2. Conserva el título original para mostrarlo en la respuesta.
3. Limpia Unicode, espacios y llaves decorativas para el embedding.
4. Construye contexto verificable de grupo principal, subclase, clase y
   sección.
5. Genera embeddings normalizados con
   `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`.
6. Escribe primero archivos temporales y solo publica la matriz/manifest al
   terminar correctamente.

Ejemplo de texto que se convierte en embedding:

```text
Specific concept: Controlling intake air.
Main group: Electrical control of supply of combustible mixture.
Subclass: Controlling combustion engines.
Class: Combustion engines.
Section: Mechanical engineering.
```

El modelo es multilingüe, por lo que una consulta en español puede compararse
contra títulos CPC en inglés sin traducir todo el catálogo.

La generación solo se repite si cambia el CSV, el modelo, la dimensión o la
versión interna del índice. En CPU puede tardar varias horas.

## Recuperación local

La recuperación es plana, no jerárquica y no usa SQLite, FAISS ni Supabase.

En la primera petición, `ClassificationService`:

- carga los metadatos de `titles.csv` una sola vez;
- abre `cpc_embeddings.npy` con `numpy.load(..., mmap_mode="r")`;
- conserva ambos objetos en memoria para peticiones posteriores.

Para cada descripción:

```python
query_embedding = encode_query(description)
scores = embeddings @ query_embedding
```

Como los vectores están normalizados, el producto punto equivale a similitud
coseno. Después:

1. Se excluyen sección, clase y subclase; solo se recomiendan símbolos que
   contienen `/` (`main_group` o `subgroup`).
2. Se excluyen además los **esquemas de indexación**: los subgrupos cuyo número
   de grupo es 2000 o mayor. Son 78.304 de los 259.657 símbolos con `/` (30%).
3. `numpy.argpartition` obtiene los 40 mejores sin ordenar las 260 mil
   puntuaciones completas.
4. Solo esos 40 candidatos se envían a Gemini.

### Por qué se excluye la serie 2000

En la CPC, la serie 2000 es información adicional que se cuelga a una patente ya
clasificada en otro sitio, no una respuesta a «cómo se clasifica esta invención».
`E05Y 2400/628` se titula «Solar cells», pero cuelga del esquema de bisagras para
puertas y significa que el mecanismo de una puerta se alimenta con paneles solares.
Sin el filtro, esos códigos competían por los 40 puestos: para una descripción
sobre reconfiguración de módulos fotovoltaicos ocupaban 31 de los 40, 28 de ellos
del esquema de *wire bonding* `H01L 2224/*`.

La regla es **exclusivamente numérica** (`is_indexing_scheme` en `cpc_catalog.py`)
y nunca por el título: 1961 de los 2082 grupos principales de la serie no llevan
«index» en el suyo —`A01D 2101/00` es «Lawn-mowers»— y, al revés, la subclase
`B42F` se titula «INDEXING» siendo una subclase normal de fichas de archivo, que
el filtro deja intacta.

El filtro actúa sobre `eligible_indexes`, **no sobre `records`**: los símbolos
siguen indexados, conservan su fila en la matriz y siguen apareciendo en las rutas
jerárquicas. No hace falta regenerar el índice, y la alineación CSV–matriz no
cambia. El log `cpc_index_load` publica `record_count` y `eligible_count` para que
un cambio accidental del filtro sea visible.

Efecto medido con el conjunto de evaluación (#64): el `recall@40` apenas se mueve
(+0.002 a +0.005 según la configuración, un caso de 35 en cada una, ninguno
empeora). Lo que cambia es la composición de la lista que ve Gemini, no cuántos
códigos del examinador se recuperan. La causa principal del recall bajo está en
otra parte; ver `data/cpc_eval/HISTORIAL.md`.

La búsqueda plana prioriza cobertura y simplicidad. Si la latencia local se
vuelve problemática, puede sustituirse por FAISS o recuperación jerárquica sin
cambiar el contrato HTTP.

## Gemini y seguridad de la respuesta

`GeminiFallbackClient` intenta los modelos configurados en `MODEL_CASCADE`, en
este orden:

1. `gemini-3.5-flash-lite`;
2. `gemini-3.1-flash-lite`;
3. `gemini-2.5-flash-lite`.

Cada modelo tiene límites RPM y RPD configurados en el código. El cliente usa
ventanas deslizantes en memoria y reserva una petición de forma atómica antes de
enviarla. Si un modelo no tiene capacidad local o Google responde 429, continúa
con el siguiente. Cualquier otro error de la API se propaga al servicio y activa
el fallback local de la clasificación.

Estos contadores no consultan la cuota real de Google, no se persisten y son
independientes por instancia y proceso. El chat y la clasificación crean clientes
separados, por lo que sus conteos tampoco se coordinan. Los valores de
`MODEL_CASCADE` deben revisarse si cambian los modelos o las cuotas del proyecto
de Google.

Gemini recibe únicamente:

- la descripción del usuario;
- los 40 candidatos recuperados;
- código, título, nivel, ruta y score de cada candidato;
- la instrucción de devolver JSON y no usar códigos externos.

El prompt pide un **rango** de códigos, no un techo: entre `TARGET_MIN_CODES` y
el `top_k` solicitado, ordenados de más a menos defendible. Quien clasifica decide
dónde cortar la lista, así que un código secundario bien razonado es información
útil y no debe omitirse. Pedir un mínimo no autoriza a rellenarlo: el prompt
prohíbe explícitamente completar el rango con códigos genéricos o emparentados
solo por palabras vagas, y admite devolver menos cuando los candidatos no dan
para más.

`confidence` mide la fuerza de la evidencia, no la conveniencia de incluir el
código. En particular `low` es una etiqueta legítima para una correspondencia
parcial o secundaria que conviene revisar, no un motivo para descartar el código.

El orden devuelto por Gemini se preserva: la validación recorre la lista tal como
llega y no la reordena por `retrieval_score`.

El backend no confía ciegamente en la respuesta. Normaliza espacios y mayúsculas
del código y descarta cualquier recomendación que no exista dentro de los 40
candidatos. También elimina duplicados y limita el resultado a `top_k`.

Si Gemini alcanza la cuota, falla como proveedor, devuelve JSON inválido o no
selecciona ningún código válido, se utiliza un fallback con hasta
`TARGET_MIN_CODES` candidatos ordenados por similitud local, sin superar el
`top_k` solicitado. Ambos caminos comparten esa constante para que el respaldo no
entregue una lista más corta que la del camino normal. La respuesta
marca `local_fallback: true`, lo indica también en `notes` y genera palabras clave
mediante extracción local.

Los errores inesperados de programación o de esquema no activan el fallback: se
propagan al manejador global, que responde con un error correlacionado. La señal
`classification_fallback` registra únicamente el tipo de error, sin la descripción
de la invención ni el contenido generado.

## API

```http
POST /clasificacion/cpc/recommend
Content-Type: application/json
```

Request:

```json
{
  "description": "Sistema electrónico que regula la inyección según temperatura y velocidad del motor.",
  "top_k": 8
}
```

Restricciones:

- `description`: 1 a 6000 caracteres y no puede contener solo espacios.
- `top_k`: entre 1 y 20.

Respuesta resumida:

```json
{
  "recommended_codes": [
    {
      "code": "F02D 41/0002",
      "title": "Controlling intake air",
      "level": "subgroup",
      "classification_path": [
        {"code": "F", "title": "...", "level": "section"},
        {"code": "F02", "title": "...", "level": "class"},
        {"code": "F02D", "title": "...", "level": "subclass"},
        {"code": "F02D 41/00", "title": "...", "level": "main_group"}
      ],
      "reason": "...",
      "confidence": "high",
      "retrieval_score": 0.78
    }
  ],
  "keywords": ["engine control", "fuel injection"],
  "google_patents_query": "(F02D41/0002) (\"engine control\" OR \"fuel injection\")",
  "notes": "...",
  "local_fallback": false
}
```

Errores relevantes:

- `422`: request vacío o `top_k` fuera de rango.
- `503`: falta un artefacto, el manifest está corrupto o el índice no coincide
  con el CSV/modelo.

## Ejecución y pruebas

El backend necesita `SUPABASE_URL`, `SUPABASE_ANON_KEY` y `GEMINI_API_KEY` en `.env`
aunque la recuperación CPC no consulte Supabase. La configuración carga `.env`
desde el directorio de trabajo, por lo que estos comandos deben ejecutarse desde
`backend/`.

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Pruebas relevantes:

```powershell
python -m pytest tests\unit\test_cpc_indexer.py
python -m pytest tests\unit\test_classification_service.py
python -m pytest tests\integration\test_classification_routes.py
```

Suite completa:

```powershell
python -m pytest -q
```

### Conjunto de evaluación

`data/cpc_eval/` contiene el conjunto congelado con el que se mide la calidad de la
recuperación. La fase por defecto solo usa los embeddings locales: no consulta
Supabase, no gasta cuota de Gemini y funciona sin credenciales.

```powershell
python exel\run_cpc_eval.py --idioma es --variante largo --etiqueta "qué se midió"
python exel\run_cpc_eval.py --fase completa   # ~35 llamadas a Gemini
```

Antes de cambiar nada de la recuperación o del prompt, leer
[data/cpc_eval/README.md](data/cpc_eval/README.md): explica las métricas, las
limitaciones del conjunto y por qué el conjunto `apartado` se ejecuta una sola vez.

## Invariantes para futuras modificaciones

- Mantener el mismo modelo para indexar el catálogo y codificar consultas.
- Mantener vectores normalizados si se usa producto punto como similitud coseno.
- Preservar la alineación exacta entre CSV y matriz.
- No devolver códigos que Gemini haya inventado o que estén fuera del top local.
- No generar embeddings del catálogo durante una petición HTTP.
- Conservar el fallback local cuando Gemini no esté disponible.
- Mantener actualizados los modelos y límites de `MODEL_CASCADE` según las cuotas
  disponibles; no asumir que los contadores en memoria representan la cuota
  global de Google.
- Si cambia el formato de artefactos, incrementar `INDEX_VERSION` y regenerar el
  índice.
- Los códigos CPC son sugerencias preliminares y requieren verificación humana.
- Medir todo cambio de la recuperación o del prompt con el conjunto de evaluación,
  antes y después, y anotar ambas corridas en `data/cpc_eval/HISTORIAL.md`. Ninguna
  conclusión sobre esta feature se sostiene en un solo ejemplo: ya invirtió
  conclusiones dos veces.
