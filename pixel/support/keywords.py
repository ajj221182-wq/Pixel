import re

_TOKEN_RE = re.compile(r"[A-Za-z0-9_]{3,}")

_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "have", "has",
    "was", "were", "are", "not", "but", "into", "onto", "when", "what",
    "then", "than", "its", "our", "you", "your", "all", "any", "can",
    "could", "did", "does", "getting", "get", "got", "how", "just",
    "like", "may", "might", "much", "must", "off", "out", "should",
    "some", "such", "them", "there", "these", "they", "too", "very",
    "will", "would", "who", "why",
}


def extract_keywords(text: str, limit: int = 12) -> list[str]:
    """Pull the significant tokens out of free-form issue text (error names,
    identifiers, log fragments) while dropping common English filler words."""
    keywords = []
    for token in _TOKEN_RE.findall(text):
        low = token.lower()
        if low in _STOPWORDS or low in keywords:
            continue
        keywords.append(low)
        if len(keywords) >= limit:
            break
    return keywords
