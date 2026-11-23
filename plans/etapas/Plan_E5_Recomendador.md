# Plan de la etapa E5: motor de recomendaciones de DCIC-Flix26

Hito: que `recommender-service` indexe el catálogo saneado al recibir la señal de datos listos, responda recomendaciones personalizadas y películas similares en menos de 100 ms, y que el frontend las muestre (o las mantenga en espera) según el estado del sistema, con `docker compose up --build` en verde en cada commit.

Este documento sigue la plantilla del plan de desarrollo de microservicios. Organiza el trabajo de E5: estrategia, decisiones, commits atómicos, riesgos y cambios pendientes en otras etapas. No contiene implementación.

Fecha tope de entrega del proyecto: **08/12/2026 23:59 hs**. Cierre tentativo de E5 en el calendario: **05/12**.

## Reglas de trabajo

Se heredan las del plan del esqueleto y las del plan de microservicios. Las específicas de esta etapa:

- **Un commit, un propósito.** Cada commit es atómico y deja `docker compose up --build` en verde.
- **Un commit no se propone si algo está en rojo.** Antes de pedir autorización deben pasar `pytest` y `ruff check` de `recommender-service` y de `flix_common`, y la comprobación del commit. Los commits que tocan el gateway o el frontend suman sus propios tests, lint y build.
- **No se avanza sin autorización explícita del usuario.** Ciclo por commit: (1) decisiones abiertas del commit, (2) aprobación, (3) archivos completos, (4) comprobación corrida por el equipo, (5) aprobación y mensaje de commit.
- **Leer antes de escribir.** Antes de generar código de un commit se leen los archivos reales: el stub actual de `recommender-service`, el layout de un servicio ya implementado (por ejemplo `data-reader`) y `flix_common`. Los nombres de módulos de este plan son tentativos y se ajustan al layout real.
- **Rama única:** `feat/recomendador`, creada desde `main` actualizado y mergeada con `--no-ff`, sin squash. Los commits de documentación de esta etapa van en la misma rama.
- **Sin credenciales hardcodeadas.** Los secretos de RabbitMQ se leen desde `/run/secrets` con `flix_common`. El servicio no usa `LLM_API_KEY` ni la red `egress`, y no tiene acceso a Mongo.
- **Calidad transversal:** sin comentarios explicativos, sin código muerto, dependencias mínimas y estilo homogéneo con el resto de los servicios.
- **Frontend (commits 10 y 11):** se sigue la skill `skills/flix-frontend-ui/`. Si la rama `chore/skills` todavía no está en `main` al empezar, se avisa antes de implementar.
- **Limitación del entorno de Claude:** sin Docker en ese entorno, las comprobaciones con contenedores las corre el equipo. Claude valida de forma estática (sintaxis, imports, tests unitarios y lint).
- **Mensajes de commit:** Conventional Commits en español, `tipo(alcance): descripción en minúsculas`.

## Decisiones ya cerradas

| # | Decisión |
| --- | --- |
| R1 | Enfoque **A+**: filtrado por contenido (TF-IDF sobre metadata), popularidad bayesiana para el cold start, explicaciones por recomendación y evaluación offline mínima. |
| R2 | **MMR descartado.** No figura ni como mejora. |
| R3 | **Review soup** y **filtrado colaborativo (SVD/ALS)** quedan como posibles mejoras (sección 7), sin commits condicionales en el plan. |
| R4 | La evaluación offline es un commit propio y sus resultados se documentan en el README. |
| R5 | Sin `scikit-surprise`: no se usa filtrado colaborativo en la base de E5. |

Cualquier cambio a estas decisiones reabre los commits afectados.

## 1. Responsabilidad única del servicio y su lugar en el diagrama

`recommender-service` construye y sirve los índices de recomendación. Consume datos saneados desde `data-reader`, los indexa en memoria y responde consultas de solo lectura. No escribe datos, no accede a Mongo y no llama a servicios externos.

```
data-reader --(RabbitMQ, lectura masiva)--> recommender-service --(HTTP, red backend)--> api-gateway --> frontend
cleaning-agent --(system.events: data.clean)--> recommender-service --(system.events: recommender.ready)--> catalog-service (estado)
```

