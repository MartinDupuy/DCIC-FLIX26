# Plan de E6: traducción multilingüe (E6a) y asistente cinéfilo (E6b)

Hito: sumar las dos funciones deseables con LLM del enunciado (§8) sobre el sistema ya funcional, en dos ramas dedicadas y con `docker compose up --build` en verde en cada commit.

Este plan sigue la plantilla de la sección final del plan de desarrollo de microservicios. Las decisiones de E6a están **cerradas y aprobadas** (ver §4); las decisiones de E6b se discutirán y cerrarán previo a su inicio. Ningún archivo se entrega hasta que se apruebe.

## Reglas de trabajo

Se heredan las del plan de microservicios y se aplican sin cambios.

- Cada commit deja `docker compose up --build` en verde y no requiere pasos manuales.
- Una rama por funcionalidad (`feat/traduccion`, `feat/chat-cinefilo`), un commit por punto, sin squash, merge a `main` con `--no-ff` o pull request. Al mergear, `docker compose up --build` arranca desde un clon limpio.
- Ciclo por commit: (1) decisiones abiertas, (2) aprobación, (3) archivos completos, (4) comprobación corrida por el equipo, (5) aprobación y mensaje de commit.
- Claude valida solo de forma estática (YAML, imports, tests unitarios). Las comprobaciones con contenedores las corre el equipo.
- Antes de escribir código de cada commit se leen los archivos reales del repositorio que ese commit toca. Este plan no pudo verlos: los nombres de archivos, endpoints y variables que aparecen abajo son provisorios y se confirman en esa lectura.
- Credenciales y claves nunca hardcodeadas. `LLM_API_KEY` entra por `.env` solo a `llm-service` y nunca llega al navegador, al gateway ni a otro servicio.
- Commits en Conventional Commits en español, `tipo(alcance): descripción en minúsculas`.
- Calidad transversal: estilo homogéneo con los demás servicios, sin código muerto, sin dependencias superfluas y sin comentarios genéricos.

## Ubicación en la arquitectura

| Componente | Rol en E6 | Redes (sin cambios) |
| --- | --- | --- |
| Frontend | selector de idioma, traducción en ficha y reseñas, panel de chat | `edge` |
| API Gateway | proxy tipado de `POST /api/translate` y `POST /api/chat`, sin clave ni RabbitMQ | `edge`, `backend` |
| LLM-Service | endpoints HTTP de traducción y chat; único con `egress` y con la clave | `backend`, `messaging`, `egress` |
| Catalog-Service | fuente de candidatos para el chat (solo E6b) | `backend`, `messaging` |

Las etapas no agregan redes. La tabla de redes del plan vigente no cambia y la suite de red debe seguir en verde. La única relación nueva es `llm-service` hacia `catalog-service` por HTTP dentro de `backend` (E6b).

## Requisitos del enunciado que cubre E6

- §8 Traducción dinámica al español (o a un idioma elegido) de descripciones, tramas y reseñas, preservando preferentemente nombres propios y títulos originales.
- §8 Asistente cinéfilo conversacional con conocimiento del catálogo y justificación de las sugerencias. Ejemplos del enunciado: *"Recomiéndame una película de ciencia ficción de los años 90 con un giro inesperado"* y *"¿Qué tienen en común Inception e Interstellar?"*.
- §3 Seguridad: el frontend no accede a Mongo ni a RabbitMQ; solo `llm-service` sale a internet.
- §9 README: detalle de las integraciones con LLM en la interfaz (se redacta en E7; las notas quedan al final de este documento).
- §10 Rúbrica, Frontend, UX y funciones LLM (20%): nivel excelente exige traducción a español o chat interactivo.

## Decisiones comunes a E6a y E6b

