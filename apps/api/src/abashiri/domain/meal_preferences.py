import re
import unicodedata

_MEAL_TERM_ALIASES = {
    "ラーメン": ("ラーメン", "らーめん", "拉麺", "ramen"),
    "ジンギスカン": ("ジンギスカン", "成吉思汗", "jingisukan"),
    "寿司": ("寿司", "すし", "鮨", "お寿司", "おすし", "sushi"),
    "海鮮": ("海鮮", "魚介", "シーフード", "seafood"),
    "焼肉": ("焼肉", "やきにく", "焼き肉", "yakiniku"),
    "ステーキ": ("ステーキ", "すてーき", "steak"),
}

_NEGATION_PATTERN = r"(?:避け|苦手|以外|なし|抜き|除いて|やめ|ダメ|だめ|ng)"


def normalize_meal_terms(terms: set[str] | list[str]) -> set[str]:
    """Map known meal-name variants to canonical Japanese terms."""
    normalized_terms = set()
    for term in terms:
        normalized = _normalize_text(term)
        if not normalized:
            continue
        normalized_terms.add(
            next(
                (
                    canonical
                    for canonical, aliases in _MEAL_TERM_ALIASES.items()
                    if normalized in {_normalize_text(alias) for alias in aliases}
                ),
                normalized,
            )
        )
    return normalized_terms


def extract_meal_terms(text: str) -> set[str]:
    """Return canonical meal terms mentioned in free-form text, ignoring negated ones."""
    normalized = _normalize_text(text)
    return {
        canonical
        for canonical, aliases in _MEAL_TERM_ALIASES.items()
        if any(_normalize_text(alias) in normalized for alias in aliases)
        and not _is_negated(normalized, aliases)
    }


def _is_negated(normalized_text: str, aliases: tuple[str, ...]) -> bool:
    return any(
        re.search(
            rf"{re.escape(_normalize_text(alias))}.{{0,12}}{_NEGATION_PATTERN}", normalized_text
        )
        for alias in aliases
    )


def matches_meal_terms(name: str, description: str, tags: set[str], terms: set[str]) -> bool:
    """Check whether catalog text provides every requested meal term."""
    searchable = _normalize_text(" ".join((name, description, *tags)))
    for term in normalize_meal_terms(terms):
        aliases = _MEAL_TERM_ALIASES.get(term, (term,))
        if not any(_normalize_text(alias) in searchable for alias in aliases):
            return False
    return True


def _normalize_text(value: str) -> str:
    return unicodedata.normalize("NFKC", value).strip().casefold()