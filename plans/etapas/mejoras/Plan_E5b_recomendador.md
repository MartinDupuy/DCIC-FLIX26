# Plan de mejora E5b: recomendador híbrido de DCIC-Flix26
 
Hito: llevar el recomendador A+ ya implementado en E5 a un híbrido liviano (contenido con review soup, popularidad y SVD propio, combinados por fusión de rangos), con cada mejora medida y adoptada solo si la evaluación la respalda, sin romper la latencia ni el warm start y con `docker compose up --build` en verde en cada commit.
 
Este documento sigue la plantilla del plan de desarrollo de microservicios y es complementario al plan de E5. No lo reemplaza: parte de E5 ya implementado y mergeado, y define una rama nueva dedicada solo a esta mejora.
 
Fecha tope de entrega del proyecto: **08/12/2026 23:59 hs**.
 
## Reglas de trabajo
 
Se heredan las del plan del esqueleto, las del plan de microservicios y las de E5. Las específicas de esta mejora:
 
- **Fase 0 antes de cualquier commit.** E5 ya está implementado y este plan no conoce su código real. Antes del commit 1 se leen los archivos reales de `recommender-service` (módulos, constantes, módulo de evaluación, modelos de datos y cliente de lectura), y se corre y registra la línea base: métricas de la evaluación actual, tiempo de construcción del índice y percentiles de latencia. Los nombres de módulos de este plan son tentativos.
- **Un commit, un propósito,** atómico y con `docker compose up --build` en verde.
- **Un commit no se propone si algo está en rojo:** deben pasar `pytest` y `ruff check` de `recommender-service` y `flix_common`, la comprobación del commit y, si toca gateway o frontend, sus tests, lint y build.
- **No se avanza sin autorización explícita del usuario.** Ciclo por commit: (1) decisiones abiertas, (2) aprobación, (3) archivos completos, (4) comprobación corrida por el equipo, (5) aprobación y mensaje de commit.
- **Cada mejora se mide antes de adoptarse.** La rama puede terminar con menos mejoras que las planificadas. Lo que no mejore se descarta y se documenta con su resultado.
- **Rama única:** `feat/recomendador-hibrido`, creada desde `main` actualizado y mergeada con `--no-ff`, sin squash. Cualquier cambio en otro servicio que resulte necesario va en su propia rama (sección 9).
- **Sin credenciales hardcodeadas.** El servicio sigue sin LLM, sin API key, sin egress y sin acceso a Mongo.
- **Calidad transversal:** sin comentarios explicativos, sin código muerto, dependencias mínimas (no se agrega `scikit-surprise`) y estilo homogéneo con el resto de los servicios.
- **Frontend (commit 8):** se sigue la skill `skills/flix-frontend-ui/`. Si `chore/skills` no está en `main` al empezar, se avisa antes de implementar.
- **Limitación del entorno de Claude:** sin Docker en ese entorno, las comprobaciones con contenedores las corre el equipo. Claude valida de forma estática (sintaxis, imports, tests unitarios y lint).
- **Mensajes de commit:** Conventional Commits en español, `tipo(alcance): descripción en minúsculas`.
## Decisiones ya cerradas
 
| # | Decisión |
| --- | --- |
| M0 | Se adopta la opción 2: A+ reforzado más SVD propio con `scipy.sparse.linalg.svds` y fusión por rangos. |
| M1 | MMR sigue descartado. Tampoco se incorporan KNNWithMeans, retrieval y re-ranking formal, grafos, redes neuronales ni explicaciones con LLM. |
| M2 | Sin `scikit-surprise`: el componente colaborativo se implementa con `numpy` y `scipy`. |
| M3 | Complejidad acotada: el motor debe seguir siendo defendible y mantenible por una sola persona. |
 
Cualquier cambio a estas decisiones reabre los commits afectados.
 
## 1. Responsabilidad y alcance
 
