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

    print("\n[4] kinds of sources: present / still missing")
    c4 = server.create_case({"name": "Tsunami Warning", "location": "San Mateo County, California", "date_text": "2024-12-05"},
                            {}, None, "search_only", start=False)["id"]

    def src(title, url, stype, label, texts):
        sid = db.insert("sources", {"case_id": c4, "url": url, "final_url": url, "title": title, "fetch_status": "ok",
                                    "relevance_status": "relevant", "excluded": 0, "origin": "search", "source_type": stype,
                                    "incident_label": label, "retrieved_at": time.time()})
        for i, t in enumerate(texts):
            db.insert("passages", {"id": f"S{sid}-P{i + 1}", "case_id": c4, "source_id": sid, "seq": i + 1, "page": 1,
                                   "para": i + 1, "text": t})
        return sid
    a = src("Residents confused by tsunami alert", "https://ktvu.com/a", "media", "this_incident",
            ['The alert said "Tsunami warning: move to higher ground immediately" and many residents left.'])
    src("County planning guide", "https://smcgov.org/guide", "government", "background", ["General planning text."])
    src("Wrong event", "https://kesq.com/x", "media", "different_incident", ["Another event."])
    chk = {c["key"]: c for c in research.source_checklist(c4)}
    check("4a the alert's wording is recognised in a this-incident report", chk["alert_text"]["present"]
          and chk["alert_text"]["sources"] == [a])
    check("4b one news report is not enough for 'local news' (needs two)", not chk["local_news"]["present"])
    check("4c background and other-incident sources do not count",
          not chk["issuer_statement"]["present"] and not chk["review"]["present"])
    src("County Urges Residents to Be Prepared Following Tsunami Warning", "https://smcgov.org/n", "government",
        "this_incident", ["The county held a town hall to share lessons learned."])
    src("Half Moon Bay residents describe gridlock", "https://hmbreview.com/a", "media", "this_incident", ["Traffic."])
    chk = {c["key"]: c for c in research.source_checklist(c4)}
    check("4d county news release, two news reports and a follow-up are now present",
          chk["issuer_statement"]["present"] and chk["local_news"]["present"] and chk["follow_up"]["present"]
          and not chk["review"]["present"])
    sent = []
    orig_g, orig_f = research.gather, research.fetch_candidates
    research.gather = lambda c_, templates, rnd: sent.extend(templates) or []
    research.fetch_candidates = lambda c_, found, via: 0

    class C4:
        def __init__(s):
            s.case = db.q1("SELECT * FROM cases WHERE id=?", (c4,))
            s.settings, s.state, s.provider, s.logs = {**research.DEFAULT_SETTINGS}, {"round": 0}, object(), []
        def log(s, lvl, m): s.logs.append(m)
        def save(s, **k): pass
    try:
        research.missing_types_round(C4())
    finally:
        research.gather, research.fetch_candidates = orig_g, orig_f
    check("4e one targeted search for each missing kind only (here: the review)",
          [p for p, _ in sent] == ["missing: review"] and "after-action" in sent[0][1], sent)
    js = open(base.ROOT / "web" / "app.js").read()
    check("4f the Sources page shows the checklist", "srcChecklist" in js and "/source_checklist" in js)

    print("\n[5] a zipped folder of files")
    import io
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("Case 77/notes/Town hall notes.txt", "San Mateo County held a town hall about the 5 December tsunami "
                                                         "warning. Residents said the alert was confusing.")
        z.writestr("Case 77/photo.jpg", b"\xff\xd8\xff")
        z.writestr("__MACOSX/._x.txt", "junk")
        z.writestr("../../evil.txt", "Path traversal attempt text that is long enough to be read as a passage.")
    r = server._add_zip(base.H(), c4, buf.getvalue(), "Case 77.zip")
    names = sorted(x["title"] for x in r["added"])
    check("5a readable files become sources; other files are listed as skipped", len(r["added"]) == 2
          and r["skipped"] == ["Case 77/photo.jpg"], r)
    check("5b archive paths are never used on disk (flattened names)", all(x["fetch_status"] == "ok" for x in r["added"])
          and names == ["Town hall notes", "evil"], names)
    fv = db.q1("SELECT found_via FROM sources WHERE id=?", (r["added"][0]["id"],))["found_via"]
    check("5c each source says which uploaded folder and file it came from", "uploaded folder: Case 77.zip" in fv, fv)
    try:
        server._add_zip(base.H(), c4, b"not a zip", "x.zip")
        check("5d a broken archive is refused", False)
    except server.ApiError:
        check("5d a broken archive is refused", True)

    print("\n[relevance score] the word score never drops a source on its own")
    from app import incident_check as ic
    c5 = server.create_case({"name": "Tsunami Warning", "location": "San Mateo County, California", "date_text": "2024"},
                            {}, None, "search_only", start=False)["id"]
    long_low = db.insert("sources", {"case_id": c5, "url": "https://smccd.edu/a", "final_url": "https://smccd.edu/a",
                                     "title": "Alert cancelled", "fetch_status": "ok", "relevance_status": "irrelevant",
                                     "relevance_reason": "name 0%", "excluded": 0, "origin": "search", "text_chars": 2400,
                                     "n_passages": 3, "retrieved_at": time.time()})
    short_low = db.insert("sources", {"case_id": c5, "url": "https://x.com/nav", "final_url": "https://x.com/nav",
                                      "title": "60 Minutes", "fetch_status": "ok", "relevance_status": "irrelevant",
                                      "excluded": 0, "origin": "followed_link", "text_chars": 120, "n_passages": 1,
                                      "retrieved_at": time.time()})
    ids = [x["id"] for x in ic.pending_sources(c5)]
    check("R1 a low-scored source with real text is sent to the incident check; a near-empty one is not",
          long_low in ids and short_low not in ids, ids)
    ic._store(db.q1("SELECT * FROM sources WHERE id=?", (long_low,)),
              {"label": "this_incident", "reason": "college district notice of the cancelled warning", "quote": "q"}, "m")
    r = db.q1("SELECT relevance_status, relevance_reason FROM sources WHERE id=?", (long_low,))
    check("R2 found to be about this incident → used, with the reason recorded",
          r["relevance_status"] == "relevant" and "incident check" in r["relevance_reason"], dict(r))

    print("\n[7] coverage of the researchers' sources (tool)")
    from tools import source_coverage as sc
    data = {"1": {"found": ["https://www.sfchronicle.com/bayarea/article/mistaken-message-1", "https://ktvb.com/x"],
                  "sources": [{"id": 5, "url": "https://ktvb.com/x", "final_url": "https://www.ktvb.com/x", "title":
                               "Idaho flood alert went out late", "fetch_status": "ok", "relevance_status": "relevant",
                               "excluded": 0, "cited": True},
                              {"id": 6, "url": "https://berkeleyca.gov/aar.pdf", "title": "2024 Tsunami Warning: After "
                               "Action Report & Community Survey", "fetch_status": "ok", "relevance_status": "relevant",
                               "excluded": 1}]}}
    refs = {"1": ["KTVB7.pdf", "https://sfchronicle.com/bayarea/article/mistaken-message-1",
                  "Berkeley 2024 Tsunami Warning After Action Report.pdf", "KPCW2.pdf"]}
    rows = {r["reference"]: r for r in sc.coverage(refs, data)}
    check("7a an outlet file name matches the outlet's site; read, kept and cited", rows["KTVB7.pdf"]["kept"]
          and rows["KTVB7.pdf"]["cited"])
    check("7b found in search but never read", rows["https://sfchronicle.com/bayarea/article/mistaken-message-1"]["found"]
          and not rows["https://sfchronicle.com/bayarea/article/mistaken-message-1"]["read"])
    check("7c a document title matches; read but not kept (excluded)",
          rows["Berkeley 2024 Tsunami Warning After Action Report.pdf"]["read"]
          and not rows["Berkeley 2024 Tsunami Warning After Action Report.pdf"]["kept"])
    check("7d a reference the tool never saw counts as missing", not rows["KPCW2.pdf"]["found"])
    sm = sc.summary(list(rows.values()))
    check("7e summary shares", sm == {"found": 0.75, "read": 0.5, "kept": 0.25, "cited": 0.25, "references": 4}, sm)

    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("FAILED:\n  " + "\n  ".join(FAIL))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
