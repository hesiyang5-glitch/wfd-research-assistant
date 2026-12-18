"""Automated research pipeline for one incident.

Stages: identify → search → fetch → gaps → followup (repeat) → coding → review.
All state is in SQLite, search/fetch/model results are cached, so a restarted job resumes without paying twice.
Stopping because a limit was reached is reported as "research incomplete", never as evidence that something is absent.
"""
from __future__ import annotations

import json
import os
import re
import time
from collections import Counter
from urllib.parse import urlparse

from . import db
from .config import DEFAULT_SETTINGS, load_pricing
from .ingest import (FILES, FetchError, classify_source, containment, content_hash, extract_file, extract_html,
                     extract_text_plain, fetch_url, make_passages, shingles, url_key)
from .search.expansion import detect_country, discover_keywords, discovery_queries, localized_templates
from .search.providers import SearchError, get_provider

STAGES = ["identify", "search", "fetch", "gaps", "followup", "coding", "review"]
NAME_STOP = {"the", "of", "and", "in", "at", "on", "a", "an", "to", "for", "alert", "alerts", "warning", "warnings",
             "emergency", "failure", "incident", "event", "county", "city", "state"}
MONTHS = "january february march april may june july august september october november december".split()


class Budget(Exception):
    pass


class Cancelled(Exception):
    pass


# ----------------------------------------------------------------------------- identity helpers
WORD = re.compile(r"[^\W_]+")  # letters/digits in any script (ä, é, 日本 ...), not only a-z


def sig_tokens(s: str) -> list[str]:
    return [t for t in WORD.findall((s or "").lower()) if t not in NAME_STOP and len(t) > 1]


def years_in(s: str) -> list[str]:
    return re.findall(r"\b(19[5-9]\d|20[0-4]\d)\b", s or "")


US_STATES = {
    "AL": "alabama", "AK": "alaska", "AZ": "arizona", "AR": "arkansas", "CA": "california", "CO": "colorado",
    "CT": "connecticut", "DE": "delaware", "FL": "florida", "GA": "georgia", "HI": "hawaii", "ID": "idaho",
    "IL": "illinois", "IN": "indiana", "IA": "iowa", "KS": "kansas", "KY": "kentucky", "LA": "louisiana", "ME": "maine",
    "MD": "maryland", "MA": "massachusetts", "MI": "michigan", "MN": "minnesota", "MS": "mississippi", "MO": "missouri",
    "MT": "montana", "NE": "nebraska", "NV": "nevada", "NH": "new hampshire", "NJ": "new jersey", "NM": "new mexico",
    "NY": "new york", "NC": "north carolina", "ND": "north dakota", "OH": "ohio", "OK": "oklahoma", "OR": "oregon",
    "PA": "pennsylvania", "RI": "rhode island", "SC": "south carolina", "SD": "south dakota", "TN": "tennessee",
    "TX": "texas", "UT": "utah", "VT": "vermont", "VA": "virginia", "WA": "washington", "WV": "west virginia",
    "WI": "wisconsin", "WY": "wyoming", "DC": "district of columbia", "PR": "puerto rico"}


def _place_names() -> list[str]:
    """U.S. state names and (ASCII) country names, longest first so 'west virginia' wins over 'virginia' (D-064)."""
    from .search.expansion import COUNTRIES
    names = set(US_STATES.values()) | {n for c in COUNTRIES.values() for n in c["names"] if n.isascii() and len(n) > 2}
    return sorted(names, key=lambda n: -len(n))


def split_name_places(name: str) -> tuple[list[str], list[str]]:
    """(name words, place words) of an incident name (D-064). Years are dropped: the date column already gives the
    target year, and a year as a NAME word made any document from that year half-match the name. U.S. state and
    country names are place words, not name words: 'Texas' in '2021 Texas Amber Alert (Chucky)' made every Texas
    document half-match. The state is only moved when at least two other name words remain ("Texas Blue Alert"
    keeps "texas", otherwise the single word "blue" would be the whole name)."""
    is_year = re.compile(r"(1[89]|20)\d\d")
    all_words = [t for t in sig_tokens(name) if not is_year.fullmatch(t)] or sig_tokens(name)
    low = (name or "").lower()
    places = []
    for pn in _place_names():
        if re.search(rf"\b{re.escape(pn)}\b", low):
            places += pn.split()
            low = re.sub(rf"\b{re.escape(pn)}\b", " ", low)
    words = [t for t in sig_tokens(low) if not is_year.fullmatch(t)]
    if len(words) < 2:
        return all_words, []
    return words, places


def current_rss_mb() -> float | None:
    """Resident memory of the server process now, in MB (Linux /proc; None elsewhere). Sampled at each saved step, so
    a short spike between two samples can be missed (D-069)."""
    try:
        with open("/proc/self/statm") as f:
            pages = int(f.read().split()[1])
        return round(pages * os.sysconf("SC_PAGE_SIZE") / 1024 / 1024, 1)
    except Exception:
        return None


def timing_summary(state: dict) -> dict:
    """D-069: readable timing of one job: working seconds per stage, per coding provider, total, sampled memory."""
    t = {k: v for k, v in (state.get("timings") or {}).items() if v}
    return {"stages": t, "coding_by_provider": state.get("coding_seconds") or {},
            "working_seconds": state.get("active_seconds"), "memory_mb": state.get("memory_mb") or {},
            "memory_peak_mb": max((state.get("memory_mb") or {}).values(), default=None)}


def case_terms(case: dict) -> dict:
    name_t, name_places = split_name_places(case["name"])
    alias_t = [sig_tokens(a) for a in (case.get("aliases") or "").split(";") if a.strip()]
    loc_t = [t for t in sig_tokens(case["location"]) if len(t) > 2]
    state_words = {w for v in US_STATES.values() for w in v.split()}
    # D-070: the location names only a state (e.g. "CA", "Texas"), no county or city
    loc_specific = [t for t in loc_t if t not in state_words]
    # D-064: a 2-letter U.S. state code in the location ("TX") also counts as the state's name for matching
    for code in re.findall(r"\b([A-Z]{2})\b", case.get("location") or ""):
        for w in US_STATES.get(code, "").split():
            if w not in loc_t:
                loc_t.append(w)
    for w in name_places:
        if w not in loc_t:
            loc_t.append(w)
    yrs = sorted(set(years_in(" ".join([case.get("date_text") or "", case.get("date_start") or "", case.get("date_end") or ""]))))
    months = [m for m in MONTHS if m in (case.get("date_text") or "").lower()]
    # automatic aliases found by keyword discovery (D-043), e.g. "Ahrtal" for "Ahr valley"; each is one alias
    try:
        auto = json.loads(case.get("identity_json") or "{}").get("auto_aliases") or []
    except (ValueError, AttributeError):
        auto = []
    alias_t += [sig_tokens(a) for a in auto if sig_tokens(a)]
    # the country's own names count as the country (Germany = Deutschland)
    country = detect_country(case.get("location") or "")
    loc_alt = {}
    if country:
        native = [n for n in country["names"] if n not in loc_t]
        for t in loc_t:
            if t in country["names"]:
                loc_alt[t] = native
    # compound-word matching only for non-U.S. locations (U.S. name/place words changed by D-064: years and state
    # names are not name words; state codes count as the state's name)
    return {"name": name_t, "aliases": alias_t, "loc": loc_t, "loc_alt": loc_alt, "years": yrs, "months": months,
            "compound": bool(country), "distinctive": distinctive_words(name_t, loc_t), "state_only": not loc_specific}


def distinctive_words(name_t: list[str], loc_t: list[str] | None = None) -> list[str]:
    """D-070: the name words that identify THIS incident (not generic hazard / alert / direction words such as
    'northern', 'false', 'earthquake', 'alert', and not the place when the name contains it, e.g. 'Anderson' in
    'Anderson, CA Errant Earthquake Notification'); all name words when none is distinctive."""
    from .search.expansion import GENERIC_NAME_WORDS
    loc = set(loc_t or []) | {w for v in US_STATES.values() for w in v.split()}
    words = [t for t in name_t if len(t) > 2 and not re.fullmatch(r"\d+", t)]  # not 'ca', 'tx', years
    non_place = [t for t in words if t not in loc]
    d = [t for t in non_place if t not in GENERIC_NAME_WORDS]
    # when every non-place word is generic ("Errant Earthquake Notification"), those words together identify the event
    return d or non_place or words or list(name_t)


def _hit(t: str, toks: set, low: str = "", compound: bool = True) -> bool:
    """Word match that also accepts compound words that start with the word (Ahr → Ahrtal, Ahrweiler) and, for
    scripts without spaces (日本語, 中文), the word inside the text."""
    if t in toks:
        return True
    if not compound:
        return False
    if not t.isascii():
        return t in low
    return len(t) >= 3 and any(x.startswith(t) and len(x) <= len(t) + 10 for x in toks)


def identity_score(text: str, terms: dict, published: str = "") -> tuple[float, str]:
    low = (text or "").lower()
    toks = set(WORD.findall(low))
    cp = terms.get("compound", False)
    name_hit = (sum(1 for t in terms["name"] if _hit(t, toks, low, cp)) / len(terms["name"])) if terms["name"] else 0
    for a in terms["aliases"]:
        if a:
            name_hit = max(name_hit, sum(1 for t in a if _hit(t, toks, low, cp)) / len(a))
    alt = terms.get("loc_alt", {})
    loc_hit = (sum(1 for t in terms["loc"] if _hit(t, toks, low, cp) or any(_hit(n, toks, low, cp) for n in alt.get(t, [])))
               / len(terms["loc"])) if terms["loc"] else 0.5
    yrs = years_in(low + " " + (published or ""))
    yr_score, why_year = 0.5, "no year stated"
    if terms["years"]:
        if any(y in terms["years"] for y in yrs):
            yr_score, why_year = 1.0, "target year mentioned"
        elif yrs:
            later = [y for y in yrs if int(y) > int(max(terms["years"]))]
            earlier = [y for y in yrs if int(y) < int(min(terms["years"]))]
            if earlier and not later:
                yr_score, why_year = 0.0, f"only earlier years mentioned ({', '.join(sorted(set(earlier))[:3])})"
            else:
                yr_score, why_year = 0.35, f"other years mentioned ({', '.join(sorted(set(yrs))[:3])})"
    why_extra = ""
    if terms.get("state_only") and terms["loc"]:
        # D-070: a state alone is weak evidence (every article in that state matches): a match counts 0.75, a miss 0.25
        loc_hit = 0.25 + 0.5 * loc_hit
        why_extra += ", state-only location"
    score = round(0.5 * name_hit + 0.3 * loc_hit + 0.2 * yr_score, 3)
    # D-070: "relevant" (>= 0.6) needs at least half of the distinctive name words, or an alias (incl. a found local
    # name) matched at least half; otherwise the source is at most "uncertain"
    dist = terms.get("distinctive") or terms["name"]
    d_hit = (sum(1 for t in dist if _hit(t, toks, low, cp)) / len(dist)) if dist else 0
    from .search.expansion import _adds_identity
    a_hit = max([sum(1 for t in a if _hit(t, toks, low, cp)) / len(a) for a in terms["aliases"]
                 if a and _adds_identity(" ".join(a), terms)] or [0])
    if max(d_hit, a_hit) < 0.5 and score > 0.55:
        score = 0.55
        why_extra += f", distinctive name words {d_hit:.0%} (< 50%): at most uncertain"
    return score, f"name {name_hit:.0%}, location {loc_hit:.0%}, {why_year}{why_extra}"