La responsabilidad de `recommender-service` no cambia: construir y servir índices de recomendación en memoria, con consultas de solo lectura. Esta mejora cambia cómo se calcula el top-N personalizado y cómo se construye el índice de contenido. Los contratos de lectura, los eventos y las rutas HTTP se mantienen, salvo los tipos de motivo de la recomendación (commits 8 y 9).
 
## 2. Redes, colas, exchanges y rutas
 
Sin cambios respecto de E5: redes `backend` y `messaging`, lectura por `data-reader`, consumo de `data.clean` y publicación de `recommender.ready`. La única variación posible es la lectura de procedencia de ratings por la vía que se cierre en la Fase 0 (decisión N1).
 
## 3. Requisitos del enunciado que refuerza
 
- §6 Libertad técnica total y enfoque creativo y bien fundamentado.
- §6.1 Documentar la estrategia en el `README.md` y por qué se eligió.
- §6.2 Latencia menor a 100 ms; sin entrenamiento ni cálculo contra el catálogo dentro de una petición HTTP.
- §4.B Warm start en pocos segundos: la mejora no debe empeorarlo de forma inaceptable.
- §5.2 y §5.3: las valoraciones imputadas por el LLM conservan su procedencia y se tratan de forma coherente.
- §10 Rúbrica del recomendador: creatividad, fundamentación, latencia y cold start.
## 4. Estrategia
 
**Tres fuentes de score,** cada una calculada sobre las películas no vistas de cada usuario al indexar:
 
1. **Contenido:** TF-IDF por bloques de campo, con un bloque nuevo de review soup (el texto de las reseñas de la comunidad por película). El perfil del usuario es el promedio ponderado de los vectores de sus películas, como en A+.
2. **Colaborativa:** PureSVD (Cremonesi et al., 2010). Se factoriza con `svds` la matriz usuario-película con ratings centrados por usuario y faltantes en cero, y el score de un usuario sale de proyectar su fila sobre los factores de película (fold-in). La matriz es de unos 2.000 usuarios, así que entrena en segundos.
3. **Popularidad:** el rating ponderado estilo IMDb de A+.
**Fusión por rangos.** En vez de sumar scores de escalas distintas, cada fuente rankea las películas candidatas y el score final es una suma ponderada de rangos: `Σ w_s / (60 + rango_s)`. Esto evita calibrar escalas y deja un solo juego de pesos por ajustar.
 
**Fuentes ausentes.** Si un usuario no tiene historial con ratings originales, se omiten las fuentes personalizadas y rige el fallback de A+ (popularidad ponderada). Una película sin reseñas sigue participando por contenido.
 
**Procedencia.** Las valoraciones imputadas por el LLM son estimaciones. Quedan fuera del entrenamiento colaborativo y se mantienen en el perfil de contenido, donde se interpretan como señal de gusto derivada del texto (decisión N2). Según el enunciado son cientos sobre unas 61.000 reseñas, así que el efecto numérico es pequeño y el valor principal es la coherencia con la auditoría.
 
**Motivo de la recomendación.** Cada recomendación expone la fuente que más aportó al score fusionado, para que la explicación sea verdadera: contenido (película del historial y atributos compartidos), colaborativa (usuarios con gustos parecidos) o popularidad.
 
**Qué mide la evaluación y qué no.** La evaluación offline mide las recomendaciones personalizadas. Las películas similares dependen solo del índice de contenido, así que la review soup las cambia sin que ninguna métrica lo vea. Se revisan a mano en el commit 5.
 
## 5. Decisiones abiertas
 
Cada una se plantea y aprueba en el commit que la necesita.
 
