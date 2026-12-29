"""Resume/job gap analysis — keyword overlap + TF-IDF cosine similarity."""
import re
from collections import Counter

from relevance.semantic import semantic_similarity


_STOPWORDS = {
    "about", "after", "also", "and", "are", "can", "for", "from", "has", "have",
    "as", "at", "be", "by", "in", "into", "is", "its", "more", "not", "of",
    "on", "or", "our", "per", "than", "the", "this", "to", "with",
    "work", "will", "you", "your", "job", "role", "team", "skills", "ability",
    "experience", "required", "preferred", "responsibilities", "requirements",
    "location", "company", "apply", "candidate", "position", "employer",
    "applicant", "applicants", "benefits", "canada", "canadian", "citizen",
    "resident", "temporary", "permit", "authorized", "respond", "direct",
    "email", "mail", "person", "onsite", "physical", "permanent", "full",
    "time", "part", "hour", "hours", "salary", "wage", "pay", "start",
    "starts", "soon", "vacancy", "vacancies", "language", "languages",
    "english", "education", "secondary", "school", "graduation",
    "certificate", "diploma", "degree", "college", "university", "program",
    "programs", "gender", "identity", "expression", "orientation", "race",
    "color", "religion", "origin", "age", "disability", "marital",
    "status", "diversity", "equity", "inclusion", "equal", "qualified",
    "consideration", "environment", "private", "privately", "held",
    "provider", "post", "market", "market-driven", "community", "western",
    "based", "driven", "offering", "career", "bachelor", "summary", "title",
    "expected", "date", "schedule", "unit", "street",
    "surrey", "vancouver", "mission", "coquitlam", "richmond", "burnaby",
    "abbotsford", "langley", "delta", "maple", "ridge", "british",
    "columbia",
    "where", "daily", "experienced", "accounting", "business", "fields",
    "healthcare", "hospitality", "information", "legal", "studies",
    "technology", "using", "warehousing", "collaborative", "curriculums",
    "dynamic", "engaging", "high", "industry", "learning", "standard",
    "students", "value", "very", "all", "committed", "creating", "diverse",
    "does", "discriminate", "involved", "national", "receive", "respected",
    "sexual",
}

_NOISY_PHRASE_STARTS = {
    "about", "additional", "benefits", "education", "employment", "expected",
    "how", "job", "location", "pay", "requirements", "responsibilities",
    "salary", "schedule", "setting", "summary", "title", "who",
}

_PHRASE_SIGNAL_TERMS = {
    "administrative", "assist", "budget", "budgeting", "communicate",
    "coordinate", "data", "efficiency", "employees", "ensure", "equipment",
    "establish", "evaluate", "improve", "inventory", "manage", "management",
    "maintain", "office", "oversee", "payroll", "perform", "prepare",
    "procedures", "productivity", "quickbooks", "records", "resolve",
    "schedule", "schedules", "staff", "supervise", "train",
}

MIN_JOB_WORDS_FOR_MATCHING = 8
MAX_MATCH_TEXT_WORDS = 2500


def _word_count(text: str) -> int:
    """Return a simple word count."""
    return len(re.findall(r"[a-zA-Z][a-zA-Z0-9+#.\-]{1,}", text or ""))


def _truncate_words(text: str, max_words: int = MAX_MATCH_TEXT_WORDS) -> str:
    """Keep matching bounded for very large resumes or job descriptions."""
    words = str(text or "").split()
    if len(words) <= max_words:
        return text or ""
    return " ".join(words[:max_words])


def _unique(items: list[str], limit: int) -> list[str]:
    """Return unique items in original order."""
    seen = set()
    unique_items = []
    for item in items:
        if item not in seen:
            seen.add(item)
            unique_items.append(item)
        if len(unique_items) >= limit:
            break
    return unique_items


def _extract_action_patterns(text: str) -> list[str]:
    """Extract common resume-relevant duty phrases."""
    lowered = (text or "").lower()
    patterns = [
        (r"supervise and coordinate office staff", "supervise coordinate office staff"),
        (r"coordinate work schedules", "coordinate work schedules"),
        (r"establish work schedules", "establish work schedules"),
        (r"train employees", "train employees"),
        (r"resolve work[- ]related issues", "resolve work-related issues"),
        (r"ensure smooth operation of office equipment", "ensure smooth office equipment"),
        (r"coordinate activities with other departments", "coordinate departments"),
        (r"improve productivity and efficiency", "improve productivity efficiency"),
        (r"oversee daily administrative operations", "oversee administrative operations"),
        (r"supervise office staff", "supervise office staff"),
        (r"perform data entry", "perform data entry"),
        (r"maintain inventory", "maintain inventory"),
        (r"budgetary controls", "budgetary controls"),
    ]
    return [label for pattern, label in patterns if re.search(pattern, lowered)]


def extract_keywords(text: str, limit: int = 30) -> list[str]:
    """Extract frequent keyword-like terms from text."""
    words = re.findall(r"[a-zA-Z][a-zA-Z0-9+#.\-]{2,}", (text or "").lower())
    cleaned = [w.strip(".-") for w in words]
    counts = Counter(w for w in cleaned if w and w not in _STOPWORDS)
    return [word for word, _ in counts.most_common(limit)]