def core_query(case: dict, with_year: bool = True) -> str:
    t = case_terms(case)
    yr = f" {t['years'][0]}" if with_year and t["years"] else ""
    # Short names ("Marshall Fire") are searched as an exact phrase; long descriptive names ("Ahr valley disaster
    # flood") are not, because few sources use exactly that wording (D-043).
    name = f"\"{case['name']}\"" if len(WORD.findall(case["name"])) <= 3 else case["name"]
    return f"{name} {case['location']}{yr}".strip()


INITIAL_TEMPLATES = [
    ("after-action report", "{core} after-action report"),
    ("after-action report (PDF)", "{core} after action review report filetype:pdf"),
    ("government documents", "{core} emergency alert site:.gov"),
    ("investigation / findings", "{core} investigation findings warning"),
    ("original alert / WEA / EAS", "{core} emergency alert wireless emergency alert"),
    ("corrections / cancellations", "{core} alert corrected OR cancelled OR retracted OR \"all clear\""),
    ("reforms / legislation", "{core} legislation OR reform OR \"new policy\" warning system"),
    ("hearings / meetings", "{core} hearing OR testimony OR commission meeting alerts"),
    ("academic / technical", "{core} warning study OR analysis OR report"),
    ("media coverage", "{core} warning failure residents"),
]


# D-097: U.S.-only templates (".gov" domain, Wireless Emergency Alerts / EAS) are skipped for a recognised non-U.S.
# location; the local-language and official-domain queries of expand_search (D-043) take their place. Measured on
# case #79 (Ahr valley, Germany): these two returned only U.S./English academic hits.
US_ONLY_TEMPLATES = {"government documents", "original alert / WEA / EAS"}


def initial_templates(case: dict) -> list[tuple[str, str]]:
    if detect_country(case.get("location") or ""):
        return [t for t in INITIAL_TEMPLATES if t[0] not in US_ONLY_TEMPLATES]
    return list(INITIAL_TEMPLATES)


# ----------------------------------------------------------------------------- context
class Ctx:
    def __init__(self, job: dict):
        self.job = job
        self.id = job["id"]
        self.case = db.q1("SELECT * FROM cases WHERE id=?", (job["case_id"],))
        self.settings = {**DEFAULT_SETTINGS, **json.loads(self.case.get("settings_json") or "{}")}
        self.params = json.loads(job.get("params_json") or "{}")
        self.state = json.loads(job.get("state_json") or "{}")
        self.state.setdefault("done", [])
        self.state.setdefault("round", 0)
        self.state.setdefault("limits_hit", [])
        self.state.setdefault("started", time.time())
        # D-064 F6: the time limit counts WORKING time only. Time spent paused (waiting for the researcher to choose the
        # incident, approve a cost, or click Resume after a restart) used to count, so a case that waited 30 minutes
        # for a year choice hit the 20-minute limit right after the choice, before reading any source.
        self._run_start = time.time()
        self._prior_active = float(self.state.get("active_seconds", 0.0))
        # D-069: working seconds per stage (paused time excluded) and sampled memory, for measuring where time goes
        self._t_mark = time.time()
        self.provider = get_provider(self.settings.get("search_provider", "auto"))
        self.terms = case_terms(self.case)
        pr = load_pricing().get("search", {})
        self.search_unit = (pr.get(self.provider.name, {}) if self.provider else {}).get("usd_per_1000_queries")

    def _tick(self):
        """Add the working time since the last mark to the current stage (D-069) and sample the server's memory."""
        now = time.time()
        stg = self.state.get("stage") or "start"
        t = self.state.setdefault("timings", {})
        t[stg] = round(float(t.get(stg, 0.0)) + (now - self._t_mark), 1)
        self._t_mark = now
        rss = current_rss_mb()
        if rss is not None:
            mem = self.state.setdefault("memory_mb", {})
            mem[stg] = max(float(mem.get(stg, 0.0)), rss)

    def save(self, **kw):
        self._tick()
        self.state["active_seconds"] = round(self._prior_active + (time.time() - self._run_start), 1)
        kw.setdefault("state_json", json.dumps(self.state))
        kw["updated_at"] = time.time()
        db.update("jobs", self.id, kw)

    def log(self, level: str, msg: str):
        db.insert("job_log", {"job_id": self.id, "at": time.time(), "stage": self.state.get("stage", ""), "level": level,
                              "message": msg})

    def stage(self, name: str, progress: float, msg: str = ""):
        self._tick()  # close the previous stage's time before switching (D-069)
        self.state["stage"] = name
        from .llm.embeddings import set_context  # D-054: embedding costs record the job and stage they belong to
        set_context(self.id, name)
        self.save(stage=name, progress=progress, message=msg)

    def check_cancel(self):
        r = db.q1("SELECT cancel_requested FROM jobs WHERE id=?", (self.id,))
        if r and r["cancel_requested"]:
            raise Cancelled()

    def elapsed_min(self) -> float:
        """Working minutes of this job across its runs (paused time excluded, D-064 F6)."""
        return (self._prior_active + (time.time() - self._run_start)) / 60

    def spent(self) -> float:
        """Spend for the whole case, across every run (the budget is per case, not per run)."""
        from .coding import case_spent
        return case_spent(self.case["id"])

    def budget(self) -> float:
        return float(self.settings["budget_usd"])

    def next_query_cost(self) -> float:
        return (self.search_unit / 1000.0) if self.search_unit is not None else 0.0

    def queries_run(self) -> int:
        r = db.q1("SELECT COUNT(*) n FROM search_queries WHERE job_id=? AND status IN ('ok','error')", (self.id,))
        return r["n"]

    def limit(self, what: str):
        if what not in self.state["limits_hit"]:
            self.state["limits_hit"].append(what)
            self.log("warn", f"limit reached: {what} — research incomplete for remaining steps")
        raise Budget(what)

    def check_limits(self, kind: str):
        s = self.settings
        if self.elapsed_min() > float(s["time_limit_minutes"]):
            self.limit(f"time limit ({s['time_limit_minutes']} min)")
        if kind == "query" and self.queries_run() >= int(s["max_queries"]):
            self.limit(f"query limit ({s['max_queries']})")
        extra = self.next_query_cost() if kind == "query" else 0.0
        if self.spent() + extra > self.budget() + 1e-9:
            self.limit(f"case cost budget (${self.budget():.2f})")


# ----------------------------------------------------------------------------- search
def run_query(ctx: Ctx, query: str, purpose: str, round_no: int, page: int = 1, target_vars: list[str] | None = None) -> list[dict]:
    ctx.check_cancel()
    ctx.check_limits("query")
    prov = ctx.provider
    if page > 1 and not prov.supports_paging:
        return []
    key = f"search:{prov.name}:{query}:{page}:{ctx.settings['results_per_query']}"
    cached = db.cache_get(key)
    qid = db.insert("search_queries", {"case_id": ctx.case["id"], "job_id": ctx.id, "round": round_no, "purpose": purpose,
                                       "query": query, "page": page, "provider": prov.name, "status": "running",
                                       "result_count": 0, "target_vars": json.dumps(target_vars or []), "created_at": time.time()})
    try:
        if cached is not None:
            results = cached
            ctx.log("info", f"search (cached, no charge): {query} [p{page}]")
        elif hasattr(prov, "search_with_usage"):
            # D-080 Claude web search: the real cost (search fee + tokens) comes back with the reply and is recorded
            # exactly; Claude may make the query more specific to the incident, and the query it sent is logged.
            results, u = prov.search_with_usage(query, page=page, count=int(ctx.settings["results_per_query"]),
                                                context=search_context(ctx))
            if u is not None:
                if u.get("cost_usd") is None:  # no token price configured: count the worst-case reserve instead
                    u["cost_usd"], u["estimated"] = ctx.next_query_cost(), 1
                db.cache_put(key, results)  # only complete, successful replies are cached
                _record_search_usage(ctx, prov, query, u)
                if (u.get("used_query") or query) != query:
                    ctx.log("info", f"Claude search refined the query: {query} -> {u['used_query']}")
        else:
            results = prov.search(query, page=page, count=int(ctx.settings["results_per_query"]))
            db.cache_put(key, results)
            cost = (ctx.search_unit / 1000.0) if ctx.search_unit is not None else None
            db.insert("usage", {"case_id": ctx.case["id"], "job_id": ctx.id, "kind": "search", "provider": prov.name,
                                "model": None, "input_tokens": None, "output_tokens": None, "units": 1, "cost_usd": cost,
                                "estimated": 1, "at": time.time(), "note": query[:120]})
        db.update("search_queries", qid, {"status": "ok", "result_count": len(results)})
    except SearchError as e:
        db.update("search_queries", qid, {"status": "error", "error": str(e)[:300]})
        if getattr(e, "cost_usd", None) is not None or getattr(e, "possibly_billed", False):
            # a failed Claude search still bills its tokens; one that may have been billed at an unknown cost is
            # counted at the worst-case reserve. Never retried.
            u = dict(getattr(e, "usage", {}) or {})
            if u.get("cost_usd") is None:
                u["cost_usd"] = e.cost_usd if e.cost_usd is not None else ctx.next_query_cost()
                u["estimated"] = 1
            _record_search_usage(ctx, prov, query, u, failed=True)
        ctx.log("error", f"search failed: {query}: {e}")
        return []
    out = []
    for r in results:
        if not r.get("url"):
            continue
        sc, why = identity_score(f"{r.get('title','')} {r.get('snippet','')} {r.get('url','')}", ctx.terms, r.get("published", ""))
        db.insert("search_results", {"query_id": qid, "case_id": ctx.case["id"], "url": r["url"], "title": r.get("title", ""),
                                     "snippet": r.get("snippet", ""), "rank": r.get("rank"), "published": r.get("published", ""),
                                     "identity_score": sc})
        out.append({**r, "identity_score": sc, "identity_why": why, "purpose": purpose})
    return out


