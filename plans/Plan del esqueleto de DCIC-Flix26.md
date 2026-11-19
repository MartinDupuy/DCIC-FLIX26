# Plan del esqueleto de DCIC-Flix26

Hito: que `docker compose up --build` arranque servicios vacíos con las redes bien separadas, y a partir de ahí agregar funcionalidad sin romper ese arranque.

## Reglas de trabajo

- **Cada commit deja `docker compose up --build` en verde.** El compose crece junto con los servicios, así que nunca hay un estado roto entre commits.
- **Ramas:** C1 va en `main` como commit inicial del repositorio. C2 a C12 van en la rama `feat/esqueleto`, un commit por punto del plan y sin squash, para que cada punto de comprobación quede identificable en el historial. Al final de la rama se hace el merge a `main` (`--no-ff` o pull request). Cada funcionalidad posterior va en su propia rama, con la regla de que `docker compose up` siga arrancando al mergear.
- **Ciclo por commit:** (1) se plantean las decisiones abiertas de ese commit, (2) se aprueban, (3) se entregan los archivos completos, (4) se corre el punto de comprobación (en commits con frontend, además de la comprobación propia, el commit cumple el checklist final de `skills/flix-frontend-ui/SKILL.md`), (5) se aprueba y se pasa el mensaje de commit. No se avanza al siguiente sin aprobación. Se rige por `skills/flix-commit-cycle/SKILL.md`.
- **Skills obligatorias:**
  - **Ciclo de entrega:** Leer `skills/flix-commit-cycle/SKILL.md` antes de empezar cualquier etapa, rama o commit, y antes de commitear, mergear o actualizar el plan.
  - **Frontend UI:** Antes de escribir o modificar cualquier componente visual del frontend, el agente lee `skills/flix-frontend-ui/SKILL.md` y los archivos de `references/` que correspondan, e informa cuáles leyó. Si la skill y el código existente discrepan (versiones, tokens, estructura), se plantea como decisión abierta antes de implementar.
- **Limitación del entorno de Claude:** no hay Docker en ese entorno, así que los puntos de comprobación los corre el equipo. Claude solo valida estáticamente: sintaxis del YAML, imports y tests unitarios de `flix_common`.
- **Dataset:** no está en este chat. Hace falta en el commit C4, ya sea subiendo `dataset.zip` de nuevo o dejándolo en `dataset/` antes de la comprobación. En C1 solo se reserva la carpeta con un `.gitkeep`.
- **Mensajes de commit:** Conventional Commits en español, con el formato `tipo(alcance): descripción en minúsculas`, por ejemplo `feat(infra): redes, volúmenes y secrets-init`.

## Convenciones aprobadas

La estructura de carpetas usa los mismos nombres que los servicios del compose, en minúsculas y con guiones. `infra/` agrupa lo que no es código de aplicación: los scripts de Mongo, la topología del broker y el contenedor `secrets-init`. `dataset/` queda tal cual lo entrega la cátedra, y cada servicio lleva su `Dockerfile` adentro.

```
dcic-flix26/
├── libs/
│   └── flix_common/
├── services/
│   ├── api-gateway/
│   ├── catalog-service/
│   ├── recommender-service/
│   ├── user-service/
│   ├── llm-service/
│   ├── cleaning-agent/
│   ├── data-reader/
│   └── data-writer/
├── frontend/
├── infra/
│   ├── mongo/
│   ├── rabbitmq/
│   └── secrets-init/
├── dataset/
├── scripts/
├── docker-compose.yml
├── .env.example
├── .gitignore
├── .dockerignore
└── README.md
```

## Etapa 0: Base del repositorio [FINALIZADA]

### C1. `chore: estructura del repositorio` [x]
- **Commit:** `34251ee` (en `main`)
- **Rama:** `main`, como commit inicial del repositorio.
- Estructura de carpetas aprobada (ver Convenciones aprobadas), con un `.gitkeep` en las carpetas que todavía no tienen archivos.
- `.gitignore`: ignora `.env`, `__pycache__`, `node_modules`, `dist` y los archivos de editor.
- `.dockerignore` raíz: como el build context es la raíz del repo, excluye `.git`, `node_modules`, `dataset/`, `.env` y similares.
- `.env.example` con solo `LLM_API_KEY=`: las credenciales de Mongo y RabbitMQ las genera `secrets-init`.
- `README.md` mínimo con el título y una línea de descripción, que se completa en C12.
- **Decisiones cerradas:** estructura de carpetas, convención de commits y flujo de ramas.
- **Comprobación:** `git status` limpio, `.env` ignorado y el árbol coincide con la estructura aprobada.

### C2. `feat(common): paquete flix_common` [x]
- **Commit:** `9394bed` (en `feat/esqueleto`)
- `pyproject.toml` del paquete y configuración de `ruff` compartida.
- Módulos: lectura de secretos desde archivos, logging uniforme, helper de `/health`, nombres de colas y exchanges como constantes, y modelo base del mensaje.
- Tests unitarios mínimos (15 passing tests con pytest).
- **Decisiones elegidas:** Python 3.12-slim estándar con `pip` y `pyproject.toml`, linter `ruff`, modelo `BaseMessage` en Pydantic v2 con `event_id`, `timestamp` UTC, `source`, `event_type` y `payload`.
- **Comprobación:** `pip install -e libs/flix_common`, `pytest` y `ruff check` pasan.

