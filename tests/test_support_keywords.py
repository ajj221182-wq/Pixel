from pixel.support.keywords import extract_keywords


def test_extract_keywords_basic():
    keywords = extract_keywords("Checkout API returning 500 errors after deploy")
    assert "checkout" in keywords
    assert "returning" in keywords
    assert "500" in keywords  # error codes are meaningful search terms
    assert "deploy" in keywords


def test_extract_keywords_drops_stopwords():
    keywords = extract_keywords("this issue was with the checkout service")
    assert "this" not in keywords
    assert "was" not in keywords
    assert "with" not in keywords
    assert "the" not in keywords
    assert "checkout" in keywords
    assert "service" in keywords


def test_extract_keywords_respects_limit():
    text = " ".join(f"tokenword{i}" for i in range(30))
    keywords = extract_keywords(text, limit=5)
    assert len(keywords) == 5


def test_extract_keywords_dedupes():
    keywords = extract_keywords("timeout timeout TIMEOUT connection timeout")
    assert keywords.count("timeout") == 1
