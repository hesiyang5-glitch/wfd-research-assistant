"""D-091: relevance score v2 — is this document about THIS incident's event?

The v1 score (research.identity_score) counted whether the case name's words, the place and the year appear anywhere.
Measured against the incident check (D-090) it was not a useful gate. v2 reads the full text and looks at the event:

  date      the event's own date (day + month, or a numeric date) is mentioned; only other years → strong minus
  together  place + hazard/alert words in the SAME paragraph (not just somewhere in a long document)
  title     the title names the place, the hazard or a distinctive name word
  described words from the researcher's "what happened" description
  learned   words typical of the sources already confirmed as "this incident" in this case (when there are any)
  minus     routine government business; archive / list pages that span many years

Free (no model). The weights were fitted on sources the incident check had labelled (see DECISIONS D-091) and are
plain constants below. The score orders reading and sets relevance_status; it never excludes a source by itself:
low-scored sources with real text still go to the incident check (D-090).
"""
from __future__ import annotations

import math
import re
from collections import Counter

MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
          "november", "december"]
HAZARD = {"alert", "alerts", "warning", "warnings", "evacuation", "evacuate", "evacuated", "siren", "sirens", "wea",
          "eas", "notification", "notifications", "emergency", "message", "messages", "cancelled", "canceled",
          "all-clear", "shelter", "tsunami", "flood", "flooding", "fire", "wildfire", "tornado", "earthquake",
          "hurricane", "storm", "amber", "shakealert", "swat", "freeze", "blizzard"}
_W = re.compile(r"[a-z0-9][a-z0-9'’-]*")
STOP = {"the", "and", "for", "with", "from", "that", "this", "was", "were", "are", "has", "have", "had", "not", "but",
        "its", "their", "they", "said", "says", "will", "would", "about", "after", "into", "over", "more", "than", "also",
        "been", "which", "when", "what", "who", "out", "all", "one", "two", "new", "can", "may", "our", "his", "her"}

# Fitted weights (D-091, 2026-12-07): logistic regression on 313 sources from 9 cases that the incident check had
# labelled (this_incident = 1; background / different_incident / unrelated = 0; "unsure" left out), validated by
# leaving one whole case out at a time. Features whose fitted weight was ~0 (title, only_other_years) or that could not
# be measured (described: no case had a "what happened" text yet) keep weight 0 and are only shown in the reason.
#   WEIGHTS       when the case already has >= 2 sources the incident check confirmed (adds "learned"): AUC 0.92
#   WEIGHTS_COLD  before that (no learned words):                                                       AUC 0.69
#   v1 (name 50 % + place 30 % + year 20 %) on the same sources:                                        AUC 0.48
WEIGHTS = {"bias": -3.4, "date": 2.4, "together": 0.95, "learned": 5.1, "routine": -0.4, "many_years": -1.6,
           "title": 0.0, "only_other_years": 0.0, "described": 0.0}
WEIGHTS_COLD = {"bias": -2.2, "date": 2.6, "together": 1.4, "routine": -0.7, "many_years": -2.2,
                "title": 0.0, "only_other_years": 0.0, "described": 0.0}
RELEVANT_AT = 0.5    # "relevant" at or above. Measured: 89 % about this incident with learned words, 78 % without
UNCERTAIN_AT = 0.08  # "uncertain" at or above, else "irrelevant". Measured: 0 of 109 this-incident sources below it
MIN_CONFIRMED = 2    # confirmed sources needed before learned words are used


def _words(s: str) -> list[str]:
    return _W.findall((s or "").lower())


