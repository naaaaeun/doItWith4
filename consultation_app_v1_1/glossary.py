"""Select a bounded set of vocabulary hints from a public pension lexicon."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).parent


def catalog():
    return json.loads((ROOT / "glossary.json").read_text(encoding="utf-8"))


def all_terms():
    return list(
        dict.fromkeys(term for topic in catalog()["topics"] for term in topic["terms"])
    )


def select_terms(context="", limit=40):
    data = catalog()
    normalized = re.sub(r"\s+", "", context)
    topics = data["topics"]
    terms = list(dict.fromkeys(t for topic in topics for t in topic["terms"]))
    selected = []

    def add(term):
        if term not in selected and len(selected) < limit:
            selected.append(term)

    for term in data["core"]:
        add(term)
    matched = [
        term
        for term in terms
        if len(term) > 1 and re.sub(r"\s+", "", term) in normalized
    ]
    for term in sorted(matched, key=len, reverse=True):
        add(term)
    ranked = []
    for topic in topics:
        score = sum(
            len(trigger)
            for trigger in topic["triggers"]
            if re.sub(r"\s+", "", trigger) in normalized
        )
        if score:
            ranked.append((score, topic))
    ranked.sort(key=lambda pair: pair[0], reverse=True)
    if ranked:
        # Strongest topics first; cycle to cover mixed-topic consultations.
        for i in range(max(len(topic["terms"]) for _, topic in ranked)):
            for _, topic in ranked:
                if i < len(topic["terms"]):
                    add(topic["terms"][i])
    elif topics:
        for i in range(max(len(topic["terms"]) for topic in topics)):
            for topic in topics:
                if i < len(topic["terms"]):
                    add(topic["terms"][i])
    return selected