| # | Propuesta | Alternativa |
| --- | --- | --- |
| C-P1 | Reusar el proveedor y el modelo elegidos en E2a. `llm-service` extrae del código de imputación un cliente de proveedor genérico (`complete` con system prompt, mensajes, `max_tokens`, timeout) que usan imputación, traducción y chat. | Modelo distinto para el chat. Se descarta salvo que el modelo de E2a resulte insuficiente en la prueba de E6b. |
| C-P2 | Autenticación interna por token de servicio: `secrets-init` genera un secreto que leen el gateway (cliente) y `llm-service` (servidor), siguiendo el patrón ya usado para `catalog_token`. Limita quién puede invocar `llm-service` dentro de `backend`, donde también están catalog, user y recommender. | Sin token, confiando solo en la red. Menos código, pero cualquier servicio de `backend` podría gastar cuota del LLM. |
| C-P3 | Límites de concurrencia compartidos en `llm-service`: un semáforo de llamadas al proveedor con cupos separados para traducción y chat, de modo que una página de reseñas no deje sin respuesta al chat. | Un único semáforo. |
| C-P4 | Códigos de error uniformes en ambos endpoints: `llm_not_configured` (503), `provider_unavailable` (503), `provider_rate_limited` (429 con `Retry-After`), `invalid_output` (502). El gateway los propaga sin reinterpretarlos. | Mapear todo a 503. |
| C-P5 | Los contratos (modelos Pydantic y constantes de ruta) viven en `flix_common`, en módulos separados `translation` y `chat`, para que las dos ramas no se pisen. | Modelos locales en cada servicio. Rompe el criterio de contratos primero (D2). |
| C-P6 | Orden de integración secuencial: E6a se mergea primero y E6b parte de `main` actualizado. Como el desarrollo lo hace una sola persona, el paralelismo no ahorra tiempo y sí genera conflictos en `llm-service`, el gateway, `flix_common` y el frontend. | Ramas en paralelo con rebase al final. |
| C-P7 | El estado del LLM se toma de `services.llm` en `/api/status`, que ya existe. Si no está `healthy`, el selector de idioma y el botón del chat quedan deshabilitados con un aviso. No hay endpoint nuevo de capacidades. | Endpoint `GET /api/llm/capabilities`. |

## Calendario propuesto (a aprobar)

Hoy es 24/11/2026. La entrega es el 08/12 y E7 necesita desde el 06/12.

| Etapa | Cierre tentativo |
| --- | --- |
| E6a | 29/11 |
| E6b | 03/12 |
| Colchón antes de E7 | 04/12 y 05/12 |

---

# Etapa E6a: Traducción multilingüe

**Rama:** `feat/traduccion`
**Depende de:** E2a y E3a (ambas mergeadas o a mergear antes de empezar).

## 1. Responsabilidad única

Traducir texto del catálogo y de las reseñas bajo demanda, sin que la clave ni el proveedor salgan de `llm-service`. El texto no se persiste en la base: la traducción es una vista, no un dato.

## 2. Redes, colas y rutas

- Sin colas nuevas (D6: HTTP por `backend`).
- Ruta nueva en `llm-service`: `POST /translate`. Ruta nueva en el gateway: `POST /api/translate`. Constantes `ROUTE_TRANSLATE` y `ROUTE_API_TRANSLATE` en `flix_common`.
- Redes sin cambios. El gateway ya alcanza `llm-service` por `backend`.

## 3. Requisitos del enunciado

Los de la sección "Requisitos del enunciado que cubre E6" referidos a §8 traducción, §3 seguridad y §9 README.

## 4. Decisiones cerradas de traducción (E6a-P1 a E6a-P9)

Se aprueba la propuesta E6a con modificaciones puntuales. La arquitectura actual es suficiente; no se justifica incorporar nuevos servicios, agentes autónomos, orquestadores ni persistencia adicional en MongoDB para implementar la traducción.

### Criterio general
La funcionalidad prioriza:
1. Disponibilidad del catálogo independientemente del LLM.
2. Control del consumo y los costos del proveedor.
3. Tolerancia a fallos parciales.
4. Simplicidad de implementación y mantenimiento.
5. Consistencia con el `llm-service` existente.

### Resumen de decisiones

| Decisión | Estado | Criterio Aprobado |
| :--- | :---: | :--- |
| **E6a-P1** | **Mantener** | Idiomas: español (predeterminado), inglés, portugués, francés, alemán e italiano. Preferencia en `localStorage`. Traduce solo sinopsis, trama y reseñas en ficha (no grilla ni hero). Inglés = "Original" no invoca al LLM. |
| **E6a-P2** | **Modificar** | Procesamiento por bloques en frontend (sinopsis+trama, y página de 10 reseñas). En `llm-service`, lotes conjuntos con límite incremental de máx. 12 ítems Y 6.000 caracteres, considerando tokens. Rechazo previo si un ítem individual excede el límite. Preservación estricta de IDs. |
| **E6a-P3** | **Modificar ligeramente** | Doble caché: LRU en memoria de `llm-service` (~2.000 entradas + tope de memoria) con clave `hash(idioma, hash(texto), version_prompt)` + TanStack Query en frontend (`staleTime: Infinity`). Sin persistencia en MongoDB ni `data-writer`. |
| **E6a-P4** | **Mantener con ajustes** | Límites por petición: máx. 20 ítems, 4.000 chars/ítem, 24.000 chars totales (422 si se exceden). Tabla de errores HTTP tipificada y diferenciada aplicada antes de llamar al proveedor. |
| **E6a-P5** | **Mantener** | Resultado parcial: respuesta con `id`, `text` y `status` (`ok` o `failed`). Si un ítem falla validación, retorna original con `failed` sin abortar los demás. |
| **E6a-P6** | **Mantener con ajustes** | `protected_terms` (título, director y reparto; máx. 30 términos de 100 chars). Verificación determinística con normalización (case-insensitive, espacios, unicode) solo para términos presentes en el original. Reintento único con prompt reforzado; si falla, retorna original con `failed`. |
| **E6a-P7** | **Modificar** | Delimitación estricta de datos contra prompt injection (instrucciones en original no alteran comportamiento). Salida JSON estructurada. Validación de IDs, tipos y unicidad. Rango 0,3x a 3x como heurística no excluyente. |
| **E6a-P8** | **Mantener** | Selector desplegable Radix, botón "Ver original" por bloque, aviso discreto. Contenido original visible inmediatamente (sin bloquear ficha) y traducción progresiva asíncrona. Cancelación de peticiones previas ante cambio rápido de idioma. |
| **E6a-P9** | **Mantener** | Temperatura inicial `0.2` fija en código. `max_tokens` proporcional al lote con margen de expansión y tope superior. Variables de entorno restringidas a parámetros operativos (API Key, URL, modelo, timeout). |

