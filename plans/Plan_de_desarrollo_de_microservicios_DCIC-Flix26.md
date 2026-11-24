# Plan de desarrollo de microservicios de DCIC-Flix26

Hito: llevar el esqueleto (C1 a C12, finalizado) a un sistema completo que cumpla el enunciado, con cada servicio construido en su propia rama y `docker compose up --build` en verde en todo momento.

Este documento solo organiza el trabajo: orden, dependencias, ramas, requisitos del enunciado que cubre cada etapa, decisiones abiertas y comprobaciones. La implementación interna de cada servicio se planifica en su propio chat, con la plantilla de la sección final.

Fecha tope de entrega: **08/12/2026 23:59 hs**.

## Reglas de trabajo

Se heredan las del plan del esqueleto y se agregan las que siguen.

- **Cada commit deja `docker compose up --build` en verde.** Ninguna etapa requiere pasos manuales para inicializar el sistema (ni migraciones, ni colas, ni endpoints que haya que tocar a mano).
- **Cada decisión se consensúa con el equipo antes de implementarse** y debe alinearse con el enunciado. Las decisiones abiertas de cada etapa se plantean, se aprueban y recién ahí se entregan los archivos.
- **Cada funcionalidad nueva va en una rama dedicada** (`feat/<nombre>`; `docs/<nombre>` para documentación), con un commit por punto del plan, sin squash, y merge a `main` con `--no-ff` o pull request. Al mergear, `docker compose up --build` debe seguir arrancando desde un clon limpio.
- **Cada fix o mejora sobre una funcionalidad va en una rama dedicada.** (`fix/<nombre>`) la rama debe de preceder de la funcionalidad a la cual se modifica, no de main.
- **Credenciales y claves nunca hardcodeadas.** Las de Mongo y RabbitMQ las genera `secrets-init` y se leen desde `/run/secrets`. `LLM_API_KEY` entra por `.env` solo a `llm-service`.
- **La API key nunca llega al navegador ni a otro servicio que no sea `llm-service`.** El frontend solo habla con el gateway.
- **Ciclo por commit:** (1) decisiones abiertas, (2) aprobación, (3) archivos completos, (4) punto de comprobación corrido por el equipo, (5) aprobación y mensaje de commit. No se avanza sin aprobación.
- **Limitación del entorno de Claude:** sin Docker en ese entorno, las comprobaciones con contenedores las corre el equipo. Claude valida de forma estática (YAML, imports, tests unitarios).
- **Mensajes de commit:** Conventional Commits en español, `tipo(alcance): descripción en minúsculas`.
- **Calidad transversal (rúbrica de código):** estilo y estructura homogéneos entre servicios, sin código muerto, sin dependencias superfluas y sin comentarios genéricos de IA. Cada etapa revisa lo que agregó antes de cerrarse.
- **Reuso del esqueleto:** todos los servicios usan `flix_common` (secretos, logging, `/health`, constantes de colas y exchanges, `BaseMessage`), puerto interno 8000 y el Dockerfile base común.
- **Frontend:** todas las implementaciones del fronted se realizaran siguiendo las skills de UI ubicadas en `/skills/flix-frontend-ui`

## Decisiones tomadas para este plan

| # | Decisión |
| --- | --- |
| D1 | Etapas en cortes verticales: cada etapa entrega un servicio de backend junto con la parte del frontend que lo usa. |
| D2 | Contratos primero: los mensajes y operaciones entre servicios se definen en `flix_common` antes de implementar los servicios (E0). |
| D3 | Una rama por funcionalidad, `feat/<nombre>`, con la parte de frontend dentro de la misma rama que su backend. |
| D4 | La imputación de ratings es una fase interna de `cleaning-agent`. Como este solo está en `messaging` y la API key vive solo en `llm-service`, pide la inferencia por RabbitMQ. |
| D5 | Canal de imputación: cola durable `llm.requests` (publica `cleaning-agent`, consume `llm-service`) y una cola de respuesta durable y de nombre fijo para el solicitante. Ambas se declaran en `definitions.json` y sus permisos en `broker-init`, porque los usuarios del broker no pueden configurar colas. Correlación por `event_id` y pedidos por lotes. |
| D6 | Chat y traducción (E6) van por HTTP desde el gateway por la red `backend` y no usan la cola de D5. |
| D7 | Nombres definitivos de colas, eventos y rutas de `system.events` se fijan en E0 y se consumen desde las constantes de `flix_common`. |

