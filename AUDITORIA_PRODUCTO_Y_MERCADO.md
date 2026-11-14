# Auditoría completa de Patentólogos: producto, código, mercado y plan

Fecha de revisión: 13 de noviembre de 2026.

## Resumen ejecutivo

Patentólogos tiene ingeniería de buen nivel y todavía no tiene producto: su función distintiva, el clasificador CPC, acierta el código exacto en 3 a 11 % de los casos, no hay usuarios ni despliegue, y el repositorio lleva detenido desde el 20 de septiembre de 2026.

Los cinco hallazgos que cambian decisiones:

1. **El clasificador no funciona aún.** Solo entre el 5 y el 11 % de los códigos correctos llega a los 40 candidatos que ve Gemini. La causa más probable es de diseño: se compara la invención con títulos de códigos en lugar de con patentes ya clasificadas.
2. **Hay una vulnerabilidad crítica sin parchear.** Next.js 16.3.4 tiene avisos de ejecución remota de código; con ella y tres altas más, el CI fallará en el próximo pull request.
3. **Publicarlo hoy expondría invenciones confidenciales.** El plan gratuito de Gemini permite a Google usar y revisar lo enviado, y no hay aviso, login ni cuotas.
4. **Buscar patentes ya es gratis, también con IA.** Competir con Google Patents o Perplexity en búsqueda general no es viable; el hueco está en el usuario hispanohablante no experto y en las instituciones que lo atienden.
5. **Falta validar que alguien lo quiera.** No hay ninguna entrevista ni usuario de prueba; es el riesgo mayor y el más barato de reducir.

Mi recomendación: una semana de higiene, cuatro semanas para hablar con diez posibles clientes mientras se replantea el clasificador, y solo entonces invertir en login, despliegue y cobro. El producto a vender es un informe preliminar de novedad en español para oficinas de transferencia, centros de apoyo y despachos pequeños.

Lo verificado hoy: 144 pruebas de backend aprobadas, lint y build del frontend correctos, 15 pruebas unitarias de frontend aprobadas. Lo no verificado está al final, en Límites de esta auditoría.

## Estado actual

Patentólogos es hoy un prototipo técnico bien construido, sin usuarios, sin despliegue y con su función principal todavía por debajo de lo utilizable. El último commit es del 20 de septiembre de 2026: el repositorio lleva casi ocho semanas detenido.