## Etapa 1: Infraestructura [FINALIZADA]

### C3. `feat(infra): redes, volúmenes y secrets-init` [x]
- **Commit:** `c9ecff2` (en `feat/esqueleto`)
- `docker-compose.yml` con las redes `edge`, `backend`, `messaging`, `data` (las tres internas y sin salida a internet) y `egress`, más los volúmenes.
- Contenedor one-shot `secrets-init` que genera credenciales aleatorias por servicio en el primer arranque y no las regenera después.
- **Decisiones elegidas:** un archivo plano por secreto en `/run/secrets/<nombre>`, permisos `644`, generación con `openssl rand -hex 16` e idempotencia comprobada por existencia previa de archivo.
- **Comprobación:** `docker compose up secrets-init` crea los archivos. Una segunda ejecución no los cambia (comparar hashes). `docker network ls` muestra las cinco redes.

### C4. `feat(infra): MongoDB con usuarios y roles` [x]
- **Commit:** `77441be` (en `feat/esqueleto`)
- Imagen oficial `mongo`, solo en la red `data`.
- `mongo-init.sh` de la cátedra sin modificar, más un script propio que crea los usuarios `read` y `readWrite` con los secretos.
- Healthcheck.
- **Decisiones elegidas:** imagen `mongo:7.0`, ejecución ordenada en `initdb.d` (`01-mongo-init.sh` seguido de `02-create-users.sh`), usuarios `reader_user` (rol `read`) y `writer_user` (rol `readWrite`) en la base `peliculas-proyectos`, puerto 27017 aislado en la red interna `data`.
- **Comprobación:**
  - `peliculas-proyectos` tiene ≈19.842 películas y ≈61.488 reseñas.
  - El usuario `read` puede leer y falla al escribir.
  - El usuario `readWrite` puede escribir.
  - Mongo no es alcanzable desde el host.

### C5. `feat(infra): RabbitMQ, topología y broker-init` [x]
- **Commit:** `41b0239` (en `feat/esqueleto`)
- Imagen oficial `rabbitmq` con management, en la red `messaging` y sin publicar el puerto de gestión.
- `definitions.json` con las cuatro colas de datos y el exchange topic `system.events`.
- Contenedor one-shot `broker-init` que importa la topología y crea un usuario por servicio con permisos solo de `read` y `write`.
- **Decisiones elegidas:** imagen `rabbitmq:4-management`, generación en runtime de `rabbitmq.conf` desde entrypoint (para compatibilidad con RabbitMQ 4.0), colas durables, exchange topic `system.events`, y 7 usuarios con permisos de lectura/escritura sin autorización de configuración (`configure: "^$"`). Puerto 15672 no publicado.
- **Comprobación:**
  - Las colas y el exchange existen sin pasos manuales.
  - Un usuario de servicio no puede declarar colas nuevas.
  - Una segunda ejecución de `broker-init` es idempotente.
  - El puerto 15672 no está publicado.

## Etapa 2: Servicios stub [FINALIZADA]

### C6. `feat(data): Data-Reader y Data-Writer` [x]
- **Commit:** `6fd0893` (en `feat/esqueleto`)
- Dockerfile base común, con build context en la raíz e instalación de `flix_common`.
- Ambos en las redes `messaging` y `data`. Cada uno verifica Mongo con su rol y se conecta a Rabbit con su usuario.
- `/health` informa el estado de ambas conexiones.
- **Decisiones elegidas:** puerto interno estándar 8000 en todos los microservicios backend, formato JSON tipado con `HealthCheckResponse` (`service`, `status`, `timestamp`, `details`). Reader verifica rol de solo lectura y Writer rol de lectura/escritura.
- **Comprobación:** ambos `healthy`, y el Reader reporta rol de solo lectura y el Writer de escritura.

### C7. `feat(services): servicios de dominio y Cleaning-Agent` [x]
- **Commit:** `948bf15` (en `feat/esqueleto`)
- `Catalog-Service`, `Recommender-Service`, `User-Service`, `LLM-Service` y `Cleaning-Agent`, cada uno con su healthcheck y sus redes según el diagrama.
- **Decisiones elegidas:** `llm-service` valida presencia de `LLM_API_KEY` y conexión a RabbitMQ en `/health` (sin consumir cuota externa); salida a internet probada vía `1.1.1.1:53` en la red `egress`. Cleaning-Agent conectado exclusivamente a la red `messaging`.
- **Comprobación:**
  - Todos en `healthy` con su usuario de Rabbit.
  - Cleaning-Agent solo está en `messaging`.
  - `LLM-Service` es el único con la red `egress`.
  - Ningún servicio de dominio tiene Mongo en su red.