Cualquier cambio a estas decisiones reabre las etapas afectadas.

## Mapa de etapas y dependencias

| Etapa | Rama | Servicios y capas | Depende de |
| --- | --- | --- | --- |
| E0. Contratos | `feat/contratos` | `flix_common`, `infra/rabbitmq` | esqueleto |
| E1. Capa de datos | `feat/data-layer` | `data-reader`, `data-writer` | E0 |
| E2a. LLM de imputación | `feat/llm-imputacion` | `llm-service` mínimo | E0 |
| E2b. Agente de limpieza | `feat/cleaning-agent` | `cleaning-agent` | E1, E2a |
| E3a. Catálogo | `feat/catalogo` | `catalog-service`, `api-gateway`, frontend | E1 |
| E3b. Estado y auditoría | `feat/estado-y-auditoria` | `catalog-service`, `api-gateway`, frontend (`/audit`) | E2b, E3a |
| E4. Interacciones | `feat/interacciones` | `user-service`, consumidor en `data-writer`, gateway, frontend | E1, E3b |
| E5. Recomendador | `feat/recomendador` | `recommender-service`, gateway, frontend | E2b, E3b |
| E6a. Traducción | `feat/traduccion` | `llm-service`, gateway, frontend | E2a, E3a |
| E6b. Chat cinéfilo | `feat/chat-cinefilo` | `llm-service`, gateway, frontend | E2a, E3a |
| E7. Cierre | `feat/cierre`, `docs/readme-final` | transversal | todas |

Paralelismo posible: tras E0 y E1, **E2a/E2b** y **E3a** son independientes entre sí. **E6a** y **E6b** pueden avanzar en paralelo a E4 y E5 una vez cerradas E2a y E3a. La ruta crítica es E0, E1, E2, E3b, E5, E7.

## Calendario propuesto (a aprobar)

Hoy es 16/11/2026 y la entrega es el 08/12/2026, unos 22 días. Fechas tentativas de cierre de cada etapa, con margen final para E7.

| Etapa | Cierre tentativo |
| --- | --- |
| E0 y E1 | 20/11 |
| E2a y E2b | 26/11 |
| E3a | 26/11 (en paralelo a E2) |
| E3b | 29/11 |
| E4 | 02/12 |
| E5 | 05/12 |
| E6a y E6b | 05/12 (en paralelo a E4 y E5) |
| E7 | 07/12, con el 08/12 como colchón |

## Etapa E0: Contratos [X]

**Rama:** `feat/contratos`
**Servicios:** `flix_common`, `infra/rabbitmq` (topología).
**Objetivo:** que todos los servicios hablen un mismo idioma antes de implementarse, sin acoplamientos improvisados.

**Requisitos del enunciado que cubre**
- §3 Coordinación y comunicación interservicio: contratos, eventos y mecanismos de comunicación interna definidos.
- §3 Desacoplamiento funcional: cada componente con una responsabilidad cohesiva y un contrato explícito.
- §3 Infraestructura base: cualquier cola nueva se declara en el compose, sin pasos manuales.

**Alcance**
- Operaciones RPC de `data-reader` y `data-writer` (catálogo, reseñas, usuarios, auditoría, operaciones masivas, estado de curación) como modelos Pydantic sobre `BaseMessage`.
- Eventos del ciclo de vida sobre `system.events`: progreso de limpieza, datos listos, recomendador listo y reseña persistida.
- Contrato del mensaje de interacción (voto más comentario) con usuario, película, rating 1 a 5, texto e identificador de idempotencia.
- Contrato de pedido y respuesta de imputación para `llm.requests` (lotes de reseñas con `rating: null` y resultado con rating entero 1 a 5 y justificación).
- Constantes de colas, exchanges y rutas en `flix_common`.
- Actualización de `definitions.json` y de los permisos de `broker-init` para las colas nuevas (incluidas las de D5 y, si se aprueba, una cola de mensajes fallidos para interacciones).