def date_patterns(date_text: str) -> dict:
    """Day-level patterns for the case date, e.g. 2024-12-05 / '12/5/2024' / 'December 5, 2024'."""
    t = (date_text or "").strip().lower()
    y = mo = d = None
    m = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", t)
    if m:
        y, mo, d = int(m[1]), int(m[2]), int(m[3])
    else:
        m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", t)
        if m:
            mo, d, y = int(m[1]), int(m[2]), int(m[3])
        else:
            m = re.search(r"([a-z]+)\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})", t)
            if m and any(m[1].startswith(x[:3]) for x in MONTHS):
                mo = next(i for i, x in enumerate(MONTHS, 1) if m[1].startswith(x[:3]))
                d, y = int(m[2]), int(m[3])
            else:
                m = re.search(r"(\d{4})", t)
                if m:
                    y = int(m[1])
                mm = next((i for i, x in enumerate(MONTHS, 1) if x in t or re.search(rf"\b{x[:3]}\b", t)), None)
                mo = mm
    pats = []
    if mo and d:
        name = MONTHS[mo - 1]
        short = name[:3]
        pats += [rf"\b{name}\s+{d}(?:st|nd|rd|th)?\b", rf"\b{short}\.?\s+{d}(?:st|nd|rd|th)?\b",
                 rf"\b{d}\s+{name}\b", rf"\b{d}\s+{short}\b", rf"\b{mo}/{d}(?:/(?:{y}|{str(y)[2:]}))?\b",
                 rf"\b{y}-{mo:02d}-{d:02d}\b"]
    month_pats = [rf"\b{MONTHS[mo - 1]}\b", rf"\b{MONTHS[mo - 1][:3]}\b"] if mo else []
    return {"year": str(y) if y else "", "day": [re.compile(p) for p in pats],
            "month": [re.compile(p) for p in month_pats]}


def place_words(location: str, name: str) -> list[str]:
    from .research import US_STATES
    states = {w for v in US_STATES.values() for w in v.split()} | {k.lower() for k in US_STATES}
    generic = {"county", "city", "parish", "town", "state", "usa", "united", "states", "area", "region", "of"}
    ws = [w for w in _words(location) if len(w) > 2 and w not in states and w not in generic]
    return list(dict.fromkeys(ws))


def learned_terms(confirmed_texts: list[str], background_texts: list[str], k: int = 15) -> list[str]:
    """Words much more frequent in this case's confirmed sources than in its other sources (e.g. Ferndale, Humboldt)."""
    if not confirmed_texts:
        return []
    pos = Counter(w for t in confirmed_texts for w in set(_words(t)) if len(w) > 3 and w not in STOP and not w.isdigit())
    neg = Counter(w for t in background_texts for w in set(_words(t)) if len(w) > 3)
    n_p, n_n = len(confirmed_texts), max(1, len(background_texts))
    scored = [(w, (c / n_p) - (neg[w] / n_n)) for w, c in pos.items() if c >= max(2, 0.4 * n_p)]
    return [w for w, s in sorted(scored, key=lambda x: -x[1]) if s > 0.25][:k]


def features(text: str, title: str, url: str, case: dict, learned: list[str] | None = None) -> dict:
    low = (text or "").lower()
    paras = [p for p in re.split(r"\n+", low) if p.strip()] or [low]
    dp = date_patterns(case.get("date_text") or "")
    places = place_words(case.get("location") or "", case.get("name") or "")
    years = set(re.findall(r"\b(19[5-9]\d|20[0-4]\d)\b", low))
    f = {}
    day = any(p.search(low) for p in dp["day"])
    month = bool(dp["year"]) and dp["year"] in years and any(p.search(low) for p in dp["month"])
    f["date"] = 1.0 if day and (not dp["year"] or dp["year"] in years or not years) else 0.6 if month else \
        0.3 if dp["year"] and dp["year"] in years else 0.0
    f["only_other_years"] = 1.0 if dp["year"] and years and dp["year"] not in years else 0.0
    best = 0.0
    for p in paras:
        pw = set(_words(p))
        has_place = any(w in pw for w in places) if places else False
        has_haz = bool(pw & HAZARD)
        has_date = any(r.search(p) for r in dp["day"])
        if has_place and has_haz:
            best = max(best, 1.0 if has_date else 0.7)
        elif has_haz and has_date:
            best = max(best, 0.6)
    f["together"] = best
    tw = set(_words(title))
    name_w = [w for w in _words(case.get("name") or "") if len(w) > 3 and w not in HAZARD and w not in STOP]
    f["title"] = 1.0 if (tw & set(places)) and (tw & HAZARD) else 0.5 if (tw & set(places)) or (tw & set(name_w)) \
        or (tw & HAZARD) else 0.0
    dw = [w for w in dict.fromkeys(_words(case.get("details") or "")) if len(w) > 3 and w not in STOP]
    allw = set(_words(low))
    f["described"] = (sum(1 for w in dw if w in allw) / len(dw)) if dw else 0.0
    f["learned"] = (sum(1 for w in (learned or []) if w in allw) / len(learned)) if learned else 0.0
    f["_learned_used"] = bool(learned)
    from .research import routine_business, case_terms
    f["routine"] = 1.0 if routine_business(title or "", url or "", case_terms({"name": case.get("name") or "",
                                                                                "location": case.get("location") or "",
                                                                                "date_text": case.get("date_text") or ""})) \
        else 0.0
    f["many_years"] = 1.0 if len(years) >= 6 else 0.0
    return f