def search_context(ctx: Ctx) -> str:
    """Incident description given to Claude web search so it can make a query more specific (D-080)."""
    c = ctx.case
    return (f"Incident under study: {c.get('name') or ''} | location: {c.get('location') or ''} | date: {c.get('date_text') or ''}"
            + (f" | details: {c['details']}" if c.get("details") else ""))


def _record_search_usage(ctx: Ctx, prov, query: str, u: dict, failed: bool = False, kind: str = "search",
                         note: str | None = None):
    db.insert("usage", {"case_id": ctx.case["id"], "job_id": ctx.id, "kind": kind, "provider": prov.name if prov else "claude",
                        "model": u.get("model"), "input_tokens": u.get("input_tokens"), "output_tokens": u.get("output_tokens"),
                        "units": 1, "cost_usd": u.get("cost_usd"), "estimated": int(bool(u.get("estimated"))),
                        "at": time.time(), "request_id": u.get("response_id"),
                        "note": (note or (("FAILED " if failed else "") + query
                                          + (f" -> {u['used_query']}" if u.get("used_query") and u["used_query"] != query else "")))[:240]})


def stage_identify(ctx: Ctx):
    ctx.stage("identify", 0.05, "Confirming incident identity")
    if ctx.params.get("identity_confirmed"):
        ctx.log("info", "identity confirmed by user")
        return
    if not ctx.provider:
        ctx.log("warn", "No search provider configured: automatic identity check and discovery are unavailable. "
                        "Add ANTHROPIC_API_KEY (Claude web search), BRAVE_API_KEY, TAVILY_API_KEY or SEARXNG_URL, "
                        "or supply sources manually.")
        return
    results = []
    for q in [core_query(ctx.case), f"{ctx.case['name']} {ctx.case['location']} emergency alert",
              f"\"{ctx.case['name']}\"" + (f" {ctx.terms['years'][0]}" if ctx.terms["years"] else "")]:
        try:
            results += run_query(ctx, q, "identity check", 0)
        except Budget:
            break
    strong = [r for r in results if r["identity_score"] >= 0.55]
    # Group strong name matches by the year they mention to detect same-name incidents in other years/places
    groups = Counter()
    examples: dict[str, list] = {}
    for r in results:
        name_part = identity_score(f"{r.get('title','')} {r.get('snippet','')}", {**ctx.terms, "loc": [], "years": []})[0]
        if name_part < 0.45:
            continue
        ys = sorted(set(years_in(f"{r.get('title','')} {r.get('snippet','')} {r.get('published','')}")))
        for y in ys[:2] or ["(no year)"]:
            groups[y] += 1
            examples.setdefault(y, []).append({"title": r.get("title"), "url": r.get("url")})
    cands = [{"year": y, "count": n, "examples": examples[y][:3]} for y, n in groups.most_common(6) if n >= 2]
    target = ctx.terms["years"]
    other = [c for c in cands if c["year"] not in target and c["year"] != "(no year)"]
    ambiguous = (not target and len([c for c in cands if c["year"] != "(no year)"]) >= 2) or \
                (target and other and other[0]["count"] > 1.5 * max([c["count"] for c in cands if c["year"] in target] or [0]))
    ident = {"checked_at": time.time(), "n_results": len(results), "n_strong": len(strong), "candidates": cands,
             "target_years": target}
    db.update("cases", ctx.case["id"], {"identity_json": json.dumps(ident)})
    if ambiguous:
        ctx.log("warn", "Several incidents with this name appear in results — waiting for you to choose.")
        ctx.state["awaiting"] = "identity"
        ctx.save(status="needs_input", message="Choose the intended incident (same name appears for different years/places).")
        raise Budget("awaiting identity choice")
    ctx.log("info", f"identity check: {len(strong)} strong matches of {len(results)} results")


def gather(ctx: Ctx, templates, round_no: int) -> list[dict]:
    found = []
    pages = int(ctx.settings.get("pages_per_query", 2))
    for purpose, tmpl, *tv in templates:
        q = tmpl.replace("{core}", core_query(ctx.case))
        for page in range(1, pages + 1):
            try:
                found += run_query(ctx, q, purpose, round_no, page, tv[0] if tv else None)
            except Budget:
                return found
    return found


def description_templates(case: dict) -> list[tuple]:
    """D-090 (item 3): the researcher's one-sentence description of what happened ('details' on the form) becomes one
    extra query (its first 14 meaningful words plus the year), so the search is not limited to a descriptive case name."""
    d = re.sub(r"\s+", " ", (case.get("details") or "")).strip()
    if not d:
        return []
    words = [w for w in re.findall(r"[\w'’.-]+", d) if len(w) > 2 or w.isdigit()][:14]
    years = years_in(" ".join([case.get("date_text") or "", case.get("date_start") or ""]))
    q = " ".join(words) + (f" {sorted(set(years))[0]}" if years and not any(y in d for y in years) else "")
    return [("what happened (researcher's description)", q)] if words else []


def stage_search(ctx: Ctx):
    ctx.stage("search", 0.15, "Searching for sources (multiple source types, beyond page 1)")
    if not ctx.provider:
        return []
    if ctx.search_unit is None and not ctx.provider.is_test:
        ctx.log("warn", f"No price is configured for search provider '{ctx.provider.name}', so search spending is not counted "
                        f"in the case budget; searches are limited by count only (max {ctx.settings['max_queries']} per run). "
                        f"Add the price under Settings → Pricing.")
    links = [l.strip() for l in re.split(r"[\s,;]+", ctx.case.get("known_links") or "") if l.strip().startswith("http")]
    for l in links:
        ctx.state.setdefault("seed_urls", []).append(l)
    found = gather(ctx, initial_templates(ctx.case) + description_templates(ctx.case), 0)
    found = expand_search(ctx, found)
    # Identity checks already paid for these leads. Recover them from this job's
    # log so a resume after identity confirmation also uses the current terms.
    identity_results = db.q("""SELECT r.url, r.title, r.snippet, r.published, q.purpose
                               FROM search_results r JOIN search_queries q ON q.id=r.query_id
                               WHERE q.job_id=? AND q.case_id=? AND q.purpose='identity check'
                                 AND q.status='ok' ORDER BY r.id""", (ctx.id, ctx.case["id"]))
    for result in identity_results:
        text = " ".join(result[key] or "" for key in ("title", "snippet", "url"))
        result["identity_score"], result["identity_why"] = identity_score(text, ctx.terms, result["published"])
    # fetch_candidates deduplicates all rounds together and enforces the fetch limit.
    return found + identity_results


def expand_search(ctx: Ctx, found: list[dict]) -> list[dict]:
    """D-043: more queries from what the user typed and from the first results, without a model.
    Aliases → queries; non-U.S. location → local-language / official-domain queries; then keywords that recur across
    matching results (several websites) → queries. Keywords are search leads only, never evidence."""
    year = ctx.terms["years"][0] if ctx.terms["years"] else ""
    country = detect_country(ctx.case.get("location") or "")
    extra = [(f"alias: {a.strip()}", f"{a.strip()} {year}".strip())
             for a in (ctx.case.get("aliases") or "").split(";") if a.strip()][:4]
    loc_q = localized_templates(ctx.case, country, year)
    if country:
        ctx.log("info", f"location recognised as {country['code']} (language {country['lang']}, official domain "
                        f"{country['site']}): adding {len(loc_q)} local queries")
    found += run_plain(ctx, extra + loc_q, 0)
    kws: list[dict] = []
    for _ in range(2):  # second pass: results recognised through the first pass's aliases (e.g. German-only titles)
        seen = {k["term"].lower() for k in kws}
        new = [k for k in discover_keywords(found, ctx.terms) if k["term"].lower() not in seen]
        if not new:
            break
        kws = sorted(kws + new, key=lambda d: (-int(d["anchored"]), -d["sites"]))[:8]
        ctx.terms = {**ctx.terms, "aliases": ctx.terms["aliases"] + [sig_tokens(k["term"]) for k in kws if k["anchored"]]}
        for r in found:
            r["identity_score"] = identity_score(f"{r.get('title', '')} {r.get('snippet', '')} {r.get('url', '')}",
                                                 ctx.terms, r.get("published", ""))[0]
    if kws:
        ident = json.loads(db.q1("SELECT identity_json FROM cases WHERE id=?", (ctx.case["id"],))["identity_json"] or "{}")
        ident["discovered_keywords"] = kws
        ident["auto_aliases"] = [k["term"] for k in kws if k["anchored"]]
        db.update("cases", ctx.case["id"], {"identity_json": json.dumps(ident)})
        ctx.case = db.q1("SELECT * FROM cases WHERE id=?", (ctx.case["id"],))
        ctx.terms = case_terms(ctx.case)
        ctx.log("info", "discovered keywords (search leads only, not evidence): " +
                ", ".join(f"{k['term']} ({k['sites']} sites{', alias' if k['anchored'] else ''})" for k in kws))
        found += run_plain(ctx, discovery_queries(kws, ctx.case, country, year), 0)
        # rescore with the new aliases so local-language results (e.g. "Ahrtal") are recognised as this incident
        for r in found:
            r["identity_score"], r["identity_why"] = identity_score(
                f"{r.get('title', '')} {r.get('snippet', '')} {r.get('url', '')}", ctx.terms, r.get("published", ""))
    return found


def run_plain(ctx: Ctx, pairs: list[tuple[str, str]], round_no: int) -> list[dict]:
    out = []
    for purpose, q in pairs:
        try:
            out += run_query(ctx, q, purpose, round_no)
        except Budget:
            break
    return out


# ----------------------------------------------------------------------------- fetching
TYPE_PRIORITY = {"aar": 0, "government": 1, "regulatory": 1, "legislative": 2, "legal": 2, "academic": 3, "ngo_technical": 3, "media": 4, "other": 6}


def existing_urls(case_id: int) -> set[str]:
    rows = db.q("SELECT url, final_url FROM sources WHERE case_id=?", (case_id,))
    return {r["url"] for r in rows} | {r["final_url"] for r in rows if r["final_url"]}