**Decisiones abiertas**
- Esquema de errores y de tiempos máximos de las llamadas RPC.
- Versionado de los contratos (campo de versión en el payload o no).
- Si la cola de mensajes fallidos de interacciones se declara aquí o en E4.

**Comprobación**
- `pytest` y `ruff check` en `flix_common` en verde.
- Las colas nuevas existen tras `docker compose up` sin pasos manuales y `broker-init` sigue siendo idempotente.
- Un usuario de servicio sigue sin poder declarar colas.
- La suite de red (`scripts/verify-network.sh`) sigue en verde.

## Etapa E1: Capa de datos [x]

**Rama:** `feat/data-layer`
**Servicios:** `data-reader`, `data-writer`.
**Objetivo:** que ningún otro servicio toque Mongo y que todo acceso a datos esté mediado por estos dos.

**Requisitos del enunciado que cubre**
- §3 Aislamiento y mínimo privilegio: solo `data-reader` (rol `read`) y `data-writer` (rol `readWrite`) están en la red `data`.
- §3 Todo acceso a la base mediado por la arquitectura propuesta; el frontend nunca la alcanza.
- §3 Ingesta asincrónica y persistencia confiable: base del consumidor que persistirá las interacciones (se completa en E4).
- §4.B Warm start: lectura rápida del estado de curación para decidir si se omite el proceso pesado.
- §5 Soporte de las operaciones masivas que necesita el agente (lectura por lotes, escritura por lotes, borrados, actualizaciones de tipo).

**Alcance**
- Consumidor RPC en `data-reader` con las operaciones de lectura de E0, con paginación y filtros para catálogo, reseñas y usuarios.
- Consumidor en `data-writer` con las operaciones de escritura de E0, idempotentes.
- Colección de estado de curación y colección de auditoría, definidas en conjunto con E2b.
- Índices de Mongo necesarios para las consultas (creados por el servicio o por scripts de `infra/mongo`).

**Decisiones abiertas**
- Esquema de limpieza: sobre colecciones de staging con promoción posterior, o sobre las colecciones originales con registro de auditoría. Condiciona las operaciones del writer y la consistencia que ve el catálogo durante el arranque en frío.
- Dónde viven los índices (script de init o arranque del servicio).
- Política de paginación y tamaños máximos de lote.

**Comprobación**
- Ambos `healthy` y consumiendo sus colas.
- El reader no puede escribir y el writer sí, a nivel de rol de Mongo.
- Round trip de lectura y escritura por RabbitMQ con datos de prueba.
- Reinicio de un servicio sin pérdida de mensajes pendientes.

## Etapa E2a: LLM de imputación [x]

**Rama:** `feat/llm-imputacion`
**Servicio:** `llm-service` (versión mínima).
**Objetivo:** dejar listo el único canal con salida a internet para que el agente pueda resolver la ambigüedad semántica.

**Requisitos del enunciado que cubre**
- §5.2 Integración obligatoria de un LLM (API externa o modelo local) para al menos una tarea semántica que las reglas no resuelven: inferir el rating entero de 1 a 5 a partir del texto de reseñas con `rating: null`.
- §3 Seguridad: `llm-service` es el único con la red `egress`; la API key no se hardcodea y no sale del servicio.
- §3 Resiliencia y desacoplamiento: consumo por cola, sin acoplamiento síncrono con el agente.

**Alcance**
- Consumidor de `llm.requests` y publicación en la cola de respuesta fija, correlacionando por `event_id`.
- Procesamiento por lotes, validación de la salida del modelo (entero 1 a 5 y justificación) y límites de reintentos.
- Lectura de `LLM_API_KEY` solo desde el entorno del propio servicio.
- `/health` que mantiene el comportamiento actual (presencia de clave y conexión al broker, sin gastar cuota).

**Decisiones abiertas**
- Proveedor y modelo (API externa o modelo local).
- Tamaño de lote, concurrencia y límites de tasa.
- Política ante fallo del proveedor o clave ausente: qué devuelve el servicio para que el agente pueda continuar.