## 2. Redes, colas, exchanges y rutas

**Redes:** `backend` y `messaging`, según la tabla de redes vigente. Esta etapa no agrega redes.

**Mensajería** (los nombres definitivos salen de las constantes de `flix_common` fijadas en E0):

- Lectura masiva de películas y reseñas por la cola de lectura masiva de `data-reader`.
- Lectura del estado de curación por la cola de lectura interactiva de `data-reader`.
- Consumo del evento `data.clean` de `system.events` mediante una cola durable propia del recomendador, declarada en `definitions.json` (E0).
- Publicación del evento `recommender.ready` en `system.events`.

**HTTP interno (puerto 8000):** el gateway consulta al recomendador por la red `backend`. Rutas propuestas, que se cierran en los commits 7 y 9:

- `GET /users/{user_id}/recommendations`
- `GET /movies/{movie_id}/similar`
- `GET /health`

## 3. Requisitos del enunciado que cubre

- §6 Libertad técnica total: elegir y justificar un enfoque.
- §6.1 Documentar en el `README.md` la estrategia, por qué se eligió y consideraciones relevantes.
- §6.2 Latencia objetivo menor a 100 ms; prohibido reentrenar o calcular similitudes contra todo el catálogo dentro de una petición HTTP; precomputar matrices, entrenar modelos o mantener índices en memoria durante el arranque o en procesos de fondo.
- §4.A.4 Escuchar la señal de datos listos, indexar o entrenar y confirmar su operatividad con el evento correspondiente.
- §4.A.3 Permanecer deshabilitado o en espera hasta entonces.
- §4.B Warm start: operativo en pocos segundos, sin repetir la barrida pesada.
- §7.5 "Recomendadas para vos" en la página principal (según el usuario activo) y "Películas similares" en la ficha de película (afinidad temática o co-visualización).
- §10 Rúbrica: enfoque creativo y fundamentado, latencia mínima y manejo de cold start.

## 4. Estrategia adoptada (A+)

**Contenido.** Cada película se representa con un vector TF-IDF construido por bloques de campos: géneros, directores y reparto, y sinopsis (`plot` y `fullplot`). Cada bloque tiene un peso fijo y el vector final se normaliza, de modo que el producto punto equivale a la similitud coseno.

**Similares.** Para cada película se precomputa el top-K de vecinas por similitud coseno, calculado por bloques de filas con producto disperso. Nunca se materializa la matriz densa completa de películas contra películas. En la petición solo se lee una lista precomputada.

**Recomendadas para vos.** El perfil de cada usuario es el promedio de los vectores de sus películas ponderado por su rating. Se puntúa todo el catálogo contra ese perfil al indexar (por lotes de usuarios, nunca en la petición), se excluyen las películas ya vistas y se guarda el top-N por usuario. Cada recomendación guarda una explicación estructurada: la película del historial que más aportó y los atributos compartidos.

**Cold start.**
- Usuario sin historial: lista global de populares con rating ponderado estilo IMDb, marcada como `popular` para que la interfaz no la presente como personalizada.
- Película sin reseñas: no necesita tratamiento especial, porque su vector de contenido no depende de las reseñas.

**Latencia.** Todo vive en memoria como arrays y diccionarios. Una petición es un lookup más la armada de la respuesta.

**Por qué este enfoque.** Hay unas 3 reseñas por película y unas 30 por usuario, con una densidad de matriz de ~0,15%, además de usuarios sintéticos cuya estructura de gustos se desconoce. Con ese panorama el contenido es la señal más robusta y explicable, y la evaluación offline (commit 6) verifica con datos si la personalización supera a la popularidad.

## 5. Decisiones abiertas

Cada decisión se plantea y se aprueba en el commit que la necesita, salvo P2, P12 y P13, que condicionan el diseño y conviene cerrar antes de empezar el commit 1.

