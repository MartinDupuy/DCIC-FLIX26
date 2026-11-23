# Plan de E4: Interacciones asincrónicas de DCIC-Flix26

Hito: que un voto con comentario viaje del navegador a MongoDB solo a través de RabbitMQ, sin pérdida de mensajes, con las valoraciones bloqueadas hasta que el sistema esté `ready`, y dejando `docker compose up --build` en verde en cada commit.

Rama: `feat/interacciones` (un commit por punto, sin squash, merge a `main` con `--no-ff` o pull request).
Depende de: E1 (capa de datos) y E3b (estado del sistema), ambas mergeadas en `main`.
Cierre tentativo del plan general: 02/12/2026.

## Estado de este documento

Este plan se escribió a partir del Plan de desarrollo de microservicios y de las decisiones ya registradas del proyecto. **No se leyeron los archivos reales de `flix_common`, `infra/rabbitmq`, `data-reader` ni `data-writer` tal como quedaron tras E0, E1 y E3b.** Los nombres de colas, constantes y rutas que aparecen abajo son provisorios. Antes del commit 1 hay que contrastarlos con el repositorio (en particular el cambio de operaciones `OP_*` a rutas REST `ROUTE_*` de data-reader y data-writer) y ajustar este documento.

## Reglas de trabajo

Se heredan las del plan de microservicios:

- Cada commit deja `docker compose up --build` en verde y sin pasos manuales.
- Cada decisión se aprueba antes de implementarse y se alinea con el enunciado.
- Credenciales de Mongo y RabbitMQ desde `/run/secrets`; nada hardcodeado. La API key no interviene en esta etapa.
- Ciclo por commit: decisiones, aprobación, archivos completos, comprobación corrida por el equipo (sin Docker en el entorno de Claude), aprobación y mensaje.
- Commits en Conventional Commits en español, `tipo(alcance): descripción en minúsculas`.
- Sin código muerto, sin dependencias superfluas y sin comentarios genéricos; estilo homogéneo con los demás servicios.

## 1. Responsabilidad y lugar en el diagrama

| Componente | Responsabilidad en E4 | Redes |
| --- | --- | --- |
| `user-service` | Listar y buscar usuarios, devolver su historial, validar la interacción y publicarla en RabbitMQ. No escribe en Mongo. | `backend`, `messaging` |
| `data-writer` | Consumir la cola de interacciones y persistirlas en Mongo con ack manual, reintentos y cola de fallidos. | `messaging`, `data` |
| `data-reader` | Servir lecturas de usuarios e historial (solo lectura). | `messaging`, `data` |
| `api-gateway` | Exponer `/api/users*` y `/api/interactions` y delegar en `user-service`. Sin acceso a RabbitMQ. | `edge`, `backend` |
| frontend | Selector de usuario, formulario de estrellas y comentario, historial y bloqueo visual. | `edge` |

Las redes no cambian. `user-service` publica, `data-writer` consume: ningún otro servicio escribe en Mongo.

## 2. Colas, exchanges y rutas

Nombres provisorios, a confirmar con las constantes de `flix_common`.

| Elemento | Detalle |
| --- | --- |
| Cola `interactions` | Durable. Publica `user-service`, consume `data-writer`. |
| Cola de espera `interactions.retry` | Durable, con TTL de mensaje y dead-letter hacia `interactions`. Sirve para reintentos diferidos. |
| Cola `interactions.failed` | Durable. Destino final de mensajes malformados o que agotaron reintentos. |
| Exchange `interactions.dlx` | Enruta los rechazos hacia `retry` y `failed`. |
| Evento `review.persisted` | Sobre `system.events`, publicado por `data-writer` tras persistir. |

Todo se declara en `definitions.json`; los permisos van en `broker-init` (los usuarios del broker no pueden configurar colas):

- `user-service`: escritura sobre `interactions`.
- `data-writer`: lectura sobre `interactions` y escritura sobre `system.events`.

## 3. Requisitos del enunciado que cubre

- §3 Ingesta asincrónica y resiliencia: las interacciones no impactan de forma síncrona en la base desde el cliente; pasan por RabbitMQ para absorber ráfagas y persistir de forma confiable.
- §3 Mínimo privilegio: el frontend solo habla con el gateway; únicamente `data-writer` escribe en Mongo.
- §4.A.3 y §7.6: la emisión de valoraciones queda pausada hasta `ready`, con bloqueo visual y rechazo en backend.
- §4.A.5: desbloqueo automático al llegar `ready`, sin recargar.
- §7.3 Selector de identidad de usuario (`usr_0001` a `usr_2000`).
- §7.4 Interacción unificada: estrellas de 1 a 5 y reseña en una misma acción, con publicación en RabbitMQ y consumidor desacoplado que persiste en Mongo.
- §10 Rúbrica de mensajería: sin pérdida de mensajes, manejo de errores en el consumidor y sin acoplamiento innecesario.

