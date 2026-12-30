"""Deterministic skill normalisation and matching (never trust an LLM to count)."""

from __future__ import annotations

import re

_ALIASES = {
    "js": "javascript",
    "ts": "typescript",
    "k8s": "kubernetes",
    "postgres": "postgresql",
    "psql": "postgresql",
    "ml": "machine learning",
    "dl": "deep learning",
    "nlp": "natural language processing",
    "gen ai": "generative ai",
    "genai": "generative ai",
    "llms": "llm",
    "large language models": "llm",
    "large language model": "llm",
    "reactjs": "react",
    "react js": "react",
    "nodejs": "node.js",
    "node js": "node.js",
    "node": "node.js",
    "golang": "go",
    "aws cloud": "aws",
    "amazon web services": "aws",
    "gcp": "google cloud",
    "google cloud platform": "google cloud",
    "ci/cd": "cicd",
    "ci cd": "cicd",
    "rest apis": "rest api",
    "restful apis": "rest api",
    "rest": "rest api",
    "sklearn": "scikit-learn",
    "scikit learn": "scikit-learn",
    "py torch": "pytorch",
    "tf": "tensorflow",
    "rag": "retrieval-augmented generation",
    "retrieval augmented generation": "retrieval-augmented generation",
}
_PUNCT = re.compile(r"[^a-z0-9+#./\- ]")


def normalize(skill: str) -> str:
    s = _PUNCT.sub(" ", skill.lower().strip())
    s = re.sub(r"\s+", " ", s).strip(" .-/")
    s = s.removesuffix(" experience").strip()
    return _ALIASES.get(s, s)


def _dedupe(skills: list[str]) -> list[str]:
    seen: dict[str, str] = {}
    for s in skills:
        n = normalize(s)
        if n:
            seen.setdefault(n, s.strip())
    return list(seen.values())


def _in_text(norm_skill: str, text_variants: set[str], text: str) -> bool:
    if norm_skill in text_variants:
        return True
    # whole-word search in resume text (handles "python" inside prose; "c++" etc. need escaping)
    pattern = rf"(?<![a-z0-9]){re.escape(norm_skill)}(?![a-z0-9])"
    return re.search(pattern, text) is not None


def match_skills(
    required: list[str], resume_skills: list[str], resume_text: str = ""
) -> tuple[list[str], list[str]]:
    """Return (matched, missing) from `required`, judged against the resume skills and text."""
    have = {normalize(s) for s in resume_skills}
    text = _normalize_text(resume_text)
    matched, missing = [], []
    for skill in _dedupe(required):
        (matched if _in_text(normalize(skill), have, text) else missing).append(skill)
    return matched, missing


_ALIAS_RE = re.compile(
    r"(?<![a-z0-9])("
    + "|".join(re.escape(a) for a in sorted(_ALIASES, key=len, reverse=True))
    + r")(?![a-z0-9])"
)


def _normalize_text(text: str) -> str:
    """Rewrite aliases to canonical names (whole words only)."""
    return _ALIAS_RE.sub(lambda m: _ALIASES[m.group(1)], text.lower())
