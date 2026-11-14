## Issue

Closes #
<!-- Usa "Refs #" si este PR resuelve solo una parte del issue. -->

## Cambios

-

## Definition of Done

No se fusiona hasta que todas las casillas de esta sección y de «Criterios comunes»
estén marcadas. Si un criterio no aplica, táchalo y explica por qué en vez de borrarlo.

Criterios propios de este PR (los del issue que resuelve):

- [ ]

Criterios comunes:

- [ ] El CI está en verde.
- [ ] Ejecuté en local los checks del área afectada (ver tabla de verificación de `AGENTS.md`).
- [ ] La documentación, ejemplos y contratos afectados están actualizados.
- [ ] El diff no contiene secretos, datos privados, artefactos generados ni cambios ajenos.
- [ ] La descripción recoge la evidencia de verificación y los riesgos.

### Después de fusionar

Criterios que solo se pueden comprobar con el cambio ya en la rama destino: que una
configuración quedó activa, que una ejecución programada corrió, que un despliegue
funciona. Borra esta sección si no hay ninguno.

- [ ]

Quien fusiona revisa estas casillas justo después del merge: marca las que ya se
cumplen con su evidencia y la fecha, y deja cada una de las demás pendiente con la
fecha o el comando que la comprobará. El issue relacionado no se cierra hasta que
estén todas marcadas. Las descripciones de PR ya fusionados se editan con
`gh api -X PATCH repos/<owner>/<repo>/pulls/<numero> -F body=@<archivo>`, porque
`gh pr edit` falla en este repositorio.

## Verificación

Comandos ejecutados y resultados.

## Riesgos y reversión