| # | Decisión | Propuesta | Alternativas | Se cierra en |
| --- | --- | --- | --- | --- |
| N1 | Origen de la procedencia de ratings | Campo de origen en la reseña, si E2b ya lo guarda; si no, el conjunto de reseñas imputadas leído de la auditoría vía `data-reader` | Cambiar `cleaning-agent` para guardar el campo (requiere rama aparte y un arranque en frío completo) | Fase 0 y commit 1 |
| N2 | Tratamiento de las imputadas | Fuera del SVD, dentro del perfil de contenido | Excluirlas de todo; incluirlas con peso reducido; incluirlas sin distinción | Commits 1 y 6 |
| N3 | Protocolo de evaluación | Partición global: se retiene la última reseña positiva (rating de 4 o más) de cada usuario según la fecha y todo se construye solo con el resto; se descartan del conjunto retenido los usuarios con pocas reseñas de entrenamiento | Leave-one-out por usuario sin reconstruir (filtra información al SVD y a la review soup); corte temporal global | Commit 3 |
| N4 | Tuning y reporte | Pesos y parámetros se ajustan con los usuarios de id par y se informa con los de id impar | Ajustar e informar sobre el mismo conjunto | Commit 3 |
| N5 | Criterio de adopción | Diferencia pareada contra el baseline con su error estándar; una mejora se adopta si supera dos errores estándar en NDCG@10 sin degradar de forma injustificada la cobertura | Comparar promedios sin error; bootstrap | Commit 3 |
| N6 | Método de fusión | Fusión de rangos ponderada con constante fija de 60 | Suma de percentiles; z-score más suma | Commit 4 |
| N7 | Matriz de entrada del SVD | Ratings centrados por usuario con faltantes en cero, comparando contra la matriz binarizada de positivos y quedándose con la mejor de las dos | Solo una variante; ALS propio con regularización (más código) | Commit 6 |
| N8 | Review soup | Reseñas concatenadas por película en un bloque con peso propio; en la evaluación solo se usan las reseñas del conjunto de entrenamiento | Un documento por reseña; recorte de longitud | Commit 5 |
| N9 | Warm start | Se hereda el umbral y la política decididos en E5. Se mide el tiempo de construcción en cada commit y, si se supera, se aplica el orden de mitigación de R2 | Persistir artefactos desde ahora | Todos los commits de índice |
| N10 | Tipos de motivo | `content`, `collaborative` y `popular`, con el texto en español armado en el frontend | Texto armado en el backend | Commits 8 y 9 |
 
## 6. Fase 0 y commits
 
### Fase 0. Relevamiento y línea base (sin commit)
- Leer el código real de `recommender-service`, su módulo de evaluación, el cliente de lectura y los modelos de datos.
- Registrar la línea base: métricas de la evaluación actual, tiempo de construcción del índice, tamaño de la imagen y percentiles de latencia del script existente.
- Verificar si las reseñas cargadas incluyen fecha y texto, y de dónde puede salir la procedencia (decisión N1).
- Presentar los resultados al usuario antes de empezar el commit 1.
### Commit 1. `feat(recommender): procedencia de las valoraciones` [X]
- **Alcance:** el modelo de reseña y la carga incorporan si el rating es original o imputado, según la vía cerrada en N1. El registro de carga informa la cantidad de cada tipo.
- **Decisiones a cerrar:** N1, N2.
- **Comprobación:**
  - Tests con un lector falso con y sin marca de procedencia.
  - Con datos reales, el log informa un número de imputadas consistente con la auditoría de `/audit`.
### Commit 2. `test(recommender): diagnóstico de densidad y distribución` [X]
- **Alcance:** informe ejecutable en el contenedor que imprime usuarios con reseñas, películas con reseñas, interacciones, densidad de la matriz, cuantiles por usuario y por película, distribución de ratings, porcentaje de imputadas y de películas sin reseñas.
- **Comprobación:**
  - Tests de las agregaciones con datos mínimos.
  - Corrida real con resultados presentados al usuario. Es el insumo para decidir si el SVD tiene sentido antes de implementarlo.
### Commit 3. `test(recommender): protocolo de evaluación con partición global` [X]
- **Alcance:**
  - Partición que retiene la última reseña positiva por usuario (por fecha, con desempate por semilla fija), reconstruyendo todas las fuentes solo con el entrenamiento.
  - Mitades de usuarios por paridad de id: una para ajustar y otra para informar.
  - Métricas HitRate@10, NDCG@10 y Coverage@10, con diferencia pareada y error estándar contra el baseline.
  - Vuelve a correr A+, popularidad y aleatorio bajo el nuevo protocolo.