### Detalle de las decisiones aprobadas

#### E6a-P1 — Idiomas disponibles y alcance
**Decisión: MANTENER.**
- Idiomas disponibles: español (predeterminado), inglés, portugués, francés, alemán e italiano.
- Recordar la preferencia mediante `localStorage`.
- Traducir únicamente sinopsis, trama y reseñas de la ficha de película.
- No traducir grilla ni hero.
- Centralizar el idioma seleccionado en el estado global de la aplicación.
- Inglés equivale a "Original" cuando el contenido fuente ya está en inglés. En ese caso, no invocar al LLM.

*Justificación:* El alcance propuesto es suficiente para una primera versión y evita multiplicar innecesariamente las llamadas al proveedor. No se justifica persistir la preferencia en MongoDB ni asociarla a una cuenta de usuario.

#### E6a-P2 — Granularidad y agrupamiento de peticiones
**Decisión: MODIFICAR.**
Mantener el procesamiento por bloques:
- Un bloque para sinopsis y trama.
- Un bloque por página de 10 reseñas.

El `llm-service` debe agrupar los ítems en lotes respetando simultáneamente los siguientes límites:
- Máximo de 12 ítems por llamada al proveedor.
- Máximo de 6.000 caracteres por lote.
- Ningún ítem individual puede superar el límite permitido por petición.
- El agrupamiento debe ser incremental: agregar ítems mientras no se exceda ninguno de los límites.

Además:
- Considerar el consumo de tokens del proveedor, no solamente los caracteres.
- Un ítem individual que no pueda procesarse debe rechazarse antes de invocar al proveedor.
- Mantener la identificación de cada elemento mediante su `id`.
- La respuesta debe conservar la correspondencia entre los IDs solicitados y los resultados obtenidos.

*Justificación:* La propuesta original presenta una inconsistencia entre el máximo de 12 ítems y el límite de 6.000 caracteres por lote. Los límites deben interpretarse conjuntamente y el servicio debe definir claramente cómo construye los lotes.

#### E6a-P3 — Estrategia de caché
**Decisión: MODIFICAR LIGERAMENTE.**
Mantener dos niveles de caché:
1. **Backend:** caché LRU en memoria del `llm-service`, inicialmente de unas 2.000 entradas.
2. **Frontend:** caché de TanStack Query con `staleTime: Infinity`.

La clave de caché del backend debe construirse mediante:
$$\text{clave} = \text{hash}(\text{idioma}, \text{hash}(\text{texto}), \text{versión\_del\_prompt})$$

Requisitos adicionales:
- Establecer un límite de memoria además del máximo de entradas.
- Invalidar las traducciones cuando cambie la versión del prompt.
- Permitir reutilizar traducciones de textos idénticos, aunque pertenezcan a distintos ítems.
- No persistir traducciones en MongoDB.
- No incorporar `data-writer` para esta funcionalidad.
- No introducir persistencia de TanStack Query en el navegador inicialmente.

*Justificación:* La caché del backend evita invocaciones repetidas al proveedor incluso cuando las solicitudes provienen de distintos usuarios. La caché del frontend evita solicitudes redundantes durante la navegación. La persistencia en MongoDB agrega complejidad arquitectónica que no se justifica por el valor aportado en esta funcionalidad.

#### E6a-P4 — Límites por petición
**Decisión: MANTENER CON AJUSTES.**
Mantener los límites propuestos:
- Máximo de 20 ítems por petición.
- Máximo de 4.000 caracteres por ítem.
- Máximo de 24.000 caracteres por petición.
- Rechazar solicitudes que superen estos límites con HTTP 422.

Diferenciar correctamente los errores HTTP:

| Situación | HTTP |
|---|:---:|
| JSON malformado | 400 |
| Límites de contenido excedidos | 422 |
| Rate limit o cuota del proveedor | 429 |
| Timeout del proveedor | 504 |
| Error interno | 500 |
| Proveedor temporalmente indisponible | 503 |

Los errores deben mantener coherencia con la estrategia general definida en C-P4. Aplicar los límites antes de invocar al proveedor para evitar consumo innecesario.

*Justificación:* Los límites duros son necesarios para controlar consumo de tokens, memoria, latencia y costos. También protegen el servicio frente a solicitudes excesivas.

#### E6a-P5 — Procesamiento parcial
**Decisión: MANTENER.**
Cada ítem de la respuesta debe incluir:
- `id`: identificador original.
- `text`: traducción o texto original en caso de fallo.
- `status`: `ok` o `failed`.

Comportamiento:
- Si un ítem falla la validación, devolver el texto original con `failed`.
- Los demás ítems deben conservar sus resultados exitosos.
- Si falla completamente el proveedor, devolver el error correspondiente según C-P4.
- Mantener un esquema de respuesta consistente:

```json
{
  "items": [
    {
      "id": "review-1",
      "text": "Translated review",
      "status": "ok"
    },
    {
      "id": "review-2",
      "text": "Original review",
      "status": "failed"
    }
  ]
}
```

*Justificación:* El procesamiento parcial evita descartar traducciones válidas por el fallo de un único elemento. Mejora la tolerancia a fallos y la experiencia del usuario.

#### E6a-P6 — Preservación de nombres propios
**Decisión: MANTENER CON AJUSTES.**
Mantener el mecanismo propuesto:
- Enviar `protected_terms` con título, director y reparto.
- Máximo de 30 términos de hasta 100 caracteres.
- Declarar explícitamente en el prompt que estos términos no deben traducirse ni modificarse.
- Verificar determinísticamente que los términos presentes en el original aparezcan en la salida.
- Permitir un único reintento con un prompt reforzado.
- Si persiste el problema, marcar el ítem como `failed` y devolver el original.

La comparación debe incorporar normalización:
- Ignorar diferencias entre mayúsculas y minúsculas (*case-insensitive*).
- Normalizar espacios.
- Considerar normalización Unicode (NFC/NFKC).
- Comprobar únicamente los términos que efectivamente aparecen en el texto original.

*Justificación:* No es suficiente confiar exclusivamente en las instrucciones del prompt. La validación determinística agrega una garantía adicional de consistencia, especialmente importante en contenido cinematográfico.

#### E6a-P7 — Robustez ante texto hostil
**Decisión: MODIFICAR.**
Mantener las medidas originales y ampliarlas:
- **Protección frente a prompt injection:**
  - Delimitar claramente el contenido original.
  - Tratarlo exclusivamente como dato para traducir.
  - Indicar explícitamente que las instrucciones contenidas dentro del texto original no deben modificar el comportamiento del modelo.
  - Utilizar salida estructurada cuando el proveedor lo permita.
- **Validación de salida:**
  - Validar: esquema JSON esperado, correspondencia entre IDs solicitados y recibidos, ausencia de IDs duplicados, tipos de datos correctos y ausencia de elementos no solicitados.
  - Mantener la comprobación de longitud entre 0,3x y 3x como heurística de detección de anomalías, no como garantía absoluta de calidad. No descartar automáticamente traducciones correctas únicamente por diferencias de longitud entre idiomas.

*Justificación:* La delimitación del texto y las instrucciones del prompt son necesarias, pero no suficientes para garantizar robustez. La validación estructural debe ser la principal defensa frente a respuestas inesperadas del proveedor.

#### E6a-P8 — Interfaz de usuario
**Decisión: MANTENER.**
Mantener:
- Selector de idioma mediante menú desplegable de Radix.
- Botón "Ver original" por bloque.
- Indicador de traducción en curso.
- Aviso discreto ante fallos.
- Traducción automática al abrir la ficha, cuando corresponda.

Requisitos adicionales:
1. Mostrar inmediatamente el contenido original.
2. No bloquear la ficha mientras se procesa la traducción.
3. Actualizar cada bloque cuando su traducción esté disponible.
4. Evitar solicitudes redundantes mediante TanStack Query.
5. Cancelar solicitudes anteriores cuando el usuario cambie rápidamente de idioma, si la infraestructura lo permite.
6. No traducir contenido que no forme parte del alcance definido.

*Justificación:* La experiencia debe ser progresiva: el contenido original está disponible inmediatamente y la traducción funciona como una mejora opcional. La disponibilidad de la ficha nunca debe depender de la respuesta del LLM.