| Pieza | Qué hace | Estado real |
| --- | --- | --- |
| Catálogo y detalle | Lista y muestra patentes guardadas en Supabase | Funciona; el corpus es un export propio, de tamaño no documentado |
| Búsqueda híbrida | FTS de PostgreSQL + embeddings, fusionados con RRF | Funciona; su calidad nunca se ha medido (issue #68) |
| Patentes similares | Vecinos por distancia coseno | Funciona |
| Chat (PatentBot) | Gemini responde sobre las patentes en pantalla | Funciona; depende de la cuota gratuita de Gemini |
| Clasificador CPC | Recomienda códigos CPC y arma una ecuación para Google Patents | Funciona de extremo a extremo, pero acierta poco: ver Backend |
| Cuentas, cuotas, pagos | No existen | Cualquier visitante puede gastar la cuota de Gemini |
| Despliegue | No existe | Sin Dockerfile, sin entorno publicado, sin dominio |

El código suma unas 6.100 líneas de Python (2.400 de ellas son tests) y 3.000 de TypeScript. La proporción de tests, la documentación y el CI son mejores de lo habitual en un proyecto de una sola persona.

Lo que no existe todavía es producto: no hay un usuario definido, ni una promesa que la herramienta cumpla mejor que Google Patents o Espacenet, que son gratis. La página `/acerca` lo describe como "proyecto académico" y ofrece "interfaz moderna" como una de sus tres ventajas.

El proyecto usaba tres nombres a la vez (NextInventia, Patentólogos y "PatentScope", este último el nombre del buscador oficial de la OMPI). El 13 de noviembre de 2026 se unificó todo en NextInventia; el resto de este documento conserva "Patentólogos" donde describe el estado original.

## Backend

La ingeniería del backend es sólida; el problema es que el clasificador CPC, la función que distingue al producto, encuentra el código correcto en menos de 1 de cada 10 casos.

### El clasificador CPC no funciona todavía

Estas son las mediciones propias del proyecto, sobre 35 patentes de desarrollo (`backend/data/cpc_eval/HISTORIAL.md`, corrida del 20 de septiembre con el cambio #62):

| Entrada | recall@40 | Código exacto en el top 5 | Subclase correcta en el top 5 |
| --- | --- | --- | --- |
| Español, título + abstract | 4,8 % | 2,9 % | 28,6 % |
| Español, solo título | 9,2 % | 2,9 % | 25,7 % |
| Inglés, título + abstract | 11,3 % | 11,4 % | 37,1 % |

El `recall@40` es el techo del sistema: Gemini solo puede elegir entre los 40 candidatos que le entrega la recuperación local. Si el código correcto no está ahí, ningún prompt lo recupera. El objetivo que el propio proyecto se fijó es 70–75 % de `recall@5`; hoy está entre 0,6 % y 4,6 %.

Tres causas probables, en orden de sospecha:

1. **El modelo de embeddings lee solo 128 tokens.** `paraphrase-multilingual-MiniLM-L12-v2` trunca el texto, así que de un abstract largo solo ve el arranque formulario. Por eso el título solo rinde mejor que el texto completo (issue #65).
2. **El modelo no es de dominio.** Es un modelo de paráfrasis general de 384 dimensiones, comparado contra títulos CPC escritos en inglés jurídico-técnico. La brecha español/inglés (4,8 % contra 11,3 %) apunta a esto (issues #61 y #69).
3. **Se compara una invención contra el título de un código, no contra patentes ya clasificadas.** Los clasificadores que funcionan aprenden de millones de patentes etiquetadas por examinadores; el título de un subgrupo CPC rara vez se parece al texto de una invención.

La tercera causa no está en ningún issue y es la más importante: el propio corpus de Supabase ya tiene patentes con sus códigos CPC asignados. Recuperar las patentes más parecidas y votar con sus códigos (k-NN sobre patentes) es el enfoque estándar y se puede probar con el conjunto de evaluación actual sin gastar cuota.

Dos advertencias sobre la medición. Con 35 casos, uno solo vale 2,9 puntos, así que casi todos los movimientos registrados son ruido. Y el instrumento de medida vive en una rama sin fusionar (`feat/64`), igual que el cambio #62.

### Otros hallazgos

| Hallazgo | Dónde | Por qué importa |
| --- | --- | --- |
| El respaldo local etiqueta "confianza alta" a los dos primeros candidatos por posición | `classification_service.py`, `_fallback_response` | Con un 3 % de acierto exacto, esa etiqueta engaña al usuario |
| Límites de Gemini escritos a mano para el plan gratuito (15 por minuto; 500, 500 y 20 por día) | `gemini_client.py`, `MODEL_CASCADE` | El techo es de unas 1.000 respuestas al día en total, y el contador se pierde al reiniciar |
| Endpoints costosos sin identidad ni cuota | `/chat/`, `/clasificacion/cpc/recommend`, `/patentes/search/semantic` | Un script agota la cuota diaria en minutos (issues #12 y #13, abiertos desde septiembre) |
| `/metrics` es público | `main.py` | Expone modelos, saturación y cuotas a cualquiera |
| El modelo y PyTorch viven dentro del proceso de la API | `embedding_service.py` | Obliga a un servidor de 1 GB o más y a arranques lentos; es lo que encarece el despliegue |
| El timeout global no detiene el trabajo síncrono | `errors.py`, `RequestTimeoutMiddleware` | El cliente recibe 504 pero el hilo sigue ocupado; sin cola ni semáforo |
| Validación desigual entre requests | `models/patent.py`, `models/classification.py` | El chat prohíbe campos extra; búsqueda y clasificación no, y la búsqueda acepta solo espacios |

### Lo que está bien resuelto

Errores públicos con código y correlation ID, timeouts y reintentos acotados, health checks separados, dependencias con hashes, contrato OpenAPI versionado, rehidratación del contexto del chat en el servidor y un prompt acotado al dominio. De los 33 hallazgos de la auditoría del 2 de septiembre, 25 están corregidos.

### Verificación local

El entorno virtual de `backend/.venv` está roto: se creó con Python 3.12.3, el sistema usa ahora 3.14.4 y los locks apuntan a 3.13. Ni `pytest` ni `fastapi` se importan desde él.

En un entorno limpio con Python 3.13 y `requirements-dev.lock`, sobre la rama `feat/62`: 144 pruebas aprobadas y `ruff check` sin errores. `pip-audit` no pudo ejecutarse por falta de espacio en disco temporal, así que las dependencias Python de producción quedan sin auditar en esta revisión.

## Frontend

El frontend compila y pasa sus pruebas, pero tiene una versión de Next.js con avisos críticos de seguridad y está escrito para quien lo construyó, no para quien lo usaría.

Ejecutado el 13 de noviembre de 2026 en `frontend/`: `npm run lint` sin errores, `npm test` con 15 de 15 pruebas aprobadas y `npm run build` correcto (5 rutas). Las pruebas E2E no se ejecutaron en esta auditoría.

### Seguridad

`npm audit --omit=dev` reporta 5 vulnerabilidades: 1 crítica, 3 altas y 1 moderada.

| Paquete | Severidad | Aviso principal |
| --- | --- | --- |
| `next` 16.3.4 (afecta 16.0.0 a 16.4.0) | Crítica | Ejecución remota de código en la optimización de imágenes y en `use cache`; envenenamiento de caché |
| `sharp` anterior a 0.35.5 | Alta | Vulnerabilidad heredada de librsvg |
| `zod` anterior a 4.6.6 | Alta | Agotamiento de memoria al validar colecciones grandes |
| `source-map-js` hasta 1.2.1 | Alta | Denegación de servicio |
| `baseline-browser-mapping` | Moderada | Ya anotada en la auditoría de septiembre, sigue sin corregir |

El CI ejecuta `npm audit --omit=dev --audit-level=high`, así que el próximo pull request fallará aunque no toque el frontend. Nadie lo ha visto porque no hay un PR desde el 19 de septiembre y no existe Dependabot ni una ejecución programada.

La CSP sigue en modo `Report-Only` con `'unsafe-inline'`: detecta, no bloquea.

### Producto y experiencia

| Hallazgo | Evidencia | Efecto |
| --- | --- | --- |
| El texto habla de tecnología, no de beneficios | Portada: "Búsqueda híbrida con PostgreSQL FTS y embeddings semánticos multilingües"; resultados: "ranking · PostgreSQL FTS + Sentence-BERT (RRF)" | Un inventor o un abogado no sabe qué gana |
| Sin aviso de privacidad | Ningún componente menciona que el texto se envía a Gemini | El usuario típico pega una invención sin publicar; ver Datos |
| Búsqueda sin filtros ni exportación | Solo texto libre; máximo 20 resultados, sin paginación | Faltan fecha, solicitante, país, CPC y estado legal, lo mínimo en cualquier buscador de patentes |
| Nada se guarda | Sin cuentas, historial ni proyectos | Cada visita empieza de cero; no hay razón para volver |
| El clasificador no pide opinión | Sin "este código es correcto / incorrecto" | Se pierde la única fuente gratuita de datos para mejorarlo |
| Dos estilos visuales | Portada con degradados y bordes redondos; clasificador en gris pizarra y bordes rectos | Parece dos aplicaciones |
| Sin analítica ni registro de errores | No hay ningún SDK de medición | Con usuarios reales no se sabría qué usan ni qué falla |
| Solo español | Textos escritos en el código | Aceptable para el primer mercado; bloquea Brasil |

### Lo que está bien resuelto

Tipos generados desde OpenAPI y validados con Zod, cancelación de peticiones, validación de enlaces externos, paginación accesible, cabeceras de seguridad versionadas y `sessionStorage` que guarda solo IDs.

## Datos, seguridad y despliegue

Hay tres bloqueos antes de mostrar el producto a un tercero: la privacidad de lo que se envía a Gemini, la falta de control de acceso y el origen del corpus de patentes.

| Tema | Estado | Riesgo | Issue |
| --- | --- | --- | --- |
| Privacidad de lo enviado a Gemini | Sin política, aviso ni consentimiento; el plan gratuito de Gemini permite a Google usar los datos para mejorar sus productos ([términos de la API](https://aistudio.google.com/docs/terms)) | Una invención sin publicar divulgada a un tercero puede comprometer su novedad; es el peor error posible en este mercado | #17, sin actividad desde el 8 de septiembre |
| Acceso a operaciones costosas | Público, sin identidad ni cuota | Agotamiento de cuota y costo sin límite al pasar a un plan de pago | #12 y #13 |
| RPC de Supabase | `anon` puede llamarlas directamente, sin los límites de FastAPI | Consultas arbitrariamente caras saltándose la API | #14 |
| Esquema de base de datos | Las migraciones amplían una tabla `patentes` que el repositorio no crea | No se puede reconstruir el entorno desde cero ni recuperarlo tras un fallo | #24 |
| Migración de duplicados | Borra filas sin respaldo ni plan de reversión | Pérdida de datos | #25 |
| RLS | Solo lectura para `anon`, versionado el 15 de septiembre | Resuelto; faltará una política para `authenticated` cuando haya login | Cerrado en #52 |
| Claves | `anon` para la API y `service_role` solo para los scripts | Resuelto | Cerrado en #51 |
| Secretos en Git | Gitleaks en CI; `.env` ignorado | Sin hallazgos | — |

### El corpus de patentes

Los scripts de carga leen archivos `ppulse-export*.xlsx`, es decir, exportaciones de una base de datos comercial de patentes. Dos consecuencias:

- **Licencia.** Los datos bibliográficos de patentes son públicos, pero un export de un proveedor comercial suele traer campos enriquecidos y condiciones que prohíben redistribuirlo. Hay que leer el contrato antes de mostrar ese corpus a terceros o cobrar por él.
- **Cobertura.** Un catálogo cargado a mano con hojas de cálculo no compite con los más de 100 millones de documentos que ofrecen gratis Google Patents, Espacenet o Lens. El corpus propio no puede ser la propuesta de valor; sirve como datos de entrenamiento y evaluación.

La salida para ambos problemas es la misma: usar fuentes abiertas (los datos masivos de la EPO y la USPTO, la API de Lens o los conjuntos de Google Patents en BigQuery) y construir encima.

### Despliegue

No hay nada desplegado ni forma reproducible de hacerlo: falta un Dockerfile, el índice CPC de 400 MB no tiene dónde vivir fuera de este equipo y el modelo se descarga en la primera petición. Los dos documentos de arquitectura del repositorio ya analizan Vercel y Railway con detalle; su conclusión sigue vigente y nadie la ha ejecutado.

El repositorio no tiene archivo de licencia. Para un producto comercial privado no es un problema; sí lo sería si se decide abrir el código.

## GitHub

El repositorio (`jjresher/NextInventia`, privado) tiene un flujo de trabajo ordenado que se detuvo a mitad de camino: hay trabajo terminado sin fusionar, un issue resuelto que sigue abierto y un CI que fallará en el próximo pull request.

### Actividad

De los 131 commits del historial, 81 son de septiembre de 2026 y ninguno es posterior al 20 de septiembre. Febrero a mayo sumaron 22, julio y agosto 23.

### Issues y pull requests

| Elemento | Cantidad | Lectura |
| --- | --- | --- |
| Issues totales | 36 | 21 cerrados, 15 abiertos |
| Abiertos de seguridad y datos | 6 (#12, #13, #14, #17, #24, #25) | Creados el 8 de septiembre; son los que bloquean publicar |
| Abiertos del clasificador | 9 (#60 a #69) | La línea de trabajo activa cuando se detuvo el proyecto |
| Pull requests | 33, todos fusionados | Ninguno abierto |
| Etiquetas propias | `type:security`, `priority:p1`, `area:frontend`, `agent-ready` | Sin hitos, sin tablero, sin versiones ni tags |

Los issues están bien escritos: problema, alcance, criterios de aceptación y verificación. Es el mejor activo del repositorio después del código.

### Cabos sueltos

| Qué | Estado | Acción |
| --- | --- | --- |
| `feat/64-conjunto-evaluacion-cpc` | Subida, sin pull request, sin CI | Abrir PR a `develop`; es el instrumento de medida y todo lo demás depende de él |
| `feat/62-excluir-esquemas-indexacion-cpc` | Subida, sin pull request, sin CI; construida sobre #64 | Abrir PR después de #64 |
| Issue #60 | Abierto; su PR #63 se fusionó en `develop` el 20 de septiembre | Mantenerlo abierto: falta la medición en fase completa (con Gemini) que exige su Definition of Done. Corregido el 14 de noviembre; la primera versión de esta auditoría recomendaba cerrarlo |
| `main` | 4 commits por detrás de `develop` | Promover cuando el CI vuelva a estar en verde |
| `feat/59-diversificar-candidatos-cpc` | Sin fusionar; el issue se cerró porque su premisa resultó falsa | Borrar la rama |
| `feat/clasificacion-cpc-y-limpieza` y `feat/supabase-rls-key-split` | Sin fusionar; su contenido parece haber entrado por otros PR | Confirmar y borrar |
| 16 ramas remotas ya fusionadas | Siguen en el remoto | Borrar y activar el borrado automático al fusionar |

### Configuración del repositorio

- **`main` no está protegida.** Se puede hacer push directo o forzado sin pasar por CI. La regla "todo merge a `main` requiere aprobación" está escrita en `AGENTS.md` pero no la impone GitHub.
- **Las alertas de Dependabot están desactivadas.** Por eso las vulnerabilidades de Next.js pasaron inadvertidas dos meses.
- **El CI solo corre en pull requests y en pushes a `develop` o `main`.** Las ramas sin PR nunca se verifican, y no hay una ejecución semanal que detecte dependencias vulnerables.
- **El CI está bien diseñado:** backend, frontend, contrato OpenAPI, auditoría de dependencias, E2E con servicios falsos y Gitleaks, en unos 3 minutos. La última ejecución, del 20 de septiembre, pasó.
- **Faltan** plantillas de issue y de PR, `CODEOWNERS` y un `CHANGELOG`. Con una o dos personas son opcionales.

## Qué falta y qué mejorar

Lo que más falta no es código: es un usuario con nombre y una conversación con él. En el código, lo urgente cabe en una semana y lo importante es decidir si el clasificador se arregla o se replantea.

### Esta semana: higiene, sin decisiones pendientes

| Acción | Por qué | Esfuerzo |
| --- | --- | --- |
| Actualizar `next`, `zod`, `sharp` y `source-map-js` | 1 vulnerabilidad crítica y 3 altas; el CI fallará en el próximo PR | 1 a 2 horas |
| Abrir los PR de `feat/64` y `feat/62` y fusionarlos | El instrumento de medida está fuera de `develop` | 1 hora |
| Promover `develop` a `main` y borrar 19 ramas | El tablero no refleja la realidad | 30 minutos |
| Activar Dependabot, proteger `main` y añadir una ejecución semanal del CI | Lo que causó dos meses de vulnerabilidades sin detectar | 30 minutos |
| Recrear `backend/.venv` con Python 3.13 | Hoy no se pueden correr las pruebas en local | 15 minutos |
| Quitar "PatentScope" del prompt y elegir un solo nombre | Riesgo de marca con la OMPI y confusión | 1 hora |

### Antes de enseñarlo a un tercero

| Acción | Por qué | Esfuerzo | Issue |
| --- | --- | --- | --- |
| Pasar Gemini a un plan de pago y publicar un aviso de privacidad visible | El plan gratuito permite entrenamiento y revisión humana de lo enviado | 1 día | #17 |
| Login con Supabase Auth y cuota diaria por usuario | Sin identidad no hay control de costo ni datos de uso | 3 a 5 días | #12, #13 |
| Revocar a `anon` la ejecución directa de las RPC y acotarlas en SQL | Se pueden saltar los límites de la API | 1 día | #14 |
| Proteger `/metrics` | Expone la operación interna | 1 hora | — |
| Dockerfile y un despliegue reproducible con el índice CPC como artefacto | Hoy solo funciona en un equipo | 2 a 3 días | — |
| Analítica de producto y registro de errores | Sin esto un piloto no enseña nada | 1 día | — |
| Confirmar la licencia del corpus o sustituirlo por datos abiertos | Riesgo contractual al mostrarlo | Depende del contrato | — |

### Para que el clasificador sirva

| Acción | Por qué | Esfuerzo | Issue |
| --- | --- | --- | --- |
| Ampliar el conjunto de evaluación a 200 o 300 casos | Con 35, un caso mueve 2,9 puntos y casi todo es ruido | 1 día | Amplía #64 |
| Probar k-NN sobre patentes ya clasificadas | Ataca la causa más probable; no gasta cuota | 2 días | Nuevo |
| Trocear la descripción en ventanas | El modelo solo lee 128 tokens | 1 a 2 días | #65 |
| Comparar un modelo multilingüe más capaz o uno entrenado con patentes, y traducir al inglés antes de recuperar | La brecha español/inglés es de más del doble | 2 a 3 días | #61, #69 |
| Predecir primero la subclase y después el grupo | La subclase ya acierta 26 a 37 %; es la señal más fuerte que hay | 2 días | Nuevo |
| Quitar la etiqueta "alta" del respaldo local y mostrar solo "sugerencia sin verificar" | Evita una confianza que las mediciones no respaldan | 1 hora | Nuevo |
| Medir si la ecuación de búsqueda devuelve patentes relevantes | Es el resultado que le importa al usuario | 2 días | #68 |

Criterio de decisión: si después de k-NN y ventanas el `recall@40` en desarrollo no supera el 50 %, conviene dejar de recomendar el código exacto y recomendar solo la subclase, que es suficiente para acotar una búsqueda.

### Producto que no existe

- **Informe preliminar descargable**, con citas a cada patente. Es el entregable que se puede cobrar.
- **Proyectos e historial** por usuario.
- **Filtros** por fecha, solicitante, país, clasificación y estado legal, y exportación a CSV.
- **Botón de opinión** en cada código y cada resultado.
- **Corpus abierto y amplio**, o búsqueda delegada en una fuente externa.
- **Página de inicio** que explique el beneficio en una frase, con términos y política de privacidad.
- **Pagos**, solo después de que alguien pida pagar.

## Mercado

El mercado paga por decisiones (¿es patentable?, ¿infrinjo?, ¿quién más trabaja en esto?), no por búsqueda: la búsqueda de patentes ya es gratis y desde 2025 también lo es la búsqueda con IA. El hueco que queda para un producto pequeño es el usuario hispanohablante no experto, al que nadie atiende.

### Tamaño y dirección

- El software y los servicios de analítica de patentes sumaron unos 1.200 millones de dólares en 2025 y se proyectan en 2.110 millones para 2030, un 11,9 % anual ([The Business Research Company](https://www.thebusinessresearchcompany.com/report/patent-analytics-global-market-report)). Otras firmas dan cifras parecidas; son estimaciones de informes de pago, útiles como orden de magnitud.
- El 85 % de los profesionales de propiedad intelectual ya usa IA en alguna medida, frente al 57 % en 2023, según una encuesta de Clarivate a más de 400 profesionales; el análisis de patentabilidad está entre los usos principales ([Asia IP](https://asiaiplaw.com/article/ai-and-the-law-firm)).
- El capital fluye hacia redacción y litigio, no hacia búsqueda: Patlytics levantó 40 millones de dólares en abril de 2026 ([Law360](https://www.law360.com/articles/2462880)) y Solve Intelligence otros 40 millones en diciembre de 2025 ([Rework](https://resources.rework.com/tools/ai-tools/best-ai-tools-for-patent-drafting-2026)).

### Quién compite y a qué precio

Precios según la comparativa de [Rework](https://resources.rework.com/tools/ai-tools/best-ai-tools-for-patent-drafting-2026); varios son estimaciones porque los proveedores cotizan a medida.

| Nivel | Ejemplos | Precio | Cliente |
| --- | --- | --- | --- |
| Gratis | Google Patents, Espacenet, Lens, PATENTSCOPE; [Perplexity Patents](https://www.testingcatalog.com/perplexity-launches-perplexity-patents-free-worldwide-beta-2) desde octubre de 2025, gratis durante la beta | 0 | Cualquiera |
| Herramientas ligeras | ClaimMaster, PatentPal, IPRally individual | 30 a 600 dólares al mes | Abogados independientes y despachos pequeños |
| IA para despachos | DeepIP, Solve Intelligence, Qatent, Rowan | 200 a 775 dólares por usuario al mes | Despachos y equipos de PI de 5 a 500 personas |
| Plataformas corporativas | PatSnap, Patlytics, Anaqua, Derwent, Questel | 15.000 a 120.000 dólares al año | Grandes empresas y despachos |

Casi todo está en inglés, se vende con demostración comercial y se factura en dólares a precios de Estados Unidos y Europa.

### Qué necesita el mercado

| Necesidad | Evidencia | Qué implica para Patentólogos |
| --- | --- | --- |
| Confidencialidad demostrable | Hay despachos que no usarán IA "hasta tener claridad absoluta sobre la seguridad de los datos de las invenciones" ([Asia IP](https://asiaiplaw.com/article/ai-and-the-law-firm)) | Con el plan gratuito de Gemini el producto es invendible; ver Riesgos |
| Resultados verificables | Los abogados responden por las "alucinaciones", incluido arte previo inventado ([Asia IP](https://asiaiplaw.com/article/ai-and-the-law-firm)) | Cada afirmación debe enlazar al documento y al párrafo; la restricción de "solo códigos del catálogo" ya va en esa dirección |
| Abaratar la búsqueda previa | Una búsqueda de patentabilidad con opinión cuesta unos 2.000 dólares de mediana en EE. UU. y consume de 4 a 15 horas ([LeanLaw](https://www.leanlaw.co/blog/search-fees-how-to-bill-for-patentability-searches-outsourced-vs-in-house-markup/)) | El entregable con valor es un informe preliminar, no una lista de resultados |
| Apoyo al solicitante local | En Colombia, 56 de 594 solicitudes de enero a abril de 2025 fueron de residentes, un 9 % ([EU IP Helpdesk](https://intellectual-property-helpdesk.ec.europa.eu/news-events/news/general-overview-colombian-intellectual-property-landscape-2025-2025-07-16_en)) | El inventor local casi no patenta; llega sin saber buscar ni clasificar |
| Atención a escala en centros de apoyo | Los centros TISC/CATI recibieron más de 2,5 millones de consultas en 2025; Colombia más de 14.000 de unos 8.000 usuarios, Perú más de 15.000 servicios en 50 centros, Argentina 40 centros ([OMPI](https://www.wipo.int/web-publications/tiscs-report-2025-building-strong-frameworks-for-innovation-support/en/tisc-network-developments.html)) | Existe un canal institucional con demanda medida y personal escaso |
| Entrada sin sintaxis | Las oficinas adoptan IA para búsqueda: la USPTO lanzó en octubre de 2025 un piloto que entrega hasta diez referencias de arte previo antes del examen ([Nixon Peabody](https://www.nixonpeabody.com/insights/alerts/2026/04/22/uspto-extends-ai-driven-prior-art-search-pilot-and-waives-petition-fee)) | La búsqueda en lenguaje natural ya es lo esperado, no un diferenciador |

### Lectura para este proyecto

1. **Competir en búsqueda general es perder.** Google Patents y Perplexity tienen más datos, mejor IA y precio cero.
2. **La clasificación CPC sola no es un producto.** Es un paso intermedio que hoy resuelven gratis las herramientas de las oficinas y que al usuario final no le importa; le importa el resultado de la búsqueda.
3. **El espacio libre está en el idioma y en el acompañamiento.** Un inventor, una pyme o una oficina de transferencia en América Latina no tiene una herramienta en español que tome una idea escrita en lenguaje corriente y devuelva un informe preliminar con las patentes más cercanas, por qué se parecen y qué hacer después.
4. **Las instituciones son mejor cliente que los inventores.** Un inventor paga una vez; una universidad, un centro de apoyo o un despacho tiene casos todas las semanas.

No encontré una encuesta sobre qué herramientas usan o echan en falta las oficinas de transferencia de la región. Ese dato hay que obtenerlo hablando con ellas.

## Modelo de negocio

Recomiendo vender un informe preliminar de novedad en español a instituciones que atienden inventores, con un nivel gratuito como embudo. Todo lo que sigue es una hipótesis de partida: el proyecto no tiene hoy ni un usuario ni una conversación con un cliente.

### La promesa

"Describe tu invención en español y recibe en minutos las patentes más cercanas, por qué se parecen, en qué clases caería y qué revisar antes de gastar en un abogado."

El clasificador CPC y la ecuación de búsqueda pasan a ser piezas internas de ese informe. El chat pasa a ser la forma de preguntar sobre el informe.

### A quién venderle

| Segmento | Qué le duele | Disposición a pagar | Veredicto |
| --- | --- | --- | --- |
| Oficinas de transferencia, centros TISC/CATI e incubadoras | Muchos casos por semana y poco personal que sepa buscar | Presupuesto institucional; compra lenta, contrato anual | Cliente principal |
| Despachos pequeños y agentes de propiedad industrial | Horas no facturables en el primer filtro de cada cliente | Media; decide una persona, en días | Cliente secundario y el más rápido de cerrar |
| Inventores, emprendedores y pymes | No saben si su idea ya existe ni cómo buscar | Baja y de una sola vez | Embudo gratuito y pago por informe |
| Corporativos con equipo de PI | Ya tienen PatSnap, Derwent o Questel | Alta, pero exigen cobertura y certificaciones | Descartar |

### Precios de partida

| Plan | Qué incluye | Precio a probar | Referencia |
| --- | --- | --- | --- |
| Gratis | Búsqueda y 2 o 3 informes breves al mes, con registro | 0 | Perplexity Patents es gratis; sin nivel gratuito no hay embudo |
| Informe completo | Un informe descargable en PDF, con citas y enlaces | 15 a 30 dólares por informe | Una búsqueda profesional ronda los 2.000 dólares en EE. UU. |
| Profesional | Informes ilimitados con uso razonable, historial y proyectos | 30 a 50 dólares al mes | Herramientas ligeras: 30 a 600 dólares al mes |
| Institucional | Varios usuarios, panel de casos, marca de la institución, acuerdo de confidencialidad | 1.500 a 4.000 dólares al año por centro | IPRally para equipos parte de 24.000 dólares al año |

Los rangos están pensados para poder adquisitivo latinoamericano y hay que validarlos con al menos diez conversaciones antes de escribir una línea de facturación.

### Costos

- **Fijos.** La estimación del propio repositorio (`ARQUITECTURA_Y_DESPLIEGUE_MVP.md`) es de 25 a 65 dólares al mes para una beta pequeña y de 70 a 105 con Supabase Pro y Vercel Pro. Sacar PyTorch del proceso de la API baja esa cifra.
- **Variables.** El costo de un informe lo dominan las llamadas al modelo de lenguaje. Con modelos de la gama ligera debería ser de centavos por informe, pero el proyecto nunca ha medido tokens: hay que instrumentarlo antes de fijar precios.
- **Punto de equilibrio.** Con costos fijos de unos 100 dólares al mes, tres suscripciones profesionales o un solo contrato institucional cubren la infraestructura. El costo real es el tiempo de quien lo construye y lo vende.

### Lo que hace defendible el negocio

1. **Confidencialidad como característica de producto:** plan de pago del proveedor de IA sin entrenamiento con los datos, política publicada, borrado a petición y, más adelante, un modo que no envíe el texto a terceros.
2. **Español y contexto local:** trámites, tasas y plazos de las oficinas de la región, y de la Decisión 486 andina, dentro del informe.
3. **Datos propios de uso:** cada corrección de un usuario sobre un código o un resultado mejora el sistema; ningún competidor global tiene esos datos en español.
4. **Relación con las instituciones:** un convenio con una red de centros de apoyo vale más que cualquier ventaja técnica.

### Qué no hacer

No cobrar por búsqueda, no construir redacción de solicitudes (ahí están los competidores con 40 millones de dólares por ronda) y no presentar el informe como opinión legal: es un filtro previo que termina recomendando a un profesional.

## Plan a futuro

El plan tiene cuatro etapas en seis meses, y solo la segunda decide si vale la pena seguir: diez entrevistas y un clasificador medido. Los plazos suponen una persona a tiempo parcial y cuentan desde el día en que se retome el proyecto.

| Etapa | Cuándo | Qué se hace | Criterio de salida |
| --- | --- | --- | --- |
| 1. Ordenar | Semana 1 | Parchear dependencias, fusionar #64 y #62, proteger `main` | CI en verde y `main` al día |
| 2. Validar | Semanas 2 a 5 | 10 entrevistas; k-NN y ventanas (#65); evaluación de 200 casos | 3 instituciones aceptan probarlo; `recall@40` sobre 50 % |
| 3. Piloto cerrado | Semanas 6 a 12 | Login y cuotas, Gemini de pago con aviso, informe descargable | 20 usuarios por semana; 1 institución pide pagar |
| 4. Cobrar | Meses 4 a 6 | Plan institucional, pagos, corpus abierto | 3 clientes de pago; costos fijos cubiertos |

Si el criterio de una etapa no se cumple, se replantea la etapa en vez de avanzar.

### Etapa 1. Ordenar

Es la tabla "Esta semana" de la sección anterior. No requiere ninguna decisión de producto y deja el repositorio en un estado desde el que cualquiera puede retomar.

### Etapa 2. Validar

Dos frentes en paralelo, porque uno es conversación y el otro es código:

1. **Diez entrevistas** con oficinas de transferencia, centros de apoyo, agentes de propiedad industrial e inventores. Tres preguntas bastan: cómo hacen hoy el primer filtro de una idea, cuánto tiempo les toma y qué pagarían por ahorrarlo. Llevar un informe de ejemplo hecho a mano, no la aplicación.
2. **El clasificador**, con el conjunto de evaluación ampliado: k-NN sobre patentes clasificadas, ventanas y comparación de modelos. Una fila en `HISTORIAL.md` por cada cambio.

Si las entrevistas no producen tres instituciones dispuestas a probarlo, el proyecto sigue siendo valioso como portafolio técnico y conviene decirlo así, sin invertir en las etapas 3 y 4.

### Etapa 3. Piloto cerrado

Lo mínimo para que diez o veinte personas invitadas lo usen sin riesgo: login, cuota diaria, proveedor de IA en plan de pago con aviso de privacidad, despliegue reproducible, analítica y el informe descargable. Es el alcance que ya describen `ARQUITECTURA_Y_DESPLIEGUE_MVP.md` y los issues #12, #13, #14 y #17.

Decisión técnica que abarata esta etapa: mover los embeddings a un servicio externo o a un proceso aparte, para que la API no cargue PyTorch.

### Etapa 4. Cobrar

Plan institucional con varios usuarios, pagos, y sustitución del corpus por una fuente abierta con cobertura amplia. Solo empieza cuando alguien del piloto pregunta cuánto cuesta.

### Más adelante, si la etapa 4 funciona

Vigilancia tecnológica con alertas, panoramas por tecnología para universidades, portugués para Brasil y un modo sin envío de datos a terceros para despachos.

## Riesgos y decisiones abiertas

El riesgo mayor es seguir puliendo ingeniería para un producto que nadie ha pedido; el segundo, publicar algo que envíe invenciones confidenciales a un proveedor que puede usarlas.

| Riesgo | Probabilidad | Impacto | Mitigación |
| --- | --- | --- | --- |
| Nadie quiere el producto tal como está definido | Alta | Alto | Diez entrevistas antes de más funciones; ver Plan |
| Divulgación de invenciones sin publicar a través del plan gratuito de Gemini | Alta si se publica hoy | Muy alto | Plan de pago, aviso, y solo datos públicos hasta entonces |
| El clasificador no llega a ser útil | Media | Medio | Criterio de corte ya definido; el informe no depende del código exacto |
| Un competidor gratuito cubre el español | Media | Alto | Diferenciarse por contexto local y canal institucional, no por tecnología |
| Licencia del corpus | Desconocida | Alto | Leer el contrato; migrar a datos abiertos |
| Abuso de endpoints sin autenticación | Alta si se publica hoy | Medio | Login y cuotas antes del primer enlace público |
| Dependencia de una persona y proyecto detenido ocho semanas | Alta | Alto | Metas de dos semanas con un criterio de salida cada una |
| Responsabilidad por un informe que alguien tome como opinión legal | Media | Alto | Texto de descargo claro y recomendación final de consultar a un profesional |

### Decisiones que solo puede tomar el dueño del proyecto

- [ ] ¿Esto es un negocio, un proyecto académico o un portafolio? La respuesta cambia casi todo lo demás; `/acerca` dice hoy "proyecto académico".
- [ ] ¿En qué país y con qué primer cliente se valida? Usé cifras de Colombia como ejemplo, sin saber si es el mercado objetivo.
- [ ] ¿Qué nombre queda: NextInventia o Patentólogos? Y registrar el dominio y la marca.
- [ ] ¿De dónde salieron los archivos `ppulse` y qué permite su licencia?
- [ ] ¿Cuántas patentes tiene hoy la tabla `patentes`? No está documentado y no consulté la base remota.
- [ ] ¿Quiénes son los cuatro colaboradores con acceso al repositorio y cuál es su papel a futuro?
- [ ] ¿Cuánto presupuesto mensual y cuántas horas por semana hay disponibles?

### Límites de esta auditoría

Revisé el código de la rama `feat/62`, el historial, los issues y los pull requests de GitHub, y ejecuté las pruebas, el lint y el build. No consulté la base de Supabase, no llamé a Gemini, no ejecuté las pruebas E2E ni `pip-audit`, y no levanté la aplicación para probarla a mano. Las cifras de mercado vienen de fuentes públicas abiertas el 13 de noviembre de 2026; los precios de competidores son en su mayoría estimaciones de terceros.