**Comprobación**
- Pedido de ejemplo publicado a mano en `llm.requests` genera respuesta en la cola correspondiente.
- Sin `LLM_API_KEY`, el servicio responde con el error acordado y no se cae.
- Ningún otro servicio tiene la clave en su entorno ni salida a internet (suite de red).

## Etapa E2b: Agente de limpieza [x]

**Rama:** `feat/cleaning-agent`
**Servicio:** `cleaning-agent` (solo en la red `messaging`).
**Objetivo:** sanear el dataset, auditar cada cambio y señalizar datos listos, tanto en arranque en frío como en el segundo arranque.

**Requisitos del enunciado que cubre**
- §4.A.2 y §4.A.4: el agente detecta datos sucios en el primer arranque, los sanea y emite la señal de datos listos por RabbitMQ.
- §4.B: en el segundo arranque detecta el estado saneado previo y no repite la limpieza ni la barrida.
- §5.1 Reglas determinísticas y validación de integridad:
  - detectar y deduplicar películas redundantes;
  - normalizar años corruptos (`"1994"`, `"2015è"`) y duraciones (`"120 min"`, negativas);
  - homogeneizar géneros a `list[str]`;
  - normalizar ratings de IMDb y limpiar espacios espurios en títulos;
  - purgar o clasificar comentarios basura (`"..."`, `""`, `"none"`, `"test"`);
  - convertir fechas dispares a `ISODate`;
  - eliminar reseñas huérfanas (`movie_id` inexistente);
  - resolver colisiones de votos duplicados de un mismo usuario sobre una misma película.
- §5.2: orquestar la imputación de reseñas con `rating: null` mediante `llm-service` (D5) y guardar las justificaciones.
- §5.3 Auditoría: registrar con precisión cada anomalía diagnosticada y corregida, con métricas macro (películas deduplicadas, años normalizados, géneros corregidos, ratings de IMDb ajustados, comentarios basura descartados, reseñas huérfanas eliminadas, notas imputadas por el LLM, etc.) y detalle antes/después por registro.
- §5 y §6 Integridad referencial: la limpieza no rompe relaciones entre películas y reseñas.

**Alcance**
- Diagnóstico inicial, reglas por tipo de anomalía y registro de auditoría por registro.
- Marcador persistente de curación completada para el warm start.
- Eventos de progreso (alimentan el `progress` de `/api/status`) y evento final de datos listos.
- Manejo de lotes pendientes del LLM tras un reinicio del agente a mitad de curación.

**Decisiones abiertas**
- Orden de las reglas y puntos de reanudación (idempotencia por etapa).
- Criterio de deduplicación de películas (claves de comparación) y de resolución de votos duplicados.
- Política para reseñas basura: purgar o clasificar y conservar.
- Tiempo máximo de espera del LLM y tratamiento de reseñas sin imputar (dejarlas marcadas y auditadas) para que el arranque en frío siempre termine.
- Modelo de datos de la auditoría (qué se guarda por registro y cómo se pagina).

**Comprobación**
- Arranque en frío: la base pasa de datos sucios a limpios, las métricas coinciden con las anomalías inyectadas y no quedan reseñas huérfanas.
- Se emite el evento de datos listos.
- Segundo arranque (`down` y `up` sin `-v`): el agente no repite el proceso y emite listo en segundos.
- Cleaning-Agent sigue únicamente en `messaging`.
- Con el LLM caído, la curación termina igualmente con las reseñas sin imputar auditadas.

## Etapa E3a: Catálogo [ ]

**Rama:** `feat/catalogo`
**Servicios:** `catalog-service`, `api-gateway`, frontend.
**Objetivo:** primer flujo visible de punta a punta, utilizable incluso durante la curación.

**Requisitos del enunciado que cubre**
- §7.1 Exploración del catálogo: posters, filtros por género y búsqueda por título.
- §7.2 Ficha de detalle: información técnica, sinopsis (`plot` y `fullplot`), reparto, director y listado navegable de críticas y calificaciones históricas.
- §4.A.3 y §7.6: el catálogo, las carátulas, las sinopsis y las reseñas previas son accesibles en todo momento, también durante el saneamiento.
- §3 Mínimo privilegio: el frontend solo consulta al gateway, que delega en `catalog-service`, y este accede a datos solo vía `data-reader`.
- §7 Interfaz atractiva, funcional y responsiva.