### C8. `feat(gateway): API Gateway y estado del sistema` [x]
- **Commit:** `06a6753` (en `feat/esqueleto`)
- Gateway en `edge` y `backend`, sin Rabbit.
- Verifica los servicios de dominio y expone `GET /api/status` con un estado placeholder.
- **Decisiones elegidas:** modelo tipado Pydantic `SystemStatusResponse` con enums `PhaseEnum` (`cleaning`, `indexing`, `ready`), `progress` (0-100), `recommender_ready` (bool), `services` (`ServiceHealthEnum`: `healthy`, `unhealthy`, `unreachable`), `gateway` y `timestamp` UTC ISO 8601. Caché en memoria de 2 segundos de TTL para mitigar el polling.
- **Comprobación:** `/health` del gateway reporta todos los servicios de dominio alcanzables, y no hay ninguna conexión a Rabbit.

### C9. `feat(frontend): SPA base y nginx` [x]
- **Commit:** `0553f77` (en `feat/esqueleto`)
- React + Vite + TypeScript + Tailwind, React Router con `/audit` diferida y sin enlace en la navegación, y TanStack Query haciendo polling a `/api/status`.
- Build multietapa servido por nginx, con proxy de `/api` al gateway. Solo en `edge`, con el puerto 8080 publicado.
- **Decisiones elegidas:** builder `node:24-alpine` y runner `nginx:1.30-alpine`. Navbar con únicamente el logo con enlace a `/` (sin enlaces muertos). SPA fallback en Nginx (`try_files $uri $uri/ /index.html;`). `/audit` cargado con `React.lazy` como placeholder explícito ("Auditoría de curación: pendiente") con versión y timestamp inyectados por Vite. Dashboard con estado de error explícito y polling cada 2s.
- **Comprobación:**
  - `http://localhost:8080` carga y muestra el estado.
  - `/audit` carga por URL directa.
  - `/audit` no aparece en el menú.
  - El proxy de `/api` responde.

## Etapa 3: Endurecimiento y cierre [FINALIZADA]

### C10. `test(infra): verificación de redes` [x]
- **Commit:** `b78dbae` (en `feat/esqueleto`)
- `scripts/verify_network.py` y wrapper `scripts/verify-network.sh`, que prueban tanto la capa estática declarativa como sondas dinámicas (DNS y TCP directo por IP con controles positivos y negativos).
- Demuestra que `mongo` y `rabbitmq` no resuelven ni son alcanzables desde el frontend, que los servicios sin acceso a datos no ven Mongo, que solo `llm-service` sale a internet, y que 8080 es el único puerto publicado.
- **Decisiones elegidas:** script único en Python estándar multiplataforma `scripts/verify_network.py` con wrapper bash `scripts/verify-network.sh` para evitar duplicación de código. Verificación estática con `docker compose config` y sondas dinámicas con clasificación estricta (`RESOLVED`, `DNS_FAILED`, `CONNECTED`, `TIMEOUT`, `NO_ROUTE`). Incorporación de `.gitattributes` en la raíz con `eol=lf` para scripts shell.
- **Comprobación:** la suite corre con 57 pruebas en verde y termina con código de salida 0.

### C11. `feat(infra): arranque en frío y segundo arranque` [x]
- **Commit:** `7f04860` (en `feat/esqueleto`)
- Configuración validada de políticas de reinicio (`restart: "no"` en contenedores efímeros y `unless-stopped` en persistentes).
- Orquestación declarativa completa con `depends_on` (`service_healthy` y `service_completed_successfully`) y start periods balanceados.
- **Decisiones elegidas:** política `restart: "no"` en inicializadores efímeros y `unless-stopped` en servicios persistentes. Start periods calibrados (30s en Mongo para importación, 20s en RabbitMQ, 10-20s en microservicios).
- **Comprobación:**
  - `down` y luego `up` sin `-v` preservó los 11 hashes SHA256 de los secretos, mantuvo intactos los 19.842 films y 61.488 reviews en Mongo, e inicializó el broker idempotentemente.
  - `down -v` y `up` completó un arranque en frío total y desatendido en 25 segundos, pasando las 57 pruebas de red en verde y dejando todos los servicios `healthy`.

### C12. `docs: README del esqueleto` [x]
- **Commit:** `3362f6c` (en `feat/esqueleto`)
- Instrucciones completas de ejecución (arranque en frío, acceso, persistencia y parada).
- Diagrama arquitectónico y justificación de las 5 redes (`edge`, `backend`, `messaging`, `data`, `egress`).
- Matriz completa de servicios, contenedores, redes, volúmenes y puertos.
- Guía para correr la suite de verificación automatizada de aislamiento.
- **Decisiones elegidas:** documentación integral y autosuficiente en `README.md` cubriendo inicio rápido, acceso a endpoints, parada/persistencia, comandos de verificación y arquitectura detallada.
- **Comprobación:** documentación completa y autosuficiente para operar el esqueleto sin conocimientos previos.

## Cierre: merge a `main`

Una vez aprobado C12, y con C10 y C11 pasando, `feat/esqueleto` se integra a `main` con `--no-ff` o con un pull request. El punto de comprobación es que `docker compose up --build` desde un clon limpio de `main` levante todo sin pasos manuales. A partir de ahí, cada funcionalidad se desarrolla en su propia rama.

## Redes que verifica el plan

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