def extract_phrases(text: str, limit: int = 12) -> list[str]:
    """Extract likely duty/skill phrases from job text."""
    action_phrases = _extract_action_patterns(text)
    normalized = re.sub(r"[^a-zA-Z0-9+#.\-]+", " ", (text or "").lower())
    words = [
        word.strip(".-")
        for word in normalized.split()
        if len(word.strip(".-")) > 2 and word.strip(".-") not in _STOPWORDS
    ]
    phrases: Counter[str] = Counter()
    for size in (2, 3, 4):
        for index in range(0, max(len(words) - size + 1, 0)):
            phrase_words = words[index:index + size]
            if phrase_words[0] in _NOISY_PHRASE_STARTS:
                continue
            if len(set(phrase_words)) < size:
                continue
            if not any(word in _PHRASE_SIGNAL_TERMS for word in phrase_words):
                continue
            phrase = " ".join(phrase_words)
            if any(char.isdigit() for char in phrase):
                continue
            phrases[phrase] += 1
    ranked = _unique(action_phrases + [phrase for phrase, _ in phrases.most_common(limit)], limit)
    return [
        phrase for phrase in ranked
        if phrase in action_phrases
        or not any(phrase != other and phrase in other for other in ranked)
    ]


def _term_matches_resume(term: str, resume_terms: set[str]) -> bool:
    """Return True when a term or simple inflection appears in the resume."""
    variants = {term, f"{term}d", f"{term}ed", f"{term}s"}
    if term.endswith("e"):
        variants.add(f"{term[:-1]}ed")
    return bool(variants & resume_terms)


def _tfidf_cosine(text1: str, text2: str) -> float:
    """Return TF-IDF cosine similarity between two texts (0.0–1.0)."""
    try:
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.metrics.pairwise import cosine_similarity
        vect = TfidfVectorizer(stop_words="english", max_features=2000, sublinear_tf=True)
        mat = vect.fit_transform([text1 or " ", text2 or " "])
        return float(cosine_similarity(mat[0:1], mat[1:2])[0][0])
    except Exception:
        return 0.0


def analyze_gap(resume_text: str, job_text: str, limit: int = 25) -> dict:
    """Compare resume text against a job description."""
    if _word_count(job_text) < MIN_JOB_WORDS_FOR_MATCHING:
        return {
            "coverage": 0.0,
            "matched": [],
            "missing": [],
            "matched_phrases": [],
            "missing_phrases": [],
            "job_keywords": [],
            "job_phrases": [],
            "matched_keywords": [],
            "missing_keywords": [],
            "match_score": 0.0,
            "suggestions": ["Job description is too short for reliable matching."],
            "status": "insufficient_job_description",
        }

    bounded_resume = _truncate_words(resume_text)
    bounded_job = _truncate_words(job_text)
    resume_text_lower = (bounded_resume or "").lower()
    resume_terms = set(extract_keywords(bounded_resume, limit=200))
    job_terms = extract_keywords(bounded_job, limit=limit)
    job_phrases = extract_phrases(bounded_job)
    missing = [term for term in job_terms if term not in resume_terms]
    matched = [term for term in job_terms if term in resume_terms]
    matched_phrases = [
        phrase for phrase in job_phrases
        if phrase in resume_text_lower
        or all(_term_matches_resume(term, resume_terms) for term in phrase.split())
    ]
    missing_phrases = [phrase for phrase in job_phrases if phrase not in matched_phrases]
    coverage = round(len(matched) / len(job_terms), 3) if job_terms else 0.0
    match_score = round(_tfidf_cosine(bounded_resume, bounded_job), 3)
    semantic = semantic_similarity(bounded_resume, bounded_job)
    semantic_score = round(max(match_score, float(semantic["score"])), 3)
    phrase_coverage = round(len(matched_phrases) / len(job_phrases), 3) if job_phrases else 0.0
    fit_score = round((coverage * 0.45) + (phrase_coverage * 0.25) + (semantic_score * 0.30), 3)
    suggestions = [
        f"This job requires {term} — not listed in your profile"
        for term in missing[:10]
    ]
    return {
        # Original fields (unchanged — existing callers depend on these)
        "coverage": coverage,
        "matched": matched,
        "missing": missing,
        "matched_phrases": matched_phrases,
        "missing_phrases": missing_phrases,
        "job_keywords": job_terms,
        "job_phrases": job_phrases,
        # Aliases and semantic score
        "matched_keywords": matched,
        "missing_keywords": missing,
        "match_score": match_score,
        "semantic_score": semantic_score,
        "phrase_coverage": phrase_coverage,
        "fit_score": fit_score,
        "score_components": {
            "keyword_coverage": coverage,
            "phrase_coverage": phrase_coverage,
            "semantic_similarity": semantic_score,
        },
        "semantic_layer": semantic["layer"],
        "suggestions": suggestions,
        "status": "ok",
    }