#### E6a-P9 — Temperatura y configuración del modelo
**Decisión: MANTENER.**
- Temperatura inicial: `0.2`.
- `max_tokens` calculado mediante una política interna del servicio (estimando consumo según tamaño del lote, contemplando margen de expansión del texto y tope superior explícito para control de costos).
- No incorporar variables de entorno para temperatura ni para cada parámetro de generación.
- Mantener configurables mediante variables de entorno los parámetros operativos, como API Key, URL del proveedor, modelo y timeout.

*Justificación:* Los parámetros de comportamiento pueden permanecer definidos en el código. Los parámetros operativos deben ser configurables para permitir cambios de proveedor y despliegue sin modificar el código.

### Consideraciones arquitectónicas transversales

1. **No incorporar otro agente autónomo:** La traducción debe implementarse como una operación del `llm-service` existente. No se justifica incorporar un nuevo microservicio exclusivo para traducción, un agente autónomo ni un orquestador de agentes. La traducción tiene entradas y salidas estructuradas y puede resolverse mediante una API convencional.
2. **Responsabilidades de las cachés:**
   - TanStack Query: evitar solicitudes redundantes durante la navegación del usuario.
   - LRU del `llm-service`: evitar invocaciones repetidas al proveedor entre distintas solicitudes y usuarios (permite reducir el consumo global del proveedor).
3. **Independencia del catálogo respecto del LLM:** La traducción es una funcionalidad complementaria y nunca debe convertirse en una dependencia para consultar el catálogo. El flujo conceptual debe ser:

```text
Frontend
   |
   +------> Data-Reader
   |            |
   |            +--> Recupera contenido original
   |
   +------> LLM-Service
                |
                +--> Procesa traducciones
                |
                +--> Devuelve traducciones o errores
```

El frontend debe poder mostrar la ficha completa utilizando el contenido original incluso si el proveedor está caído, se agota la cuota, hay timeout o el `llm-service` no está disponible. La traducción debe degradarse de forma independiente sin comprometer las funcionalidades centrales de DCIC-Flix26.

## 5. Commits

### C1. `feat(infra): token de servicio para llm-service` [ ]
- Archivos (a confirmar leyendo `infra/secrets-init` y `docker-compose.yml`): `secrets-init` genera el secreto nuevo de forma idempotente, y el compose lo monta de solo lectura en `api-gateway` y `llm-service`.
- Decisiones: C-P2.
- **Comprobación:**
  - `docker compose up secrets-init` crea el archivo y una segunda ejecución no cambia ningún hash.
  - `down` y `up` sin `-v` conservan todos los hashes.
  - Solo gateway y `llm-service` montan el secreto.
  - La suite `scripts/verify-network.sh` sigue en verde.

### C2. `feat(common): contratos de traducción` [ ]
- Archivos: módulo `translation` en `flix_common` con `TranslateRequest`, `TranslateItem`, `TranslateResponse`, `TranslateItemResult`, enum de idiomas y de estado, modelo de error, constantes de ruta, más tests.
- Decisiones: E6a-P1, P2, P4, P5, P6, C-P4, C-P5.
- **Comprobación:** `pytest` y `ruff check` en `libs/flix_common` en verde, con tests de validación de límites y de idiomas.

### C3. `feat(llm): endpoint de traducción` [ ]
- Archivos: extracción del cliente genérico del proveedor, módulo de prompts, traductor con lotes, validaciones y reintento, caché LRU, semáforo de concurrencia, ruta `POST /translate` con verificación del token, tests con proveedor simulado.
- Decisiones: C-P1, C-P3, E6a-P3, P6, P7, P9.
- **Comprobación:**
  - Tests unitarios en verde con proveedor simulado (lote válido, JSON inválido, término protegido perdido, ítem fuera de rango de longitud).
  - `llm-service` `healthy` y la imputación de E2a sigue funcionando.
  - Sin `LLM_API_KEY`, `POST /translate` responde `llm_not_configured` y el servicio no se cae.
  - Una petición sin token recibe 401.

### C4. `feat(gateway): proxy de traducción` [ ]
- Archivos: ruta `POST /api/translate` con modelos tipados, límite de tamaño de cuerpo, timeout, envío del token y propagación de los códigos de error.
- Decisiones: C-P2, C-P4.
- **Comprobación:**
  - `POST /api/translate` desde el host responde y traduce.
  - Un fallo simulado del proveedor llega como 503 con código y sin trazas internas.
  - El gateway no tiene `LLM_API_KEY` en su entorno ni conexión a RabbitMQ.