- **Decisiones a cerrar:** N3, N4, N5.
- **Comprobación:**
  - Test que verifica que ninguna reseña retenida aparece en los datos de construcción (fuga de información).
  - Test de las métricas con casos calculados a mano.
  - Dos corridas dan la misma salida.
  - Resultado de A+ bajo el nuevo protocolo presentado al usuario.
### Commit 4. `feat(recommender): mezcla de popularidad por fusión de rangos` [X]
- **Alcance:** abstracción de fuente de score y fusión de rangos ponderada (`fusion.py`). La primera versión combina contenido y popularidad con $k=60$ determinístico. El fallback para usuarios sin historial se mantiene.
- **Decisiones cerradas:** N6 (RRF con rangos sobre todo el catálogo no visto y desempate estable por id de película).
- **Comprobación:**
  - Tests unitarios completos de cálculo manual, desempates determinísticos y tests de regresión identitaria ($w_{\text{pop}}=0$ reproduce A+, $w_{\text{content}}=0$ reproduce Popularidad).
  - Búsqueda en grilla sobre la mitad de ajuste (pares): para $w_{\text{pop}} \in [0.05, 0.50]$ la mejora es nula ($\bar{\Delta} = 0.0$), y para $w_{\text{pop}} = 1.0$ si bien $\bar{\Delta} = +0.0016$, $t = 1.38 < 2.0$ y la cobertura cae $-39.7\%$ (violando el límite de $-20\%$ de N5).
  - Dictamen metodológico N5: **NO ADOPTADA la mezcla de popularidad en perfiles personalizados**. Se mantiene por defecto $w_{\text{pop}} = 0.0$ (A+ puro intacto, preservando 100% de la diversidad).
### Commit 5. `feat(recommender): review soup en el índice de contenido` [X]
- **Alcance:** bloque adicional del vector de contenido con el texto concatenado de las reseñas (`comment`) por película, con TF-IDF independiente, $w_{\text{reviews}}$ propio y normalización con denominador fijo $\sqrt{w_{\text{meta}}^2 + w_{\text{reviews}}^2}$ (N8). Cero fuga de datos en evaluación (solo reseñas de entrenamiento entran al vocabulario).
- **Decisiones cerradas:** N8 (denominador fijo, $w_{\text{reviews}}=0$ reproduce C4 bit a bit, reseñas imputadas participan con su texto, `max_df=0.5`).
- **Comprobación:**
  - Tests unitarios: igualdad bit a bit con $w_{\text{reviews}}=0$, ausencia estricta de términos de test en el vocabulario, escala proporcional en películas sin reseñas y tolerancia a comentarios vacíos.
  - Tiempo de construcción: 1.02s sin sopa vs 1.43s con sopa (overhead mínimo de ~0.4s para 19.842 películas).
  - Revisión cualitativa de 5 películas similares: preserva coherencia temática (e.g. *Narnia* asocia *Prince Caspian*, *Percy Jackson*, *Alice in Wonderland*) sin degradar a vocabulario de polaridad.
  - Evaluación cuantitativa en la mitad par (tune):
    - $w_{\text{reviews}} = 0.2$: $\bar{\Delta} = 0.000000$ ($SE=0.0$), cobertura $-7.2\%$.
    - $w_{\text{reviews}} = 0.5$: $\bar{\Delta} = +0.000762$, $t = 1.40 < 2.0$, cobertura cae $-32.6\%$ (de 3.430 a 2.312 películas, violando N5).
    - $w_{\text{reviews}} = 1.0$: $\bar{\Delta} = +0.001174$, $t = 1.72 < 2.0$, cobertura cae $-45.0\%$ (violando N5).
  - Dictamen metodológico N5: **NO ADOPTADO $w_{\text{reviews}} > 0$ en perfiles de usuario**. Se mantiene por defecto $w_{\text{reviews}} = 0.0$ (estado adoptado en C4 intacto).
