import type { IdiomaCodigo } from '../tipos';

export const MENSAJES: Record<IdiomaCodigo, Record<string, string>> = {
  es: {
    // Navegación y estructura
    nav_inicio: 'Inicio',
    nav_historial: 'Historial',
    nav_peliculas: 'Películas',
    nav_series: 'Series',
    btn_volver_catalogo: 'Volver al catálogo',
    cargando_seccion: 'Cargando sección...',
    pie_pagina: 'DCIC-Flix26 • Plataforma de Exploración y Recomendación Cinematográfica',

    // Ficha de película
    sinopsis_titulo: 'Sinopsis',
    traduciendo_a: 'Traduciendo a',
    traduccion_no_disponible: 'Traducción no disponible',
    btn_ver_original: 'Ver original',
    btn_ver_traduccion: 'Ver traducción',
    traducido_a: 'Traducido a',
    meta_duracion: 'Duración',
    meta_minutos: 'min',
    meta_estreno: 'Año',
    meta_clasificacion: 'Clasificación',
    meta_direccion: 'Dirección',
    meta_reparto: 'Elenco',
    meta_guion: 'Guión',
    meta_pais: 'País',
    meta_generos: 'Géneros',
    sin_puntaje: 'Sin puntaje',
    usuario_default: 'Usuario de DCIC-Flix',
    usuario_tu: 'Tú',
    procesando: 'Procesando...',
    recien_enviado: 'Recién enviado',
    sin_resenas: 'Esta película aún no cuenta con críticas registradas.',
    error_resenas: 'No se pudieron cargar las críticas en este momento.',
    pagina: 'Página',
    de: 'de',
    btn_anterior: 'Anterior',
    btn_siguiente: 'Siguiente',
    pelicula_no_disponible: 'Película no disponible',
    pelicula_no_disponible_desc:
      'La película solicitada no existe o fue actualizada durante el proceso de curación de datos.',

    // Críticas y reseñas (encabezados, filtros, formulario)
    criticas_titulo: 'Críticas de la audiencia',
    ordenar_por: 'Ordenar por:',
    orden_recientes: 'Más recientes',
    orden_antiguas: 'Más antiguas',
    orden_mayor_puntaje: 'Mayor puntuación',
    orden_menor_puntaje: 'Menor puntuación',
    valora_titulo: 'Valora esta película',
    participando_como: 'Participando como',
    calificacion_estrellas: 'Calificación (1 a 5 estrellas)',
    estrellas_aria: 'estrellas',
    critica_opinion: 'Crítica u opinión (mín. 10 caracteres)',
    placeholder_resena: 'Escribe tu reseña sobre la película, dirección, actores o guión...',
    placeholder_resena_pausa: 'Formulario pausado temporalmente hasta finalizar fase ready...',
    btn_publicar_resena: 'Publicar reseña',
    enviando_interaccion: 'Enviando interacción...',
    valoracion_en_pausa_titulo: 'La emisión de valoraciones está en pausa',
    valoracion_en_pausa_desc: 'El ecosistema se encuentra en fase',
    valoracion_en_pausa_fin:
      'Esta sección se habilitará automáticamente al completar la curación, sin necesidad de recargar la página.',
    inicializando: 'Inicializando',

    // Recomendaciones
    rec_para_vos: 'Recomendadas para vos, {nombre}',
    rec_para_ti_generico: 'Recomendadas para vos',
    rec_populares: 'Populares del catálogo',
    rec_badge_personalizado: 'Personalizado',
    rec_badge_sin_historial: 'Sin historial previo',
    rec_en_preparacion: 'en preparación',
    rec_en_preparacion_desc:
      'El recomendador está procesando el catálogo en segundo plano. Esta sección se habilitará automáticamente sin recargar la página.',
    rec_error_titulo: 'No se pudieron cargar las recomendaciones',
    rec_reintentar: 'Reintentar',

    // Motivos de recomendación
    motivo_por_ver: 'Por ver "{titulo}"',
    motivo_afinidad: 'Afinidad:',
    motivo_contenido: 'Recomendada por contenido',
    motivo_colaborativo: 'Gusto similar a otros usuarios',
    motivo_popular: 'Popular del catálogo',
    motivo_sugerencia: 'Sugerencia recomendada',
    motivo_origen: 'Origen:',
    motivo_generos: 'Géneros:',
    motivo_direccion: 'Dirección:',
    motivo_colab_desc:
      'Recomendada porque usuarios con gustos afines a los tuyos disfrutaron esta película.',
    motivo_pop_desc: 'Película popular seleccionada por calificación ponderada global.',
    motivo_sug_desc: 'Recomendación sugerida para explorar el catálogo.',

    // Similares
    similares_titulo: 'Películas similares',
    similares_afinidad: 'Afinidad temática',
    similares_vacio:
      'No se encontraron películas con suficiente afinidad temática en el catálogo.',

    // Catálogo y Hero
    btn_ver_ficha: 'Ver ficha',
    todos_los_generos: 'Todos los géneros',
    buscar_placeholder: 'Buscar por título...',
    limpiar_filtros: 'Limpiar filtros',
    resultados_busqueda: 'Resultados',
    explorar_catalogo: 'Explorar todo el catálogo',
    no_se_encontraron_peliculas: 'No se encontraron películas',
    no_se_encontraron_peliculas_desc:
      'Prueba ajustando los términos de búsqueda o seleccionando otro género.',
    error_catalogo: 'No se pudo cargar el catálogo',

    // Historial de usuario
    historial_titulo: 'Historial de Opiniones y Valoraciones',
    historial_total: 'Total de valoraciones:',
    historial_vacio_titulo: 'No has emitido valoraciones todavía',
    historial_vacio_desc:
      'Navega por el catálogo de películas y comparte tus opiniones y calificaciones cinematográficas.',
    historial_explorar_btn: 'Explorar películas',
    historial_id_canonico: 'Identificador canónico:',
    historial_cargando: 'Cargando perfil...',
    historial_error: 'Error al consultar el historial del usuario.',
    historial_pelicula: 'Película',
    historial_pelicula_no_disponible: 'Película no disponible',
    usuario_buscar_placeholder: 'Buscar (ej. usr_0001 o nombre)...',
    usuario_buscando: 'Buscando usuarios...',
    usuario_no_encontrado: 'No se encontraron usuarios',
    resena_singular: 'reseña',
    resena_plural: 'reseñas',
    hero_region: 'Películas destacadas',
    hero_diapositiva: '{actual} de {total}',
    hero_ir_a: 'Ir a la diapositiva {numero}: {titulo}',
  },
  en: {
    // Navigation & structure
    nav_inicio: 'Home',
    nav_historial: 'History',
    nav_peliculas: 'Movies',
    nav_series: 'TV Series',
    btn_volver_catalogo: 'Back to catalog',
    cargando_seccion: 'Loading section...',
    pie_pagina: 'DCIC-Flix26 • Cinema Exploration and Recommendation Platform',

    // Movie details
    sinopsis_titulo: 'Synopsis',
    traduciendo_a: 'Translating to',
    traduccion_no_disponible: 'Translation unavailable',
    btn_ver_original: 'View original',
    btn_ver_traduccion: 'View translation',
    traducido_a: 'Translated to',
    meta_duracion: 'Runtime',
    meta_minutos: 'min',
    meta_estreno: 'Year',
    meta_clasificacion: 'Rated',
    meta_direccion: 'Director',
    meta_reparto: 'Cast',
    meta_guion: 'Writers',
    meta_pais: 'Country',
    meta_generos: 'Genres',
    sin_puntaje: 'No rating',
    usuario_default: 'DCIC-Flix user',
    usuario_tu: 'You',
    procesando: 'Processing...',
    recien_enviado: 'Just posted',
    sin_resenas: 'This movie has no reviews yet.',
    error_resenas: 'Could not load reviews at this time.',
    pagina: 'Page',
    de: 'of',
    btn_anterior: 'Previous',
    btn_siguiente: 'Next',
    pelicula_no_disponible: 'Movie unavailable',
    pelicula_no_disponible_desc:
      'The requested movie does not exist or was updated during data curation.',

    // Reviews & ratings
    criticas_titulo: 'Audience reviews',
    ordenar_por: 'Sort by:',
    orden_recientes: 'Most recent',
    orden_antiguas: 'Oldest',
    orden_mayor_puntaje: 'Highest rating',
    orden_menor_puntaje: 'Lowest rating',
    valora_titulo: 'Rate this movie',
    participando_como: 'Rating as',
    calificacion_estrellas: 'Rating (1 to 5 stars)',
    estrellas_aria: 'stars',
    critica_opinion: 'Review or opinion (min. 10 characters)',
    placeholder_resena: 'Write your review about the movie, directing, cast or plot...',
    placeholder_resena_pausa: 'Form temporarily paused until ready phase completes...',
    btn_publicar_resena: 'Post review',
    enviando_interaccion: 'Submitting review...',
    valoracion_en_pausa_titulo: 'Review submissions are paused',
    valoracion_en_pausa_desc: 'The ecosystem is in phase',
    valoracion_en_pausa_fin:
      'This section will automatically enable once curation completes, without reloading the page.',
    inicializando: 'Initializing',

    // Recommendations
    rec_para_vos: 'Recommended for you, {nombre}',
    rec_para_ti_generico: 'Recommended for you',
    rec_populares: 'Popular in catalog',
    rec_badge_personalizado: 'Personalized',
    rec_badge_sin_historial: 'No prior history',
    rec_en_preparacion: 'in preparation',
    rec_en_preparacion_desc:
      'The recommender is processing the catalog in the background. This section will enable automatically without reloading.',
    rec_error_titulo: 'Could not load recommendations',
    rec_reintentar: 'Retry',

    // Recommendation reasons
    motivo_por_ver: 'From watching "{titulo}"',
    motivo_afinidad: 'Thematic match:',
    motivo_contenido: 'Recommended by content',
    motivo_colaborativo: 'Similar taste to other users',
    motivo_popular: 'Popular in catalog',
    motivo_sugerencia: 'Suggested recommendation',
    motivo_origen: 'Source:',
    motivo_generos: 'Genres:',
    motivo_direccion: 'Direction:',
    motivo_colab_desc:
      'Recommended because users with similar tastes enjoyed this movie.',
    motivo_pop_desc: 'Popular movie selected by overall weighted rating.',
    motivo_sug_desc: 'Suggested recommendation to explore the catalog.',

    // Similar movies
    similares_titulo: 'Similar movies',
    similares_afinidad: 'Thematic match',
    similares_vacio: 'No movies with sufficient thematic match found in catalog.',

    // Catalog & Hero
    btn_ver_ficha: 'View details',
    todos_los_generos: 'All genres',
    buscar_placeholder: 'Search by title...',
    limpiar_filtros: 'Clear filters',
    resultados_busqueda: 'Results',
    explorar_catalogo: 'Explore full catalog',
    no_se_encontraron_peliculas: 'No movies found',
    no_se_encontraron_peliculas_desc:
      'Try adjusting your search terms or selecting another genre.',
    error_catalogo: 'Could not load catalog',

    // User history
    historial_titulo: 'Reviews and Ratings History',
    historial_total: 'Total ratings:',
    historial_vacio_titulo: 'You have not submitted any reviews yet',
    historial_vacio_desc:
      'Browse the movie catalog and share your cinematic reviews and ratings.',
    historial_explorar_btn: 'Explore movies',
    historial_id_canonico: 'Canonical identifier:',
    historial_cargando: 'Loading profile...',
    historial_error: 'Error loading user history.',
    historial_pelicula: 'Movie',
    historial_pelicula_no_disponible: 'Movie unavailable',
    usuario_buscar_placeholder: 'Search (e.g. usr_0001 or name)...',
    usuario_buscando: 'Searching users...',
    usuario_no_encontrado: 'No users found',
    resena_singular: 'review',
    resena_plural: 'reviews',
    hero_region: 'Featured movies',
    hero_diapositiva: '{actual} of {total}',
    hero_ir_a: 'Go to slide {numero}: {titulo}',
  },
  pt: {
    // Navegação
    nav_inicio: 'Início',
    nav_historial: 'Histórico',
    nav_peliculas: 'Filmes',
    nav_series: 'Séries',
    btn_volver_catalogo: 'Voltar ao catálogo',
    cargando_seccion: 'Carregando seção...',
    pie_pagina: 'DCIC-Flix26 • Plataforma de Exploração e Recomendação Cinematográfica',

    // Ficha
    sinopsis_titulo: 'Sinopse',
    traduciendo_a: 'Traduzindo para',
    traduccion_no_disponible: 'Tradução indisponível',
    btn_ver_original: 'Ver original',
    btn_ver_traduccion: 'Ver tradução',
    traducido_a: 'Traduzido para',
    meta_duracion: 'Duração',
    meta_minutos: 'min',
    meta_estreno: 'Ano',
    meta_clasificacion: 'Classificação',
    meta_direccion: 'Direção',
    meta_reparto: 'Elenco',
    meta_guion: 'Roteiro',
    meta_pais: 'País',
    meta_generos: 'Gêneros',
    sin_puntaje: 'Sem nota',
    usuario_default: 'Usuário DCIC-Flix',
    usuario_tu: 'Você',
    procesando: 'Processando...',
    recien_enviado: 'Recém-enviado',
    sin_resenas: 'Este filme ainda não possui avaliações registradas.',
    error_resenas: 'Não foi possível carregar as avaliações no momento.',
    pagina: 'Página',
    de: 'de',
    btn_anterior: 'Anterior',
    btn_siguiente: 'Próximo',
    pelicula_no_disponible: 'Filme indisponível',
    pelicula_no_disponible_desc:
      'O filme solicitado não existe ou foi atualizado durante a curadoria.',

    // Avaliações
    criticas_titulo: 'Avaliações do público',
    ordenar_por: 'Ordenar por:',
    orden_recientes: 'Mais recentes',
    orden_antiguas: 'Mais antigas',
    orden_mayor_puntaje: 'Maior pontuação',
    orden_menor_puntaje: 'Menor pontuação',
    valora_titulo: 'Avalie este filme',
    participando_como: 'Participando como',
    calificacion_estrellas: 'Avaliação (1 a 5 estrelas)',
    estrellas_aria: 'estrelas',
    critica_opinion: 'Crítica ou opinião (mín. 10 caracteres)',
    placeholder_resena: 'Escreva sua avaliação sobre o filme, direção, atores ou roteiro...',
    placeholder_resena_pausa: 'Formulário pausado temporariamente até a fase ready...',
    btn_publicar_resena: 'Publicar avaliação',
    enviando_interaccion: 'Enviando avaliação...',
    valoracion_en_pausa_titulo: 'O envio de avaliações está pausado',
    valoracion_en_pausa_desc: 'O ecossistema está em fase',
    valoracion_en_pausa_fin:
      'Esta seção será ativada automaticamente após a conclusão da curadoria, sem necessidade de recarregar a página.',
    inicializando: 'Inicializando',

    // Recomendações
    rec_para_vos: 'Recomendados para você, {nombre}',
    rec_para_ti_generico: 'Recomendados para você',
    rec_populares: 'Populares do catálogo',
    rec_badge_personalizado: 'Personalizado',
    rec_badge_sin_historial: 'Sem histórico prévio',
    rec_en_preparacion: 'em preparação',
    rec_en_preparacion_desc:
      'O recomendador está processando o catálogo em segundo plano. Esta seção será ativada automaticamente sem recarregar a página.',
    rec_error_titulo: 'Não foi possível carregar as recomendações',
    rec_reintentar: 'Tentar novamente',

    // Motivos
    motivo_por_ver: 'Por ter assistido "{titulo}"',
    motivo_afinidad: 'Afinidade:',
    motivo_contenido: 'Recomendado por conteúdo',
    motivo_colaborativo: 'Gosto semelhante a outros usuários',
    motivo_popular: 'Popular do catálogo',
    motivo_sugerencia: 'Sugestão recomendada',
    motivo_origen: 'Origem:',
    motivo_generos: 'Gêneros:',
    motivo_direccion: 'Direção:',
    motivo_colab_desc:
      'Recomendado porque usuários com gostos semelhantes aos seus gostaram deste filme.',
    motivo_pop_desc: 'Filme popular selecionado por classificação ponderada global.',
    motivo_sug_desc: 'Recomendação sugerida para explorar o catálogo.',

    // Similares
    similares_titulo: 'Filmes semelhantes',
    similares_afinidad: 'Afinidade temática',
    similares_vacio:
      'Nenhum filme com afinidade temática suficiente encontrado no catálogo.',

    // Catálogo & Hero
    btn_ver_ficha: 'Ver detalhes',
    todos_los_generos: 'Todos os gêneros',
    buscar_placeholder: 'Buscar por título...',
    limpiar_filtros: 'Limpar filtros',
    resultados_busqueda: 'Resultados',
    explorar_catalogo: 'Explorar todo o catálogo',
    no_se_encontraron_peliculas: 'Nenhum filme encontrado',
    no_se_encontraron_peliculas_desc:
      'Tente ajustar os termos de busca ou selecionar outro gênero.',
    error_catalogo: 'Não foi possível carregar o catálogo',

    // Histórico
    historial_titulo: 'Histórico de Opiniões e Avaliações',
    historial_total: 'Total de avaliações:',
    historial_vacio_titulo: 'Você ainda não enviou avaliações',
    historial_vacio_desc:
      'Navegue pelo catálogo e compartilhe suas opiniões cinematográficas.',
    historial_explorar_btn: 'Explorar filmes',
    historial_id_canonico: 'Identificador canônico:',
    historial_cargando: 'Carregando perfil...',
    historial_error: 'Erro ao carregar histórico.',
    historial_pelicula: 'Filme',
    historial_pelicula_no_disponible: 'Filme não disponível',
    usuario_buscar_placeholder: 'Buscar (ex. usr_0001 ou nome)...',
    usuario_buscando: 'Buscando usuários...',
    usuario_no_encontrado: 'Nenhum usuário encontrado',
    resena_singular: 'avaliação',
    resena_plural: 'avaliações',
    hero_region: 'Filmes em destaque',
    hero_diapositiva: '{actual} de {total}',
    hero_ir_a: 'Ir para o slide {numero}: {titulo}',
  },
  fr: {
    // Navigation
    nav_inicio: 'Accueil',
    nav_historial: 'Historique',
    nav_peliculas: 'Films',
    nav_series: 'Séries',
    btn_volver_catalogo: 'Retour au catalogue',
    cargando_seccion: 'Chargement de la section...',
    pie_pagina: 'DCIC-Flix26 • Plateforme d’exploration et de recommandation cinématographique',

    // Fiche
    sinopsis_titulo: 'Synopsis',
    traduciendo_a: 'Traduction vers',
    traduccion_no_disponible: 'Traduction non disponible',
    btn_ver_original: "Voir l'original",
    btn_ver_traduccion: 'Voir la traduction',
    traducido_a: 'Traduit en',
    meta_duracion: 'Durée',
    meta_minutos: 'min',
    meta_estreno: 'Année',
    meta_clasificacion: 'Classification',
    meta_direccion: 'Réalisation',
    meta_reparto: 'Distribution',
    meta_guion: 'Scénario',
    meta_pais: 'Pays',
    meta_generos: 'Genres',
    sin_puntaje: 'Non noté',
    usuario_default: 'Utilisateur DCIC-Flix',
    usuario_tu: 'Vous',
    procesando: 'Traitement en cours...',
    recien_enviado: 'Récemment envoyé',
    sin_resenas: "Ce film n'a pas encore de critiques enregistrées.",
    error_resenas: 'Impossible de charger les critiques pour le moment.',
    pagina: 'Page',
    de: 'sur',
    btn_anterior: 'Précédent',
    btn_siguiente: 'Suivant',
    pelicula_no_disponible: 'Film non disponible',
    pelicula_no_disponible_desc:
      'Le film demandé n’existe pas ou a été mis à jour lors de la curation.',

    // Critiques
    criticas_titulo: 'Critiques du public',
    ordenar_por: 'Trier par :',
    orden_recientes: 'Plus récents',
    orden_antiguas: 'Plus anciens',
    orden_mayor_puntaje: 'Meilleure note',
    orden_menor_puntaje: 'Moins bonne note',
    valora_titulo: 'Évaluez ce film',
    participando_como: 'En tant que',
    calificacion_estrellas: 'Note (1 à 5 étoiles)',
    estrellas_aria: 'étoiles',
    critica_opinion: 'Critique ou avis (min. 10 caractères)',
    placeholder_resena: 'Rédigez votre critique sur le film, la réalisation, les acteurs ou le scénario...',
    placeholder_resena_pausa: 'Formulaire temporairement suspendu jusqu’à la phase ready...',
    btn_publicar_resena: 'Publier la critique',
    enviando_interaccion: 'Envoi de la critique...',
    valoracion_en_pausa_titulo: 'L’envoi de critiques est en pause',
    valoracion_en_pausa_desc: 'L’écosystème est en phase',
    valoracion_en_pausa_fin:
      'Cette section s’activera automatiquement une fois la curation terminée, sans recharger la page.',
    inicializando: 'Initialisation',

    // Recommandations
    rec_para_vos: 'Recommandés pour vous, {nombre}',
    rec_para_ti_generico: 'Recommandés pour vous',
    rec_populares: 'Populaires du catalogue',
    rec_badge_personalizado: 'Personnalisé',
    rec_badge_sin_historial: 'Sans historique préalable',
    rec_en_preparacion: 'en préparation',
    rec_en_preparacion_desc:
      'Le moteur de recommandation traite le catalogue en arrière-plan. Cette section s’activera automatiquement sans recharger la page.',
    rec_error_titulo: 'Impossible de charger les recommandations',
    rec_reintentar: 'Réessayer',

    // Motifs
    motivo_por_ver: 'Pour avoir vu "{titulo}"',
    motivo_afinidad: 'Affinité :',
    motivo_contenido: 'Recommandé par contenu',
    motivo_colaborativo: 'Goûts similaires à d’autres utilisateurs',
    motivo_popular: 'Populaire du catalogue',
    motivo_sugerencia: 'Suggestion recommandée',
    motivo_origen: 'Origine :',
    motivo_generos: 'Genres :',
    motivo_direccion: 'Réalisation :',
    motivo_colab_desc:
      'Recommandé parce que des spectateurs aux goûts proches des vôtres ont apprécié ce film.',
    motivo_pop_desc: 'Film populaire sélectionné par note globale pondérée.',
    motivo_sug_desc: 'Recommandation suggérée pour explorer le catalogue.',

    // Similaires
    similares_titulo: 'Films similaires',
    similares_afinidad: 'Affinité thématique',
    similares_vacio:
      'Aucun film avec une affinité thématique suffisante trouvé dans le catalogue.',

    // Catalogue & Hero
    btn_ver_ficha: 'Voir la fiche',
    todos_los_generos: 'Tous les genres',
    buscar_placeholder: 'Rechercher par titre...',
    limpiar_filtros: 'Effacer les filtres',
    resultados_busqueda: 'Résultats',
    explorar_catalogo: 'Explorer tout le catalogue',
    no_se_encontraron_peliculas: 'Aucun film trouvé',
    no_se_encontraron_peliculas_desc:
      'Essayez d’ajuster les termes de recherche ou de sélectionner un autre genre.',
    error_catalogo: 'Impossible de charger le catalogue',

    // Historique
    historial_titulo: 'Historique des avis et évaluations',
    historial_total: 'Total des évaluations :',
    historial_vacio_titulo: 'Vous n’avez pas encore soumis d’évaluations',
    historial_vacio_desc:
      'Parcourez le catalogue et partagez vos avis cinématographiques.',
    historial_explorar_btn: 'Explorer les films',
    historial_id_canonico: 'Identifiant canonique :',
    historial_cargando: 'Chargement du profil...',
    historial_error: 'Erreur lors du chargement de l’historique.',
    historial_pelicula: 'Film',
    historial_pelicula_no_disponible: 'Film non disponible',
    usuario_buscar_placeholder: 'Rechercher (ex. usr_0001 ou nom)...',
    usuario_buscando: 'Recherche d’utilisateurs...',
    usuario_no_encontrado: 'Aucun utilisateur trouvé',
    resena_singular: 'critique',
    resena_plural: 'critiques',
    hero_region: 'Films en vedette',
    hero_diapositiva: '{actual} sur {total}',
    hero_ir_a: 'Aller à la diapositive {numero} : {titulo}',
  },
  de: {
    // Navigation
    nav_inicio: 'Startseite',
    nav_historial: 'Verlauf',
    nav_peliculas: 'Filme',
    nav_series: 'Serien',
    btn_volver_catalogo: 'Zurück zum Katalog',
    cargando_seccion: 'Abschnitt wird geladen...',
    pie_pagina: 'DCIC-Flix26 • Film-Erkundungs- und Empfehlungsplattform',

    // Details
    sinopsis_titulo: 'Übersicht',
    traduciendo_a: 'Übersetzen nach',
    traduccion_no_disponible: 'Übersetzung nicht verfügbar',
    btn_ver_original: 'Original ansehen',
    btn_ver_traduccion: 'Übersetzung ansehen',
    traducido_a: 'Übersetzt auf',
    meta_duracion: 'Laufzeit',
    meta_minutos: 'Min.',
    meta_estreno: 'Jahr',
    meta_clasificacion: 'Altersfreigabe',
    meta_direccion: 'Regie',
    meta_reparto: 'Besetzung',
    meta_guion: 'Drehbuch',
    meta_pais: 'Land',
    meta_generos: 'Genres',
    sin_puntaje: 'Keine Bewertung',
    usuario_default: 'DCIC-Flix-Nutzer',
    usuario_tu: 'Du',
    procesando: 'Wird verarbeitet...',
    recien_enviado: 'Gerade gepostet',
    sin_resenas: 'Für diesen Film liegen noch keine Bewertungen vor.',
    error_resenas: 'Bewertungen konnten derzeit nicht geladen werden.',
    pagina: 'Seite',
    de: 'von',
    btn_anterior: 'Zurück',
    btn_siguiente: 'Weiter',
    pelicula_no_disponible: 'Film nicht verfügbar',
    pelicula_no_disponible_desc:
      'Der angeforderte Film existiert nicht oder wurde während der Datenkuration aktualisiert.',

    // Bewertungen
    criticas_titulo: 'Zuschauerbewertungen',
    ordenar_por: 'Sortieren nach:',
    orden_recientes: 'Neueste',
    orden_antiguas: 'Älteste',
    orden_mayor_puntaje: 'Höchste Bewertung',
    orden_menor_puntaje: 'Niedrigste Bewertung',
    valora_titulo: 'Bewerte diesen Film',
    participando_como: 'Teilnahme als',
    calificacion_estrellas: 'Bewertung (1 bis 5 Sterne)',
    estrellas_aria: 'Sterne',
    critica_opinion: 'Kritik oder Meinung (mind. 10 Zeichen)',
    placeholder_resena: 'Schreibe deine Kritik über den Film, Regie, Besetzung oder Handlung...',
    placeholder_resena_pausa: 'Formular vorübergehend pausiert bis zur Fertigstellung...',
    btn_publicar_resena: 'Bewertung veröffentlichen',
    enviando_interaccion: 'Bewertung wird gesendet...',
    valoracion_en_pausa_titulo: 'Die Bewertungsabgabe ist pausiert',
    valoracion_en_pausa_desc: 'Das Ökosystem befindet sich in Phase',
    valoracion_en_pausa_fin:
      'Dieser Abschnitt wird automatisch aktiviert, sobald die Kuration abgeschlossen ist, ohne die Seite neu zu laden.',
    inicializando: 'Wird initialisiert',

    // Empfehlungen
    rec_para_vos: 'Für dich empfohlen, {nombre}',
    rec_para_ti_generico: 'Für dich empfohlen',
    rec_populares: 'Beliebt im Katalog',
    rec_badge_personalizado: 'Personalisiert',
    rec_badge_sin_historial: 'Ohne bisherigen Verlauf',
    rec_en_preparacion: 'wird vorbereitet',
    rec_en_preparacion_desc:
      'Das Empfehlungssystem verarbeitet den Katalog im Hintergrund. Dieser Abschnitt wird automatisch aktiviert, ohne die Seite neu zu laden.',
    rec_error_titulo: 'Empfehlungen konnten nicht geladen werden',
    rec_reintentar: 'Erneut versuchen',

    // Motive
    motivo_por_ver: 'Weil du "{titulo}" gesehen hast',
    motivo_afinidad: 'Affinität:',
    motivo_contenido: 'Inhaltliche Empfehlung',
    motivo_colaborativo: 'Ähnlicher Geschmack wie andere Nutzer',
    motivo_popular: 'Beliebt im Katalog',
    motivo_sugerencia: 'Empfohlener Vorschlag',
    motivo_origen: 'Ursprung:',
    motivo_generos: 'Genres:',
    motivo_direccion: 'Regie:',
    motivo_colab_desc:
      'Empfohlen, weil Nutzer mit ähnlichem Geschmack diesen Film mochten.',
    motivo_pop_desc: 'Beliebter Film, ausgewählt nach globaler Gewichtung.',
    motivo_sug_desc: 'Empfohlener Vorschlag zum Erkunden des Katalogs.',

    // Ähnliche
    similares_titulo: 'Ähnliche Filme',
    similares_afinidad: 'Thematische Übereinstimmung',
    similares_vacio:
      'Keine Filme mit ausreichender thematischer Übereinstimmung im Katalog gefunden.',

    // Katalog & Hero
    btn_ver_ficha: 'Details ansehen',
    todos_los_generos: 'Alle Genres',
    buscar_placeholder: 'Nach Titel suchen...',
    limpiar_filtros: 'Filter zurücksetzen',
    resultados_busqueda: 'Ergebnisse',
    explorar_catalogo: 'Gesamten Katalog erkunden',
    no_se_encontraron_peliculas: 'Keine Filme gefunden',
    no_se_encontraron_peliculas_desc:
      'Versuche die Suchbegriffe anzupassen oder ein anderes Genre zu wählen.',
    error_catalogo: 'Katalog konnte nicht geladen werden',

    // Verlauf
    historial_titulo: 'Bewertungs- und Rezensionsverlauf',
    historial_total: 'Gesamte Bewertungen:',
    historial_vacio_titulo: 'Du hast noch keine Bewertungen abgegeben',
    historial_vacio_desc:
      'Durchstöbere den Katalog und teile deine filmischen Meinungen und Bewertungen.',
    historial_explorar_btn: 'Filme entdecken',
    historial_id_canonico: 'Kanonische Kennung:',
    historial_cargando: 'Profil wird geladen...',
    historial_error: 'Fehler beim Laden des Verlaufs.',
    historial_pelicula: 'Film',
    historial_pelicula_no_disponible: 'Film nicht verfügbar',
    usuario_buscar_placeholder: 'Suchen (z. B. usr_0001 oder Name)...',
    usuario_buscando: 'Benutzer werden gesucht...',
    usuario_no_encontrado: 'Keine Benutzer gefunden',
    resena_singular: 'Bewertung',
    resena_plural: 'Bewertungen',
    hero_region: 'Empfohlene Filme',
    hero_diapositiva: '{actual} von {total}',
    hero_ir_a: 'Zu Folie {numero} gehen: {titulo}',
  },
  it: {
    // Navigazione
    nav_inicio: 'Home',
    nav_historial: 'Cronologia',
    nav_peliculas: 'Film',
    nav_series: 'Serie',
    btn_volver_catalogo: 'Torna al catalogo',
    cargando_seccion: 'Caricamento della sezione...',
    pie_pagina: 'DCIC-Flix26 • Piattaforma di Esplorazione e Raccomandazione Cinematografica',

    // Scheda
    sinopsis_titulo: 'Sinossi',
    traduciendo_a: 'Traduzione in',
    traduccion_no_disponible: 'Traduzione non disponibile',
    btn_ver_original: 'Mostra originale',
    btn_ver_traduccion: 'Mostra traduzione',
    traducido_a: 'Tradotto in',
    meta_duracion: 'Durata',
    meta_minutos: 'min',
    meta_estreno: 'Anno',
    meta_clasificacion: 'Classificazione',
    meta_direccion: 'Regia',
    meta_reparto: 'Cast',
    meta_guion: 'Sceneggiatura',
    meta_pais: 'Paese',
    meta_generos: 'Generi',
    sin_puntaje: 'Senza voto',
    usuario_default: 'Utente DCIC-Flix',
    usuario_tu: 'Tu',
    procesando: 'Elaborazione in corso...',
    recien_enviado: 'Appena inviato',
    sin_resenas: 'Questo film non ha ancora recensioni registrate.',
    error_resenas: 'Impossibile caricare le recensioni al momento.',
    pagina: 'Pagina',
    de: 'di',
    btn_anterior: 'Precedente',
    btn_siguiente: 'Successivo',
    pelicula_no_disponible: 'Film non disponibile',
    pelicula_no_disponible_desc:
      'Il film richiesto non esiste o è stato aggiornato durante la cura dei dati.',

    // Recensioni
    criticas_titulo: 'Recensioni del pubblico',
    ordenar_por: 'Ordina per:',
    orden_recientes: 'Più recenti',
    orden_antiguas: 'Più vecchie',
    orden_mayor_puntaje: 'Valutazione più alta',
    orden_menor_puntaje: 'Valutazione più bassa',
    valora_titulo: 'Valuta questo film',
    participando_como: 'Partecipi come',
    calificacion_estrellas: 'Valutazione (da 1 a 5 stelle)',
    estrellas_aria: 'stelle',
    critica_opinion: 'Recensione o opinione (min. 10 caratteri)',
    placeholder_resena: 'Scrivi la tua recensione sul film, regia, attori o trama...',
    placeholder_resena_pausa: 'Modulo temporaneamente in pausa fino al completamento della fase ready...',
    btn_publicar_resena: 'Pubblica recensione',
    enviando_interaccion: 'Invio della recensione...',
    valoracion_en_pausa_titulo: 'L’invio di recensioni è in pausa',
    valoracion_en_pausa_desc: 'L’ecosistema è in fase',
    valoracion_en_pausa_fin:
      'Questa sezione si abiliterà automaticamente al termine della curatela, senza bisogno di ricaricare la pagina.',
    inicializando: 'Inizializzazione',

    // Raccomandazioni
    rec_para_vos: 'Consigliati per te, {nombre}',
    rec_para_ti_generico: 'Consigliati per te',
    rec_populares: 'Popolari nel catalogo',
    rec_badge_personalizado: 'Personalizzato',
    rec_badge_sin_historial: 'Nessuna cronologia precedente',
    rec_en_preparacion: 'in preparazione',
    rec_en_preparacion_desc:
      'Il motore di raccomandazione sta elaborando il catalogo in background. Questa sezione si abiliterà automaticamente senza ricaricare la pagina.',
    rec_error_titulo: 'Impossibile caricare i consigli',
    rec_reintentar: 'Riprova',

    // Motivi
    motivo_por_ver: 'Per aver visto "{titulo}"',
    motivo_afinidad: 'Affinità:',
    motivo_contenido: 'Consigliato per contenuto',
    motivo_colaborativo: 'Gusto simile ad altri utenti',
    motivo_popular: 'Popolare nel catalogo',
    motivo_sugerencia: 'Suggerimento consigliato',
    motivo_origen: 'Origine:',
    motivo_generos: 'Generi:',
    motivo_direccion: 'Regia:',
    motivo_colab_desc:
      'Consigliato perché utenti con gusti simili ai tuoi hanno apprezzato questo film.',
    motivo_pop_desc: 'Film popolare selezionato in base alla valutazione globale ponderata.',
    motivo_sug_desc: 'Raccomandazione suggerita per esplorare il catalogo.',

    // Simili
    similares_titulo: 'Film simili',
    similares_afinidad: 'Affinità tematica',
    similares_vacio:
      'Nessun film con sufficiente affinità tematica trovato nel catalogo.',

    // Catalogo & Hero
    btn_ver_ficha: 'Vedi scheda',
    todos_los_generos: 'Tutti i generi',
    buscar_placeholder: 'Cerca per titolo...',
    limpiar_filtros: 'Cancella filtri',
    resultados_busqueda: 'Risultati',
    explorar_catalogo: 'Esplora l’intero catalogo',
    no_se_encontraron_peliculas: 'Nessun film trovato',
    no_se_encontraron_peliculas_desc:
      'Prova a modificare i termini di ricerca o a selezionare un altro genere.',
    error_catalogo: 'Impossibile caricare il catalogo',

    // Cronologia
    historial_titulo: 'Cronologia di Opinioni e Valutazioni',
    historial_total: 'Totale valutazioni:',
    historial_vacio_titulo: 'Non hai ancora inviato recensioni',
    historial_vacio_desc:
      'Esplora il catalogo dei film e condividi le tue opinioni cinematografiche.',
    historial_explorar_btn: 'Esplora film',
    historial_id_canonico: 'Identificatore canonico:',
    historial_cargando: 'Caricamento del profilo...',
    historial_error: 'Errore durante il caricamento della cronologia.',
    historial_pelicula: 'Film',
    historial_pelicula_no_disponible: 'Film non disponibile',
    usuario_buscar_placeholder: 'Cerca (es. usr_0001 o nome)...',
    usuario_buscando: 'Ricerca utenti...',
    usuario_no_encontrado: 'Nessun utente trovato',
    resena_singular: 'recensione',
    resena_plural: 'recensioni',
    hero_region: 'Film in primo piano',
    hero_diapositiva: '{actual} di {total}',
    hero_ir_a: 'Vai alla diapositiva {numero}: {titulo}',
  },
};

