"""D-064: relevance and memory fixes found in the owner's first real batch. Run:  python -m tests.test_relevance_aliases
Offline. Reproduces the "2021 Texas Amber Alert (Chucky)" and "Oroville Dam" problems:
  F1 years / state names are not name words; F2 automatic aliases only from distinctive name words;
  F3 'Analyze whole batch' skips cases whose research is paused; F4 PDF memory guards; F5 at most 3 passages per
  source per variable (and the analysis / evidence versions say so)."""
from __future__ import annotations

import json
import os
import socket
import sys
import tempfile
import time
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="wfdrel_"))
os.environ["WFD_DATA_DIR"] = str(TMP / "data")
for k in ("ANTHROPIC_API_KEY", "TAVILY_API_KEY", "BRAVE_API_KEY", "OPENAI_API_KEY", "OPENAI_BASE_URL", "WFD_TEST_FIXTURE",
          "EMBEDDING_MODEL"):
    os.environ.pop(k, None)
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
PASS, FAIL = [], []
_real = socket.socket.connect


def _guard(self, addr):
    host = addr[0] if isinstance(addr, tuple) else str(addr)
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise OSError("network blocked in tests")
    return _real(self, addr)


socket.socket.connect = _guard


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("  PASS " if cond else "  FAIL ") + name + ("" if cond else f"  -- {detail}"))


class H:
    user = "researcher1"


def r(title, url, snippet=""):
    return {"title": title, "url": url, "snippet": snippet}