### Commit 6. `feat(recommender): svd puro como fuente colaborativa` [X]
- **Alcance:** modelo `SVDCollaborativeModel` (`svd_model.py`) con `svds` determinístico (`random_state=42`), entrenado exclusivamente con ratings originales de entrenamiento. Puntuación por fold-in matricial, omisión de la fuente (`NaN`) para usuarios con fila nula o sin historial original, y exclusión de películas sin reseñas de entrenamiento (aporte 0 a RRF sin sesgo de desempate). Separación estricta de "vistas" (incluye imputadas) de la "matriz" (solo originales).
- **Decisiones cerradas:** N7 (PureSVD determinístico, comparación de matriz centrada vs binarizada con $k \in \{10, 20, 50\}$, selección en dos pasos).
- **Comprobación:**
  - Tests unitarios: coincidencia de proyector $V_k V_k^T$ frente a SVD densa en matriz pequeña, equivalencia del fold-in a $r_u V_k V_k^T$, omisión de fuente (`NaN`) en varianza nula y películas sin reseñas, exclusión de imputadas en matriz y media, y determinismo entre corridas.
  - Paso 1 (Selección aislada en mitad par):
    - `centered`: $k=10$ ($NDCG=0.0007$), $k=20$ ($NDCG=0.0000$), $k=50$ ($NDCG=0.0006$).
    - `binarized`: $k=10$ ($HitRate=0.0050, NDCG=0.0033$, $\Delta$ vs Contenido $= +0.0033, t=+2.05 \ge 2.0$), $k=20$ ($NDCG=0.0010$), $k=50$ ($NDCG=0.0021$).
    - Configuración ganadora aislada: **`binarized` con $k=10$** (supera a contenido y popularidad).
  - Paso 2 (Fusión inicial $w_{\text{content}}=1.0, w_{\text{svd}}=1.0$ vs Baseline C5):
    - HitRate@10: 0.0040, NDCG@10: 0.0027, Cobertura: 0.1143 (2.267 películas).
    - $\bar{\Delta}\text{ NDCG@10} = +0.002684$ ($SE = 0.001491, t = +1.80$).
    - Caída de cobertura: $-33.9\%$ (violando el límite de $-20\%$ de N5 para peso 1.0).
    - Dictamen N5: No adoptable con $w_{\text{svd}}=1.0$ por cobertura; el ajuste fino de pesos ($w_{\text{svd}} \in [0.05, 0.50]$) se delega al Commit 7.
### Commit 7. `feat(recommender): ajuste de pesos de la fusión` [X]
- **Alcance:** búsqueda en grilla sobre la mitad de ajuste (pares) para $w_{\text{svd}} \in [0.05, 1.0]$ y ablaciones de cada fuente. Actualización de constantes del módulo (`DEFAULT_W_SVD = 0.0`), conexión en `state.py` y validación única en la mitad ciega de informe (impares).
- **Comprobación:**
  - Búsqueda en grilla sobre la mitad par (tune):
    - $w_{\text{svd}} \in [0.05, 0.85]$: $\bar{\Delta} = 0.000000$ ($t = 0.00$), sin alteración de las recomendaciones top-10.
    - $w_{\text{svd}} = 0.90$: $\bar{\Delta} = +0.000656$ ($t = 1.41 < 2.0$), caída de cobertura $-8.0\%$ (Inconcluso: $1 \cdot SE \le \Delta < 2 \cdot SE$).
    - $w_{\text{svd}} = 1.00$: $\bar{\Delta} = +0.002684$ ($t = 1.80 < 2.0$), caída de cobertura $-33.9\%$ (violando el límite de $-20\%$ de N5).
    - Ablación SVD primario ($w_{\text{svd}}=1.0, w_{\text{content}}=0.0$): $\bar{\Delta} = +0.003282$ ($t = +2.05 \ge 2.0$), pero la cobertura colapsa $-92.3\%$ (de 3.430 a 265 películas únicas).
  - Dictamen metodológico N5: **NO ADOPTADO $w_{\text{svd}} > 0$ en la mezcla final**. Se mantiene por defecto $w_{\text{content}}=1.0, w_{\text{pop}}=0.0, w_{\text{svd}}=0.0$, protegiendo la máxima diversidad y personalización del catálogo.
  - Validación única en la mitad ciega de reporte (impares / test):
    - **Contenido puro (A+ final):** HitRate@10 = 0.0000, NDCG@10 = 0.0000, Coverage@10 = 0.1659 (3.292 películas únicas).
    - **Popularidad:** HitRate@10 = 0.0030, NDCG@10 = 0.0012, Coverage@10 = 0.0007 (13 películas únicas).
    - **PureSVD aislado:** HitRate@10 = 0.0060, NDCG@10 = 0.0020, Coverage@10 = 0.0134 (266 películas únicas).
    - Se confirma rigurosamente que la configuración final no es peor que A+ en el conjunto de prueba no visto.
