# Histórico de corridas del conjunto de evaluación CPC

Una fila por corrida. Se anota **antes y después** de cada cambio, para que la trayectoria
quede completa y no solo los resultados que favorecen al cambio.

Convenciones:

- `fase`: `recuperación` (solo embeddings locales, sin cuota) o `completa` (con Gemini).
- `split`: `desarrollo` salvo la corrida final de confirmación, que usa `apartado`.
- Las corridas de `apartado` se marcan en negrita: son las que no se repiten.
- `sha256` identifica la versión del conjunto. Si cambia, las filas anteriores dejan de
  ser comparables.

Las métricas se leen con las advertencias del [README](README.md), en particular que la
expectativa realista de `recall@5` está en torno al 70–75%.

## Corridas

| Fecha | Commit | Cambio medido | Fase | Split | Idioma / variante | recall@40 | exacto@5 | subclase@5 | recall@5 | sha256 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-09-19 | a331521 | línea base, sin #62 ni #65 | recuperación | desarrollo | es / largo | 0.044 | 0.029 | 0.314 | 0.006 | `c36a410b7e4b` |
| 2026-09-19 | a331521 | línea base, sin #62 ni #65 | recuperación | desarrollo | es / corto | 0.090 | 0.029 | 0.257 | 0.029 | `c36a410b7e4b` |
| 2026-09-19 | a331521 | línea base, sin #62 ni #65 | recuperación | desarrollo | en / largo | 0.108 | 0.086 | 0.371 | 0.040 | `c36a410b7e4b` |

`a331521` es el commit de `develop` sobre el que se midió. El commit que añade el
conjunto y el guion no cambia el comportamiento medido: solo aporta el instrumento.

### Magnitudes y suelo de ruido

Mismas corridas. Estas columnas no miden calidad, miden el sesgo de longitud: sirven
para saber si una mejora aparente viene de la señal o del fondo. **No se comparan entre
variantes de distinta longitud para juzgar calidad**, solo para cuantificar el sesgo.

| Fecha | Idioma / variante | ventanas | máximo medio | suelo de ruido medio | margen (máx − suelo) | descartados del ruido |
| --- | --- | --- | --- | --- | --- | --- |
| 2026-09-20 | es / largo | 1.0 | 0.676 | 0.576 | 0.100 | 263 / 35.000 |
| 2026-09-20 | es / corto | 1.0 | 0.620 | 0.490 | 0.130 | 263 / 35.000 |
| 2026-09-20 | en / largo | 1.0 | 0.671 | 0.546 | 0.125 | 263 / 35.000 |

Las métricas de calidad se reprodujeron exactas al tomar estas magnitudes el 2026-09-20,
lo que confirma que la corrida es determinista con el conjunto congelado.

## Lectura de la línea base

El punto de partida es malo y conviene decirlo sin adornos: en el mejor de los tres
casos, solo el 11% de los códigos esperados llega a estar entre los 40 candidatos, y el
sistema acierta un código exacto en el 9% de los casos. Los códigos correctos existen en
el índice —el 92% de los esperados está, y ningún caso se queda sin ninguno— pero la
recuperación los deja en puestos que van del 300 al 70.000 de 259.657.

`acierto_subclase@5` entre 26% y 37% dice que el sistema sí cae a veces en el vecindario
correcto, pero falla el símbolo concreto.

Dos comparaciones que ya orientan el trabajo pendiente:

- **Inglés largo (0.108) rinde mejor que español largo (0.044)**, con el mismo caso y los
  mismos códigos esperados. Es la brecha entre idiomas que tiene que medir #61.
- **Español corto (0.090) rinde mejor que español largo (0.044)**, aunque el texto corto
  sea solo el título. Coherente con el truncamiento a 128 tokens de #65: del texto largo
  el modelo solo lee el arranque formulario del abstract.

La expectativa de 70–75% de `recall@5` del README es el objetivo de un sistema que
funcione, no una predicción de la línea base. Hoy está en 0.006–0.040.

## Lectura del sesgo de longitud

Hoy la recuperación usa **una sola ventana** (`ventanas = 1.0` en las tres corridas),
así que todavía no existe el efecto de «máximo de n muestras» que #65 va a introducir.
Aun así el sesgo de longitud ya se mide, y no es pequeño:

- **El texto largo tiene el suelo de ruido más alto que el corto: 0.576 contra 0.490.**
  Con una sola ventana esto no puede venir del máximo entre ventanas. Es el propio
  vector: el embedding de un texto largo está más cerca de *todo*, también de códigos sin
  ninguna relación con el caso.
- **El texto largo sube más el ruido (+0.086) que la señal (+0.056).** El margen entre el
  mejor candidato y el fondo cae de 0.130 a 0.100. El texto largo no separa mejor: separa
  peor.

Esto da una explicación cuantitativa a lo que la tabla de calidad ya enseñaba: el texto
largo rinde peor que el título solo. Coherente con el truncamiento a 128 tokens (#65),
porque lo que el modelo llega a leer del abstract es el arranque formulario, que se
parece un poco a cualquier cosa.

**Corrección pendiente, anotada para #66:** el umbral de las etiquetas transversales no
puede ser un valor absoluto del coseno. Un umbral fijo calibrado con textos cortos
marcaría como relevante casi cualquier cosa en un texto largo, cuyo fondo está 0.086 más
arriba. El umbral tiene que ser relativo al suelo de ruido de esa misma consulta.

`descartados del ruido` = 263 de 35.000 muestras, unos 7,5 por caso. El issue #64
anticipaba «cero o casi»; la medición dice que no, porque las subclases esperadas de un
caso reúnen bastantes más códigos de los que sugiere la proporción 1000 / 259.657. No
invalida nada —para eso estaba el descarte—, pero confirma que descartar era necesario y
no una precaución vacía.