| # | Decisión | Propuesta | Alternativas | Se cierra en |
| --- | --- | --- | --- | --- |
| P1 | Dependencias | `numpy`, `scipy` y `scikit-learn` con versiones fijadas | TF-IDF a mano (más código y riesgo, sin ventaja) | Commit 2 |
| P2 | Disparo del indexado | Consultar el estado de curación al arrancar y suscribirse a `data.clean`, con un único punto de entrada idempotente por versión de datos | Solo evento (frágil ante reinicios y warm start); solo consulta periódica (latencia) | Commit 1 |
| P3 | Composición del vector de contenido | Bloques TF-IDF por campo con pesos fijos | Una sola soup concatenada (más simple, pesos no ajustables) | Commit 2 |
| P4 | Tamaños K y N | K = 30 vecinas y N = 50 recomendaciones, como constantes del módulo | Variables de entorno (más superficie sin necesidad real) | Commits 3 y 5 |
| P5 | Fuente de popularidad | Campos IMDb del catálogo (rating y votos) | Reseñas de la comunidad (muy ruidosas con ~3 por película); mezcla de ambas | Commit 4 |
| P6 | Pesos del perfil de usuario | Rating centrado en la media del usuario, descartando los valores negativos | Solo ratings de 4 o más con peso uniforme; rating crudo | Commit 5, ajustada con el 6 |
| P7 | Forma de la explicación | Estructura (tipo, película origen, atributos compartidos) y texto armado en el frontend | Texto en español desde el backend (acopla idioma y complica E6a) | Commits 5 y 7 |
| P8 | Dónde corre la evaluación | Módulo dentro del servicio, ejecutado con `docker compose run --rm` | Servicio extra en el compose; script externo con datos exportados (requeriría acceso a Mongo, que la arquitectura no permite) | Commit 6 |
| P9 | Métricas | Leave-one-out con HitRate@10 y NDCG@10, contra baselines de popularidad y aleatorio | Sumar una métrica por género | Commit 6 |
| P10 | `/health` y respuestas durante la construcción | `/health` sano mientras haya conexión (estado en `details`) y consultas con 503 y código estable hasta estar listo | `/health` no sano hasta estar listo (rompe `depends_on` y el arranque) | Commit 7 |
| P11 | Contrato de respuesta | Tarjetas embebidas (id, título, año, géneros, poster), más `strategy` y `reason` | Solo ids, con el gateway componiendo contra el catálogo (salto extra y más latencia) | Commit 7 |
| P12 | Warm start | Reconstruir en cada arranque desde `data-reader`; umbral propuesto de 10 s de construcción; volumen con artefactos solo si se supera | Persistir artefactos siempre (volumen e invalidación por versión de datos, más código) | Se mide en el commit 5 y se decide antes del 8 |
| P13 | Actualización con reseñas nuevas | Ninguna en E5; el límite se documenta (sección 7) | Refresco por usuario ante reseña persistida (depende de E4); refresco periódico completo | Commit 7 |
| P14 | Rutas HTTP del recomendador y del gateway | Las propuestas de la sección 2 | Otras convenciones, según el gateway real | Commits 7 y 9 |

## 6. Commits

Todos en la rama `feat/recomendador`. Cada uno termina con `pytest` y `ruff check` en verde y `docker compose up --build` sin errores. Los tests unitarios usan datos sintéticos pequeños y un lector falso, sin depender de Docker.

### Commit 1. `feat(recommender): carga de datos y disparo del indexado` [X]
- **Alcance:**
  - Cliente de lectura masiva y paginada de películas y reseñas por `data-reader`, con modelos de dominio en memoria.
  - Estados `waiting` y `building`, visibles en `details` de `/health`. `ready` y `failed` se agregan en los commits que los producen.
  - Al arrancar, consulta el estado de curación: si está saneado carga de inmediato, y si no, espera `data.clean`. Ambos caminos convergen en un único punto de entrada protegido contra ejecuciones simultáneas.
- **Decisiones a cerrar:** P2.
- **Comprobación:**
  - Tests con lector falso: paginación, identificadores serializados como texto, fallo parcial del lector.
  - Arranque en frío: `healthy` en `waiting` durante la curación y carga al llegar `data.clean`, con conteos que coinciden con los de la base saneada.
  - Warm start: carga inmediata sin esperar evento.

