"""Clasificador léxico determinístico de sentimiento con soporte para negaciones.

Se utiliza como mecanismo de contingencia (Decisión 3 / §5.2) cuando llm-service
no está disponible, excede la cuota de peticiones o devuelve errores de inferencia.
"""

import re
import unicodedata

# Diccionarios de términos con valencia positiva (+1)
POSITIVE_WORDS = {
    # Español
    "excelente",
    "buena",
    "bueno",
    "buen",
    "gran",
    "genial",
    "maravillosa",
    "maravilloso",
    "maravilla",
    "recomendada",
    "recomendable",
    "recomiendo",
    "magnifica",
    "magnifico",
    "fantastica",
    "fantastico",
    "espectacular",
    "divertida",
    "divertido",
    "fascinante",
    "brillante",
    "acertada",
    "acertado",
    "impresionante",
    "increible",
    "sobresaliente",
    "destacable",
    "obra de arte",
    "obra maestra",
    "gusto",
    "encanto",
    # Inglés
    "excellent",
    "good",
    "great",
    "masterpiece",
    "wonderful",
    "amazing",
    "fantastic",
    "brilliant",
    "fun",
    "impressive",
    "classic",
    "superb",
    "awesome",
    "enjoyed",
    "loved",
    "best",
    "perfect",
    "nice",
    "entertaining",
}

# Diccionarios de términos con valencia negativa (-1)
NEGATIVE_WORDS = {
    # Español
    "mala",
    "malo",
    "mal",
    "pesima",
    "pesimo",
    "horrible",
    "terrible",
    "aburrida",
    "aburrido",
    "basura",
    "bodrio",
    "desastre",
    "desastrosa",
    "desastroso",
    "decepcionante",
    "decepcion",
    "lenta",
    "lento",
    "tediosa",
    "tedioso",
    "inaguantable",
    "infumable",
    "peor",
    "mediocre",
    "perdida de tiempo",
    "perdida",
    "fallida",
    "fallido",
    "lamentable",
    # Inglés
    "bad",
    "worst",
    "worse",
    "boring",
    "trash",
    "garbage",
    "disaster",
    "disappointing",
    "disappointment",
    "slow",
    "unbearable",
    "awful",
    "dull",
    "poor",
    "waste of time",
    "waste",
    "pointless",
    "hated",
}

# Modificadores de negación (invierten la polaridad de las palabras en una ventana de 3 tokens)
NEGATION_TOKENS = {
    "no",
    "nunca",
    "jamas",
    "sin",
    "tampoco",
    "nada",
    "not",
    "never",
    "hardly",
    "scarcely",
    "barely",
}


def _strip_accents(text: str) -> str:
    """Remueve tildes y diacríticos para comparación normalizada."""
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def _tokenize(text: str) -> list[str]:
    """Tokeniza el texto preservando palabras alfanuméricas en minúsculas sin acentos."""
    clean = _strip_accents(text.lower())
    return re.findall(r"\b\w+\b", clean)


def classify_sentiment_lexical(text: str) -> tuple[int | None, str]:
    """Clasifica el sentimiento de un texto y asigna un rating entero de 1 a 5.

    Maneja negaciones previas en una ventana de 3 palabras (ej. 'no es buena' -> negativa).
    Devuelve (rating, justificacion). Si no se detecta ninguna señal léxica con valencia
    afectiva, devuelve None para que la reseña quede sin resolver y sea auditada (FIX-R4).
    """
    tokens = _tokenize(text)
    if not tokens:
        return None, "Imputación léxica: texto vacío o sin palabras reconocibles"

    net_score = 0
    detected_terms: list[str] = []

    for i, token in enumerate(tokens):
        base_val = 0
        if token in POSITIVE_WORDS:
            base_val = 1
        elif token in NEGATIVE_WORDS:
            base_val = -1

        if base_val == 0:
            continue

        # Verificar si hay una negación en los 3 tokens anteriores
        window_start = max(0, i - 3)
        window = tokens[window_start:i]
        is_negated = any(w in NEGATION_TOKENS for w in window)

        final_val = -base_val if is_negated else base_val
        net_score += final_val

        term_desc = f"{'no ' if is_negated else ''}{token}"
        detected_terms.append(f"{term_desc} ({'+' if final_val > 0 else ''}{final_val})")

    # Si no se encontró ningún término con carga semántica, queda sin resolver (FIX-R4)
    if not detected_terms:
        return None, "Imputación léxica: sin señal de sentimiento afectivo reconocible"

    # Mapeo determinista de net_score a rating 1..5 con señal explícita
    if net_score >= 2:
        rating: int | None = 5
        desc = "fuertemente positivo"
    elif net_score == 1:
        rating = 4
        desc = "moderadamente positivo"
    elif net_score == 0:
        rating = 3
        desc = "neutral o equilibrado (señal explícita balanceada)"
    elif net_score == -1:
        rating = 2
        desc = "moderadamente negativo"
    else:  # net_score <= -2
        rating = 1
        desc = "fuertemente negativo"

    terms_str = f" [{', '.join(detected_terms[:3])}]"
    justification = (
        f"Imputación léxica (fallback): sentimiento {desc} (score={net_score:+d}){terms_str}"
    )
    return rating, justification[:200]