const DICCIONARIO_GENEROS: Record<string, Record<IdiomaCodigo, string>> = {
  Action: { es: 'Acción', en: 'Action', pt: 'Ação', fr: 'Action', de: 'Action', it: 'Azione' },
  Adventure: { es: 'Aventura', en: 'Adventure', pt: 'Aventura', fr: 'Aventure', de: 'Abenteuer', it: 'Avventura' },
  Animation: { es: 'Animación', en: 'Animation', pt: 'Animação', fr: 'Animation', de: 'Animation', it: 'Animazione' },
  Comedy: { es: 'Comedia', en: 'Comedy', pt: 'Comédia', fr: 'Comédie', de: 'Komödie', it: 'Commedia' },
  Crime: { es: 'Crimen', en: 'Crime', pt: 'Crime', fr: 'Crime', de: 'Krimi', it: 'Crime' },
  Documentary: { es: 'Documental', en: 'Documentary', pt: 'Documentário', fr: 'Documentaire', de: 'Dokumentation', it: 'Documentario' },
  Drama: { es: 'Drama', en: 'Drama', pt: 'Drama', fr: 'Drame', de: 'Drama', it: 'Dramma' },
  Family: { es: 'Familiar', en: 'Family', pt: 'Família', fr: 'Famille', de: 'Familie', it: 'Famiglia' },
  Fantasy: { es: 'Fantasía', en: 'Fantasy', pt: 'Fantasia', fr: 'Fantastique', de: 'Fantasy', it: 'Fantasia' },
  History: { es: 'Historia', en: 'History', pt: 'História', fr: 'Histoire', de: 'Geschichte', it: 'Storia' },
  Horror: { es: 'Terror', en: 'Horror', pt: 'Terror', fr: 'Horreur', de: 'Horror', it: 'Horror' },
  Music: { es: 'Música', en: 'Music', pt: 'Música', fr: 'Musique', de: 'Musik', it: 'Musica' },
  Mystery: { es: 'Misterio', en: 'Mystery', pt: 'Mistério', fr: 'Mystère', de: 'Mystery', it: 'Mistero' },
  Romance: { es: 'Romance', en: 'Romance', pt: 'Romance', fr: 'Romance', de: 'Liebesfilm', it: 'Romance' },
  'Sci-Fi': { es: 'Ciencia Ficción', en: 'Sci-Fi', pt: 'Ficção Científica', fr: 'Science-Fiction', de: 'Science-Fiction', it: 'Fantascienza' },
  Thriller: { es: 'Suspenso', en: 'Thriller', pt: 'Suspense', fr: 'Thriller', de: 'Thriller', it: 'Thriller' },
  War: { es: 'Bélica', en: 'War', pt: 'Guerra', fr: 'Guerre', de: 'Kriegsfilm', it: 'Guerra' },
  Western: { es: 'Western', en: 'Western', pt: 'Faroeste', fr: 'Western', de: 'Western', it: 'Western' },
};

export function t(
  clave: string,
  idioma: IdiomaCodigo,
  params?: Record<string, string | number>
): string {
  let texto = MENSAJES[idioma]?.[clave] ?? MENSAJES.es[clave] ?? clave;
  if (params) {
    for (const [k, v] of Object.entries(params)) {
      texto = texto.replace(new RegExp(`\\{${k}\\}`, 'g'), String(v));
    }
  }
  return texto;
}

export function traducirGenero(genero: string, idioma: IdiomaCodigo): string {
  return DICCIONARIO_GENEROS[genero]?.[idioma] ?? genero;
}

export function traducirListaGeneros(
  generos: string[] | string | null | undefined,
  idioma: IdiomaCodigo
): string {
  if (!generos) return '';
  const lista = Array.isArray(generos) ? generos : generos.split(',').map((g) => g.trim());
  return lista.map((g) => traducirGenero(g, idioma)).join(', ');
}
