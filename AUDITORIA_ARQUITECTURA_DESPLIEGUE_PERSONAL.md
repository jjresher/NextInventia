# Auditoría de arquitectura para despliegue personal

Fecha de revisión: 16 de septiembre de 2026.

## 1. Objetivo y alcance

Esta auditoría evalúa una publicación de Patentólogos para uso personal y no
comercial. El escenario previsto es deliberadamente pequeño:

- el propietario mantiene y administra la aplicación;
- un amigo accede desde Internet para probarla;
- la función principal de la prueba es recomendar códigos CPC a partir de unas
  pocas descripciones técnicas;
- no se busca todavía disponibilidad continua, alta concurrencia ni una
  plataforma comercial;
- se desea minimizar el costo sin degradar la clasificación hasta volverla poco
  fiable.

La combinación evaluada es frontend Next.js en Vercel y backend FastAPI en
Railway, usando además Supabase y Gemini. Esta auditoría complementa
[ARQUITECTURA_Y_DESPLIEGUE_MVP.md](ARQUITECTURA_Y_DESPLIEGUE_MVP.md); no reemplaza
sus recomendaciones de seguridad, privacidad, backups y preparación de releases.

Los límites y precios citados pueden cambiar. Deben comprobarse otra vez justo
antes del despliegue.

## 2. Resumen ejecutivo

**Vercel Hobby es una buena opción para el frontend de esta prueba personal.** El
proyecto encaja con el propósito no comercial del plan y obtiene despliegues desde
Git, HTTPS y soporte nativo para Next.js. El frontend no contiene el modelo ni el
índice CPC.

**Railway Free no es una base fiable para el clasificador CPC actual.** Después de
la prueba inicial, el plan permite como máximo 0,5 GB de RAM por servicio, 0,5 GB
de volumen y USD 1 mensual de consumo. El índice CPC ocupa aproximadamente 400 MB
en disco y el proceso necesita además Python, NumPy, PyTorch, Sentence
Transformers, el modelo multilingüe y memoria temporal para calcular similitudes.
El uso de `mmap` reduce la carga inmediata, pero no elimina la presión de memoria
cuando se recorre la matriz.

Para esta evaluación de dos personas, la alternativa con mejor relación entre
tiempo, riesgo y costo es:

1. desplegar el frontend en Vercel Hobby;
2. probar el backend completo durante el trial de Railway, inicialmente con 1 GB;
3. medir RAM máxima, arranque en frío y duración de varias clasificaciones;
4. si la clasificación es útil, mantener temporalmente Railway Hobby con una sola
   réplica y la memoria mínima que las mediciones demuestren segura;
5. apagar el servicio al finalizar la evaluación si ya no se necesita.

Separar el clasificador CPC es una evolución razonable si se quiere mantener una
API ligera disponible y encender el componente ML solo bajo demanda. Sin embargo,
**separar procesos no elimina el límite de 0,5 GB de Railway Free**. Dormir un
servicio reduce consumo facturable; no reduce la memoria que necesita cuando está
clasificando.

## 3. Arquitectura actual del clasificador

La clasificación CPC no consulta Supabase. Su flujo actual es:

```text
Descripción del usuario
        │
        ▼
Sentence Transformers
paraphrase-multilingual-MiniLM-L12-v2
        │
        ▼
Embedding normalizado de 384 dimensiones
        │
        ▼
Producto punto contra ~260.000 vectores CPC
        │
        ▼
40 candidatos semánticos
        │
        ▼
Gemini selecciona, justifica y extrae palabras clave
        │
        ▼
Validación local y respuesta
```

Los artefactos son una unidad versionada:

```text
backend/data/cpc_index/
├── titles.csv
├── cpc_embeddings.npy
└── manifest.json
```

`cpc_embeddings.npy` contiene vectores `float32` normalizados y ocupa alrededor
de 400 MB. `ClassificationService` abre la matriz con
`numpy.load(..., mmap_mode="r")`, conserva el catálogo y el mapeo para las
peticiones siguientes y calcula:

```python
scores = embeddings @ query_embedding
```

El modelo también se carga de manera perezosa y se conserva como singleton. Esta
estrategia hace que las peticiones posteriores sean rápidas, pero mantiene el
modelo residente mientras el proceso siga activo.