def save_source(ctx_case_id: int, meta: dict, extracted: dict | None, fetch_status: str, error: str = "", terms=None) -> int:
    row = {"case_id": ctx_case_id, "url": meta.get("url"), "final_url": meta.get("final_url"), "title": meta.get("title") or "",
           "publisher": meta.get("publisher") or "", "published_date": meta.get("published") or "", "retrieved_at": time.time(),
           "origin": meta.get("origin", "search"), "found_via": meta.get("found_via", ""), "fetch_status": fetch_status,
           "fetch_error": error, "content_type": meta.get("content_type", ""), "file_path": meta.get("path", ""),
           "snippet": meta.get("snippet", ""), "relevance_status": "unchecked", "excluded": 0,
           "job_id": meta.get("job_id")}  # D-045: the search run that found it (None for manual additions)
    if extracted is None:
        row["source_type"] = classify_source(meta.get("url", ""), meta.get("title", ""))
        return db.insert("sources", row)
    full = "\n".join(p for pg in extracted["pages"] for p in pg["paragraphs"])
    row.update({"title": row["title"] or extracted.get("title") or meta.get("url", ""),
                "publisher": row["publisher"] or extracted.get("publisher", "") or urlparse(meta.get("final_url") or meta.get("url") or "").netloc,
                "published_date": row["published_date"] or extracted.get("published", ""),
                "language": extracted.get("language") or "",
                "ocr_status": extracted.get("ocr_status"), "n_pages": extracted.get("n_pages"),
                "text_chars": len(full), "content_hash": content_hash(full) if full.strip() else None})
    row["source_type"] = classify_source(meta.get("final_url") or meta.get("url", ""), row["title"], full)
    if not full.strip():
        row["fetch_status"] = "failed"
        row["fetch_error"] = "no extractable text" + (f" ({extracted.get('ocr_status')})" if extracted.get("ocr_status") else "")
        return db.insert("sources", row)
    # exact duplicate?
    dup = db.q1("SELECT id FROM sources WHERE case_id=? AND content_hash=? AND duplicate_of IS NULL", (ctx_case_id, row["content_hash"]))
    if dup:
        row["duplicate_of"] = dup["id"]
    sid = db.insert("sources", row)
    passages = make_passages(extracted)
    with db.tx() as c:
        for i, p in enumerate(passages, start=1):
            c.execute("INSERT INTO passages (id,case_id,source_id,seq,page,para,text) VALUES (?,?,?,?,?,?,?)",
                      (f"S{sid}-P{i}", ctx_case_id, sid, i, p["page"], p["para"], p["text"]))
    dropped = passages[0].get("dropped_boilerplate", 0) if passages else 0
    db.update("sources", sid, {"n_passages": len(passages),
                               "ocr_status": (row.get("ocr_status") or "") + (f"; {dropped} boilerplate passage(s) (ads/navigation) not indexed" if dropped else "")})
    if not dup:
        mark_near_duplicates(ctx_case_id, sid, full)
    assess_relevance(ctx_case_id, sid, full, terms)
    return sid


_shingle_cache: dict[int, set] = {}


def source_shingles(sid: int) -> set:
    if sid not in _shingle_cache:
        txt = " ".join(r["text"] for r in db.q("SELECT text FROM passages WHERE source_id=? ORDER BY seq", (sid,)))
        _shingle_cache[sid] = shingles(txt)
    return _shingle_cache[sid]


def mark_near_duplicates(case_id: int, sid: int, full: str):
    """Flag syndicated/near-identical copies. The copy is linked to the more authoritative original
    (official > academic > media; PDF originals over HTML reprints; earlier retrieval breaks ties)."""
    mine = shingles(full)
    _shingle_cache[sid] = mine
    best, best_id = 0.0, None
    for o in db.q("SELECT id FROM sources WHERE case_id=? AND id<>? AND fetch_status='ok' AND duplicate_of IS NULL "
                  "AND near_duplicate_of IS NULL", (case_id, sid)):
        c = containment(mine, source_shingles(o["id"]))
        if c > best:
            best, best_id = c, o["id"]
    if not best_id or best < 0.6:
        return
    a = db.q1("SELECT id, source_type, content_type FROM sources WHERE id=?", (sid,))
    b = db.q1("SELECT id, source_type, content_type FROM sources WHERE id=?", (best_id,))

    def rank(x):
        return (TYPE_PRIORITY.get(x["source_type"], 5), 0 if x["content_type"] == "application/pdf" else 1, x["id"])
    original, copy = (a, b) if rank(a) < rank(b) else (b, a)
    db.update("sources", copy["id"], {"near_duplicate_of": original["id"], "similarity": round(best, 3)})


def assess_relevance(case_id: int, sid: int, full: str, terms=None, learned: list[str] | None = None):
    """D-091: relevance status from score v2 (date, place + alert words together, learned words, routine business,
    archive pages); the old word-match score v1 is kept in the reason for comparison. A source the researcher added
    is never set "irrelevant" by the score (at most "uncertain"); a reviewer's own setting is never overwritten."""
    from . import relevance
    case = db.q1("SELECT * FROM cases WHERE id=?", (case_id,))
    if terms is None:
        terms = case_terms(case)
    src = db.q1("SELECT title, url, final_url, origin, relevance_reason FROM sources WHERE id=?", (sid,)) or {}
    if (src.get("relevance_reason") or "").startswith("set by reviewer"):
        return False
    v1 = max(identity_score(full[:6000], terms)[0], identity_score(full[:60000], terms)[0])
    if learned is None:
        learned = relevance.case_learned_terms(case_id, exclude_sid=sid)
    url = src.get("final_url") or src.get("url") or ""
    head = relevance.assess(full[:2800], src.get("title") or "", url, case, learned)
    body = relevance.assess(full[:60000], src.get("title") or "", url, case, learned) if len(full) > 2800 else head
    s, why, f = max(head, body, key=lambda x: x[0])
    status = relevance.status_for(s)
    if not learned and status != "irrelevant" and not f["date"] and not f["together"] and v1 < 0.4:
        # before any source is confirmed, v2 alone cannot safely set "irrelevant" (measured); a source with no event
        # date, no place + alert words together AND a low old word score is (0 of 109 this-incident sources had all three)
        status, why = "irrelevant", why + "; old word score also low"
    from .incident_check import MANUAL_ORIGINS
    if status == "irrelevant" and src.get("origin") in MANUAL_ORIGINS:
        status, why = "uncertain", why + "; added by a researcher, so not set irrelevant"
    db.update("sources", sid, {"relevance_score": s, "relevance_status": status,
                               "relevance_reason": f"{why}; v1 word score {v1:.2f}"[:400]})
    return True


def rescore_case(case_id: int) -> dict:
    """D-091: after the incident check, score again the sources it has not labelled, now with the words typical of the
    sources it confirmed (free, no model). Labelled sources and reviewer settings are left alone."""
    from . import relevance
    learned_all = relevance.case_learned_terms(case_id)
    rep = {"rescored": 0, "changed": 0, "learned": learned_all}
    if not learned_all:
        return rep
    for r in db.q("SELECT id, relevance_status FROM sources WHERE case_id=? AND fetch_status='ok' AND duplicate_of IS NULL "
                  "AND incident_label IS NULL AND COALESCE(n_passages,0)>0", (case_id,)):
        full = " ".join(p["text"] for p in db.q("SELECT text FROM passages WHERE source_id=? ORDER BY seq", (r["id"],)))
        if not assess_relevance(case_id, r["id"], full, learned=learned_all):
            continue  # a reviewer's own setting
        rep["rescored"] += 1
        now = db.q1("SELECT relevance_status FROM sources WHERE id=?", (r["id"],))["relevance_status"]
        rep["changed"] += int(now != r["relevance_status"])
    return rep


def fetch_candidates(ctx: Ctx, cands: list[dict], found_via: str = "search") -> int:
    ctx.stage("fetch", 0.35 + 0.05 * ctx.state["round"], "Retrieving full text and removing duplicates")
    have = existing_urls(ctx.case["id"])
    best: dict[str, dict] = {}
    for c in cands:
        u = c["url"].split("#")[0]
        if u in have:
            continue
        if u not in best or c["identity_score"] > best[u]["identity_score"]:
            best[u] = c
    for u in ctx.state.pop("seed_urls", []):
        if u not in have:
            best[u] = {"url": u, "title": "", "snippet": "", "identity_score": 1.0, "purpose": "user-supplied link", "origin": "manual_url"}
    # D-090 (owner 2026-12-06, item 1): no candidate is rejected on its pre-download score any more (Claude search
    # returns no excerpts, so official pages scored 0.07-0.225 on title alone and were never read, case #78). Everything
    # is read up to the fetch limit and the incident check decides on the full text. Order: official sites first, then
    # the pre-download score, then source type. Two exceptions, both visible in the search log:
    #  - obvious routine government business (repairs, bids, agendas, jobs, permits ...) whose title does not name the
    #    incident or its hazard is skipped;
    #  - at most SAME_TITLE_MAX results with the same headline (syndicated wire copies) are read.
    for c in best.values():
        c["_type"] = classify_source(c["url"], c.get("title", ""))
        c["_routine"] = routine_business(c.get("title", ""), c["url"], ctx.terms)
    ranked = sorted(best.values(), key=lambda c: (0 if c["_type"] in OFFICIAL_TYPES else 1,
                                                  -round(c["identity_score"], 1), TYPE_PRIORITY.get(c["_type"], 5)))
    title_seen: Counter = Counter()
    n = 0
    for c in ranked:
        ctx.check_cancel()
        fetched_so_far = db.q1("SELECT COUNT(*) n FROM sources WHERE case_id=? AND origin IN ('search','followed_link')",
                               (ctx.case["id"],))["n"]
        if fetched_so_far >= int(ctx.settings["max_fetch"]):
            ctx.limit(f"fetch limit ({ctx.settings['max_fetch']} pages for this case, all runs; "
                      f"can be raised in the Re-run research dialog)")
        ctx.check_limits("fetch")
        if c["_routine"]:
            ctx.state.setdefault("skipped_routine", []).append(c["url"])
            continue  # remains visible in the search log as not fetched; reason in the job log
        tkey = _title_key(c.get("title", ""))
        if tkey:
            title_seen[tkey] += 1
            if title_seen[tkey] > SAME_TITLE_MAX:
                continue  # a further copy of the same headline (wire story): the reading budget goes to other sources
        n += fetch_one(ctx, c["url"], {"title": c.get("title", ""), "snippet": c.get("snippet", ""),
                                       "published": c.get("published", ""), "origin": c.get("origin", "search"),
                                       "found_via": c.get("found_via") or f"{found_via}: {c.get('purpose','')}"})
    sk = ctx.state.get("skipped_routine") or []
    if sk:
        ctx.log("info", f"not read: {len(sk)} result(s) that look like routine government business (repairs, bids, "
                        f"agendas, jobs, permits ...) and do not name the incident or its hazard")
        ctx.state["skipped_routine"] = []
    dup = sum(v - SAME_TITLE_MAX for v in title_seen.values() if v > SAME_TITLE_MAX)
    if dup:
        ctx.log("info", f"not read: {dup} further copies of headlines already read twice (syndicated stories)")
    return n


