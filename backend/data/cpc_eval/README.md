# Conjunto de evaluación de la clasificación CPC

Instrumento de medida de la recuperación y la recomendación de códigos CPC. Existe
porque hasta ahora las decisiones sobre esta feature se tomaban con un solo ejemplo, y
eso ya invirtió conclusiones dos veces (ver #59 y #61).

- `eval_set.jsonl` — el conjunto, **congelado**.
- `HISTORIAL.md` — una fila por corrida.
- `ultima_corrida.json` — detalle por caso de la última ejecución, no se versiona.

Se construye con `exel/build_cpc_eval_set.py` y se mide con `exel/run_cpc_eval.py`.

## Qué contiene

50 patentes de la tabla `patentes`, elegidas de forma deliberada y reproducible
(semilla fija). Una patente por familia: se deduplica por título normalizado, porque la
misma invención publicada dos veces podría caer una en desarrollo y otra en el apartado
y contaminar la medición.

Campos por caso:

| Campo | Contenido |
| --- | --- |
| `pn`, `dominio`, `seccion` | número de publicación, categoría temática, sección del primer código técnico |
| `split` | `desarrollo` (35 casos) o `apartado` (15 casos) |
| `longitud` | `corto` (<600 car.), `medio` (600–1400), `largo` (>1400) |
| `texto_corto_en` / `texto_corto_es` | solo el título: lo que escribiría alguien con prisa |
| `texto_largo_en` / `texto_largo_es` | título más abstract completo |
| `cpc_tecnicos` | respuesta esperada, sin esquemas de indexación ni sección Y |
| `cpc_transversales` | códigos `Y02`/`Y04` de la misma patente, aparte |

Reparto: H 12, F 11, G 9, B 9, C 6, E 2, A 1. 12 cortos, 26 medios, 12 largos. 25 casos
con etiqueta transversal y 25 sin ninguna. Los tres ejes se conservan en las dos
particiones.

## Las dos particiones

**Desarrollo (35 casos)** es con lo que se mide cada cambio.

**Apartado (15 casos) no se mira durante la optimización.** Se ejecuta una sola vez, al
final, para comprobar que la mejora fue real. Si desarrollo dice 85% y el apartado 68%,
lo que se ajustó fue el conjunto y no el problema. Mirarlo antes lo inutiliza: deja de
ser una comprobación independiente y pasa a ser parte de lo que se optimiza.

## Las métricas

| Métrica | Qué mide |
| --- | --- |
| `recall@40` | cuántos de los códigos esperados llegan a estar entre los 40 candidatos. Es el techo del sistema antes de que Gemini elija, y la única disponible sin gastar cuota |
| `acierto_exacto@5` | porcentaje de casos con al menos un código esperado exacto entre los 5 devueltos |
| `acierto_subclase@5` | igual, pero basta con acertar la subclase (4 primeros caracteres) |
| `recall@5` | media de `|esperados ∩ top 5| / min(5, |esperados|)`. Se normaliza por `min(5, ...)` para que una patente con 8 códigos no arrastre un techo artificial |

**Expectativa realista: `recall@5` en torno al 70–75%, no el 100%.** Los códigos de una
patente los asignó un examinador con la solicitud completa delante, no solo el abstract,
y son varios por patente. Perseguir el 100% sería perseguir el ruido del criterio humano.

## El suelo de ruido y el sesgo de longitud

Cuando la recuperación pase a trocear la descripción en ventanas (#65), el candidato se
puntúa por el máximo entre ventanas. Tomar el máximo de n muestras sube con n aunque el
texto no aporte más señal, así que un texto largo podría parecer mejor solo por tener más
ventanas. Como aquí el mismo caso se mide en versión corta y larga, ese efecto se
confundiría con una mejora.

Por eso cada corrida registra un **suelo de ruido** por caso: el máximo del coseno contra
una muestra fija de 1000 códigos, descartando los que comparten subclase con los
esperados de ese caso, para que sea ruido y no señal disfrazada. Si el suelo sube con el
número de ventanas, el sesgo existe y está cuantificado aparte de la señal.

**Qué hacer y qué no con ese número.** Restar el suelo a todos los candidatos de una
consulta **no cambia su orden**, porque es la misma resta para todos: no es una
mitigación del sesgo en el ranking. Sirve para comparar magnitudes **entre consultas
distintas**, que es lo que necesita el umbral relativo de las etiquetas transversales
(#66). Si alguna vez se ve que el sesgo afecta al orden dentro de una misma consulta, la
corrección es otra: normalizar **cada ventana** contra su propio fondo antes de tomar el
máximo, porque ahí la resta sí es distinta para cada ventana y por tanto sí reordena.

**Lo que ya se midió.** En la línea base, con una sola ventana, el texto largo tiene el
suelo de ruido más alto que el corto (0.576 contra 0.490) y sube más el ruido que la
señal: el margen entre el mejor candidato y el fondo cae de 0.130 a 0.100. Es decir, el
sesgo de longitud **no nace del troceado en ventanas**, existe ya en el vector de un
texto largo. Las cifras y su lectura están en [HISTORIAL.md](HISTORIAL.md). La
consecuencia práctica para #66 es que su umbral no puede ser un valor absoluto del
coseno: tiene que ser relativo al suelo de ruido de la misma consulta.

**Regla de interpretación:** las configuraciones se comparan siempre sobre la misma
variante, corta con corta y larga con larga, y con métricas de ranking. Nunca se comparan
puntuaciones absolutas entre textos de distinta longitud.

## Limitaciones, que hay que leer antes que los números

1. **El corpus está sesgado hacia energía.** Casi todo es ingeniería eléctrica y mecánica,
   con algo de química. A tiene 30 casos disponibles, E 48 y D solo 3, así que D queda
   fuera y A y E entran de forma simbólica. **Este conjunto no dice nada sobre
   biotecnología, farmacia, textil ni software puro.**
2. **El texto es de patente, no de persona.** Los abstracts son jurídico-formales
   («According to an aspect of the present invention...»). Nadie escribe así en el
   formulario. Por eso cada caso tiene versión corta y larga: para separar al menos el
   efecto de la longitud del efecto del registro.
3. **Los CPC de una patente no son una respuesta única.** Reflejan el criterio de un
   examinador y no se deducen del abstract. Un código que el sistema propone y no está en
   la lista puede ser correcto y contar aquí como fallo.
4. **Las traducciones al español las generó Gemini**, una sola vez al construir el
   conjunto. Son fieles en el vocabulario técnico, pero son traducción automática de un
   texto formal, no lenguaje espontáneo. La comparación entre `es` y `en` mide la brecha
   entre idiomas del modelo de embeddings, no la calidad de la redacción de un usuario.
5. **El techo de `recall@40` no es 1, es 0.92.** El 8% de los códigos esperados no existe
   en `titles.csv`: el catálogo indexado y la versión de la CPC con la que se clasificaron
   estas patentes no son la misma (`H02J7/63`, `F03D13/401` y similares son posteriores).
   Ningún caso se queda sin ningún código esperado, así que todos siguen siendo medibles,
   pero ese 8% es inalcanzable por construcción y no debe leerse como fallo del sistema.

Una advertencia de lectura, no del conjunto: en las corridas con `--variante corto` el
desglose por `corto/medio/largo` sigue refiriéndose a la longitud del **abstract** del
caso, no del texto medido, que ahí es siempre el título. Sirve para ver si las patentes
de abstract largo se comportan distinto, pero no es un desglose por longitud del texto
de entrada.

## Congelado

Una vez creado no se modifica. Si hace falta ampliarlo se crea `eval_set_v2.jsonl`: en
cuanto cambia el conjunto, las filas anteriores del histórico dejan de ser comparables.
Por eso cada corrida registra el sha256 del fichero.