### Implicaciones de recursos

- El archivo mapeado no reserva necesariamente 400 MB de RAM al abrirse, pero el
  barrido de la matriz provoca lecturas y uso de caché del sistema operativo.
- PyTorch y Sentence Transformers aumentan considerablemente el tamaño de la
  instalación, la imagen y la memoria del proceso.
- La primera petición paga la carga del modelo y puede ser mucho más lenta.
- Si el modelo no está incorporado en la imagen o en un volumen persistente, un
  arranque puede intentar descargarlo, aumentando latencia y puntos de fallo.
- Un segundo worker duplicaría gran parte de la memoria residente. Para este
  escenario debe mantenerse un solo worker.

## 4. Viabilidad de Vercel Hobby para el frontend

Vercel Hobby resulta apropiado bajo estas condiciones:

- el uso continúa siendo personal y no comercial;
- el frontend se despliega desde `frontend/`;
- `NEXT_PUBLIC_API_URL` apunta a una API HTTPS alcanzable desde el navegador;
- el backend acepta como origen CORS únicamente el dominio estable del frontend;
- las previews no reciben secretos ni acceso administrativo.

No se recomienda convertir el backend ML en una Vercel Function. Aunque las
funciones Hobby admiten hasta 2 GB de memoria, el límite publicado para un bundle
Python sin comprimir es de 500 MB. PyTorch, Sentence Transformers, los pesos y el
índice CPC hacen probable excederlo. También aparecerían arranques en frío y carga
repetida de artefactos pesados.

Referencias:

- [Vercel Hobby](https://vercel.com/docs/plans/hobby)
- [Límites de Vercel Functions](https://vercel.com/docs/functions/limitations)

## 5. Viabilidad de Railway Free y Hobby

Los límites publicados relevantes son:

| Plan | Precio base | RAM máxima por servicio | Volumen | Crédito incluido |
| --- | ---: | ---: | ---: | ---: |
| Trial | USD 0 por hasta 30 días | 1 GB | 0,5 GB | USD 5 una sola vez |
| Free | USD 0/mes | 0,5 GB | 0,5 GB | USD 1/mes |
| Hobby | USD 5/mes mínimo | hasta 48 GB | hasta 5 GB | USD 5/mes |

Railway cobra recursos por uso. La referencia publicada indica USD 10 por GB de
RAM al mes, USD 20 por vCPU al mes, USD 0,15 por GB de volumen al mes y USD 0,05
por GB de egreso. La facturación es por minuto, por lo que suspender un servicio
puede reducir el costo, pero los límites máximos del plan siguen aplicándose
cuando el proceso está activo.

El trial es útil para medir, pero 1 GB puede ser todavía justo. El servicio debe
probarse con descripciones representativas y registrar el pico, no solo la memoria
en reposo. Una asignación de 2 GB en Hobby es un punto inicial prudente, no un
requisito demostrado. La medición decidirá si 1 GB es seguro o si hacen falta 2 GB.

Referencias:

- [Planes de Railway](https://docs.railway.com/pricing/plans)
- [Prueba gratuita de Railway](https://docs.railway.com/pricing/free-trial)
- [Precios por recurso de Railway](https://docs.railway.com/pricing)

## 6. Alternativa A: servicio CPC separado y bajo demanda

### Diseño

```text
                            ┌───────────────────────────┐
                            │ API ligera FastAPI        │
Frontend en Vercel ────────►│ patentes, búsqueda, chat │
        │                   │ Supabase y Gemini         │
        │                   └───────────────────────────┘
        │
        └──────────────────►┌───────────────────────────┐
                            │ Servicio CPC              │
                            │ modelo + índice + Gemini  │
                            └───────────────────────────┘
```

La API ligera no instalaría PyTorch ni Sentence Transformers y no contendría el
índice CPC. El servicio CPC expondría únicamente:

```http
POST /clasificacion/cpc/recommend
GET /health/live
GET /health/ready
```

El frontend podría usar dos variables públicas:

```dotenv
NEXT_PUBLIC_API_URL=https://api.example
NEXT_PUBLIC_CPC_API_URL=https://cpc.example
```

Otra posibilidad es que la API ligera actúe como proxy hacia el servicio CPC. El
proxy oculta la topología al frontend, pero añade una conexión y hace que ambos
servicios participen en cada clasificación. Para esta prueba pequeña, una llamada
directa desde el navegador es suficiente si CORS y los límites de uso están bien
configurados.

### Organización propuesta

```text
backend/
├── app/
│   ├── main.py                 # API ligera
│   ├── cpc_main.py             # aplicación FastAPI exclusiva para CPC
│   ├── routes/
│   │   ├── patents.py
│   │   ├── chat.py
│   │   └── classification.py
│   └── services/
├── requirements-api.txt
├── requirements-cpc.txt
├── Dockerfile.api
└── Dockerfile.cpc
```

`requirements-api.txt` excluiría `sentence-transformers`, PyTorch y cualquier
dependencia ML que no usen otros endpoints. `requirements-cpc.txt` conservaría
NumPy, Sentence Transformers y los clientes necesarios para Gemini.

### Arranque en frío esperado

La primera petición después de una suspensión tendría que:

1. iniciar el contenedor;
2. importar Python, PyTorch y Sentence Transformers;
3. cargar y validar el catálogo;
4. abrir el índice;
5. cargar el modelo;
6. generar el embedding;
7. recorrer el índice;
8. consultar Gemini.

El frontend debería mostrar un estado como “Iniciando el clasificador; la primera
consulta puede tardar” y utilizar un timeout compatible con el tiempo medido. No
se debe descargar ni generar el índice durante la petición.

### Ventajas

- La API general queda pequeña y rápida.
- Los fallos o picos de memoria del clasificador no derriban catálogo y chat.
- El servicio ML puede escalar, suspenderse o migrarse de proveedor por separado.
- Los cambios del frontend o de la API ligera no obligan a reconstruir la imagen
  pesada del clasificador.

### Desventajas

- Dos despliegues, dos dominios, dos health checks y dos configuraciones CORS.
- La suspensión introduce latencia visible en la primera clasificación.
- Hay que proteger también el endpoint CPC contra uso ajeno.
- Railway Free continúa ofreciendo solo 0,5 GB cuando el servicio despierta.
- Para dos usuarios puede ser más complejidad que beneficio inmediato.

### Conclusión sobre esta alternativa

Es una arquitectura sólida si Patentólogos continúa evolucionando. No es la vía
más corta para la prueba inicial y no convierte por sí sola al plan Free en
viable. Se justifica cuando se desea dejar disponible la API general mientras el
ML se ejecuta solo ocasionalmente, o cuando el consumo medido obliga a aislarlo.

## 7. Alternativa B: base vectorial remota

### Diseño

```text
Descripción
    │
    ▼
Proveedor remoto de embeddings
    │
    ▼
Base vectorial: recuperación de 40 códigos CPC
    │
    ▼
Gemini: selección, razones y palabras clave
    │
    ▼
Validación en FastAPI
```

El backend dejaría de cargar PyTorch, Sentence Transformers y la matriz local.
Eso permite un proceso web mucho más pequeño y con arranques rápidos.

### Restricción crítica: los espacios vectoriales no son intercambiables

Los vectores actuales se generaron con
`sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`, dimensión 384 y
normalización. La descripción debe convertirse usando el mismo modelo y el mismo
preprocesamiento. Un embedding de Gemini u otro modelo no se puede comparar con
los vectores actuales, aunque ambos representen semántica.

Hay dos variantes válidas:

#### B1. Conservar el índice actual

- Importar los vectores actuales en una base vectorial.
- Llamar a una API que ejecute exactamente el modelo MiniLM compatible.
- Normalizar la consulta igual que en el indexador.
- Pedir los 40 vecinos más cercanos.

Hugging Face ofrece la tarea de extracción de características, pero el crédito
mensual para una cuenta gratuita es actualmente muy pequeño y sujeto a cambios.
Puede servir para experimentar, no debe asumirse como disponibilidad gratuita
garantizada.

Referencias:

- [Precios de Hugging Face Inference Providers](https://huggingface.co/docs/inference-providers/pricing)
- [Feature Extraction](https://huggingface.co/docs/inference-providers/tasks/feature-extraction)

#### B2. Reindexar con otro proveedor

- Elegir un modelo remoto de embeddings, por ejemplo uno ofrecido por Gemini.
- Regenerar los vectores de todo el catálogo CPC con ese modelo.
- Guardarlos en la base vectorial.
- Usar exactamente el mismo modelo para cada descripción.
- Volver a evaluar la calidad de recuperación antes de reemplazar el índice
  actual.

Esta variante elimina la dependencia de Sentence Transformers en producción,
pero implica un trabajo offline considerable, consumo de cuota y una nueva
validación de calidad. Si cambia el modelo, se debe reconstruir el índice entero.

### Por qué Supabase Free no es buen destino para el índice completo

Supabase Free entra en modo de solo lectura cuando la base supera 500 MB. Una base
nueva ya consume aproximadamente 40–60 MB. La matriz cruda actual ocupa alrededor
de 400 MB antes de añadir overhead de filas, catálogo, índice HNSW o IVFFlat y las
patentes ya existentes.

Por tanto, trasladar las 260.000 filas al proyecto gratuito actual probablemente
agotaría el límite o dejaría un margen operacional insuficiente.

Referencias:

- [Tamaño de base de datos en Supabase](https://supabase.com/docs/guides/platform/database-size)
- [Precios y límites de Supabase](https://supabase.com/pricing)

### Posibles optimizaciones futuras

- Almacenar vectores en media precisión mediante `halfvec` si la extensión y la
  estrategia elegidas lo soportan.
- Recuperar jerárquicamente: primero subclases y después grupos o subgrupos dentro
  de las mejores ramas.
- Evaluar una reducción de dimensión contra un conjunto de descripciones con
  códigos esperados.
- Excluir niveles que nunca se recomiendan antes de construir el índice.
- Usar un proveedor vectorial con más almacenamiento incluido.

Ninguna optimización debe aprobarse únicamente por ahorro de espacio. Hay que medir
recall y calidad final de recomendaciones.

## 8. Alternativa C: embedding remoto e índice local

Esta alternativa intermedia elimina PyTorch del servidor, pero conserva
`cpc_embeddings.npy`:

```text
Descripción
    │
    ▼
API remota ejecuta MiniLM compatible
    │
    ▼
Vector normalizado de 384 dimensiones
    │
    ▼
NumPy + índice local mmap recuperan 40 candidatos
    │
    ▼
Gemini selecciona y explica
```

### Qué se elimina

- PyTorch.
- Sentence Transformers.
- Pesos del modelo en la imagen y en RAM.
- El costo de cargar el modelo en cada arranque en frío.

### Qué permanece

- El archivo de aproximadamente 400 MB.
- NumPy y la memoria temporal del cálculo.
- El catálogo y el manifest.
- La dependencia de que el proveedor remoto ofrezca exactamente el modelo y el
  formato necesarios.

### Evaluación

Es el cambio más prometedor si el objetivo futuro es minimizar memoria sin
reindexar el catálogo. Aun así, el índice casi llena por sí solo el volumen de
0,5 GB de Railway Free, y el servicio sigue necesitando margen para el sistema y
los artefactos. Puede funcionar en un entorno cuidadosamente medido, pero no es
una base cómoda ni fiable para compartir una demo.

## 9. Comparación de alternativas

| Alternativa | Cambios | Memoria del backend | Arranque en frío | Dependencias externas | Riesgo para la prueba |
| --- | --- | --- | --- | --- | --- |
| Backend actual en Railway Hobby | Bajos | Alta | Medio | Supabase y Gemini | Bajo |
| Servicio CPC separado | Medios | Alta solo en CPC | Alto si duerme | Supabase y Gemini | Medio |
| Base vectorial + MiniLM remoto | Altos | Baja | Bajo/medio | Embeddings, base vectorial y Gemini | Medio/alto |
| Reindexar con Gemini | Altos | Baja | Bajo | Supabase/vector DB y Gemini | Alto hasta validar calidad |
| MiniLM remoto + índice local | Medios | Media | Medio | Embeddings y Gemini | Medio |

## 10. Recomendación para la prueba personal

### Fase 1: medir sin rediseñar

1. Construir una imagen Linux reproducible con un solo worker.
2. Incorporar una versión fija del modelo y de los tres artefactos CPC; no
   descargarlos ni generarlos durante una petición.
3. Desplegar el backend completo en el trial de Railway.
4. Ejecutar entre 10 y 20 descripciones representativas, incluyendo textos largos.
5. Registrar:
   - memoria en reposo;
   - pico durante la primera clasificación;
   - pico en clasificaciones posteriores;
   - duración del arranque;
   - duración de recuperación local;
   - duración total incluyendo Gemini;
   - reinicios, OOM y timeouts.
6. Comprobar el comportamiento después de que el servicio haya estado inactivo.

### Fase 2: elegir con evidencia

- Si 1 GB es estable y la clasificación cumple el objetivo, usar Railway Hobby
  temporalmente con ese tamaño.
- Si 1 GB falla y 2 GB funciona, decidir si el pequeño costo adicional es
  aceptable durante el periodo de evaluación.
- Si el backend consume recursos principalmente por CPC pero se desea mantener
  catálogo y chat disponibles, separar el servicio CPC.
- Si se necesita costo recurrente mínimo durante varios meses, experimentar con
  embedding remoto compatible e índice local.
- Migrar a una base vectorial remota solo después de medir tamaño, costo y calidad
  de recuperación con el catálogo completo.

### Estimación prudente

No se debe prometer un valor exacto antes de medir. Para una única réplica y dos
usuarios, el costo práctico de Railway podría quedar aproximadamente entre USD 5
y USD 20 durante el mes de prueba, dependiendo de RAM, CPU y tiempo activo. Es
probable que este costo sea inferior al valor del tiempo necesario para diseñar,
migrar y validar inmediatamente una arquitectura distribuida solo para evitarlo.

## 11. Cambios requeridos si se separa el clasificador

Antes de implementar la alternativa A se debe definir:

- un segundo punto de entrada FastAPI que no cree clientes de Supabase si no los
  necesita;
- requirements y locks separados para API y CPC;
- Dockerfiles separados y builds que solo se disparen cuando cambie su área;
- configuración explícita de la ruta del índice;
- incorporación reproducible del modelo y artefactos autorizados;
- autenticación o un secreto entre servicios si la API actúa como proxy;
- rate limiting pequeño para evitar que terceros consuman Gemini o despierten el
  servicio repetidamente;
- CORS exacto si el navegador llama directamente al servicio CPC;
- manejo de “servicio iniciando” y timeout en el frontend;
- health de proceso barato y readiness que valide índice y modelo sin ejecutar una
  clasificación completa;
- logging sin guardar descripciones técnicas.

No se debe copiar la `SUPABASE_SERVICE_ROLE_KEY` al servicio CPC. De hecho, si ese
servicio solamente clasifica, no debería recibir ninguna credencial de Supabase.

## 12. Privacidad para las descripciones de prueba

Aunque la prueba sea entre amigos, una descripción puede revelar una invención no
publicada. El flujo actual envía la descripción a Gemini para seleccionar y
explicar códigos. Si se adopta embedding remoto, también se enviaría a ese segundo
proveedor.

Antes de probar deben acordarse estas reglas mínimas:

- usar inicialmente ejemplos públicos, sintéticos o no confidenciales;
- mostrar qué proveedores reciben la descripción;
- no guardar descripciones completas en logs;
- no incluirlas en herramientas de analítica;
- eliminar datos de prueba cuando termine la evaluación;
- tratar la recomendación CPC como preliminar y exigir revisión humana.

## 13. Decisión propuesta

Para el objetivo actual se aprueba conceptualmente:

```text
Vercel Hobby + Railway trial/Hobby + Supabase Free + Gemini
```

Se pospone la separación del clasificador hasta disponer de mediciones reales. La
primera optimización a evaluar, si el costo o la memoria resultan problemáticos,
será **embedding remoto compatible con MiniLM más índice local**. La segunda será
un **servicio CPC separado y suspendible**. La migración del índice completo a
Supabase Free no se recomienda por el límite de tamaño de la base.

Esta decisión prioriza que el amigo pueda probar la calidad del clasificador con
la menor cantidad de cambios, conservando una ruta clara para reducir costo o
aislar recursos después de validar la utilidad del producto.
