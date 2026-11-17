---
name: flix-commit-cycle
description: Proceso de entrega de DCIC-Flix26 con ramas por funcionalidad, un commit por punto del plan, Conventional Commits en español, ciclo de cinco pasos con aprobación del equipo y regla de que `docker compose up --build` quede en verde en cada commit. Leer antes de empezar cualquier etapa, rama o commit, y antes de commitear, mergear o actualizar el plan.
---

# Ciclo de entrega de DCIC-Flix26

Esta skill fija cómo se entrega cada cambio. El enunciado evalúa clonando el repositorio y corriendo un único `docker compose up --build`, así que el repositorio tiene que estar en un estado arrancable en cada commit, y el equipo, que es el responsable final del código, tiene que poder revisar cada decisión antes de que se implemente.

## Antes de empezar una etapa

1. Leer el plan de desarrollo: la etapa, sus dependencias, los requisitos del enunciado que cubre y sus decisiones abiertas.
2. Leer el estado real del repositorio: rama actual, `git status`, `git log --oneline` y los archivos que la etapa va a tocar. No asumir que existe lo que el plan describe; verificarlo.
3. Verificar que las etapas de las que depende ya estén mergeadas en `main`, y que `docker compose up --build` funcione en `main` antes de ramificar.
4. Crear la rama desde `main` actualizado, con el nombre del plan: `feat/<nombre>`; `docs/<nombre>` para documentación; `chore/<nombre>` para herramientas del repositorio. Una rama por funcionalidad, dedicada solo a ella.

Si dos etapas avanzan en paralelo, van en ramas independientes. La segunda en mergear integra primero `main` y vuelve a comprobar el arranque.

## Reglas

- **Cada commit deja `docker compose up --build` en verde.** Un commit que rompe el arranque no se entrega aunque el siguiente lo arregle: el historial es auditable commit por commit.
- **Un commit por punto del plan, sin squash y sin reescribir historia.** Nada de `--amend`, `rebase` ni `push --force` sobre lo ya aprobado. Si un punto crece demasiado, se propone partirlo en dos antes de seguir.
- **Merge a `main` con `--no-ff` (o pull request)** al cerrar la etapa, y solo si desde un clon limpio de la rama `docker compose up --build` levanta todo sin pasos manuales.
- **Ningún paso manual.** Ni migraciones, ni colas creadas a mano, ni endpoints que haya que tocar para inicializar el sistema. Si una comprobación necesita uno, es un defecto del commit.
- **Credenciales y claves nunca hardcodeadas.** Mongo y RabbitMQ salen de `secrets-init` y se leen desde `/run/secrets`. `LLM_API_KEY` entra por `.env` solo a `llm-service`. Antes de commitear, revisar `git diff --staged` buscando secretos, y agregar archivos por nombre en vez de `git add -A`.
- **Cada decisión se consensúa con el equipo y se alinea con el enunciado antes de implementarse.** Un cambio a una decisión ya aprobada reabre las etapas que dependen de ella.
- **Calidad transversal:** estilo homogéneo entre servicios, `ruff` sin errores, sin código muerto, sin dependencias superfluas y sin comentarios genéricos. Antes de cerrar cada commit, revisar lo que se agregó.

## Mensajes de commit

Conventional Commits en español: `tipo(alcance): descripción en minúsculas`, sin punto final.

- Tipos: `feat`, `fix`, `refactor`, `test`, `docs`, `chore`, `build`.
- Alcance: el componente o área (`common`, `infra`, `data`, `gateway`, `frontend`, o el nombre del servicio sin sufijo, como `cleaning` o `recommender`).
- Ejemplos: `feat(infra): redes, volúmenes y secrets-init`, `test(infra): verificación de redes`, `docs: README del esqueleto`.

El mensaje se propone en el paso 5 y se usa tal como el equipo lo aprueba.

## Ciclo por commit

No se avanza al paso siguiente sin la aprobación indicada.

1. **Decisiones abiertas.** Presentar el commit con este formato y detenerse:

   ```
   Commit <n>: <tipo>(<alcance>): <descripción>
   Rama: <rama>
   Requisitos del enunciado que cubre: <secciones>
   Decisiones abiertas:
   1. <decisión>. Propuesta: <opción>. Alternativas: <opciones>. Efecto en enunciado y rúbrica: <efecto>.
   Archivos previstos: <lista>
   Comprobación prevista: <lista>
   ```

2. **Aprobación del equipo.** Esperar la respuesta. Una decisión no respondida no está aprobada, y no se completa con una suposición.
3. **Implementación.** Escribir los archivos completos y coherentes con el resto del repositorio (nada de fragmentos con "el resto igual"), siguiendo las decisiones aprobadas y las skills que correspondan a lo que se toca.
4. **Comprobación.** Ejecutar la comprobación del plan. Si el entorno tiene Docker, correrla y mostrar la salida real; si no, entregar los comandos exactos para que el equipo los corra. Nunca declarar que una comprobación pasó sin haberla ejecutado o sin que el equipo haya informado el resultado. Si falla, corregir y repetir antes de pedir aprobación.
5. **Aprobación y commit.** Informar el resultado de la comprobación, listar los archivos cambiados y proponer el mensaje. Recién con la aprobación explícita, commitear con ese mensaje y registrar el cierre en el plan.

## Registro en el plan

Al cerrar un commit, actualizar el documento del plan con el mismo formato que usa el resto: marcar el punto como hecho `[x]`, agregar el hash del commit y la rama, las decisiones elegidas y el resultado de la comprobación. El plan es la fuente de verdad del avance; no se deja desactualizado entre commits.

## Cierre de etapa

1. Todos los puntos de la etapa en `[x]`, con su comprobación.
2. Merge a `main` con `--no-ff` o pull request.
3. Desde un clon limpio de `main`: `docker compose up --build`, y la suite `scripts/verify-network.sh` en verde.
4. Actualizar el estado de la etapa en el plan.

## Checklist por commit

- La rama es la de la etapa y el commit corresponde a un solo punto del plan.
- `docker compose up --build` arranca sin pasos manuales.
- No hay secretos en el diff ni claves en archivos versionados; `.env` sigue ignorado.
- `ruff` y los tests de lo tocado pasan.
- Sin código muerto, dependencias nuevas sin consenso ni comentarios genéricos.
- El mensaje respeta el formato y el plan quedó actualizado.
