"""D-090: source quality — read by incident check not title score, routine government business skipped, headline copies
limited, anti-bot / empty pages treated as failed downloads, manual links get Claude's fetch, body-only links, source
type by web address. Run:  python -m tests.test_source_quality   (offline; no network, no paid call)"""
from __future__ import annotations

import time

import tests.test_model_rows as base

check, PASS, FAIL, TMP = base.check, base.PASS, base.FAIL, base.TMP


def main():
    from app import db, ingest, research, server
    db.conn()
    server.bootstrap_schema()

    print("[6] source type by web address")
    cs = ingest.classify_source
    for url, title, want in (
            ("https://www.smdailyjournal.com/news/local/x", "San Mateo County promises to learn", "media"),
            ("https://www.smcgov.org/ceo/news/lessons", "Lessons from the Tsunami Warning", "government"),
            ("https://sanmateo.courts.ca.gov/system/files/report.pdf", "Grand jury report", "legal"),
            ("https://news.ycombinator.com/item?id=1", "Tsunami Warning for Northern California", "other"),
            ("https://www.facebook.com/x", "post", "other"),
            ("https://berkeleyca.gov/files/aar.pdf", "2024 Tsunami Warning: After Action Report", "aar"),
            ("https://keyt.com/news/2024/12/06/x", "What to know", "media"),
            ("https://www.weather.gov/x", "Tsunami", "government"),
            ("https://www.countyofsb.org/news", "County news", "government"),
            ("https://geology.example.edu/paper", "Tsunami study", "academic")):
        check(f"6 {url.split('/')[2]} → {want}", cs(url, title) == want, cs(url, title))

    print("\n[1] routine government business")
    terms = research.case_terms({"name": "Tsunami Warning and Erroneous All-Clear", "location": "San Mateo County, California",
                                 "date_text": "2024-12-05"})
    for title, url, want in (("Highway 1 road repair schedule", "https://smcgov.org/pw/road-repair", True),
                             ("Half Moon Bay Approves Interim Objective Design Standards", "https://x.com/hmb", True),
                             ("Planning Commission agenda December 2024", "https://smcgov.org/agenda", True),
                             ("Request for proposals: radio maintenance", "https://smcgov.org/rfp", True),
                             ("Board minutes: tsunami warning review", "https://smcgov.org/minutes", False),
                             ("Tsunami evacuation road closures lifted", "https://smcgov.org/news", False),
                             ("County Urges Residents to Be Prepared Following Tsunami Warning", "https://smcgov.org/n", False)):
        check(f"1 routine={want}: {title}", research.routine_business(title, url, terms) is want)

    print("\n[2] headline copies, unusable pages, links")
    k = research._title_key
    check("2a wire copies with different site suffixes share one headline key",
          k("What to know about Northern California's rare tsunami warning - KESQ") ==
          k("What to know about Northern California’s rare tsunami warning | myMotherLode.com") ==
          k("What to know about Northern California's rare tsunami warning"))
    check("2b short or generic titles are never grouped", k("Tsunami") == "" and k("Watch CBS News") == "")
    page = lambda title, text: {"title": title, "pages": [{"paragraphs": [text]}]}
    check("2c anti-bot page detected", research.unusable_page(page("One moment, please...", "Please wait while your "
                                                                    "request is being verified")).startswith("anti-bot"))
    check("2d nearly empty page detected", research.unusable_page(page("x", "Loading")).startswith("nearly empty"))
    check("2e a short real notice is kept", research.unusable_page(page("Kerr County update", "Kerr County officials "
                                                                       "released an update on the July 4 flood response.")) == "")
    html = (b"<html><body><nav><a href='https://cbsnews.com/60-minutes/'>60 Minutes</a></nav><header>"
            b"<a href='https://x.org/cbs-reports'>CBS Reports</a></header><article><p>The county released "
            b"<a href='https://smcgov.org/report.pdf'>its review report</a> and posted on "
            b"<a href='https://www.facebook.com/smc'>Facebook</a>.</p><p>More text about the tsunami warning here.</p>"
            b"</article><footer><a href='https://x.org/about-us'>About us</a></footer></body></html>")
    links = [l["url"] for l in ingest.extract_html(html, "https://news.example.com/a")["links"]]
    check("2f only links in the page body are followed; menus, headers, footers and social links are not",
          links == ["https://smcgov.org/report.pdf"], links)

    print("\n[1+2] fetch order and limits (no download)")
    cid = server.create_case({"name": "Tsunami Warning and Erroneous All-Clear", "location": "San Mateo County, California",
                              "date_text": "2024-12-05"}, {}, None, "search_only", start=False)["id"]
    case = db.q1("SELECT * FROM cases WHERE id=?", (cid,))

    class C:  # the parts of a research context that fetch_candidates uses
        def __init__(s):
            s.case, s.state, s.terms, s.logs = case, {"round": 0}, research.case_terms(case), []
            s.settings = {**research.DEFAULT_SETTINGS, "max_fetch": 60}
        def stage(s, *a): pass
        def check_cancel(s): pass
        def check_limits(s, *a): pass
        def limit(s, m): raise research.Budget(m)
        def log(s, lvl, m): s.logs.append(m)
    ctx = C()
    got = []
    orig = research.fetch_one
    research.fetch_one = lambda c_, url, meta: got.append(url) or 1
    try:
        cands = [
            {"url": "https://keyt.com/a", "title": "What to know about Northern California's rare tsunami warning - KEYT", "identity_score": 0.5},
            {"url": "https://kesq.com/a", "title": "What to know about Northern California's rare tsunami warning - KESQ", "identity_score": 0.5},
            {"url": "https://kob.com/a", "title": "What to know about Northern California's rare tsunami warning | KOB", "identity_score": 0.5},
            {"url": "https://www.smcgov.org/ceo/news/county-urges", "title": "County Urges Residents to Be Prepared Following Tsunami Warning", "identity_score": 0.1},
            {"url": "https://www.sfchronicle.com/bayarea/article/mistaken-message", "title": "Mistaken message on tsunami danger sent to thousands", "identity_score": 0.225},
            {"url": "https://smcgov.org/pw/road-repair", "title": "Highway 1 road repair schedule", "identity_score": 0.05},
        ]
        research.fetch_candidates(ctx, [dict(c, snippet="") for c in cands])
    finally:
        research.fetch_one = orig
    check("1a low pre-download scores are no longer rejected (county release 0.1, Chronicle 0.225 are read)",
          "https://www.smcgov.org/ceo/news/county-urges" in got and "https://www.sfchronicle.com/bayarea/article/mistaken-message" in got, got)
    check("1b official sites are read first", got and got[0] == "https://www.smcgov.org/ceo/news/county-urges", got)
    check("1c routine government business is not read, and the log says so",
          "https://smcgov.org/pw/road-repair" not in got and any("routine government business" in m for m in ctx.logs))
    check("2g at most 2 copies of one headline are read, and the log says so",
          sum(u in got for u in ("https://keyt.com/a", "https://kesq.com/a", "https://kob.com/a")) == 2
          and any("further copies" in m for m in ctx.logs), got)

    print("\n[2] links added by hand")
    calls = []
    orig_f, orig_c = research.fetch_url, research.claude_fetch_fallback
    p = TMP / "challenge.html"
    p.write_bytes(b"<html><head><title>One moment, please...</title></head><body><p>Please wait while your request is "
                  b"being verified...</p></body></html>")
    research.fetch_url = lambda u: {"final_url": u, "content_type": "text/html", "path": str(p), "status": 200}
    research.claude_fetch_fallback = lambda c_, url, meta, err: calls.append((type(c_).__name__, url, err)) or None
    try:
        sid = research.ingest_manual(cid, "url", {"url": "https://emergency.smccd.info/2024/12/x/"})
    finally:
        research.fetch_url, research.claude_fetch_fallback = orig_f, orig_c
    s = db.q1("SELECT * FROM sources WHERE id=?", (sid,))
    check("2h an anti-bot page from a link you add is a failed download, offered to Claude's web fetch",
          calls and calls[0][0] == "_ManualCtx" and "anti-bot" in calls[0][2] and s["fetch_status"] == "failed"
          and "anti-bot" in (s["fetch_error"] or ""), (calls, dict(s)))
    check("2i it is never marked as a duplicate of another empty page", s["duplicate_of"] is None)
    print("\n[3] what happened")
    from app import incident_check as ic
    c3 = {"name": "Tsunami Warning and Erroneous All-Clear", "location": "San Mateo County, California",
          "date_text": "2024-12-05", "details": "NWS tsunami warning; San Mateo County residents got a mistaken all-clear message"}
    t = research.description_templates(c3)
    check("3a the description becomes one extra search query, with the year",
          len(t) == 1 and t[0][1].startswith("NWS tsunami warning") and t[0][1].endswith("2024"), t)
    check("3b no description → no extra query", research.description_templates({**c3, "details": ""}) == [])
    head = ic.build_prompt(c3, [], {})
    check("3c the incident check is told what happened, and its rules say how to use it",
          "WHAT HAPPENED (researcher's description): NWS tsunami warning" in head and "WHAT HAPPENED" in ic.SYSTEM)
    check("3d a changed description is a new incident-check identity (cache)", ic._identity(c3) != ic._identity({**c3, "details": "x"}))
    js = open(base.ROOT / "web" / "app.js").read()
    check("3e the field is visible on the form (not folded away), with an example", 'id="f_details" rows="2" placeholder=' in js
          and '<details style="margin-top:10px" class="single-only">' not in js)

    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("FAILED:\n  " + "\n  ".join(FAIL))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