**Alcance**
- Endpoints de listado, filtros, búsqueda, detalle y reseñas paginadas en `catalog-service`, y su exposición en el gateway.
- Frontend: vista de catálogo, ficha de detalle, lista de reseñas, navegación y diseño responsivo.
- Tolerancia a datos todavía sin sanear mientras la curación está en curso.

**Decisiones abiertas**
- Esquema de paginación y de búsqueda (índice de texto de Mongo o filtro por prefijo).
- Origen y manejo de las imágenes de poster (URL externas vs. imagen de reemplazo) y comportamiento ante posters rotos.
- Consistencia de lo que ve el catálogo mientras el agente modifica datos (depende de la decisión de staging de E1).
- Librerías de UI y estructura de carpetas del frontend, alineadas con la base ya creada en C9.

**Comprobación**
- Navegar el catálogo, filtrar por género, buscar por título y abrir una ficha con sus reseñas.
- Lo anterior funciona durante el arranque en frío, con la curación en curso.
- El frontend no resuelve ni alcanza Mongo ni RabbitMQ (suite de red).
- Respuestas del catálogo con tiempos razonables sobre ~20.000 películas.

## Etapa E3b: Estado del sistema y auditoría [ ]

**Rama:** `feat/estado-y-auditoria`
**Servicios:** `catalog-service`, `api-gateway`, frontend.
**Objetivo:** reemplazar el estado placeholder por el real, habilitar el manejo del estado transitorio y entregar la ruta oculta `/audit`.

**Requisitos del enunciado que cubre**
- §4.A.3 y §7.6: indicar con claridad el estado transitorio (curación e indexación en curso), con el módulo de recomendaciones y el envío de valoraciones restringidos hasta recibir la confirmación de datos listos.
- §4.A.5: habilitación plena automática del frontend al llegar la confirmación, sin recargar.
- §4.B: frontend plenamente habilitado desde el primer instante en el segundo arranque.
- §5.3 y §7.7 Ruta oculta `/audit` accesible por URL directa y sin enlace en la navegación pública, con:
  - métricas macro consolidadas;
  - detalle de registros individuales modificados o depurados, con comparativas antes/después y justificaciones del LLM.

**Alcance**
- `/api/status` con fase (`cleaning`, `indexing`, `ready`), progreso y estado del recomendador a partir de los eventos reales de `system.events`.
- Endpoints de auditoría (resumen y detalle paginado, con filtros por tipo de anomalía) detrás del gateway.
- Frontend: indicadores y banner de estado, bloqueo condicionado de recomendaciones y de valoraciones, y vista `/audit` con tablero macro y paneles desplegables de detalle.

**Decisiones abiertas**
- Qué servicio mantiene el estado del sistema a partir de los eventos, dado que el gateway no tiene acceso a RabbitMQ (propuesta: `catalog-service`) y qué servicio sirve la auditoría.
- Granularidad del progreso y frecuencia de actualización (polling actual de 2 s).
- Diseño de la vista de auditoría (tablas, acordeones, filtros por tipo de anomalía).

**Comprobación**
- Arranque en frío: el estado avanza por `cleaning`, `indexing` y `ready` y el frontend desbloquea las secciones sin recargar.
- Segundo arranque: el estado es `ready` desde el primer instante.
- `/audit` carga por URL directa, no está en el menú y muestra las métricas y el detalle antes/después.
- Las métricas del tablero coinciden con las del registro de auditoría del agente.

## Etapa E4: Interacciones asincrónicas [ ]

**Rama:** `feat/interacciones`
**Servicios:** `user-service`, `data-writer` (consumidor), `api-gateway`, frontend.
**Objetivo:** votos y comentarios canalizados por RabbitMQ y persistidos sin pérdida.