OFFICIAL_TYPES = {"aar", "government", "regulatory", "legislative", "legal"}
SAME_TITLE_MAX = 2
# D-090: routine government business. Skipped before reading unless the title also names the incident or its hazard.
ROUTINE_BUSINESS = re.compile(
    r"\b(repairs?|maintenance|paving|road (?:work|closure|closures)|lane closure|street sweeping|construction project|"
    r"bids?|rfp|rfq|request for (?:proposals|qualifications)|procurement|contract award|purchase order|"
    r"agenda|agendas|job|jobs|careers?|employment|hiring|permits?|budget|tax(?:es)?|zoning|housing|rental|"
    r"design standards|parking|utility billing|water bill|trash|recycling|dog licen[cs]e|park reservation|"
    r"foia|public records request)\b", re.I)


def routine_business(title: str, url: str, terms: dict) -> bool:
    t = f"{title} {url}".lower()
    if not ROUTINE_BUSINESS.search(t):
        return False
    words = set(re.findall(r"[a-z0-9]+", t))
    named = [w for w in (terms.get("name") or []) if len(w) > 3]
    hazard = {"alert", "alerts", "warning", "warnings", "evacuation", "siren", "sirens", "tsunami", "flood", "fire",
              "wildfire", "tornado", "earthquake", "hurricane", "emergency", "wea", "eas", "amber", "shelter"}
    return not (words & hazard or any(w in words for w in named))


def _title_key(title: str) -> str:
    t = re.sub(r"\s+[-|–—]\s+[^-|–—]{2,40}$", "", (title or "").strip())  # drop " - Site name" suffixes
    t = re.sub(r"[^a-z0-9 ]+", "", t.lower())
    t = re.sub(r"\s+", " ", t).strip()
    return t if len(t) >= 25 else ""


# D-090 (item 2): pages that are an anti-bot check or nearly empty are not content. They are treated as a failed download
# (so Claude's web fetch may read them, within its limits) and never compared for duplicates.
CHALLENGE_PAGE = re.compile(r"one moment,? please|just a moment|checking (?:your|if the site connection) |"
                            r"verify(?:ing)? you are (?:a )?human|attention required|enable javascript and cookies|"
                            r"access denied|are you a robot|ddos protection|captcha", re.I)
MIN_PAGE_CHARS = 60  # short official notices (e.g. a 90-character county update) are real content


def unusable_page(ex: dict) -> str:
    text = " ".join(p for pg in (ex or {}).get("pages", []) for p in pg.get("paragraphs", []))
    head = f"{(ex or {}).get('title', '')} {text[:400]}"
    if CHALLENGE_PAGE.search(head) and len(text) < 2000:
        return "anti-bot check page instead of content"
    if len(text.strip()) < MIN_PAGE_CHARS:
        return f"nearly empty page ({len(text.strip())} characters of text)"
    return ""


CRASH_SKIP_REASON = ("skipped: the server restarted while reading this source (it may be too large or too complex "
                     "for the server's memory). Not retried automatically; add the text manually if it is needed.")


def fetch_one(ctx: Ctx, url: str, meta: dict) -> int:
    meta = {**meta, "url": url, "job_id": ctx.id}
    # Remember which source is being read before reading it. If reading it takes the server down, startup recovery
    # records it as failed (jobs.recover_interrupted), so Resume skips it instead of crashing on it again.
    ctx.state["fetch_in_progress"] = {k: meta.get(k, "") for k in ("url", "title", "snippet", "origin", "found_via", "job_id")}
    ctx.save()
    try:
        return _fetch_one(ctx, url, meta)
    finally:
        ctx.state.pop("fetch_in_progress", None)
        ctx.save()


def _fetch_one(ctx: Ctx, url: str, meta: dict) -> int:
    try:
        res = fetch_url(url)
        meta.update(res)
        if res["content_type"] == "application/pdf":
            ex = extract_file(res["path"])
        else:
            raw = open(res["path"], "rb").read()
            ex = extract_html(raw, res["final_url"])
        bad = unusable_page(ex)
        if bad:
            raise FetchError(bad)  # D-090: handled like any failed download (Claude web fetch, else recorded as failed)
        if db.q1("SELECT id FROM sources WHERE case_id=? AND final_url=?", (ctx.case["id"], res["final_url"])):
            return 0
        sid = save_source(ctx.case["id"], meta, ex, "ok", terms=ctx.terms)
        if ctx.settings.get("follow_links") and meta.get("origin") != "followed_link":
            queue_links(ctx, sid, ex.get("links", []))
        ctx.log("info", f"retrieved S{sid}: {meta.get('title') or url} ({res['content_type']})")
        return 1
    except FetchError as e:
        got = claude_fetch_fallback(ctx, url, meta, str(e))
        if got is not None:
            return got
        sid = save_source(ctx.case["id"], meta, None, "failed", str(e))
        ctx.log("warn", f"retrieval failed S{sid}: {url}: {e}")
        return 0
    except Exception as e:  # extraction bug or malformed file: record, do not crash the run
        sid = save_source(ctx.case["id"], meta, None, "failed", f"extraction error: {type(e).__name__}: {e}")
        ctx.log("warn", f"extraction failed S{sid}: {url}: {e}")
        return 0


def claude_fetch_reserve() -> float:
    """Worst-case cost of one Claude web fetch, reserved before sending (pricing.json search.claude_web_fetch)."""
    v = (load_pricing().get("search", {}).get("claude_web_fetch") or {}).get("worst_case_usd_per_fetch")
    return float(v) if v is not None else 0.15


def claude_fetch_fallback(ctx: Ctx, url: str, meta: dict, our_error: str):
    """D-080: our download failed; try Claude's web fetch once. Returns 1/0 when Claude's fetch was used (source saved),
    or None when it was not tried (switched off, no key, per-case count or budget reached), so the caller records the
    original failure. Never retried; a failed fetch is recorded with its real (or worst-case) cost."""
    from .config import env
    from .search.claude_web import ClaudeWebError, claude_fetch
    if not ctx.settings.get("claude_fetch_fallback", True) or not env("ANTHROPIC_API_KEY") or env("WFD_CLAUDE_WEB") == "0":
        return None
    if ctx.provider is not None and ctx.provider.is_test:
        return None  # TEST-FIXTURE runs never call a paid service
    used = db.q1("SELECT COUNT(*) n FROM usage WHERE case_id=? AND kind='fetch'", (ctx.case["id"],))["n"]
    cap = int(ctx.settings.get("max_claude_fetches_per_case", 15))
    if used >= cap:
        if "claude_fetch_cap" not in ctx.state:
            ctx.state["claude_fetch_cap"] = True
            ctx.log("info", f"Claude web fetch not tried: {cap} fetches already used for this case")
        return None
    reserve = claude_fetch_reserve()
    if ctx.spent() + reserve > ctx.budget() + 1e-9:
        ctx.log("info", f"Claude web fetch not tried for {url}: the case budget cannot cover its worst case (${reserve:.2f})")
        return None
    model = env("WFD_CLAUDE_SEARCH_MODEL") or "claude-haiku-5-5"

    class _P:  # usage rows name the tool, not the search provider
        name = "claude_web_fetch"
    try:
        doc, u = claude_fetch(env("ANTHROPIC_API_KEY"), url, model=model)
    except ClaudeWebError as e:
        uu = dict(e.usage or {})
        if uu.get("cost_usd") is None:
            uu["cost_usd"] = e.cost_usd if e.cost_usd is not None else (reserve if e.possibly_billed else 0.0)
            uu["estimated"] = 1
        uu.setdefault("model", model)
        _record_search_usage(ctx, _P, url, uu, failed=True, kind="fetch", note=f"FAILED web fetch: {url} ({e})")
        sid = save_source(ctx.case["id"], meta, None, "failed", f"{our_error}; Claude web fetch also failed: {e}")
        ctx.log("warn", f"retrieval failed S{sid}: {url}: {our_error}; Claude web fetch: {e}")
        return 0
    if u.get("cost_usd") is None:  # no token price configured: count the worst-case reserve instead
        u["cost_usd"], u["estimated"] = reserve, 1
    _record_search_usage(ctx, _P, url, u, kind="fetch", note=f"web fetch: {url}")
    if doc["kind"] == "pdf":
        path = FILES / f"{url_key(url)}-claude.pdf"
        path.write_bytes(doc["pdf_bytes"])
        ex = extract_file(str(path))
        ctype = "application/pdf"
        try:
            path.unlink()  # extracted text is stored; the PDF itself is not kept (disk space, K-80)
        except OSError:
            pass
    else:
        ex = extract_text_plain(doc["text"])
        ctype = "text/plain"
    final = doc.get("url") or url
    if db.q1("SELECT id FROM sources WHERE case_id=? AND final_url=?", (ctx.case["id"], final)):
        return 0
    meta = {**meta, "final_url": final, "content_type": f"{ctype} (via Claude web fetch)", "path": "",
            "title": meta.get("title") or doc.get("title") or "",
            "found_via": (meta.get("found_via") or "") + " [read via Claude web fetch]"}
    sid = save_source(ctx.case["id"], meta, ex, "ok", terms=ctx.terms)
    ctx.log("info", f"retrieved S{sid} via Claude web fetch after our download failed ({our_error}): "
                    f"{meta.get('title') or url}")
    return 1


LINK_HINT = re.compile(r"after[- ]action|\baar\b|report|findings|investigation|review|timeline|assessment|testimony|minutes|"
                       r"\.pdf($|\?)", re.I)