## 4. Decisiones abiertas

Cada una con propuesta y alternativas. Ninguna se implementa hasta que se apruebe.

### E4-P1. Voto repetido del mismo usuario sobre la misma película
- **Propuesta:** reemplazar (el último voto gana) mediante upsert por la clave `(user_id, movie_id)`. Es la misma regla que debe aplicar el agente en E2b al resolver colisiones, y permite que el usuario corrija su opinión desde la interfaz.
- **Alternativas:** rechazar con error explícito (más simple, pero el usuario no puede editar); conservar ambos votos (rompe la unicidad que el agente impone).
- **Condición:** confirmar el criterio que adoptó E2b para que ambas reglas coincidan.

### E4-P2. Idempotencia y orden de mensajes
- **Propuesta:** el frontend genera un identificador por envío y `user-service` lo propaga como `interaction_id` (el `event_id` de `BaseMessage`). El writer guarda `submitted_at` y solo aplica el upsert si el mensaje es más reciente que el documento almacenado, de modo que un reintento viejo no pisa un voto nuevo.
- **Alternativas:** generar el id solo en `user-service` (no protege contra doble clic); upsert ciego sin comparar fechas (más simple, con riesgo de reordenamiento tras reintentos).

### E4-P3. Reintentos y cola de mensajes fallidos
- **Propuesta:** clasificar el error en el consumidor. Un mensaje malformado o con datos inválidos va directo a `interactions.failed` sin reintentos. Un error transitorio (por ejemplo Mongo caído) se rechaza hacia `interactions.retry`, vuelve a `interactions` tras un TTL de unos segundos y se limita a 3 intentos contados con el header de `x-death`; al agotarlos pasa a `failed`. Ack manual solo después de persistir, con prefetch acotado.
- **Alternativas:** `nack` con `requeue` inmediato (riesgo de bucle caliente); reintentos en memoria del proceso (se pierden al reiniciar); colas quorum con `delivery-limit` (más pesado para un solo nodo).

### E4-P4. Fuente de verdad del estado `ready`
- **Propuesta:** `user-service` consulta el endpoint de estado de `catalog-service` (el que fija E3b) por HTTP en la red `backend`, con caché corta, y falla cerrado: si no puede determinar el estado, rechaza. Se evita duplicar la máquina de estados.
- **Alternativas:** `user-service` se suscribe a `system.events` y mantiene su propio estado (más desacoplado, pero duplica lógica y necesita lectura inicial en warm start).
- **Condición:** depende de lo aprobado en E3b-P1.

### E4-P5. Origen de la lista de usuarios
- **Propuesta:** el dataset no trae una colección de usuarios; derivarlos de `reviews` (`user_id`, `user_name`) con una agregación en `data-reader`, indexada por `user_id`, y cacheada en `user-service`. Al frontend solo se expone `user_id` y `user_name`; el email no sale del backend.
- **Alternativas:** que el agente cree una colección `users` en la curación (modelo más limpio, pero agrega trabajo y acoplamiento a E2b).

### E4-P6. Reglas de validación de la interacción
- **Propuesta:** `user_id` existente, `movie_id` existente, rating entero de 1 a 5, comentario obligatorio con recorte de espacios y longitud mínima y máxima (por ejemplo 10 a 1000 caracteres), y rechazo de comentarios que el agente clasificaría como basura. Ese criterio se comparte desde `flix_common` si E2b lo definió allí.
- **Alternativas:** validar solo tipos y rangos (permite que se cuelen reseñas que la limpieza habría purgado).

### E4-P7. Interacción aceptada pero todavía no persistida
- **Propuesta:** respuesta `202` con `interaction_id`. El frontend muestra la reseña propia como "procesando" y reconsulta las reseñas de la película hasta que aparece (con tope de unos segundos y mensaje de que sigue en proceso). No hay endpoint de estado por interacción.
- **Alternativas:** endpoint `GET /api/interactions/{id}` respaldado por una búsqueda en el reader (más preciso, más superficie de API).

### E4-P8. Evento `review.persisted`
- **Propuesta:** `data-writer` lo publica en `system.events` con solo identificadores, para que E5 decida si refresca el recomendador en segundo plano. Se declara el permiso de escritura sobre el exchange.
- **Alternativas:** no emitirlo hasta que E5 lo necesite (menos superficie ahora, retoca el broker después).

