# job-hunter-skill 4c836f2, job_hunter_skill/shared.py (MIT)
import re
def normalize_text(text: str) -> str:
    text = re.sub(r"[\ud800-\udfff]", " ", text)
    text = re.sub(r"&#x?[0-9a-fA-F]+;", " ", text)
    text = re.sub(r"[\ue000-\uf8ff]", " ", text)
    text = text.replace("\u3000", " ").replace("\ufeff", " ").replace("\u200b", " ")
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def compact_match_text(text: str) -> str:
    """Return a matching form that tolerates common spacing differences."""

    normalized = normalize_text(text).lower()
    return re.sub(r"[\s\u3000_\-/·・]+", "", normalized)


def keyword_in_text(keyword: str, text: str) -> bool:
    keyword = normalize_text(str(keyword))
    if not keyword:
        return False

    normalized_text = normalize_text(text).lower()
    normalized_keyword = keyword.lower()
    if normalized_keyword in normalized_text:
        return True

    compact_keyword = compact_match_text(keyword)
    if len(compact_keyword) < 2:
        return False
    return compact_keyword in compact_match_text(text)