def score(f: dict, weights: dict | None = None) -> float:
    w = weights or (WEIGHTS if f.get("_learned_used") else WEIGHTS_COLD)
    z = w["bias"] + sum(w[k] * v for k, v in f.items() if k in w)
    return round(1 / (1 + math.exp(-z)), 3)


def explain(f: dict) -> str:
    bits = []
    bits.append({1.0: "event date mentioned", 0.6: "event month mentioned", 0.3: "event year only"}.get(f["date"],
                                                                                                  "event date not found"))
    if f["only_other_years"]:
        bits.append("only other years")
    bits.append({1.0: "place + alert words + date in one paragraph", 0.7: "place + alert words in one paragraph",
                 0.6: "alert words + date in one paragraph"}.get(f["together"], "place and alert words never together"))
    if f["described"]:
        bits.append(f"what-happened words {f['described']:.0%}")
    if f["learned"]:
        bits.append(f"confirmed-source words {f['learned']:.0%}")
    if f["routine"]:
        bits.append("routine government business")
    if f["many_years"]:
        bits.append("spans many years (list/archive)")
    return ("v2+learned: " if f.get("_learned_used") else "v2: ") + "; ".join(bits)


def status_for(s: float) -> str:
    return "relevant" if s >= RELEVANT_AT else ("uncertain" if s >= UNCERTAIN_AT else "irrelevant")


def case_learned_terms(case_id: int, exclude_sid: int | None = None) -> list[str]:
    """Learned words from this case's sources the incident check labelled (never the source being scored)."""
    from . import db
    rows = db.q("SELECT id, incident_label FROM sources WHERE case_id=? AND fetch_status='ok' AND duplicate_of IS NULL "
                "AND incident_label IN ('this_incident','kept_by_reviewer','background','different_incident','unrelated')",
                (case_id,))
    pos = [r["id"] for r in rows if r["incident_label"] in ("this_incident", "kept_by_reviewer") and r["id"] != exclude_sid]
    if len(pos) < MIN_CONFIRMED:
        return []
    neg = [r["id"] for r in rows if r["incident_label"] not in ("this_incident", "kept_by_reviewer") and r["id"] != exclude_sid]
    return learned_terms([source_text(i) for i in pos], [source_text(i) for i in neg])


def source_text(sid: int, limit: int = 2800) -> str:
    """Opening text of a source (passages in order), the same window the weights were fitted on."""
    from . import db
    out, n = [], 0
    for r in db.q("SELECT text FROM passages WHERE source_id=? ORDER BY seq", (sid,)):
        out.append(r["text"])
        n += len(r["text"])
        if n >= limit:
            break
    return "\n".join(out)[:limit]


def assess(text: str, title: str, url: str, case: dict, learned: list[str] | None = None) -> tuple[float, str, dict]:
    f = features(text[:2800], title, url, case, learned)
    s = score(f)
    return s, explain(f), f