### Commit 2. `feat(recommender): índice de contenido tf-idf` [X]
- **Alcance:**
  - Normalización de la metadata, vectorizador por bloques de campo con pesos y matriz dispersa normalizada indexada por película.
  - Tolerancia a campos ausentes.
  - Registro del tiempo de construcción y del tamaño del vocabulario.
- **Decisiones a cerrar:** P1, P3.
- **Comprobación:**
  - Tests: película sin sinopsis, campos vacíos, orden estable del índice, normalización de las filas.
  - Con datos reales, el log informa tiempo y tamaño.

### Commit 3. `feat(recommender): vecinos precomputados por película` [X]
- **Alcance:** top-K de vecinas por bloques de filas, excluyendo la propia película y guardando solo ids y scores en arrays.
- **Decisiones a cerrar:** P4 (K).
- **Comprobación:**
  - Test de igualdad contra fuerza bruta sobre una matriz pequeña.
  - Con datos reales se mide tiempo y pico de memoria, sin superar el límite del contenedor.

### Commit 4. `feat(recommender): popularidad bayesiana y cold start` [X]
- **Alcance:** rating ponderado estilo IMDb con los campos del catálogo, lista global ordenada y manejo de películas sin rating o sin votos.
- **Decisiones a cerrar:** P5.
- **Comprobación:**
  - Tests de la fórmula, empates y datos faltantes.
  - Revisión del top con datos reales: sin películas de pocos votos en las primeras posiciones.

### Commit 5. `feat(recommender): perfiles y top-n por usuario con explicaciones` [X]
- **Alcance:**
  - Perfil por usuario, puntuación contra el catálogo por lotes de usuarios, exclusión de vistas y top-N.
  - Explicación estructurada por recomendación.
  - Usuarios sin historial resueltos con la lista de populares, marcada como `popular`.
- **Decisiones a cerrar:** P4 (N), P6, P7.
- **Comprobación:**
  - Tests: perfil, exclusión de vistas, explicación, usuario con una sola reseña, usuario sin historial.
  - Con datos reales se mide el tiempo total de construcción (insumo de P12) y se revisan a mano tres usuarios con historial reconocible.

### Commit 6. `test(recommender): evaluación offline` [X]
- **Alcance:**
  - Módulo ejecutable con `docker compose run --rm recommender-service`, que reutiliza los mismos constructores de producción.
  - Protocolo leave-one-out con semilla fija: por usuario con suficientes reseñas positivas se retiene una, se arma el perfil con el resto y se rankea el catálogo no visto.
  - Baselines de popularidad y aleatorio. Salida como tabla Markdown por stdout.
  - Como el índice de contenido no depende de las reseñas, no hace falta reconstruirlo por usuario.
- **Decisiones a cerrar:** P8, P9.
- **Hito de decisión:** los resultados se presentan al usuario antes de seguir. Si A+ no supera a la popularidad, se discute qué hacer (ajustar pesos, revisar la sección 7 o documentar el hallazgo) antes del commit 7.
- **Comprobación:**
  - Tests de las métricas con casos calculados a mano.
  - Corrida real reproducible: dos ejecuciones dan la misma salida.

### Commit 7. `feat(recommender): api de consulta` [X]
- **Alcance:**
  - Endpoints de recomendaciones y similares con tarjetas embebidas, `strategy` y `reason`.
  - Respuesta 503 con código estable mientras el índice no esté listo, 404 para usuario o película desconocidos y validación de `limit`.
  - Estado interno `ready` al terminar la construcción.
- **Decisiones a cerrar:** P10, P11, P13, P14 (rutas del recomendador).
- **Comprobación:**
  - Tests: las rutas solo leen estructuras precomputadas (las funciones de entrenamiento y similitud se reemplazan por otras que fallan si se invocan), 503, 404, cold start de usuario y de película.
  - Consultas desde dentro de la red con datos reales.

### Commit 8. `feat(recommender): evento de recomendador listo` [X]
- **Alcance:**
  - Publica `recommender.ready` con cantidad de películas y usuarios indexados, versión de datos y segundos de construcción.
  - Un nuevo `data.clean` con la misma versión de datos no reconstruye: vuelve a emitir el evento de listo.
  - Estado `failed` con reintentos acotados y registro.