**Requisitos del enunciado que cubre**
- §3 Ingesta asincrónica y resiliencia: las interacciones no impactan de forma síncrona en la base desde el cliente; pasan por RabbitMQ para absorber ráfagas y persistir de forma confiable.
- §7.3 Selector de identidad de usuario (`usr_0001` a `usr_2000`) para ver recomendaciones y emitir votos en su nombre.
- §7.4 Interacción unificada: calificación de 1 a 5 estrellas y reseña en una misma acción, con flujo asincrónico (publicación en RabbitMQ y consumidor desacoplado que persiste en Mongo).
- §4.A.3 y §7.6: la emisión de valoraciones está pausada hasta que el sistema esté `ready`.
- §10 Rúbrica de mensajería: sin pérdida de mensajes, manejo de errores en el consumidor y sin acoplamiento innecesario.

**Alcance**
- `user-service`: listado y búsqueda de usuarios, historial por usuario, validación de la interacción y publicación del mensaje.
- Consumidor en `data-writer` con confirmación manual, reintentos acotados y cola de mensajes fallidos.
- Rechazo explícito en el backend de interacciones recibidas antes de `ready`, además del bloqueo visual en el frontend.
- Frontend: selector de usuario, formulario de estrellas y comentario, retroalimentación de envío y vista de historial.

**Decisiones abiertas**
- Idempotencia y política ante un voto repetido del mismo usuario sobre la misma película (reemplazar o rechazar), consistente con la regla que aplicó el agente.
- Estrategia de reintentos y de la cola de mensajes fallidos.
- Cómo refleja el frontend una interacción aceptada pero todavía no persistida.
- Si la persistencia dispara el evento de reseña persistida para refrescar datos del recomendador.

**Comprobación**
- Un voto aparece en Mongo a través de la cola y no por escritura directa del cliente.
- Con `data-writer` detenido los mensajes se acumulan y se persisten al volver, sin pérdidas.
- Una interacción malformada va a la cola de mensajes fallidos sin trabar el consumidor.
- Antes de `ready` el envío queda bloqueado en el frontend y rechazado en el backend.
- Ningún servicio salvo `data-writer` escribe en Mongo.

## Etapa E5: Motor de recomendaciones [ ]

**Rama:** `feat/recomendador`
**Servicios:** `recommender-service`, `api-gateway`, frontend.
**Objetivo:** recomendaciones personalizadas y de similitud con latencia mínima y arranque rápido.

**Requisitos del enunciado que cubre**
- §6 Libertad técnica total: elegir y justificar un enfoque (filtrado colaborativo, basado en contenido, híbrido, retrieval y re-ranking, grafos o redes neuronales).
- §6.1 Documentar en el `README.md` la estrategia, por qué se eligió y consideraciones relevantes.
- §6.2 Latencia objetivo menor a 100 ms; prohibido reentrenar o calcular similitudes contra todo el catálogo dentro de una petición HTTP; precomputar matrices, entrenar modelos o mantener índices en memoria durante el arranque o en procesos de fondo.
- §4.A.4 Escuchar la señal de datos listos, indexar o entrenar y confirmar su operatividad con el evento correspondiente.
- §4.A.3 Permanecer deshabilitado o en espera hasta entonces.
- §4.B Warm start: operativo en pocos segundos, sin repetir la barrida pesada.
- §7.5 "Recomendadas para vos" en la página principal (según el usuario activo) y "Películas similares" en la ficha de película (afinidad temática o co-visualización).
- §10 Rúbrica: enfoque creativo y fundamentado, latencia mínima y manejo de cold start.

**Alcance**
- Indexación o entrenamiento al recibir datos listos, con artefactos en memoria y consultas solo de lectura.
- Endpoints de recomendaciones por usuario y de películas similares, expuestos por el gateway.
- Manejo del cold start de usuario (sin historial) y de película (sin reseñas).
- Evento de recomendador listo y estado reflejado en `/api/status`.
- Frontend: secciones de recomendaciones y de similares, y estado deshabilitado o en espera hasta `ready`.
- Medición de latencia reproducible.

