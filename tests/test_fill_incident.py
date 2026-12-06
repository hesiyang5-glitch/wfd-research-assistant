"""D-089: fill places left empty by the limits; this-incident sources first. Run:  python -m tests.test_fill_incident
Offline reconstruction of case #78: a huge general-background guide and a long report fill the first candidates, the
limits reject most of them, and the incident's own news reports rank lower."""
from __future__ import annotations

import time
from collections import Counter

import tests.test_model_rows as base

check, PASS, FAIL = base.check, base.PASS, base.FAIL


def main():
    from app import coding, db, server
    db.conn()
    server.bootstrap_schema()
    F = {f["name"]: f for f in coding.active_schema()["fields"]}
    ft = F["FAILURE_TYPE"]
    words = "failure type technical organizational process message design geotargeting timing channel composite"

    def make(name, labels=True):
        cid = server.create_case({"name": name, "location": "San Mateo County, CA", "date_text": "2024-12-05"}, {}, None,
                                 "search_only", start=False)["id"]
        def src(title, stype, label, texts):
            sid = db.insert("sources", {"case_id": cid, "url": f"https://{title}.x/", "final_url": f"https://{title}.x/",
                                        "title": title, "fetch_status": "ok", "relevance_status": "relevant",
                                        "excluded": 0, "origin": "search", "source_type": stype,
                                        "incident_label": label if labels else None, "retrieved_at": time.time()})
            for i, t in enumerate(texts):
                db.insert("passages", {"id": f"S{sid}-P{i + 1}", "case_id": cid, "source_id": sid, "seq": i + 1,
                                       "page": 1, "para": i + 1, "text": t})
            return sid
        g = src("guide", "government", "background", [f"{words} {words} guidance appendix {i}" for i in range(60)])
        m = src("manual", "government", "background", [f"{words} {words} manual section {i}" for i in range(40)])
        r = src("berkeley", "aar", "this_incident", [f"{words} {words} Berkeley finding {i}" for i in range(30)])
        news = [src(f"news{n}", "media", "this_incident",
                    [f"In San Mateo County the evacuation caused gridlock on Highway 1 and residents said the warning failure was confusing {n}.{j}"
                     for j in range(2)]) for n in range(3)]
        return cid, {"guide": g, "manual": m, "berkeley": r, "news": set(news)}

    settings = {**coding.DEFAULT_SETTINGS}
    cid, ids = make("Tsunami warning")
    src_of = {p["id"]: p["source_id"] for p in db.q("SELECT id, source_id FROM passages WHERE case_id=?", (cid,))}
    diag = []
    _, _, _, per = coding.build_batches(cid, [ft], settings, diag)
    sel = per[ft["name"]]
    k = int(settings.get("passages_per_variable", 8))
    check("1 all places are filled", len(sel) == k, (len(sel), k))
    news_sel = [p for p in sel if src_of[p] in ids["news"]]
    check("2 the incident's own reports get places, spread over sources (3 news reports + Berkeley)", len({src_of[p] for p in news_sel}) == 3 and len(news_sel) >= 3, sel)
    c = Counter(src_of[p] for p in sel)
    check("3 per-source limit still holds (≤3)", max(c.values()) <= 3)
    check("4 background limit still holds (≤2)", c[ids["guide"]] + c[ids["manual"]] <= 2)
    whys = Counter(d["why"] for d in diag if d["selected"])
    check("5 diagnostics say why", whys["selected (about this incident)"] >= 4, whys)

    saved = (coding.INCIDENT_PRIORITY_SLOTS, coding.FILL_SEARCH_DEPTH)
    coding.INCIDENT_PRIORITY_SLOTS, coding.FILL_SEARCH_DEPTH = 0, 4  # = behaviour before D-089 (no fill, no priority)
    try:
        _, _, _, old = coding.build_batches(cid, [ft], settings)
    finally:
        coding.INCIDENT_PRIORITY_SLOTS, coding.FILL_SEARCH_DEPTH = saved
    check("6 before the fix: places left empty and fewer incident reports (reproduces #78)",
          len(old[ft["name"]]) < k and len({src_of[p] for p in old[ft["name"]] if src_of[p] in ids["news"]}) < 3, old[ft["name"]])

    cid2, ids2 = make("Tsunami warning 2", labels=False)
    _, _, _, p2 = coding.build_batches(cid2, [ft], settings)
    check("7 a case without incident-check labels still gets all places filled", len(p2[ft["name"]]) == k)
    src2 = {p["id"]: p["source_id"] for p in db.q("SELECT id, source_id FROM passages WHERE case_id=?", (cid2,))}
    check("8 without labels the per-source limit still holds", max(Counter(src2[p] for p in p2[ft["name"]]).values()) <= 3)
    check("9 diagnostics record only candidates actually looked at", len([d for d in diag]) <= k * coding.FILL_SEARCH_DEPTH)
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("FAILED:\n  " + "\n  ".join(FAIL))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