- **Decisiones a cerrar:** P12 (con la medición del commit 5).
- **Comprobación:**
  - Arranque en frío: espera, luego `ready` y evento emitido, con `/api/status` mostrando `recommender_ready`.
  - Warm start (`down` y `up` sin `-v`): operativo dentro del umbral acordado.
  - Reinicio solo del recomendador con el sistema ya saneado: reconstruye por el estado de curación y no queda esperando un evento que no llegará.

### Commit 9. `feat(gateway): rutas de recomendaciones` [X]
- **Alcance:** rutas en el gateway con timeout corto, validación del formato de `user_id`, tipos Pydantic de la respuesta y traducción del 503 del recomendador a un código estable para el frontend.
- **Decisiones a cerrar:** P14 (rutas del gateway).
- **Comprobación:**
  - Tests con un upstream falso.
  - Respuestas reales por `http://localhost:8080/api/...`, con 503 durante el arranque en frío.
  - El gateway sigue sin conexión a RabbitMQ.

### Commit 10. `feat(frontend): recomendadas para vos` [X]
- **Alcance:**
  - Sección en la página principal que usa el usuario activo del selector de E4.
  - Estados: en espera (bloqueada con mensaje de curación) hasta `recommender_ready`, cargando, personalizada, populares y error.
  - Motivo visible en cada tarjeta.
  - Desbloqueo automático por el polling de `/api/status`, sin recargar.
- **Comprobación:**
  - `tsc` y build del frontend sin errores, y los tests del frontend que existan en verde.
  - Arranque en frío: sección bloqueada y luego habilitada sin recargar.
  - Cambio de usuario actualiza la lista.
  - Usuario sin historial ve populares y no se presenta como personalizada.

### Commit 11. `feat(frontend): películas similares en la ficha` [X]
- **Alcance:** sección "Películas similares" en la ficha con los mismos estados que el commit 10 (componente de espera reutilizado) y atributos compartidos como motivo.
- **Comprobación:**
  - `tsc` y build sin errores.
  - Ficha de una película con y sin reseñas.
  - Estado en espera durante la curación.

### Commit 12. `test(recommender): medición de latencia` [X]
- **Alcance:** `scripts/measure_recommender_latency.py` con biblioteca estándar, conexión persistente y descarte de calentamiento. Muestra usuarios (incluidos usuarios sin historial) y películas, y reporta p50, p95, p99 y máximo extremo a extremo por el puerto 8080. Termina con código distinto de cero si el p99 es de 100 ms o más.
- **Comprobación:** p99 menor a 100 ms con una muestra suficiente, con los resultados registrados para el README.

### Commit 13. `docs(recommender): estrategia, evaluación y latencia` [ ]
- **Alcance:** sección del README con la estrategia y su justificación, el flujo de arranque en frío y warm start, la tabla real de la evaluación (commit 6), los percentiles reales de latencia (commit 12), los límites conocidos y las mejoras evaluadas o descartadas. La integración final del README queda en E7.
- **Comprobación:** cada afirmación del texto está respaldada por un resultado de los commits 6 o 12.

### Cierre de la etapa
Con los 13 commits aprobados, se mergea `feat/recomendador` a `main` con `--no-ff` y se verifica `docker compose up --build` desde un clon limpio.

### Orden y paralelismo
Los commits 1 a 5 solo necesitan `data-reader` (E1) y pueden desarrollarse antes de que cierren E2b y E3b, siempre sobre una rama creada desde `main` actualizado. El commit 6 necesita datos saneados (E2b). El 8 necesita los contratos de eventos de E0 y que `catalog-service` refleje el estado (E3b). El 10 necesita además el selector de usuario de E4.

## 7. Posibles mejoras

Quedan fuera del plan y sin commit asignado. Se evalúan al final si sobra tiempo o si la evaluación del commit 6 las justifica.

