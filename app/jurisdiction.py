"""Passage-level jurisdiction check (D-100, prototype). Free: word rules only, no model request.

Problem (owner's audit of case #78, Dec 2026): the incident check labels whole SOURCES. A source about the right
incident can still supply passages about another jurisdiction's own actions. #78 (San Mateo County) cited the City of
Berkeley's after-action report 16 times; the owner judged 5 valid, 3 partly valid and 8 not valid, because those 8
described Berkeley's own reviews, reforms, sirens and lessons. FAILURE_VERIFICATION_SOURCE = 1 and
POLICY_OR_ADMINISTRATIVE_ACTIONS = 1 rested only on such passages.

Rule (source-quality rule 2 of the project instructions): passages about another jurisdiction's own actions must not
support the case's own actions; shared regional facts (the hazard, NWS / tsunami-centre warnings, WEA) may be used.

How a passage is labelled (all in this file, deterministic, recorded in the retrieval diagnostics):
  1. The case's own places come from the form location ("San Mateo County, CA" -> "san mateo"). A case whose location
     names only a state or country has no place to compare with: the check does nothing for it.
  2. A source's HOME jurisdiction: only for documents a government writes about itself (types aar / government /
     regulatory / legislative / legal, or "after action" in the title). The jurisdiction named most in its title,
     web address and opening text ("City of Berkeley", "Berkeley Police", berkeleyca.gov). News has no home.
  3. Each passage:
       own          names the case's place                                   -> used as before
       shared       other home, regional facts only (NWS, magnitude, WEA...)  -> used as before
       mixed        other home, regional facts AND local actions              -> used, with a warning to the models
       other        other home, no case place, no regional fact               -> NOT used (mode "block")
       other_named  any source: names another jurisdiction's own actions and not the case's place -> NOT used
       neutral      nothing to say                                            -> used as before
     Separately `other_event`: the passage names years and none is the case's year, with event words, and does not
     name the case's place -> NOT used.
  4. Only the variables in JURISDICTION_FREE (country, state, hazard) may still use a blocked passage, with a warning.
     Mode "flag" blocks nothing and only warns; mode "off" does nothing.

Every list below is the assistant's first proposal (GUESS, not checked against the owner's 16 judgments yet: the
passage ids of that audit are needed). Edit freely; the version string goes into the evidence snapshot so a change
gives new evidence identity instead of silently reusing old results.
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

VERSION = "jurisdiction-v1"
MODES = ("block", "flag", "off")

OFFICIAL_TYPES = ("aar", "government", "regulatory", "legislative", "legal")
OPENING_CHARS = 3000

# Variables where a blocked passage may still be used (with a warning). Kept small on purpose: the owner's goal
# (2026-12-10, "不论输入什么案例,都能保证sources是相关的(尽管数量少)") is that only relevant text reaches the models,
# even if little is left. GUESS.
JURISDICTION_FREE = {"COUNTRY", "STATE_OR_TERRITORY", "TRIGGER_OR_HAZARD_CONTEXT"}
BLOCKED_SCOPES = ("other", "other_named")

# Facts shared by every jurisdiction of a regional event. GUESS (word list).
REGIONAL = [
    r"national weather service", r"\bnws\b", r"tsunami warning cent(?:er|re)", r"\bntwc\b", r"\bptwc\b", r"\bnoaa\b",
    r"\busgs\b", r"geological survey", r"magnitude", r"epicent(?:er|re)", r"earthquake (?:struck|occurred|hit)",
    r"off the coast", r"wireless emergency alert", r"\bwea\b", r"\bipaws\b", r"\bfema\b", r"\bcal ?oes\b",
    r"governor'?s office of emergency", r"state of california", r"warning was (?:issued|cancel+ed|lifted|downgraded)",
    r"(?:issued|cancel+ed|lifted|downgraded) (?:a|the) tsunami (?:warning|advisory)", r"tsunami (?:advisory|watch)",
    r"wave (?:height|heights|arrival)", r"\bwaves? (?:arrived|reached)",
]
# A jurisdiction's own actions: reviews, reforms, sirens, lessons, staff... GUESS (word list).
LOCAL_ACTION = [
    r"\bthe city\b", r"\bcity'?s\b", r"\bcity (?:staff|council|manager|officials?|departments?)\b", r"\bour\b", r"\bwe\b",
    r"\bcouncil\b", r"\bmayor\b", r"\bpolice\b", r"\bfire (?:department|chief|station)s?\b", r"\beoc\b",
    r"emergency operations cent(?:er|re)", r"\bsirens?\b", r"door[- ]to[- ]door", r"\bafter[- ]action\b", r"\blessons?\b",
    r"\brecommend", r"\bimprovement", r"\bcorrective\b", r"\breview(?:ed|s)?\b", r"\breforms?\b", r"\btraining\b",
    r"\bstaff\b", r"\bdepartments?\b", r"\bdrills?\b", r"\bprocedures?\b", r"\bevacuation (?:zone|map|route)s?\b",
]
EVENT_WORDS = r"\b(?:tsunami|earthquake|flood|fire|hurricane|storm|alert|warning|evacuat\w*|disaster)\b"

_NAME = r"[A-Z][A-Za-z'.\-]+(?:\s+(?:de|del|la|los|las|of)?\s*[A-Z][A-Za-z'.\-]+){0,3}"
JURIS_PATTERNS = [
    re.compile(rf"\b(?:City|Town|County|Village|Borough|Parish) of ({_NAME})"),
    re.compile(rf"\b({_NAME}) (?:County|Parish|Borough)\b"),
    # "Fire" only as a fire service: "Palisades Fire" / "Hawk Fire" name a wildfire, not a jurisdiction (workbook check)
    re.compile(rf"\b({_NAME})(?:'s)? (?:Police|Fire (?:Department|Chief|Rescue|Protection District|Authority)|"
               rf"Office of Emergency|Emergency Services|Emergency Management|City Council|City Manager|Mayor|Sheriff)"),
]
# Capitalised words that start a phrase but are not places
NOT_PLACE = {"the", "a", "an", "this", "that", "our", "state", "national", "federal", "local", "regional", "each", "every",
             "city", "county", "town", "village", "emergency", "office", "department", "and", "in", "on", "for",
             "after", "before", "during", "when", "while", "if", "both", "all", "other", "many", "some", "as", "by"}
LOCATION_DROP = {"county", "parish", "borough", "city", "town", "of", "the", "census", "area", "municipality"}


def _norm(s: str) -> str:
    """Lower case, letters in any script kept (Pāhoa), apostrophes dropped (Hawai'i -> hawaii), other marks -> space."""
    s = re.sub(r"['\u2018\u2019\u02bb\u02bc`]", "", (s or "").lower())
    return re.sub(r"\s+", " ", re.sub(r"[^\w ]+|_", " ", s)).strip()


# Capitalised words that end a place name ("City of Berkeley After Action Report" -> "berkeley")
PLACE_END = {"after", "action", "report", "review", "plan", "police", "fire", "office", "department", "emergency",
             "council", "manager", "mayor", "sheriff", "tsunami", "earthquake", "flood", "warning", "alert", "alerts",
             "news", "press", "release", "public", "community", "residents", "officials", "staff", "and", "to", "on",
             "in", "for", "at", "is", "was", "will", "has", "had"}


def _clean_place(raw: str) -> str:
    words = _norm(raw).split()
    while words and words[0] in NOT_PLACE:
        words = words[1:]
    for i, w in enumerate(words):
        if w in PLACE_END:
            words = words[:i]
            break
    while words and words[-1] in LOCATION_DROP | {"s"}:
        words = words[:-1]
    return " ".join(w for w in words if w not in ("of",)) if words else ""


def case_places(case: dict) -> list[str]:
    """The case's own places from the form location, e.g. 'San Mateo County, CA' -> ['san mateo']. States, countries
    and words like 'county' are dropped. [] when only a state or country is given (the check then does nothing)."""
    from .coding import form_location
    loc = form_location(case)
    out = []
    for part in re.split(r"[;/&]| and ", f"{loc.get('COUNTY_OR_PARISH') or ''};{loc.get('CITY_OR_TOWN') or ''}"):
        if re.search(r"\b(?:multi|multiple|statewide|nationwide|various|several)\b", part, re.I):
            continue  # "Multi-County", "Multi-City", "Statewide": no specific place (workbook check)
        p = _clean_place(part)
        if p and len(p) > 2:
            out.append(p)
    return list(dict.fromkeys(out))


def case_has_county(case: dict) -> bool:
    """The location names one specific county (not "Multi-County")."""
    from .coding import form_location
    c = form_location(case).get("COUNTY_OR_PARISH") or ""
    return bool(c) and not re.search(r"\b(?:multi|multiple|statewide|several)\b", c, re.I)


def case_states(case: dict) -> set[str]:
    """U.S. state names in the location ('CA' or 'California' -> 'california')."""
    from .research import US_STATES
    loc = case.get("location") or ""
    out = {US_STATES[c].lower() for c in re.findall(r"\b([A-Z]{2})\b", loc) if c in US_STATES}
    low = f" {_norm(loc)} "
    out |= {v for v in US_STATES.values() if f" {v} " in low}
    return out


def mentions(text: str, counties: bool = True) -> list[str]:
    """Jurisdictions named as actors or places of government in the text (normalised, e.g. 'berkeley').
    counties=False leaves out names found only as a county ('X County', 'County of X')."""
    out = []
    for pat in JURIS_PATTERNS:
        for m in pat.finditer(text or ""):
            if not counties and re.search(r"\b(?:County|Parish|Borough)\b", m.group(0)):
                continue
            p = _clean_place(m.group(1))
            if p and len(p) > 2 and not re.fullmatch(r"[\d ]+", p):
                out.append(p)
    return out


def inside_case_place(home: str, text: str, own: list[str]) -> bool:
    """The document places its jurisdiction inside the case's ('Half Moon Bay, San Mateo County', 'Pacifica in San
    Mateo County'): then it is part of the case, not another jurisdiction."""
    low = _norm(text)
    return any(re.search(rf"\b{re.escape(home)}\b(?: \w+){{0,4}} (?:in |of )?(?:the )?{re.escape(o)}\b", low) for o in own)


def is_case_place(place: str, own: list[str]) -> bool:
    return any(place == o or f" {o} " in f" {place} " or f" {place} " in f" {o} " for o in own)


def names_case_place(text: str, own: list[str]) -> bool:
    low = f" {_norm(text)} "
    return any(f" {o} " in low for o in own)


def _count(pats: list[str], low: str) -> int:
    return sum(1 for p in pats if re.search(p, low))


def source_home(source: dict, opening: str, own: list[str], case_has_county: bool = True,
                states: set | None = None) -> str | None:
    """Jurisdiction a government document is written by / about, when it is not the case's own; None otherwise.
    When the case is located by a city only, a county is never 'another jurisdiction' (the city may lie in it), and a
    document that places its jurisdiction inside the case's place is not either."""
    title = source.get("title") or ""
    official = (source.get("source_type") in OFFICIAL_TYPES) or re.search(r"after[- ]action", title, re.I)
    if not official:
        return None
    score: dict[str, float] = {}
    for p in mentions(title, counties=case_has_county):
        score[p] = score.get(p, 0) + 3
    for p in mentions(opening[:OPENING_CHARS], counties=case_has_county):
        score[p] = score.get(p, 0) + 1
    host = (urlparse(source.get("final_url") or source.get("url") or "").hostname or "").replace("www.", "")
    host_flat = host.replace("-", "").replace(".", "")
    for p in list(score):
        if p.replace(" ", "") in host_flat:
            score[p] += 3
    if not score:
        return None
    own_score = sum(v for p, v in score.items() if is_case_place(p, own))
    # the case's own state is the level above, not another jurisdiction ("Hawaii Emergency Management Agency" for a
    # Honolulu case; "North Carolina Emergency Management" for Yancey County) - workbook check
    higher = set(states or ())
    best, v = max(((p, v) for p, v in score.items() if not is_case_place(p, own) and p not in higher),
                  key=lambda x: x[1], default=(None, 0))
    if best and v >= 3 and v > own_score and not inside_case_place(best, f"{title}\n{opening}", own):
        return best
    return None


def years(text: str) -> set[str]:
    return set(re.findall(r"\b(19[5-9]\d|20[0-4]\d)\b", text or ""))


# a year used as the time of an event ("in 2005", "the 2005 tsunami"), not any number that looks like a year
# ("changed the event year from 1925 to 2025" describes this incident's software error - workbook check)
EVENT_YEAR = re.compile(r"\b(?:in|during|since|after|before|of|the)\s+(?:(?:early|late|mid|january|february|march|april|"
                        r"may|june|july|august|september|october|november|december)[- ]?)?(19[5-9]\d|20[0-4]\d)\b|"
                        r"\b(19[5-9]\d|20[0-4]\d)\s+(?:tsunami|earthquake|quake|fire|wildfire|flood|hurricane|storm|"
                        r"tornado|alert|warning|event|incident|evacuation)", re.I)


def event_years(text: str) -> set[str]:
    return {a or b for a, b in EVENT_YEAR.findall(text or "")}


def passage_scope(text: str, home: str | None, own: list[str], case_years: set[str],
                  states: set | None = None, has_county: bool = True) -> dict:
    """{'scope': own|shared|mixed|other|other_named|neutral, 'other_event': bool, 'why': str, 'home': str|None}."""
    low = (text or "").lower()
    rec = {"scope": "neutral", "other_event": False, "why": "", "home": home}
    ys = event_years(text)
    if case_years and ys and not (years(text) & case_years) and re.search(EVENT_WORDS, low):
        rec["other_event"] = True
    if names_case_place(text, own):
        rec.update(scope="own", why="names the case's place")
        return rec
    r, l = _count(REGIONAL, low), _count(LOCAL_ACTION, low)
    if home:
        # naming a jurisdiction other than the case's is a local actor too ("Cass County ... and the NWS began
        # investigating" is mixed, not shared - workbook check)
        l += sum(1 for p in mentions(text, counties=has_county) if not is_case_place(p, own) and p not in (states or ()))
        if r and not l:
            rec.update(scope="shared", why=f"{home.title()} document; regional facts only")
        elif r and l:
            rec.update(scope="mixed", why=f"{home.title()} document; regional facts and {home.title()}'s own actions")
        else:
            rec.update(scope="other", why=f"{home.title()} document; about {home.title()}'s own actions, "
                                          f"not the case's place")
        return rec
    # a county is not "another jurisdiction" for a case located without one ("Multi-County, Henefer, UT": Summit County
    # is the case's own county - workbook check). Naming another jurisdiction is enough unless the passage gives only
    # regional facts (workbook check: catches 14 % of wrong-case sentences in news text instead of 4 %)
    others = [p for p in mentions(text, counties=has_county) if not is_case_place(p, own) and p not in (states or ())]
    if others and (l or not r):
        rec.update(scope="other_named", why=f"names {others[0].title()}'s own actions, not the case's place")
    return rec


def case_scopes(case: dict, passages: list[dict], smeta: dict) -> dict:
    """{passage_id: scope record} for a case; {} when the case has no specific place (state / country only)."""
    own = case_places(case)
    if not own:
        return {}
    has_county = case_has_county(case)
    states = case_states(case)
    case_years = years(" ".join(str(case.get(k) or "") for k in ("date_text", "date_start", "date_end", "name")))
    by_src: dict[int, list[dict]] = {}
    for p in passages:
        by_src.setdefault(p["source_id"], []).append(p)
    out = {}
    for sid, ps in by_src.items():
        ps = sorted(ps, key=lambda p: p.get("seq") or 0)
        opening, n = "", 0
        for p in ps:
            if n >= OPENING_CHARS:
                break
            opening += (p.get("text") or "") + "\n"
            n += len(p.get("text") or "")
        home = source_home(smeta.get(sid) or {"title": ps[0].get("title"), "url": ps[0].get("url"),
                                                "source_type": ps[0].get("source_type")}, opening, own, has_county, states)
        for p in ps:
            out[p["id"]] = passage_scope(p.get("text") or "", home, own, case_years, states, has_county)
    return out


def mode_of(settings: dict) -> str:
    m = str((settings or {}).get("passage_jurisdiction_check", "block")).lower()
    return m if m in MODES else "block"


def blocks(rec: dict | None, variable: str, mode: str) -> bool:
    """Mode "block": passages about another jurisdiction's own actions (other, other_named) or another event (other
    year) are not used, except for the few variables in JURISDICTION_FREE. A passage naming the case's place is never
    blocked as another event's (it may compare the two)."""
    if not rec or mode != "block" or variable in JURISDICTION_FREE:
        return False
    return rec["scope"] in BLOCKED_SCOPES or (rec.get("other_event") and rec["scope"] != "own")


def flag_text(rec: dict | None, place_label: str) -> list[str]:
    """Warnings shown with a passage (same text to both providers, D-036)."""
    if not rec:
        return []
    out = []
    home = (rec.get("home") or "").title()
    if rec["scope"] in ("other", "mixed"):
        out.append(f"ANOTHER JURISDICTION'S DOCUMENT ({home}): use only for facts shared across the region (the hazard, "
                   f"NWS / tsunami-centre / WEA warnings), not for {place_label}'s own actions, reviews, reforms, sirens "
                   f"or lessons")
    elif rec["scope"] == "other_named":
        out.append(f"PASSAGE ABOUT ANOTHER JURISDICTION'S ACTIONS: not evidence of {place_label}'s own actions")
    if rec.get("other_event"):
        out.append("PASSAGE MAY DESCRIBE ANOTHER EVENT (other year): not evidence about this incident")
    return out


def summary(scopes: dict) -> dict:
    out: dict[str, int] = {}
    for r in scopes.values():
        out[r["scope"]] = out.get(r["scope"], 0) + 1
        if r.get("other_event"):
            out["other_event"] = out.get("other_event", 0) + 1
    return out