def queue_links(ctx: Ctx, sid: int, links: list[dict]):
    src = db.q1("SELECT relevance_status, final_url FROM sources WHERE id=?", (sid,))
    if not src or src["relevance_status"] != "relevant":
        return
    base_host = urlparse(src["final_url"] or "").netloc
    picked = []
    for l in links:
        u, t = l["url"], l.get("text", "")
        host = urlparse(u).netloc
        if not LINK_HINT.search(u + " " + t):
            continue
        official = host.endswith(".gov") or host.endswith(".us") or host.endswith(".mil") or host == base_host
        if not official and not u.lower().endswith(".pdf"):
            continue
        sc, _ = identity_score(t + " " + u, {**ctx.terms, "years": []})
        # relevance is re-checked on the full text after fetching, so only obviously unrelated links are skipped here
        picked.append({"url": u, "title": t, "snippet": "", "identity_score": max(sc, 0.35), "origin": "followed_link",
                       "found_via": f"link in S{sid}", "purpose": "followed link"})
    picked.sort(key=lambda x: -x["identity_score"])
    ctx.state.setdefault("link_queue", []).extend(picked[:4])


# ----------------------------------------------------------------------------- gaps
GENERIC_WORDS = {"message", "characteristics", "type", "status", "flag", "indicators", "assessment", "summary", "notes",
                 "or", "and", "the", "of", "level", "count", "source", "sources", "id", "details"}


# D-087 (owner 2026-12-06, step 5 of the blank-cell plan): the five MESSAGE_CHARACTERISTICS variables all need the
# alert's own wording, which researchers usually had (screenshot, quoted alert) and the tool usually did not. When any of
# them is a gap, the follow-up round asks for the alert text itself with these queries, in place of one query per
# message variable ("{core} language", "{core} length" ...), so the number of paid searches does not grow.
ALERT_TEXT_QUERIES = ('{core} "emergency alert" message text read',
                      '{core} alert said screenshot wording')


def gap_queries(ctx: Ctx, gaps: list[dict], limit: int = 8) -> list[tuple]:
    from .retrieval import EXPANSIONS
    out, seen = [], set()
    msg = [g["name"] for g in gaps if g["name"].startswith("MESSAGE_CHARACTERISTICS")]
    if msg:
        for q in ALERT_TEXT_QUERIES:
            seen.add(q)
            out.append(("gap: alert text", q, msg))
        gaps = [g for g in gaps if not g["name"].startswith("MESSAGE_CHARACTERISTICS")]
    for g in gaps:
        words = [w for w in g["name"].lower().split("_") if w and w not in GENERIC_WORDS][:3]
        extra = ""
        for w in words:
            for k, v in EXPANSIONS.items():
                if w.startswith(k[:5]):
                    extra = " ".join(v.split()[:3])
                    break
        q = "{core} " + " ".join(words) + (f" {extra}" if extra else "")
        if q in seen:
            continue
        seen.add(q)
        out.append((f"gap: {g['name']}", q, [g["name"]]))
        if len(out) >= limit:
            break
    return out


def stage_gaps(ctx: Ctx) -> list[dict]:
    from .coding import model_coded, schema_for_case
    from .retrieval import CorpusIndex, evidence_strength, load_case_passages, variable_query
    ctx.stage("gaps", 0.55 + 0.05 * ctx.state["round"], "Checking evidence gaps against the codebook")
    schema = schema_for_case(ctx.case)
    passages = load_case_passages(ctx.case["id"])
    fields = [f for f in schema["fields"] if model_coded(f)]
    if not passages:
        gaps = [{"name": f["name"], "strength": 0.0} for f in fields]
    else:
        from .retrieval import get_index
        idx = get_index(ctx.case["id"], passages)
        gaps = []
        for f in fields:
            hits = idx.search(variable_query(f), k=5)
            s = evidence_strength(hits, f)
            if s < 0.35:
                gaps.append({"name": f["name"], "strength": s})
    ctx.state["gaps"] = gaps
    ctx.log("info", f"evidence gaps: {len(gaps)} of {len(fields)} variables have weak evidence in {len(passages)} passages")
    return gaps


# ----------------------------------------------------------------------------- coding
def stage_coding(ctx: Ctx):
    from .coding import PROVIDER_DISPLAY, estimate, limit_needs, resolve_plan, run_coding_plan
    from .display import mode_display
    ctx.stage("coding", 0.85, "Coding and validating")
    mode = ctx.params.get("mode") or ctx.settings.get("coding_mode") or "single"
    resume = ctx.params.get("resume")  # continue ONE provider's stopped variables inside an earlier coding group
    if resume:
        from .llm.clients import make_client
        mode = resume.get("mode") or mode
        c = make_client(resume["provider"], ctx.settings.get("model_name", "claude-sonnet-5-5"), ctx.settings)
        plan, err = ([(c, resume.get("role") or "primary")], None) if c else \
            ([], f"Cannot resume {PROVIDER_DISPLAY.get(resume['provider'], resume['provider'])}: its API key is not configured.")
    else:
        plan, mode, err = resolve_plan(ctx.settings, mode)
    if err:
        ctx.state["awaiting"] = "provider"
        ctx.save(status="needs_input", message=err)
        raise Budget("model provider not configured")
    from .llm.clients import LLMError
    for c, _role in plan:  # free availability check (e.g. OpenAI GET /models/{model}) before estimating or paying
        if hasattr(c, "preflight"):
            try:
                c.preflight()
            except LLMError as e:
                if e.config_error:
                    ctx.state["awaiting"] = "provider"
                    ctx.save(status="needs_input", message=str(e)[:500])
                    raise Budget("model provider configuration error")
                ctx.log("warn", f"could not check {PROVIDER_DISPLAY.get(c.provider, c.provider)} model availability now ({str(e)[:160]}); will check again "
                                f"before the first paid call")
    variables = (resume or {}).get("variables") or ctx.params.get("variables")
    spent, budget = ctx.spent(), ctx.budget()
    remaining = max(0.0, budget - spent)
    ctx.state["coding_mode"] = mode
    runs = ctx.state.setdefault("provider_runs", {})
    for c, role in plan:  # shown on the Progress page with Stop / Resume buttons
        runs.setdefault(c.provider, {"status": "pending", "role": role, "model": c.model})
    if resume:
        ctx.state["resume_of"] = resume
    if plan:
        est = estimate(ctx.case, ctx.settings, variables, plan=plan)
        ctx.state["estimate"] = est
        ctx.state["budget"] = {"budget_usd": round(budget, 2), "spent_usd": round(spent, 4), "remaining_usd": round(remaining, 4)}
        for p in est["providers"]:
            ctx.log("info", f"estimate [{PROVIDER_DISPLAY.get(p['provider'], p['provider'])} · {p['model']}, "
                            f"{'cross-model review' if p['role'] == 'reviewer' else 'independent'}]: {p['calls']} call(s) "
                            f"({p['calls_uncached']} not cached), ~{p['input_tokens']:,} input tokens, cost "
                            f"${p['cost_low']}–${p['cost_high']} worst case")
        ctx.log("info", f"{mode_display(mode)}: combined worst case ${est['cost_high']}; case has spent ${spent:.2f} of ${budget:.2f}")
        for n in est.get("price_notes", []):
            ctx.log("warn", f"pricing: {n}")
        if est["cost_high"] is None:
            missing = ", ".join(p["model"] for p in est["providers"] if p["cost_high"] is None)
            ctx.state["awaiting"] = "price"
            ctx.save(status="needs_input", message=f"No price is configured for model {missing}, so the budget cannot be "
                                                   f"enforced. Add its price under Settings → Pricing (use 0 for a free local "
                                                   f"model) and resume, or code manually.")
            raise Budget("awaiting model price")
        needs = limit_needs(ctx.case["id"], ctx.settings, est)
        ctx.state["limit_needs"] = needs
        if needs and ctx.settings.get("require_approval_over_budget") and not ctx.params.get("approve_over_budget"):
            ctx.state["awaiting"] = "budget"
            parts = [f"{v['label']}: {v['current']} → needs {v['needed']}" for v in needs.values()]
            if "budget_usd" in needs:
                head = (f"Worst-case model cost ${est['cost_high']:.2f} exceeds this case's remaining budget "
                        f"${remaining:.2f} (spent ${spent:.2f} of ${budget:.2f}).")
            else:
                head = "This run could exceed a case limit."
            ctx.save(status="needs_input", message=f"{head} Limits to raise (explicit amounts): {'; '.join(parts)}. "
                                                   f"Raise them, or code manually.")
            raise Budget("awaiting budget approval")
        if (ctx.job.get("kind") == "research" and ctx.settings.get("pause_before_coding")
                and not ctx.params.get("coding_approved") and not resume):
            # Stage 2 of the estimate (D-036): research is done, nothing has been sent to a model. The owner sees the
            # exact estimate for the evidence actually found and decides whether to start paid coding.
            ctx.state["awaiting"] = "coding_approval"
            parts = [f"{PROVIDER_DISPLAY.get(p['provider'], p['provider'])}: {p['calls']} request(s), "
                     f"{p['calls_uncached']} new, up to ${p['cost_high']:.2f}" for p in est["providers"]]
            ctx.save(status="needs_input", message=(
                f"Research finished. Nothing has been sent to a model yet. Exact estimate for the evidence found — "
                f"{'; '.join(parts)}; combined worst case ${est['cost_high']:.2f} (case has spent ${spent:.2f} of "
                f"${budget:.2f}). Start coding, or stop here at no model cost."))
            raise Budget("awaiting coding approval")
        names = " + ".join(PROVIDER_DISPLAY.get(c.provider, c.provider) for c, _role in plan)
        from .coding import parallel_providers_enabled
        how = "at the same time" if len(plan) > 1 and parallel_providers_enabled() else "one after another"
        ctx.log("info", f"coding with {names} (independent; same shared evidence; processed {how}); "
                        f"search and evidence are shared — nothing is searched again per provider")
    else:
        ctx.log("warn", "No AI coding provider configured — running local evidence retrieval only (manual coding mode).")
    # The cap always applies: approving raises the case budget to a set amount, it never removes the limit.
    def on_status(provider, status, **extra):
        r = ctx.state["provider_runs"].setdefault(provider, {})
        now = time.time()
        if status == "running":
            r["_t_start"] = now
        elif r.get("_t_start"):  # D-069: working seconds of each provider's coding (summed over resumes)
            ct = ctx.state.setdefault("coding_seconds", {})
            ct[provider] = round(float(ct.get(provider, 0.0)) + (now - r.pop("_t_start")), 1)
        r.update({"status": status, **extra, "updated_at": now})
        ctx.save()

    rep = run_coding_plan(ctx.case, ctx.settings, plan, ctx.id, ctx.log, (spent + remaining) if plan else None, variables,
                          cancelled=lambda: bool(db.q1("SELECT cancel_requested FROM jobs WHERE id=?", (ctx.id,))["cancel_requested"]),
                          mode=mode, group_id=(resume or {}).get("group_id"), on_status=on_status)
    ctx.state["coding_report"] = rep
    ctx.state["group_id"] = rep["group_id"]


