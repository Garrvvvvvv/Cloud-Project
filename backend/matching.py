"""Pure matching logic (no AWS calls) so it can be unit-tested locally.

A lost report and a found report are compared on five signals:
  * Rekognition labels (Jaccard similarity of the two label sets)
  * free-text similarity of title + description
  * category (exact match)
  * location (exact / word overlap)
  * date proximity (a found date well before the lost date is impossible)
"""
import re
from datetime import date

THRESHOLD = 0.45

_STOP = {
    "the", "and", "with", "for", "was", "near", "from", "that", "this", "has", "have",
    "lost", "found", "left", "item", "found", "last", "one", "its", "some", "very",
    "are", "not", "but", "you", "your", "can", "any", "please", "contact", "inside",
}


def tokens(text):
    out = set()
    for w in re.findall(r"[a-z0-9]+", (text or "").lower()):
        if len(w) < 3 or w in _STOP:
            continue
        if len(w) > 3 and w.endswith("s"):
            w = w[:-1]
        out.add(w)
    return out


def jaccard(a, b):
    a, b = set(a), set(b)
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _norm_labels(labels):
    return {str(x).strip().lower() for x in (labels or []) if str(x).strip()}


def date_similarity(lost_date, found_date):
    """1.0 within a day, fading to 0 at two weeks. Found long before lost = 0."""
    try:
        delta = (date.fromisoformat(found_date) - date.fromisoformat(lost_date)).days
    except (TypeError, ValueError):
        return 0.0
    if delta < -1:
        return 0.0
    if delta <= 1:
        return 1.0
    return max(0.0, 1.0 - (delta - 1) / 13.0)


def location_similarity(a, b):
    na, nb = (a or "").strip().lower(), (b or "").strip().lower()
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    return jaccard(tokens(na), tokens(nb))


def score_pair(a, b):
    """Return (score 0..1, breakdown) for two items of opposite type."""
    lost, found = (a, b) if a.get("type") == "lost" else (b, a)

    la, lb = _norm_labels(a.get("labels")), _norm_labels(b.get("labels"))
    has_labels = bool(la) and bool(lb)
    label_sim = jaccard(la, lb) if has_labels else 0.0
    text_sim = jaccard(
        tokens(f"{a.get('title', '')} {a.get('description', '')}"),
        tokens(f"{b.get('title', '')} {b.get('description', '')}"),
    )
    cat_sim = 1.0 if a.get("category") and a.get("category") == b.get("category") else 0.0
    loc_sim = location_similarity(a.get("location"), b.get("location"))
    date_sim = date_similarity(lost.get("date"), found.get("date"))

    # An item must look at least a little alike - same place and day is not enough.
    if max(label_sim, text_sim) < 0.1:
        return 0.0, {"labels": label_sim, "text": text_sim, "category": cat_sim,
                     "location": loc_sim, "date": date_sim}

    if has_labels:
        score = 0.35 * label_sim + 0.15 * text_sim + 0.20 * cat_sim + 0.15 * loc_sim + 0.15 * date_sim
    else:
        score = 0.50 * text_sim + 0.20 * cat_sim + 0.15 * loc_sim + 0.15 * date_sim

    return round(score, 3), {"labels": round(label_sim, 3), "text": round(text_sim, 3),
                             "category": cat_sim, "location": round(loc_sim, 3),
                             "date": round(date_sim, 3)}