### Commit 8. `feat(gateway,frontend): tipos de motivo de la recomendación` [X]
- **Alcance:** el gateway acepta los tipos `content`, `collaborative` y `popular`, y el frontend los muestra con su texto en español. Un tipo desconocido se presenta con un texto genérico, sin romper la tarjeta.
- **Decisiones cerradas:** N10 (tipos de motivo `content`, `collaborative` y `popular`, con texto en español armado en frontend y tolerancia a fallbacks desconocidos).
- **Comprobación:**
  - Contratos y gateway verificados con tests para `content`, `collaborative`, `popular` y tipos desconocidos.
  - `tsc` y build de Vite en frontend completados en verde sin errores (578 módulos transformados en 2.45s).
  - Componentes `TarjetaPelicula.tsx` y `FilaRecomendaciones.tsx` actualizados con badge, indicador y tooltip diferenciados en español.
### Commit 9. `feat(recommender): motivo según la fuente dominante` [X]
- **Alcance:** cada recomendación guarda la fuente con mayor contribución al score fusionado (`compute_rrf_single_user` con `return_dominant_source=True`) y la expone como motivo (`content`, `collaborative`, `popular`). En contenido sigue incluyendo la película del historial y los atributos compartidos.
- **Comprobación:**
  - Tests unitarios: seguimiento de fuente dominante en RRF, motivo colaborativo por SVD, motivo por contenido con atributos compartidos y motivo popular en cold start.
  - Verificación cualitativa con datos reales (2.002 usuarios): `usr_0001` recibe *Sex and the City 2* por ver *Sex and the City*; `usr_0002` recibe *Oliver Twist* por ver *Dead Poets Society*; y cold start asigna popularidad.
  - 48 tests pasando en verde en 1.27s; `ruff check` sin errores.
### Commit 10. `docs(recommender): estrategia híbrida y evaluación` [X]
- **Alcance:** actualizar la sección del README con la estrategia final, el protocolo, la tabla real de resultados (incluida la línea base A+), el diagnóstico de densidad, las mejoras adoptadas y descartadas con su evidencia y los límites conocidos.
- **Comprobación:** cada afirmación está respaldada por una corrida de los commits 2, 3, 4, 5, 6 o 7. Todas las tablas, métricas y decisiones empíricas reflejadas fielmente.
### Cierre de la mejora
Con los commits aprobados, se mergea `feat/recomendador-hibrido` a `main` con `--no-ff`, se vuelve a medir la latencia con el script existente y se verifica `docker compose up --build` desde un clon limpio.
 
### Orden y puntos de corte
Los commits 1 a 3 son la base y no se omiten, porque sin protocolo no se puede juzgar ninguna mejora. Desde el commit 4 cada prefijo deja un estado coherente y documentable. Si el tiempo aprieta, el SVD (commit 6) es lo primero que se recorta, seguido de la review soup (5). Los commits 8 y 9 solo hacen falta si hay fuentes nuevas que expliquen, y el 10 no se omite.
 