# ----------------------------------------------------------------------------- orchestration
# D-090 (owner 2026-12-06, item 4): which kinds of sources a well-documented warning failure usually has, and whether
# this case has them. Decided from the sources themselves (type, title, text), not by a model: free and repeatable.
# "About this incident" = labelled this_incident / kept by a reviewer, or (no incident check yet) marked relevant.
SOURCE_CHECKLIST = [
    ("issuer_statement", "Statement or news release from an official agency", "官方机构的声明或新闻稿",
     '{core} official statement news release'),
    ("review", "Review, after-action report, investigation or grand jury report", "审查、事后报告、调查或大陪审团报告",
     '{core} after-action review report findings'),
    ("alert_text", "The alert's own wording (quoted or reproduced)", "警报原文（引用或转载）",
     '{core} "emergency alert" message text read'),
    ("local_news", "At least two local news reports", "至少两篇本地新闻报道",
     '{core} local news residents'),
    ("follow_up", "Follow-up: town hall, hearing, lessons learned or reforms", "后续：市民会、听证、经验教训或改革",
     '{core} town hall hearing lessons changes'),
]
_REVIEW_WORDS = re.compile(r"after[- ]action|\baar\b|review|investigation|grand jury|findings|inquiry|assessment report", re.I)
_RELEASE_WORDS = re.compile(r"news release|press release|statement|update|announce|urges|bulletin|advisory", re.I)
_FOLLOW_WORDS = re.compile(r"town ?hall|hearing|testimony|lessons|reform|legislation|new (?:system|policy|procedure)|"
                           r"changes? (?:to|in)|improve|council (?:meeting|discussion)", re.I)
_ALERT_QUOTE = re.compile(r"(?:alert|message|warning|notification|text)[^.]{0,60}?(?:said|read|stated|reading|saying|:)\s*"
                          r"[\"“'‘][^\"”’]{15,}", re.I)


def source_checklist(case_id: int) -> list[dict]:
    rows = db.q("""SELECT id, title, source_type, incident_label, relevance_status FROM sources
                   WHERE case_id=? AND fetch_status='ok' AND duplicate_of IS NULL AND excluded=0
                     AND relevance_status!='irrelevant'""", (case_id,))
    about = [r for r in rows if r["incident_label"] in ("this_incident", "kept_by_reviewer")
             or (r["incident_label"] is None and r["relevance_status"] == "relevant")]
    ids = [r["id"] for r in about]
    text = {}
    if ids:
        for p in db.q(f"SELECT source_id, text FROM passages WHERE source_id IN ({','.join('?' * len(ids))})", ids):
            text.setdefault(p["source_id"], []).append(p["text"] or "")
    official = {"aar", "government", "regulatory", "legislative", "legal"}
    hit = {k: [] for k, *_ in SOURCE_CHECKLIST}
    for r in about:
        t, body = r["title"] or "", " ".join(text.get(r["id"], []))
        if r["source_type"] in official and (_RELEASE_WORDS.search(t) or r["source_type"] == "government"):
            hit["issuer_statement"].append(r["id"])
        if r["source_type"] == "aar" or (r["source_type"] in official | {"academic", "ngo_technical"} and _REVIEW_WORDS.search(t)):
            hit["review"].append(r["id"])
        if _ALERT_QUOTE.search(body):
            hit["alert_text"].append(r["id"])
        if r["source_type"] == "media":
            hit["local_news"].append(r["id"])
        if _FOLLOW_WORDS.search(t) or _FOLLOW_WORDS.search(body[:6000]):
            hit["follow_up"].append(r["id"])
    out = []
    for key, en, zh, _q in SOURCE_CHECKLIST:
        need = 2 if key == "local_news" else 1
        out.append({"key": key, "label": en, "label_zh": zh, "present": len(hit[key]) >= need, "sources": hit[key][:6]})
    return out


def missing_types_round(ctx: Ctx) -> int:
    """D-090 (item 4): one targeted search for each kind of source the case still lacks (at most one query each), then
    read the new results. Returns the number of sources read. Counts toward the case's query and cost limits."""
    if not ctx.provider or not ctx.settings.get("missing_type_search", True):
        return 0
    missing = [c for c in source_checklist(ctx.case["id"]) if not c["present"]]
    if not missing:
        return 0
    qmap = {k: q for k, _e, _z, q in SOURCE_CHECKLIST}
    templates = [(f"missing: {c['key']}", qmap[c["key"]]) for c in missing]
    ctx.log("info", "still missing: " + "; ".join(c["label"] for c in missing) + " — one targeted search each")
    try:
        found = gather(ctx, templates, ctx.state.get("round", 0))
        n = fetch_candidates(ctx, found, "missing-source search")
        q = ctx.state.pop("link_queue", [])
        if q:
            n += fetch_candidates(ctx, q, "followed link")
    except Budget:
        ctx.save()
        return 0
    return n


def coverage_report(ctx: Ctx) -> dict:
    cid = ctx.case["id"]
    # D-045: in a search-only run the codebook gap check is not run, so "gaps remaining" is reported as not checked
    srcs = db.q("SELECT fetch_status, relevance_status, duplicate_of, near_duplicate_of, excluded, ocr_status FROM sources WHERE case_id=?", (cid,))
    qs = db.q("SELECT status, round FROM search_queries WHERE case_id=?", (cid,))
    return {
        "queries_ok": sum(1 for x in qs if x["status"] == "ok"), "queries_failed": sum(1 for x in qs if x["status"] == "error"),
        "rounds": (max([x["round"] for x in qs]) if qs else 0),
        "sources_ok": sum(1 for s in srcs if s["fetch_status"] == "ok"),
        "sources_failed": sum(1 for s in srcs if s["fetch_status"] == "failed"),
        "exact_duplicates": sum(1 for s in srcs if s["duplicate_of"]),
        "near_duplicates": sum(1 for s in srcs if s["near_duplicate_of"]),
        "irrelevant": sum(1 for s in srcs if s["relevance_status"] == "irrelevant"),
        "uncertain": sum(1 for s in srcs if s["relevance_status"] == "uncertain"),
        "ocr_gaps": sum(1 for s in srcs if (s["ocr_status"] or "").startswith("ocr_unavailable")),
        "limits_hit": ctx.state.get("limits_hit", []),
        "automatic_search_ran": any(x["status"] == "ok" for x in qs) and not (ctx.provider and ctx.provider.is_test),
        "research_complete": bool(ctx.provider) and not ctx.provider.is_test and any(x["status"] == "ok" for x in qs)
                             and not ctx.state.get("limits_hit"),
        "gaps_remaining": [g["name"] for g in ctx.state.get("gaps", [])],
        "gaps_checked": not ctx.state.get("search_only"),
        "search_only": bool(ctx.state.get("search_only")),
        "spent_usd": round(ctx.spent(), 4),
        "budget_usd": round(ctx.budget(), 2),
        "search_price_configured": ctx.search_unit is not None,
        "search_provider": ctx.provider.name if ctx.provider else None,
        "search_is_test_fixture": bool(ctx.provider and ctx.provider.is_test),
        "source_checklist": source_checklist(cid),  # D-090 (item 4)
    }


def _waiting_approval(ctx: Ctx) -> bool:
    """Research with "pause before coding": nothing is sent to a model before the owner approves."""
    return bool(ctx.job.get("kind") == "research" and ctx.settings.get("pause_before_coding")
                and not ctx.params.get("coding_approved"))


def _incident_check(ctx: Ctx):
    """D-078: label the sources not yet checked (or whose label is out of date, D-099); verified "different incident"
    sources are excluded. Only sources not checked before cost anything; the rest come from the cache."""
    if ctx.params.get("resume") or _waiting_approval(ctx) or not usable_passage_count(ctx.case["id"]):
        return
    from .incident_check import run_incident_check
    rep = run_incident_check(
        ctx.case, ctx.settings, ctx.id, ctx.log, ctx.budget(),
        cancelled=lambda: bool(db.q1("SELECT cancel_requested FROM jobs WHERE id=?", (ctx.id,))["cancel_requested"]))
    prev = ctx.state.get("incident_check") or {}
    if prev and isinstance(prev, dict):  # several checks in one run (D-099): add up what was checked
        rep = {**rep, "checked": rep["checked"] + prev.get("checked", 0),
               "cost_usd": round(rep["cost_usd"] + prev.get("cost_usd", 0.0), 4),
               "cache_hits": rep.get("cache_hits", 0) + prev.get("cache_hits", 0),
               "excluded": (prev.get("excluded") or []) + rep["excluded"],
               "labels": {k: rep["labels"].get(k, 0) + (prev.get("labels") or {}).get(k, 0)
                          for k in set(rep["labels"]) | set(prev.get("labels") or {})}}
    ctx.state["incident_check"] = rep
    ctx.save()


def _unchecked_stop(ctx: Ctx) -> bool:
    """D-099 (problem 2): no coding from sources the incident check has not labelled for this incident description.
    Returns True when the run stopped (needs_input, no model request made)."""
    from .incident_check import switched_off, unchecked_for_coding
    if ctx.params.get("resume") or _waiting_approval(ctx):
        return False  # resume continues an earlier coding group on its fixed evidence; approval pauses before coding
    from .config import env
    off = switched_off(ctx.settings) or ("" if env("ANTHROPIC_API_KEY") else "cannot run (no Anthropic API key)")
    if off:
        ctx.log("warn", f"incident check {off}: sources are used without an incident check")
        return False
    todo = unchecked_for_coding(ctx.case)
    if not todo:
        return False
    rep = ctx.state.get("incident_check") or {}
    why = rep.get("skipped") or ("cancelled or some requests failed" if rep else "the check did not run")
    ids = ", ".join(f"S{s['id']}" for s in todo[:12]) + (" …" if len(todo) > 12 else "")
    msg = (f"Stopped before coding: {len(todo)} source(s) that the analysis would use have no up-to-date incident check "
           f"({ids}; reason: {why}). No coding request was made. Fix the reason (e.g. raise the case budget) and run "
           f"Re-analyze — only these sources are checked; or exclude them on the Sources tab.")
    ctx.log("warn", msg)
    ctx.state["awaiting"] = "incident_check"
    ctx.state["coverage"] = coverage_report(ctx)
    ctx.save(status="needs_input", message=msg)
    return True