- **Review soup:** indexar el texto de las reseñas por película como bloque extra del vector de contenido. Se mide contra A+ con el mismo script de evaluación.
- **Filtrado colaborativo (SVD/ALS propio con numpy y scipy)** y fusión de scores con el contenido, si la evaluación muestra señal colaborativa.
- **Co-valoración para similares,** con *shrinkage* por la escasez de reseñas por película.
- **Refresco por usuario ante reseña persistida:** recalcular en segundo plano el perfil y el top-N de un solo usuario al recibir el evento de E4. Corrige el límite actual: las votaciones posteriores a la construcción no se excluyen de la lista hasta reconstruir.
- **Mezcla ligera de popularidad en el score** de las recomendaciones personalizadas.
- **Reducción de dimensionalidad (LSA)** si el tiempo de construcción excede el umbral de warm start.
- **Persistencia de artefactos en un volumen** (ver riesgo R1).

## 8. Riesgos y criterios de salida

### Riesgos

| # | Riesgo | Mitigación |
| --- | --- | --- |
| R1 | El tiempo de construcción supera el umbral de warm start (P12). | Medir desde el commit 2. Reducir vocabulario (`min_df`, `max_features`), luego LSA, y como último recurso persistir artefactos en un volumen. En ese caso el volumen deja de ser mejora y pasa a requisito, y se plantea como decisión antes del commit 8. |
| R2 | La personalización no supera a la popularidad (usuarios sintéticos sin estructura de gustos). | El commit 6 lo detecta antes de invertir en API y frontend. El resultado se documenta con honestidad en el README. |
| R3 | Una votación posterior a la construcción no se excluye de la lista. | Límite documentado (P13). Mejora posible en la sección 7. |
| R4 | Las dependencias numéricas aumentan el tamaño de la imagen y el tiempo de build. | Versiones fijadas y ruedas precompiladas. Se verifica el tiempo de `docker compose up --build`. |
| R5 | Faltan contratos de E0 (cola propia para `data.clean`, lecturas masivas, versión de datos). | Se verifican al empezar. Se anotan como cambios pendientes (sección 9). |
| R6 | Pico de memoria al calcular vecinas o puntuar usuarios. | Procesamiento por bloques con tamaño de bloque constante y medición del pico en los commits 3 y 5. |
| R7 | El frontend de recomendadas necesita el selector de usuario de E4. | Verificar E4 antes del commit 10. Si no está, reordenar o posponer el commit. |
| R8 | Tiempo insuficiente antes del 08/12. | Los commits 12 y 13 no se pueden omitir (latencia y documentación pesan en la rúbrica). La evaluación (6) tampoco, porque respalda la fundamentación. |

### Criterios de salida

- Latencia p99 menor a 100 ms medida con el script del commit 12.
- Ninguna ruta HTTP entrena ni calcula contra el catálogo, verificado por tests.
- Arranque en frío: recomendador en espera, luego operativo tras `data.clean` y con su propio evento emitido, y el frontend desbloquea sin recargar.
- Warm start: operativo dentro del umbral acordado en P12.
- Usuarios sin historial y películas sin reseñas reciben respuestas coherentes.
- Resultados de la evaluación offline y de la latencia registrados en el README.
- `pytest`, `ruff check`, build del frontend, `docker compose up --build` y la suite de red (`scripts/verify-network.sh`) en verde.

## 9. Cambios necesarios en otros servicios y planes

Anotados como pendientes. No se implementan en esta etapa.

- **E0 (contratos):**
  - Operación de lectura masiva y paginada de películas y reseñas.
  - Lectura del estado de curación.
  - Evento `data.clean` con versión de datos en el payload.
  - Cola durable propia del recomendador enlazada a `data.clean`, con sus permisos en `broker-init`.
  - Payload de `recommender.ready` y constantes en `flix_common`.
- **E1 (`data-reader`):** implementar esas lecturas con proyección de campos y serialización de identificadores como texto.
- **E3b (estado):** `catalog-service` consume `recommender.ready` y lo refleja en `/api/status` (`recommender_ready` y fase `indexing` a `ready`).
- **E4 (interacciones):** el selector de usuario es prerrequisito del commit 10. El evento de reseña persistida es prerrequisito de la mejora de refresco por usuario.
- **Plan de desarrollo de microservicios:** la tabla de dependencias debe indicar que la parte de frontend de E5 depende también de E4.
- **E7 (cierre):** ampliar `scripts/verify_network.py` para cubrir el recomendador y sus colas, e integrar la sección del README de esta etapa en el README final.