## 7. Posibles mejoras
 
Quedan fuera del plan y sin commit asignado.
 
- **Refresco por usuario al persistirse su reseña.** El fold-in del SVD y el perfil de contenido permiten recalcular el top-N de un solo usuario en segundo plano sin reentrenar. Depende del evento de reseña persistida de E4.
- **Vecinas latentes para similares:** similitud coseno entre factores de película, fusionada con la de contenido.
- **Filas por género** en la página principal, reutilizando los scores ya calculados.
- **Reducción de dimensionalidad (LSA)** si el tiempo de construcción excede el umbral.
- **Persistencia de artefactos en un volumen** si el warm start lo exige.
## 8. Riesgos y criterios de salida
 
### Riesgos
 
| # | Riesgo | Mitigación |
| --- | --- | --- |
| R1 | Ninguna mejora supera el ruido de la evaluación. Si los usuarios sintéticos no tienen estructura de gustos, nada supera a la popularidad. | El diagnóstico (commit 2) y el protocolo (commit 3) lo detectan antes de invertir en el SVD. El resultado se documenta con honestidad. |
| R2 | La review soup o el SVD empeoran el tiempo de construcción o la memoria y se supera el umbral de warm start. | Medir en cada commit. Orden de mitigación: recortar vocabulario, bajar la cantidad de factores, LSA y, como último recurso, persistir artefactos en un volumen (decisión nueva antes del cierre). |
| R3 | Fuga de información en la evaluación (la reseña retenida aporta al soup o al SVD). | Construcción solo con entrenamiento y test explícito en el commit 3. |
| R4 | La popularidad domina y reduce personalización y cobertura. | Cobertura en la evaluación y ablación por fuente en el commit 7. |
| R5 | La procedencia no está disponible sin cambiar `cleaning-agent`. | Vía alternativa por auditoría (N1). Si ninguna sirve, se difiere y se documenta que las imputadas se tratan como originales. |
| R6 | El cambio de tipos de motivo rompe la interfaz. | Orden de commits 8 antes del 9 y tolerancia a tipos desconocidos. |
| R7 | Las similares cambian por la review soup sin métrica que lo respalde. | Revisión manual y documentación del límite. |
| R8 | Este plan no conoce el código real de E5. | Fase 0 obligatoria antes del commit 1. |
| R9 | Tiempo insuficiente antes del 08/12. | Puntos de corte de la sección 6. |
 
### Criterios de salida
 
- Protocolo documentado, con A+ recalculado y cada mejora medida con diferencia pareada y error estándar.
- La configuración final no es peor que A+ en la mitad de informe, y lo descartado queda documentado con su resultado.
- Latencia p99 menor a 100 ms con el script existente y sin entrenamiento ni cálculo contra el catálogo dentro de una petición.
- Warm start dentro del umbral heredado de E5.
- Los motivos mostrados se corresponden con la fuente dominante.
- `pytest`, `ruff check`, build del frontend, `docker compose up --build` y la suite de red (`scripts/verify-network.sh`) en verde.
- README actualizado con la estrategia final.
## 9. Cambios necesarios en otros servicios y planes
 
Anotados como pendientes. No se implementan en esta rama.
 
- **E2b (`cleaning-agent`) y `data-reader`:** si la procedencia de los ratings no está disponible por ninguna vía (decisión N1), hace falta una rama aparte `fix/procedencia-ratings` para guardarla en la reseña, y un arranque en frío completo para regenerar los datos.
- **E0 (contratos):** si la procedencia se lee de la auditoría, verificar que la operación de lectura de auditoría permite filtrar por tipo de anomalía y obtener el conjunto de reseñas imputadas por lotes.
- **Gateway y frontend:** los nuevos tipos de motivo se implementan en el commit 8 de esta rama.
- **E7 (cierre):** integrar la sección actualizada del README en el README final. La suite de red no cambia, porque no se agregan redes ni colas.
 