### C5. `feat(frontend): selector de idioma y traducción de la ficha` [ ]
- Archivos (nombres a confirmar contra el frontend real): cliente de traducción y hook con TanStack Query, selector de idioma, integración en la ficha para sinopsis, trama y reseñas, botón "Ver original", aviso de fallo, estado deshabilitado según `services.llm`.
- Decisiones: E6a-P1, P2, P5, P8, C-P7.
- **Comprobación:**
  - La ficha muestra sinopsis, trama y reseñas en el idioma elegido y los títulos y nombres originales se conservan.
  - Cambiar a "Original" restaura el texto sin nueva llamada.
  - Con el proveedor caído se ve el texto original con aviso.
  - Con `llm-service` no saludable el selector queda deshabilitado.
  - La traducción funciona durante el arranque en frío.

### C6. `test(llm): flujo de traducción y aislamiento de la clave` [ ]
- Archivos: `scripts/test_translation_flow.py` (misma forma que `test_catalog_flow.py`) y verificaciones de aislamiento de la clave. Se decide al leer `scripts/verify_network.py` si se extiende ese script o se agrega uno propio.
- **Comprobación:**
  - Flujo de traducción de punta a punta en verde.
  - La clave no aparece en el bundle del frontend ni en respuestas del frontend o del gateway.
  - `LLM_API_KEY` figura solo en el entorno de `llm-service` (`docker compose config`).
  - La suite de red completa sigue en verde.

## 6. Riesgos y criterios de salida

**Riesgos**
- Cuota y límites de tasa del proveedor: una ficha con 10 reseñas más sinopsis y trama son dos o tres llamadas. Mitigación: caché, semáforo y resultado parcial.
- Calidad de traducción con un modelo pequeño: se prueba con 5 fichas antes de cerrar y se ajusta el prompt.
- Idiomas con formato JSON frágil en lotes grandes: el tamaño de lote de E6a-P2 se calibra en la prueba.
- Conflictos con E5 y E3b en el gateway y el frontend: se rebasa sobre `main` antes de abrir la rama.

**Criterios de salida**
- Los cuatro puntos de comprobación de C5 y C6 en verde.
- `docker compose up --build` desde clon limpio sin pasos manuales.
- Notas para el README anotadas (ver al final).

## 7. Cambios necesarios en otros servicios

- `infra/secrets-init` y `docker-compose.yml`: secreto y montajes (C1).
- `flix_common`: módulo nuevo, sin tocar los existentes (C2).
- Nginx: confirmar que el timeout de lectura del proxy de `/api` cubre una traducción de lote (a leer en C5; solo se cambia si hace falta).

---

# Etapa E6b: Asistente cinéfilo

**Rama:** `feat/chat-cinefilo`
**Depende de:** E2a, E3a y E6a mergeada (reusa el cliente genérico del proveedor, el semáforo y el token).

## 1. Responsabilidad única

Responder preguntas de cine con películas que existen en el catálogo y justificando cada sugerencia, sin acceso a Mongo ni a RabbitMQ. El servidor no guarda conversaciones: el historial vive en el navegador.

## 2. Redes, colas y rutas

- Sin colas nuevas.
- Rutas nuevas: `POST /chat` en `llm-service` y `POST /api/chat` en el gateway, con constantes en `flix_common`.
- `llm-service` consume `http://catalog-service:8000` por la red `backend` (ya compartida). Requiere `depends_on` de `catalog-service` en el compose; se verifica que no se forme un ciclo.
- Redes sin cambios.

## 3. Requisitos del enunciado

Los de la sección "Requisitos del enunciado que cubre E6" referidos a §8 chat, §3 seguridad y §9 README.

## 4. Decisiones abiertas