**Decisiones abiertas**
- Enfoque algorítmico (el eje de creatividad del proyecto) y librerías.
- Persistencia de los artefactos precomputados en un volumen o reconstrucción rápida desde Mongo en cada arranque, para cumplir el warm start en pocos segundos.
- Política de actualización con las reseñas nuevas (refresco en segundo plano periódico o ninguno).
- Fallbacks de cold start (por ejemplo, populares ponderadas).
- Cómo se explican las recomendaciones en la interfaz.

**Comprobación**
- Latencia menor a 100 ms medida sobre muestras de usuarios y películas (percentiles, no solo promedio).
- Ninguna petición HTTP dispara entrenamiento ni cálculo contra todo el catálogo.
- Arranque en frío: recomendador en espera, luego operativo tras el evento de datos listos y confirmación de su propio evento.
- Segundo arranque: operativo en segundos.
- Respuesta coherente para usuarios sin historial y películas sin reseñas.

## Etapa E6a: Traducción multilingüe [ ]

**Rama:** `feat/traduccion`
**Servicios:** `llm-service`, `api-gateway`, frontend.
**Objetivo:** traducir al español (o a un idioma elegido) el texto del catálogo y de las reseñas.

**Requisitos del enunciado que cubre**
- §8 Traducción dinámica de descripciones, tramas y reseñas de la comunidad, preservando preferentemente los nombres propios y títulos originales.
- §3 y reglas de trabajo: la llamada al proveedor ocurre solo en `llm-service`; la API key no llega al navegador.
- §9 README: detalle de la integración con LLM en la interfaz.

**Alcance**
- Endpoint de traducción en `llm-service` vía el gateway, por la red `backend`.
- Frontend: selector de idioma y traducción de sinopsis, tramas y reseñas bajo demanda.

**Decisiones abiertas**
- Lista de idiomas, idioma por defecto y granularidad (por campo, por ficha o por lote de reseñas).
- Caché de traducciones y su ubicación (memoria del servicio o persistencia vía capa de datos).
- Cuota, límites de tasa y comportamiento ante fallo del proveedor.
- Preservación de títulos y nombres propios (instrucciones del prompt y verificación).

**Comprobación**
- Sinopsis, trama y reseñas se muestran traducidas al idioma elegido.
- Los títulos originales se conservan.
- La clave no aparece en el bundle ni en las respuestas del frontend o del gateway.
- Un fallo del proveedor deja el texto original visible con un aviso.

## Etapa E6b: Asistente cinéfilo [ ]

**Rama:** `feat/chat-cinefilo`
**Servicios:** `llm-service`, `api-gateway`, frontend.
**Objetivo:** chat integrado que responda con conocimiento del catálogo y justifique sus sugerencias.

**Requisitos del enunciado que cubre**
- §8 Asistente conversacional con ejemplos como recomendar una película de ciencia ficción de los años 90 con giro inesperado o comparar títulos, respondiendo con conocimiento del catálogo y justificando.
- §3 y reglas de trabajo: sin acceso directo a Mongo, la API key solo en `llm-service`.
- §9 README: detalle de la integración con LLM en la interfaz.

**Alcance**
- Endpoint de chat en `llm-service` vía el gateway, con acceso al catálogo mediante los servicios de dominio y no a la base.
- Frontend: panel de chat integrado y manejo del historial de conversación.

**Decisiones abiertas**
- Estrategia de conocimiento del catálogo (búsqueda previa de candidatos y contexto al modelo, o llamada a herramientas).
- Respuestas por streaming o completas, y longitud del historial.
- Límites de uso y cuidado de costos.
- Interacción con las recomendaciones del motor (si el chat las reutiliza).

**Comprobación**
- Las preguntas de ejemplo del enunciado se responden con películas existentes en el catálogo y con justificación.
- Un fallo del proveedor se informa en el chat sin romper la interfaz.
- Ninguna conexión desde el frontend o el gateway a Mongo ni a RabbitMQ.

## Etapa E7: Cierre [ ]

**Ramas:** `feat/cierre` y `docs/readme-final`
**Alcance:** transversal.
**Objetivo:** entregar un repositorio que un docente clone, ejecute con un único comando y pueda evaluar sin intervención.