def run_research(job: dict):
    ctx = Ctx(job)
    from .llm.embeddings import set_context
    set_context(ctx.id, ctx.state.get("stage"))  # D-054: also when a paused job resumes mid-stage
    ctx.save(status="running", error=None)
    done = ctx.state["done"]
    try:
        if ctx.job["kind"] in ("research",):
            if "identify" not in done:
                stage_identify(ctx)
                done.append("identify"); ctx.save()
            if "search" not in done:
                try:
                    cands = stage_search(ctx)
                except Budget:
                    cands = []
                ctx.state["cands"] = [{k: c.get(k) for k in ("url", "title", "snippet", "published", "identity_score", "purpose")} for c in cands]
                done.append("search"); ctx.save()
            if "fetch" not in done:
                try:
                    fetch_candidates(ctx, ctx.state.get("cands", []))
                    q = ctx.state.pop("link_queue", [])
                    if q:
                        fetch_candidates(ctx, q, "followed link")
                except Budget:
                    pass
                ctx.state.pop("cands", None)
                done.append("fetch"); ctx.save()
            if ctx.params.get("search_only"):
                if "missing_types" not in done:
                    missing_types_round(ctx)  # D-090 (item 4)
                    done.append("missing_types"); ctx.save()
                finish_search_only(ctx)
                return
            # gap-driven follow-up rounds
            while ctx.state["round"] < int(ctx.settings["max_search_rounds"]) and ctx.provider:
                _incident_check(ctx)  # D-099 (problem 4): wrong-incident sources must not count as evidence found
                gaps = stage_gaps(ctx)
                if not gaps:
                    break
                ctx.state["round"] += 1
                ctx.stage("followup", 0.6 + 0.05 * ctx.state["round"], f"Targeted follow-up search, round {ctx.state['round']}")
                before = db.q1("SELECT COUNT(*) n FROM sources WHERE case_id=? AND fetch_status='ok'", (ctx.case["id"],))["n"]
                try:
                    found = gather(ctx, gap_queries(ctx, gaps), ctx.state["round"])
                    fetch_candidates(ctx, found, "gap search")
                    q = ctx.state.pop("link_queue", [])
                    if q:
                        fetch_candidates(ctx, q, "followed link")
                except Budget:
                    ctx.save()
                    break
                after = db.q1("SELECT COUNT(*) n FROM sources WHERE case_id=? AND fetch_status='ok'", (ctx.case["id"],))["n"]
                ctx.save()
                if after == before:
                    ctx.log("info", "follow-up round found no new sources; stopping follow-up")
                    break
            _incident_check(ctx)  # D-099 (problem 4)
            stage_gaps(ctx)
            if "missing_types" not in done:
                missing_types_round(ctx)  # D-090 (item 4); the incident check below labels the new sources
                done.append("missing_types")
            done.append("followup"); ctx.save()
        # D-078: before analysis, label every unchecked source; verified "different incident" sources are excluded
        _incident_check(ctx)
        # D-045: analysis needs USABLE selected text (read, not a duplicate, not deselected, not marked irrelevant) —
        # the same rule the evidence snapshot uses. No usable text → no model calls at all.
        n_pass = usable_passage_count(ctx.case["id"])
        if ctx.job["kind"] != "research" and n_pass:
            stage_gaps(ctx)
        if n_pass == 0:
            msg = ("No usable source text is selected. " + ("Automatic search found nothing retrievable. " if ctx.provider else
                   "No search provider is configured. ") + "Add links, upload files, or paste text on the Sources tab, "
                   "or select sources for analysis, then re-run. No model request was made.")
            ctx.state["coverage"] = coverage_report(ctx)
            ctx.save(status="needs_input", stage="fetch", message=msg)
            db.update("cases", ctx.case["id"], {"status": "needs_sources", "updated_at": time.time()})
            return
        if _unchecked_stop(ctx):
            return
        stage_coding(ctx)
        ctx.state["coverage"] = coverage_report(ctx)
        cov = ctx.state["coverage"]
        why = ("" if cov["research_complete"] else
               " — research incomplete: " + ("; ".join(cov["limits_hit"]) if cov["limits_hit"] else
                                              "no real automatic web search in this run"))
        ctx.stage("review", 1.0, "Ready for human review" + why)
        ctx.save(status="done")
        db.update("cases", ctx.case["id"], {"status": "review", "updated_at": time.time()})
    except Budget as b:
        if ctx.state.get("awaiting"):
            return  # needs_input already saved
        ctx.state["coverage"] = coverage_report(ctx)
        ctx.save(status="done", message=f"Stopped: {b}. Research incomplete.")
    except Cancelled:
        ctx.state["coverage"] = coverage_report(ctx)
        ctx.save(status="cancelled", message="Cancelled by user. Completed work is kept.")
    except Exception as e:
        import traceback
        ctx.log("error", traceback.format_exc()[-1500:])
        ctx.save(status="failed", error=f"{type(e).__name__}: {e}")


def usable_passage_count(case_id: int) -> int:
    """Passages analysis may use: read OK, not a duplicate, selected (not excluded), not marked irrelevant (D-045).
    Same filter as retrieval.load_case_passages, which builds the evidence snapshot."""
    return db.q1("""SELECT COUNT(*) n FROM passages p JOIN sources s ON s.id=p.source_id
                    WHERE p.case_id=? AND s.fetch_status='ok' AND s.duplicate_of IS NULL AND s.excluded=0
                    AND s.relevance_status!='irrelevant'""", (case_id,))["n"]


def finish_search_only(ctx: Ctx):
    """D-045 Search only: stop after discovery, deduplication, relevance screening, ranking and retrieval.

    Not run: the codebook evidence-gap check and its follow-up searches (they are organised around coding variables),
    and any model coding. Sources stay viewable and exportable; analysis can be started later (Re-analyze)."""
    ctx.state["search_only"] = True
    if ctx.settings.get("incident_check_in_search_only") and usable_passage_count(ctx.case["id"]) \
            and not (ctx.provider is not None and ctx.provider.is_test):
        # D-081 (setting, off by default): label sources in Search only too, so curated source lists are screened
        from .incident_check import run_incident_check
        ctx.state["incident_check"] = run_incident_check(
            ctx.case, ctx.settings, ctx.id, ctx.log, ctx.budget(),
            cancelled=lambda: bool(db.q1("SELECT cancel_requested FROM jobs WHERE id=?", (ctx.id,))["cancel_requested"]))
        ctx.save()
    ctx.state["coverage"] = coverage_report(ctx)
    cov = ctx.state["coverage"]
    n_ok = db.q1("SELECT COUNT(*) n FROM sources WHERE case_id=? AND fetch_status='ok'", (ctx.case["id"],))["n"]
    why = ("" if cov["research_complete"] else
           " — search incomplete: " + ("; ".join(cov["limits_hit"]) if cov["limits_hit"] else "no real automatic web search in this run"))
    ctx.log("info", f"search only: stopping after retrieval ({n_ok} sources read); no evidence-gap check, follow-up search "
                    "or coding analysis was run")
    if not n_ok:  # same outcome as the full pipeline when nothing could be read
        msg = ("No source text is available yet. " + ("Automatic search found nothing retrievable. " if ctx.provider else
               "No search provider is configured. ") + "Add links, upload files, or paste text on the Sources tab, then re-run.")
        ctx.save(status="needs_input", stage="fetch", message=msg)
        db.update("cases", ctx.case["id"], {"status": "needs_sources", "updated_at": time.time()})
        return
    ctx.stage("sources", 1.0, f"Sources ready ({n_ok} read) — search only, no coding analysis{why}")
    ctx.save(status="done")
    db.update("cases", ctx.case["id"], {"status": "sources_ready", "updated_at": time.time()})


class _ManualCtx:
    """D-090: the few parts of a research context that Claude's web fetch needs, for a link added on the Sources page."""
    id = None
    provider = None

    def __init__(self, case: dict):
        self.case = case
        self.settings = {**DEFAULT_SETTINGS, **json.loads(case.get("settings_json") or "{}")}
        self.state: dict = {}
        self.terms = case_terms(case)

    def log(self, level: str, msg: str):
        pass

    def spent(self) -> float:
        from .coding import case_spent
        return case_spent(self.case["id"])

    def budget(self) -> float:
        return float(self.settings["budget_usd"])


def ingest_manual(case_id: int, kind: str, payload: dict) -> int:
    """Optional supplements: a URL, an uploaded file, or pasted text."""
    case = db.q1("SELECT * FROM cases WHERE id=?", (case_id,))
    terms = case_terms(case)
    if kind == "url":
        meta = {"url": payload["url"], "origin": "manual_url", "found_via": "added by user"}
        try:
            res = fetch_url(payload["url"])
            meta.update(res)
            ex = extract_file(res["path"]) if res["content_type"] == "application/pdf" else extract_html(open(res["path"], "rb").read(), res["final_url"])
            bad = unusable_page(ex)
            if bad:
                raise FetchError(bad)
            return save_source(case_id, meta, ex, "ok", terms=terms)
        except FetchError as e:
            # D-090 (item 2): a link the researcher added also gets Claude's web fetch when our download fails, within the
            # same per-case count and budget as during research
            mctx = _ManualCtx(case)
            got = claude_fetch_fallback(mctx, payload["url"], {k: v for k, v in meta.items() if k in (
                "url", "origin", "found_via", "title")}, str(e))
            if got:
                row = db.q1("SELECT id FROM sources WHERE case_id=? ORDER BY id DESC LIMIT 1", (case_id,))
                return row["id"]
            if got == 0:  # Claude's fetch was tried and failed: the source was saved as failed there
                row = db.q1("SELECT id FROM sources WHERE case_id=? ORDER BY id DESC LIMIT 1", (case_id,))
                return row["id"]
            return save_source(case_id, meta, None, "failed", str(e))
    if kind == "file":
        meta = {"url": "", "title": payload.get("title") or payload["filename"], "origin": "upload",
                "found_via": f"uploaded file: {payload['filename']}", "path": payload["path"],
                "content_type": payload.get("content_type", "")}
        try:
            ex = extract_file(payload["path"])
        except Exception as e:
            return save_source(case_id, meta, None, "failed", f"could not read file: {e}")
        if payload.get("url"):
            meta["url"] = payload["url"]
        return save_source(case_id, meta, ex, "ok", terms=terms)
    if kind == "text":
        meta = {"url": payload.get("url", ""), "title": payload.get("title") or "Pasted text", "origin": "paste",
                "found_via": "pasted by user", "published": payload.get("published", "")}
        return save_source(case_id, meta, extract_text_plain(payload["text"]), "ok", terms=terms)
    raise ValueError(kind)
