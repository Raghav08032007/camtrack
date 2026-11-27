"""Semantic vector search over events using pure-NumPy character-ngram + token TF-IDF embeddings."""

from __future__ import annotations

import json
import re
from typing import Any

import numpy as np


_SYNONYMS: dict[str, list[str]] = {
    "theft": ["intrusion", "steal", "concealment", "shoplifting", "robbery"],
    "steal": ["intrusion", "theft", "concealment", "shoplifting"],
    "billing": ["counter", "cash", "pos", "register", "checkout"],
    "counter": ["billing", "cash", "pos", "queue"],
    "night": ["after_hours", "dark", "closed", "late"],
    "safety": ["ppe", "helmet", "vest", "fire", "fall"],
    "fire": ["smoke", "flame", "burn", "heat"],
    "crowd": ["queue", "walkaway", "people", "busy"],
}


def _ngrams(text: str, expand_synonyms: bool = False) -> list[str]:
    words = [w for w in re.split(r"[^a-z0-9]+", text.lower()) if len(w) >= 2]
    expanded = list(words)
    if expand_synonyms:
        for w in words:
            if w in _SYNONYMS:
                expanded.extend(_SYNONYMS[w])
    # Add 3-char subword ngrams for fuzzy/stem matching
    grams = list(expanded)
    for w in expanded:
        if len(w) >= 4:
            for i in range(len(w) - 2):
                grams.append(w[i: i + 3])
    return grams


def semantic_rank_events(
    query: str,
    events: list[dict[str, Any]],
    top_k: int = 10,
    min_score: float = 0.05,
) -> list[dict[str, Any]]:
    """Rank events by cosine similarity against `query` using TF-IDF vectors."""
    if not query.strip() or not events:
        return []

    docs = []
    for ev in events:
        text = " ".join([
            str(ev.get("type") or ""),
            str(ev.get("severity") or ""),
            str(ev.get("camera_name") or ""),
            str(ev.get("summary") or ""),
            json.dumps(ev.get("meta_json") or {}),
        ])
        docs.append(_ngrams(text, expand_synonyms=False))

    q_tokens = _ngrams(query, expand_synonyms=True)
    vocab: dict[str, int] = {}
    for tok in q_tokens:
        if tok not in vocab:
            vocab[tok] = len(vocab)
    for doc in docs:
        for tok in doc:
            if tok not in vocab:
                vocab[tok] = len(vocab)

    n_docs = len(docs) + 1
    df = np.zeros(len(vocab), dtype=np.float32)
    for doc in [q_tokens] + docs:
        for tok in set(doc):
            df[vocab[tok]] += 1.0
    idf = np.log((n_docs + 1.0) / (df + 1.0)) + 1.0

    def _vec(tokens: list[str]) -> np.ndarray:
        v = np.zeros(len(vocab), dtype=np.float32)
        for tok in tokens:
            v[vocab[tok]] += 1.0
        v *= idf
        norm = float(np.linalg.norm(v))
        return v / norm if norm > 0 else v

    q_vec = _vec(q_tokens)
    scored: list[tuple[float, dict[str, Any]]] = []
    for ev, doc in zip(events, docs):
        d_vec = _vec(doc)
        sim = float(np.dot(q_vec, d_vec))
        if sim >= min_score:
            scored.append((round(sim, 4), {**ev, "semantic_score": round(sim, 4)}))

    scored.sort(key=lambda item: -item[0])
    return [item[1] for item in scored[:top_k]]