**Requisitos del enunciado que cubre**
- §2 Criterio de evaluación: `docker compose up --build` desde un clon limpio, sin pasos manuales adicionales.
- §2 Responsabilidad del equipo: código auditado, integrado y depurado; sin inconsistencias estilísticas entre microservicios, código muerto ni dependencias superfluas.
- §4 Cold start y warm start completos, de punta a punta.
- §3 Aislamiento de redes: suite de verificación actualizada a la topología final.
- §9 Entregables: `docker-compose.yml`, código fuente por componente, carpeta `dataset/` con los archivos y scripts de la cátedra, y `README.md` técnico y conciso.

**Alcance**
- Ampliación de `scripts/verify_network.py` para cubrir `user-service`, `recommender-service` y las colas nuevas.
- Auditoría de código por servicio: estilo homogéneo, `ruff` en todos, dependencias mínimas, sin código muerto ni comentarios genéricos.
- Ensayo completo en un clon limpio de `main`: arranque en frío, segundo arranque, bloqueo y desbloqueo del frontend, votos, recomendaciones y `/audit`.
- README final con:
  - instrucciones de ejecución (`docker compose up --build`);
  - diagrama y justificación de la arquitectura de redes;
  - estrategia de limpieza y uso del LLM en el agente;
  - confirmación de funcionamiento de `/audit` (métricas macro y detalle);
  - explicación profunda de la estrategia del recomendador y justificación del modelo;
  - detalle de las integraciones con LLM en la interfaz.
- Verificación de que `.env.example` solo contiene lo necesario y de que no hay secretos en el historial del repositorio.

**Decisiones abiertas**
- Criterio de congelamiento de funcionalidades (fecha límite para aceptar cambios).
- Qué hacer con las funciones deseables que no lleguen a tiempo (se documenta el alcance real en el README).

**Comprobación**
- Clon limpio de `main`, `docker compose up --build` y sistema operativo sin pasos adicionales.
- `down -v` y `up`: arranque en frío completo; `down` y `up`: segundo arranque en segundos.
- Suite de red en verde.
- Checklist del enunciado revisado punto por punto contra el README.

## Trazabilidad con la rúbrica

| Criterio de la rúbrica | Peso | Etapas que lo cubren |
| --- | :-: | --- |
| Orquestación y redes en Docker | 20% | E0, E3b, E7 (sobre la base del esqueleto) |
| Agente de limpieza e integración LLM | 25% | E1, E2a, E2b, E3b |
| Motor de recomendaciones | 25% | E5 |
| Frontend, UX y funciones LLM | 20% | E3a, E3b, E4, E5, E6a, E6b |
| Mensajería asincrónica (RabbitMQ) | 5% | E0, E4 |
| Calidad y consistencia del código | 5% | todas (regla transversal) y E7 |

## Redes que verifica el plan

La tabla del esqueleto sigue vigente. Las etapas no agregan redes: cualquier cambio de topología se discute como decisión antes de implementarse.

| Servicio | edge | backend | messaging | data | egress |
| --- | :-: | :-: | :-: | :-: | :-: |
| Frontend | ✓ |  |  |  |  |
| API Gateway | ✓ | ✓ |  |  |  |
| Catalog, User, Recommender |  | ✓ | ✓ |  |  |
| LLM-Service |  | ✓ | ✓ |  | ✓ |
| Cleaning-Agent |  |  | ✓ |  |  |
| Data-Reader, Data-Writer |  |  | ✓ | ✓ |  |
| RabbitMQ |  |  | ✓ |  |  |
| MongoDB |  |  |  | ✓ |  |

## Plantilla para el plan específico de cada servicio

Cada chat de servicio arranca con este documento y produce un plan con la misma forma que el del esqueleto.

1. Responsabilidad única del servicio y su lugar en el diagrama.
2. Redes, colas, exchanges y rutas que usa, tomados de los contratos de E0.
3. Requisitos del enunciado de su etapa, copiados de este documento.
4. Decisiones abiertas de su etapa, con propuesta y alternativas.
5. Commits ordenados, cada uno con archivos, decisiones elegidas y comprobación, dejando `docker compose up --build` en verde.
6. Riesgos y criterios de salida (hito de la etapa).
7. Cambios necesarios en otros servicios, anotados como pendientes y no implementados en este chat.