def main():
    from app import db, research, server
    from app.search import expansion as ex
    db.conn()
    server.bootstrap_schema()

    print("[F1] name words vs place words")
    chucky = {"name": "2021 Texas Amber Alert (Chucky)", "location": "TX", "date_text": "1/29/2021"}
    t = research.case_terms(chucky)
    check("1 the year is not a name word; 'Texas' is a place word", t["name"] == ["amber", "chucky"] and "texas" in t["loc"], t)
    check("2 a state code in the location counts as the state's name (TX → texas)",
          "texas" in research.case_terms({"name": "Uvalde Shooting Alert", "location": "TX", "date_text": "2022"})["loc"])
    check("3 the state stays a name word when it would leave fewer than two words (Texas Blue Alert)",
          research.case_terms({"name": "Texas Blue Alert", "location": "TX", "date_text": "2024"})["name"] == ["texas", "blue"])
    check("4 multi-word states are recognised (West Virginia, North Carolina)",
          research.case_terms({"name": "Hurricane Helene (North Carolina)", "location": "Yancey County, NC",
                               "date_text": "2024"})["name"] == ["hurricane", "helene"])
    winter = "After Action Report February 2021 Winter Storm Texas Department of Emergency Management"
    s_old_like = research.identity_score(winter, {**t, "name": ["2021", "texas", "amber", "chucky"], "loc": []})[0]
    s_new = research.identity_score(winter, t)[0]
    real = research.identity_score("Texas DPS issues Amber Alert featuring Chucky doll by mistake (January 2021)", t)[0]
    check("5 the unrelated Texas winter-storm report no longer counts as 'relevant' (< 0.6) and ranks far below a real source",
          s_new < 0.6 and real >= 0.9 and s_new < s_old_like, (s_old_like, s_new, real))
    check("6 Marshall Fire (no state in name) is unchanged", research.case_terms(
        {"name": "Marshall Fire", "location": "Boulder County, Colorado", "date_text": "2021"})["name"] == ["marshall", "fire"])

    print("[F2] automatic aliases only from distinctive name words")
    res = [r("Texas Department of Public Safety Amber Alert Chucky", "https://a.com/1"),
           r("Texas Department of Public Safety apologizes for Chucky Amber Alert", "https://b.com/2"),
           r("Chucky Doll Amber Alert sent by Texas DPS", "https://c.com/3"),
           r("Chucky Doll in Texas Amber Alert", "https://d.com/4"),
           r("Texas DPS Chucky Amber Alert", "https://e.com/5")]
    for x in res:
        x["identity_score"] = 0.9
    kws = ex.discover_keywords(res, t)
    anch = [k["term"] for k in kws if k["anchored"]]
    check("7 'Texas Department' / 'Texas DPS' are not aliases (state name)",
          not any(a.lower().startswith("texas") for a in anch), kws)
    check("8 'Chucky Doll' (distinctive name word) can still be an alias", "Chucky Doll" in anch, kws)
    oro = research.case_terms({"name": "Oroville Dam", "location": "Butte County, Oroville, CA", "date_text": "2/12/2017"})
    res2 = [r("Butte County Sheriff evacuation Oroville Dam Spillway", "https://a.com/1"),
            r("Oroville Dam Spillway damage Butte County", "https://b.com/2"),
            r("Dam Spillway Damage Butte County evacuations Oroville", "https://c.com/3"),
            r("Oroville Dam Spillway crisis Butte County", "https://d.com/4")]
    for x in res2:
        x["identity_score"] = 0.9
    anch2 = [k["term"] for k in ex.discover_keywords(res2, oro) if k["anchored"]]
    check("9 'Butte County' (location only), 'Dam Spillway' and 'Damage' (generic 'dam') are not aliases",
          not any(a in ("Butte County", "Dam Spillway", "Damage", "Butte County Sheriff") for a in anch2), anch2)
    # D-070 (tightened): 'Oroville Dam Spillway' adds only a place word ('oroville' is also the location) and generic
    # words, so it is not an automatic alias either; the incident name itself already matches such sources
    check("10 'Oroville Dam Spillway' (place word + generic words only) is not an automatic alias (D-070)",
          not any(a.lower().startswith("oroville") for a in anch2), anch2)
    camp = "A Case Study of the Camp Fire Butte County 2018 evacuation warnings Paradise"
    check("11 with the fix the Camp Fire report is not a 'name 100%' match for Oroville Dam",
          "name 100%" not in research.identity_score(camp, oro)[1], research.identity_score(camp, oro))
    ahr = research.case_terms({"name": "Ahr valley flood", "location": "germany Ahr valley", "date_text": "2021"})
    res3 = [r("Ahrtal Flutkatastrophe", "https://a.de/1"), r("Ahrtal Hochwasser", "https://b.de/2"),
            r("Ahrweiler Ahrtal", "https://c.de/3"), r("Ahrweiler Warnung", "https://d.de/4")]
    for x in res3:
        x["identity_score"] = 0.9
    anch3 = [k["term"] for k in ex.discover_keywords(res3, ahr) if k["anchored"]]
    check("12 the D-043 case still works: Ahrtal / Ahrweiler ← Ahr", "Ahrtal" in anch3 and "Ahrweiler" in anch3, anch3)

    print("[F3] Analyze whole batch skips paused research")
    out = server.api_new_batch(H(), {"name": "B", "rows": [{"name": "Camp Fire", "location": "CA", "date_text": "2018"},
                                                          {"name": "Carr Fire", "location": "CA", "date_text": "2018"}],
                                     "run_mode": "search_only", "start": False})
    a, b = out["case_ids"]
    for cid, st in ((a, "needs_input"), (b, "done")):
        db.insert("jobs", {"case_id": cid, "kind": "research", "stage": "fetch", "status": st, "progress": 50,
                           "message": "Interrupted by a server restart during 'fetch'." if st == "needs_input" else "",
                           "created_at": time.time(), "updated_at": time.time()})
        sid = db.insert("sources", {"case_id": cid, "url": f"https://x.org/{cid}", "final_url": f"https://x.org/{cid}",
                                    "title": "t", "fetch_status": "ok", "relevance_status": "relevant", "excluded": 0,
                                    "origin": "search", "retrieved_at": time.time()})
        db.insert("passages", {"id": f"S{sid}-P1", "case_id": cid, "source_id": sid, "seq": 1, "page": None, "para": 1,
                               "text": "Some usable passage text about the incident and the warning."})
    try:
        res = server.api_batch_analyze(H(), out["id"], {"coding_mode": "single", "providers": ["anthropic"]})
    except Exception as e:  # no API key configured offline: the skip decision is what matters
        res = {"error": str(e)}
    sk = {x["id"]: x["why"] for x in (res.get("skipped") or [])}
    check("13 a case whose research is paused / waiting is skipped with the reason",
          "paused" in sk.get(a, ""), res)
    check("14 a case whose research finished is not skipped for that reason", "paused" not in sk.get(b, ""), res)

    print("[F4] PDF memory guards")
    from app import ingest
    big = TMP / "big.pdf"
    big.write_bytes(b"%PDF-1.4\n" + b"0" * (ingest.PDF_MAX_BYTES + 10))
    try:
        ingest.extract_pdf(big)
        check("15 a PDF over the size limit is refused before reading", False, "no error")
    except ingest.FetchError as e:
        check("15 a PDF over the size limit is refused before reading, with a clear message", "too large" in str(e), e)
    check("16 page and OCR limits are set", ingest.PDF_MAX_PAGES == 300 and ingest.OCR_MAX_PAGES == 30)
    pdfs = os.environ.get("WFD_TEST_PDFS")
    sample = next(Path(pdfs).glob("*.pdf"), None) if pdfs else None
    if sample:
        old = ingest.PDF_MAX_PAGES
        ingest.PDF_MAX_PAGES = 2
        try:
            ex2 = ingest.extract_pdf(sample)
            check("17 pages beyond the limit are not read and the source says so",
                  ex2["n_pages"] <= 2 and ("only the first 2" in ex2["ocr_status"] or ex2["n_pages"] < 2), ex2["ocr_status"])
        finally:
            ingest.PDF_MAX_PAGES = old

    print("[F5] at most 3 passages per source per variable")
    from app import coding
    case = db.q1("SELECT * FROM cases WHERE id=?", (b,))
    s_big = db.insert("sources", {"case_id": b, "url": "https://big.org", "final_url": "https://big.org", "title": "Huge report",
                                  "fetch_status": "ok", "relevance_status": "relevant", "excluded": 0, "origin": "search",
                                  "retrieved_at": time.time()})
    for i in range(30):
        db.insert("passages", {"id": f"S{s_big}-P{i + 1}", "case_id": b, "source_id": s_big, "seq": i + 1, "page": i + 1, "para": 1,
                               "text": f"Evacuation warning alert sirens residents notified late warning failure {i}"})
    s_small = db.insert("sources", {"case_id": b, "url": "https://small.org", "final_url": "https://small.org",
                                    "title": "Small", "fetch_status": "ok", "relevance_status": "relevant", "excluded": 0,
                                    "origin": "search", "retrieved_at": time.time()})
    for i in range(5):
        db.insert("passages", {"id": f"S{s_small}-P{i + 1}", "case_id": b, "source_id": s_small, "seq": i + 1, "page": 1, "para": i + 1,
                               "text": f"The county sent an evacuation warning by wireless emergency alert {i}"})
    fields = [f for f in coding.schema_for_case(case)["fields"] if f.get("field_class") in coding.MODEL_CLASSES
              and not f.get("rule_missing")][:6]
    _, pmap, _, per_var = coding.build_batches(b, fields, {"passages_per_variable": 8, "max_passages_per_call": 40})
    srcmap = {p["id"]: p["source_id"] for p in db.q("SELECT id, source_id FROM passages WHERE case_id=?", (b,))}
    worst = max(max([sum(1 for pid in ids if srcmap.get(pid) == s) for s in (s_big, s_small)] or [0])
                for ids in per_var.values())
    check("18 no variable gets more than 3 passages from one source", worst <= 3 and any(per_var.values())
          and all(pid for ids in per_var.values() for pid in ids), per_var)
    check("19 the freed places go to other sources", any(any(srcmap.get(pid) == s_small for pid in ids)
                                                         for ids in per_var.values()), per_var)
    spec = db.q1("SELECT batching_json FROM analysis_specs WHERE id=?", (coding.analysis_spec("cb", {}),))
    check("20 the analysis version records the per-source limit (new analysis version)",
          '"max_passages_per_source": 3' in spec["batching_json"], spec)

    print("[F6] time limit counts working time, not time spent waiting for the researcher")
    jid = db.insert("jobs", {"case_id": a, "kind": "research", "stage": "identify", "status": "needs_input", "progress": 5,
                             "state_json": json.dumps({"done": ["identify"], "started": time.time() - 3600,
                                                       "active_seconds": 120.0}),
                             "created_at": time.time() - 3600, "updated_at": time.time()})
    ctx = research.Ctx(db.q1("SELECT * FROM jobs WHERE id=?", (jid,)))
    check("21 a job that waited an hour after 2 working minutes has used ~2 minutes, not 60",
          1.9 < ctx.elapsed_min() < 2.5, ctx.elapsed_min())
    try:
        ctx.check_limits("search")
        check("22 it does not hit the 20-minute time limit", True)
    except research.Budget as e:
        check("22 it does not hit the 20-minute time limit", False, e)
    ctx.save()
    st = json.loads(db.q1("SELECT state_json FROM jobs WHERE id=?", (jid,))["state_json"])
    check("23 working time is saved for the next resume", 119 < st["active_seconds"] < 150, st)

    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("FAILED:", FAIL)
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