### E4-P9. Identidad por defecto en el frontend
- **Propuesta:** el usuario activo se guarda en el navegador y, en la primera visita, arranca en `usr_0001` para que quien evalúe pueda votar de inmediato.
- **Alternativas:** sin usuario por defecto, obligando a elegir uno antes de votar.

### E4-P10. Manejo de ráfagas
- **Propuesta:** `publisher confirms` y mensajes persistentes en el publicador; el consumidor procesa de a un mensaje con prefetch moderado. Con 2.000 usuarios el volumen no justifica escrituras por lotes. Límite de tamaño de cuerpo en el gateway, sin rate limiting adicional.
- **Alternativas:** escrituras por lotes con `bulk_write` (más rendimiento, más complejidad en ack y reintentos).

## 5. Commits

Todos en `feat/interacciones`. Los nombres de archivos son orientativos hasta contrastar con el repositorio.

### C1. `feat(infra): cola de interacciones, reintentos y fallidos` [x]
- **Archivos:** `infra/rabbitmq/definitions.json`, `infra/rabbitmq/init-broker.sh`, `libs/flix_common/src/flix_common/messaging.py`, `libs/flix_common/src/flix_common/__init__.py`, `libs/flix_common/tests/test_messaging.py`.
- **Contenido:** exchange `interactions.dlx`, colas `interactions`, `interactions.retry` (TTL 5s hacia `interactions`) e `interactions.failed` (dead-letter final), bindings correspondientes, y permisos de mínimo privilegio para `user-service` y `data-writer` (escritura en `system.events`, `interactions` e `interactions.dlx`).
- **Decisiones que implementa:** E4-P3, E4-P8.
- **Comprobación:**
  - Topología declarada e importada en `definitions.json`.
  - Permisos de `user_service` y `data_writer` configurados en `init-broker.sh`.
  - Tests de contratos y constantes en `libs/flix_common` pasando al 100%.

### C2. `feat(user-service): usuarios e historial` [x]
- **Archivos:** `services/user-service/` (aplicación FastAPI, cliente del reader, `Dockerfile`), lectura de usuarios e historial en `data-reader` si falta, `docker-compose.yml`.
- **Contenido:** `GET /users` con búsqueda y paginación, `GET /users/{user_id}` y `GET /users/{user_id}/reviews`. Caché de la lista de usuarios. `/health` verificando `data-reader` y RabbitMQ.
- **Decisiones que implementa:** E4-P5.
- **Comprobación:**
  - `healthy`.
  - La lista devuelve 2.000 usuarios y no incluye emails.
  - El historial de un usuario coincide con sus reseñas en Mongo.
  - El servicio sigue solo en `backend` y `messaging`.

### C3. `feat(user-service): validación y publicación de interacciones` [x]
- **Archivos:** modelos de interacción en `user-service`, publicador con confirms, verificación de estado.
- **Contenido:** `POST /interactions` con las validaciones de E4-P6, rechazo con `409` o `503` si el sistema no está `ready` (E4-P4), publicación persistente en `interactions` y respuesta `202` con `interaction_id`.
- **Decisiones que implementa:** E4-P2, E4-P4, E4-P6, E4-P10.
- **Comprobación:**
  - Una interacción válida aparece en la cola.
  - Una inválida recibe `422` y no llega al broker.
  - Antes de `ready` se rechaza.
  - Con RabbitMQ detenido responde `503` y no pierde silenciosamente el mensaje.

### C4. `feat(data-writer): consumidor de interacciones` [x]
- **Archivos:** consumidor y lógica de persistencia en `services/data-writer/`, evento `review.persisted`.
- **Contenido:** consumo con ack manual y prefetch acotado, upsert condicionado por `submitted_at` sobre `reviews` (campos con el mismo esquema que el dataset), clasificación de errores, reintentos diferidos y envío a `failed`. Publicación del evento tras persistir.
- **Decisiones que implementa:** E4-P1, E4-P2, E4-P3, E4-P8.
- **Comprobación:**
  - Un voto aparece en Mongo a través de la cola.
  - Un segundo voto del mismo usuario sobre la misma película reemplaza al primero.
  - Un mensaje malformado va a `failed` sin trabar el consumidor.
  - Con Mongo detenido el mensaje reintenta y se persiste al volver.
  - `data-writer` sigue siendo el único con rol `readWrite`.

### C5. `feat(gateway): endpoints de usuarios e interacciones` [x]
- **Archivos:** rutas del gateway, límite de tamaño de cuerpo.
- **Contenido:** proxy de `/api/users*` y `/api/interactions` hacia `user-service`, con propagación fiel de los códigos de error.
- **Comprobación:**
  - Las rutas responden a través del gateway.
  - El gateway no abre conexión a RabbitMQ.
  - El frontend no alcanza `user-service` directamente.