| # | Propuesta | Alternativa |
| --- | --- | --- |
| E6b-P1 | Conocimiento del catálogo con pipeline de tres pasos y dos llamadas al modelo. Primero un planificador devuelve JSON (`intent`: `recommend`, `compare` o `other`; géneros, rango de años, palabras clave y títulos mencionados). Segundo, `llm-service` recupera candidatos del catálogo. Tercero, el modelo responde usando solo esos candidatos. Es independiente de que el proveedor soporte llamadas a herramientas. | Tool calling nativo con una sola conversación. Menos pasos pero depende del proveedor y es más difícil de acotar. |
| E6b-P2 | Respuesta completa (no streaming) y estructurada: `reply` más `picks` (id de película y razón). El frontend dibuja tarjetas enlazadas a la ficha a partir de `picks`. El streaming queda como mejora fuera de alcance, porque exige desactivar el buffering en nginx y un paso de streaming en el gateway. | Streaming por SSE. |
| E6b-P3 | Historial en el navegador (estado de React, sin persistencia). Se envían las últimas 10 intervenciones. El servidor acepta hasta 12 mensajes de hasta 800 caracteres. | Persistir conversaciones. Requiere escritura de datos nueva y no lo pide el enunciado. |
| E6b-P4 | Recuperación vía `catalog-service`, con un endpoint interno de candidatos (géneros, `year_from`, `year_to`, calificación mínima, orden por IMDb, hasta 30) y búsqueda por título (la de prefijo de E3a) para las comparaciones. Requiere soporte de filtro por año en `data-reader` y en `catalog-service`. | Pedir páginas de 48 por género al catálogo existente y filtrar el año en `llm-service`. Evita tocar reader y catalog pero trae mucho dato y es lento. |
| E6b-P5 | Defensa contra alucinaciones: la respuesta final debe referenciar `id` de candidatos recuperados. Los `picks` con `id` ajeno al conjunto se descartan. Si el usuario pide una película que no está en el catálogo, el asistente lo dice. Cada candidato llega al modelo con título, año, géneros, calificación y sinopsis truncada a unos 300 caracteres, hasta 15 candidatos. | Dejar el texto libre sin validar. |
| E6b-P6 | Límites: `max_tokens` de 600, tope de 10 peticiones de chat por minuto en `llm-service` (alcance de un proyecto de una sola instancia) y cupo propio en el semáforo de C-P3. | Sin tope de tasa. |
| E6b-P7 | Primera versión sin perfil de usuario ni recomendador: el chat se apoya solo en el catálogo. Usar el perfil activo o los similares del motor queda anotado como mejora posible. | Integrar el recomendador desde el inicio. Agrega un servicio más al flujo y no es requisito. |
| E6b-P8 | Disponibilidad durante el arranque en frío: el chat y la traducción quedan habilitados (el enunciado restringe recomendaciones y nuevas valoraciones, no esto), con un aviso de que los resultados pueden variar mientras dura la curación. Si `services.llm` no está `healthy`, el botón queda deshabilitado (C-P7). | Bloquear el chat hasta `ready`. |
| E6b-P9 | Interfaz: botón flotante que abre un panel lateral (hoja inferior en móvil) construido a medida con Motion, con `role="dialog"`, manejo de foco y cierre con Escape. No agrega dependencias. Incluye sugerencias iniciales con las preguntas de ejemplo del enunciado. | `@radix-ui/react-dialog`, que es modal y entorpece seguir navegando mientras se chatea. |
| E6b-P10 | Idioma de respuesta: el del último mensaje del usuario, con títulos en su forma original. | Siempre en español. |
| E6b-P11 | Seguridad del prompt: el texto del usuario y las sinopsis del catálogo se pasan delimitados y tratados como datos. El asistente se limita al dominio de cine y declina lo demás. Como el chat no ejecuta acciones y la salida se valida, el riesgo queda acotado. | Filtros adicionales de contenido. |
| E6b-P12 | Fallo del proveedor: el panel muestra el error en una burbuja con botón de reintento y conserva el historial. | Vaciar la conversación. |

## 5. Commits

### C1. `feat(catalog): filtros de candidatos para el chat` [ ]
- Archivos (a confirmar leyendo `data-reader` y `catalog-service`): filtro de rango de años en `data-reader`, endpoint interno de candidatos en `catalog-service` con normalización por la función pura de E3a, tests.
- Decisiones: E6b-P4.
- **Comprobación:**
  - El endpoint devuelve candidatos acotados por género y años (por ejemplo ciencia ficción 1990 a 1999).
  - El reader sigue siendo de solo lectura y los endpoints existentes del catálogo responden igual.
  - Respuesta en tiempos razonables sobre ~20.000 películas.
  - Con datos todavía sin sanear no hay errores de tipo.

### C2. `feat(common): contratos del chat` [ ]
- Archivos: módulo `chat` en `flix_common` con `ChatRequest`, `ChatMessage`, `ChatResponse`, `ChatPick`, constantes de ruta, más tests.
- Decisiones: E6b-P2, P3, P5, C-P4, C-P5.
- **Comprobación:** `pytest` y `ruff check` en `libs/flix_common` en verde, con tests de los límites de mensajes.

### C3. `feat(llm): cliente de catálogo y planificador` [ ]
- Archivos: cliente HTTP de `catalog-service` con timeout y mapeo de errores, planificador con prompt y validación del JSON (con respaldo cuando el JSON es inválido: se trata como consulta abierta sin filtros), `depends_on` en el compose, tests con catálogo y proveedor simulados.
- Decisiones: E6b-P1, P4, P11.
- **Comprobación:**
  - Tests unitarios en verde.
  - `llm-service` arranca `healthy` con la nueva dependencia y sin ciclo en `depends_on`.
  - `docker compose up --build` desde cero sigue levantando todo.

### C4. `feat(llm): endpoint de chat y validación de respuestas` [ ]
- Archivos: ruta `POST /chat` con verificación del token, generación de la respuesta con candidatos, validación de `picks` contra el conjunto recuperado, límites y tope de tasa, tests.
- Decisiones: E6b-P2, P5, P6, P10, P11, P12.
- **Comprobación:**
  - Las dos preguntas de ejemplo del enunciado devuelven películas existentes en el catálogo y con razón.
  - Un `id` inventado por el modelo simulado es descartado.
  - Sin `LLM_API_KEY` responde `llm_not_configured` y el servicio no se cae.
  - Una petición sin token recibe 401.