### C6. `feat(frontend): selector de usuario` [x]
- **Archivos:** contexto de usuario activo, componente `SelectorUsuario`, integración en la navegación, cliente de la API.
- **Contenido:** desplegable con búsqueda por servidor y debounce (dos mil usuarios), usuario activo persistido en el navegador, `usr_0001` por defecto (E4-P9). Sin enlaces nuevos hacia `/audit`.
- **Decisiones que implementa:** E4-P9.
- **Comprobación:**
  - Cambiar de usuario actualiza el contexto y persiste tras recargar.
  - La búsqueda no descarga la lista completa.
  - Responsivo en móvil.

### C7. `feat(frontend): valoración, estado de envío e historial` [x]
- **Archivos:** formulario de valoración en la ficha, vista de historial del usuario, hook de estado del sistema.
- **Contenido:** estrellas más comentario en una sola acción, validación en cliente alineada con E4-P6, bloqueo con mensaje explicativo mientras el estado no sea `ready` y desbloqueo sin recargar, estado "procesando" y reconciliación (E4-P7), historial del usuario activo.
- **Decisiones que implementa:** E4-P7.
- **Comprobación:**
  - Arranque en frío: formulario bloqueado y luego habilitado sin recargar.
  - Un voto enviado aparece primero como "procesando" y luego como publicado.
  - Un rechazo del backend se muestra sin romper la interfaz.

### C8. `test(interacciones): resiliencia del flujo asincrónico` [x]
- **Archivos:** `scripts/smoke_interactions_flow.py` y, si corresponde, su wrapper en `scripts/`.
- **Contenido:** pruebas de punta a punta con los escenarios de la sección de comprobación final, con salida y código de retorno claros.
- **Comprobación:** la suite corre en verde sobre un arranque en frío y sobre un segundo arranque.

## 6. Comprobación final de la etapa

- Un voto aparece en Mongo por la cola y no por escritura directa del cliente.
- Con `data-writer` detenido los mensajes se acumulan en `interactions` y se persisten al volver, sin pérdidas.
- Una ráfaga de varios cientos de votos se absorbe y queda persistida completa.
- Una interacción malformada termina en `interactions.failed` sin detener al consumidor.
- Antes de `ready` el envío está bloqueado en el frontend y rechazado en el backend.
- Ningún servicio salvo `data-writer` escribe en Mongo y el frontend no resuelve ni alcanza Mongo ni RabbitMQ (suite de red).
- `down` y `up` sin `-v` conserva mensajes pendientes y datos; `down -v` y `up` arranca en frío sin pasos manuales.

## 7. Riesgos y criterios de salida

**Riesgos**
- **Unicidad de `(user_id, movie_id)`:** para que el upsert sea atómico hace falta un índice único en `reviews`. Debe existir en la colección final, es decir, tiene que crearse sobre `reviews_staging` antes de la promoción por `renameCollection`, porque el índice viaja con la colección.
- **Mensajes huérfanos de una ejecución anterior:** si el volumen de Mongo se borra pero el de RabbitMQ no, podrían consumirse votos sobre datos crudos. El bloqueo antes de `ready` evita generarlos; el caso queda documentado.
- **Dependencia del estado:** si E3b cambia el contrato del endpoint de estado, `user-service` debe adaptarse.
- **Desfasaje con la regla de limpieza:** si E2b y E4 resuelven distinto el voto repetido o la basura, las reseñas nuevas quedarían inconsistentes con las saneadas.

**Criterio de salida**
- Los 8 commits aprobados, la comprobación final en verde sobre un clon limpio de la rama, y merge a `main` con `docker compose up --build` arrancando sin pasos manuales.

## 8. Cambios necesarios en otros servicios (pendientes, no implementados aquí)

- **E1, `data-reader`:** agregación de usuarios y lectura de reseñas por usuario, con índice sobre `user_id`.
- **E2b, `cleaning-agent`:** crear el índice único `(user_id, movie_id)` sobre `reviews_staging` antes de promover; confirmar el criterio de voto repetido y compartir el predicado de comentario basura.
- **E3b, `catalog-service`:** exponer el estado del sistema para `user-service` con un indicador explícito de interacciones habilitadas.
- **E5, `recommender-service`:** decidir si consume `review.persisted`.
- **E7:** ampliar `scripts/verify_network.py` con `user-service` y las colas nuevas, y documentar el flujo asincrónico en el README.