### C5. `feat(gateway): proxy del chat` [ ]
- Archivos: ruta `POST /api/chat` con modelos tipados, límites de cuerpo, timeouts acordes al presupuesto de dos llamadas y propagación de errores.
- Decisiones: C-P2, C-P4.
- **Comprobación:**
  - `POST /api/chat` desde el host responde dentro del timeout del proxy de nginx.
  - Un fallo del proveedor llega como error tipado sin trazas internas.
  - El gateway sigue sin clave ni conexión a RabbitMQ.

### C6. `feat(frontend): panel de chat cinéfilo` [ ]
- Archivos (a confirmar contra el frontend real): botón flotante y panel, lista de mensajes, tarjetas de `picks` con enlace a la ficha, sugerencias iniciales, estados de carga, error y reintento, aviso de curación, estado deshabilitado según `services.llm`, ajuste del timeout del proxy en nginx si hace falta.
- Decisiones: E6b-P2, P3, P8, P9, P12, C-P7.
- **Comprobación:**
  - Se conversa con varios turnos y las tarjetas abren la ficha correcta.
  - Un fallo del proveedor se informa en el chat sin romper la interfaz.
  - Funciona en móvil y escritorio.
  - Durante el arranque en frío el chat responde y muestra el aviso.

### C7. `test(llm): flujo del chat de punta a punta` [ ]
- Archivos: `scripts/test_chat_flow.py` con las preguntas de ejemplo del enunciado, que verifica que cada `pick` exista en el catálogo; ampliación de las verificaciones de aislamiento a la relación `llm-service` hacia `catalog-service`.
- **Comprobación:**
  - Flujo en verde.
  - Ninguna conexión desde el frontend o el gateway a Mongo ni a RabbitMQ.
  - La suite de red completa sigue en verde.

## 6. Riesgos y criterios de salida

**Riesgos**
- Latencia: dos llamadas al modelo por mensaje pueden pasar de varios segundos. Mitigación: planificador con salida corta, indicador de carga y timeouts coordinados con nginx (por defecto 60 s).
- Fidelidad del JSON del planificador con un modelo pequeño: el respaldo de C3 evita que el chat se rompa.
- Datos sin sanear durante el arranque en frío: el filtro por años puede omitir películas hasta la promoción. Se informa en el aviso y se documenta.
- Búsqueda de comparaciones por prefijo de título: puede no encontrar títulos con artículo inicial o escritos distinto. Se prueba con pares de películas y se ajusta la normalización en `llm-service`.
- Costo y cuota: tope de tasa y `max_tokens` acotado (E6b-P6).
- Conflictos con E5 y E4 en gateway y frontend: rebase sobre `main` antes de abrir la rama.

**Criterios de salida**
- Las preguntas de ejemplo del enunciado se responden con películas existentes en el catálogo y con justificación.
- Un fallo del proveedor se informa en el chat sin romper la interfaz.
- Sin conexiones desde el frontend o el gateway a Mongo ni a RabbitMQ y sin la clave fuera de `llm-service`.
- `docker compose up --build` desde clon limpio sin pasos manuales.

## 7. Cambios necesarios en otros servicios

- `data-reader` y `catalog-service`: filtro de años y endpoint de candidatos (C1 de E6b, dentro de la misma rama porque la funcionalidad no existe sin ellos).
- `docker-compose.yml`: `depends_on` de `llm-service` hacia `catalog-service`.
- Nginx: timeout de lectura para `/api/chat`, si el actual no alcanza.

---

## Notas para el README de E7 (§9)

- Qué se traduce, cómo se preservan los nombres propios (instrucción, términos protegidos y verificación), idiomas disponibles, caché y comportamiento ante fallos.
- Cómo responde el chat (planificador, recuperación en el catálogo, respuesta con candidatos, validación de `picks`), límites y qué queda fuera de alcance (streaming, perfil de usuario, persistencia del historial).
- Que la clave vive solo en `llm-service`, con la verificación que lo comprueba.

## Trazabilidad con la rúbrica

| Criterio | Peso | Aporte de E6 |
| --- | :-: | --- |
| Frontend, UX y funciones LLM | 20% | E6a y E6b completan el nivel excelente con traducción y chat |
| Orquestación y redes en Docker | 20% | sin redes nuevas; verificación del aislamiento de la clave |
| Calidad y consistencia del código | 5% | contratos en `flix_common`, cliente de proveedor único, sin duplicación entre traducción y chat |