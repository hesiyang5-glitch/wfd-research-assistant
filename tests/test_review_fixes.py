"""D-101..D-104: fixes from the live-site review of 2026-12-10. Run:  python -m tests.test_review_fixes
Offline, no network, no paid request:
  [1] date checks (two different years, future year, impossible day), API, case page field, batch preview, and the
      identity choice replacing the typed year instead of appending a second one (D-101);
  [2] what a paused batch case waits for (choose the incident vs approve) (D-102);
  [3] the search warning only when it asks something of the researcher; other unreadable pages counted (D-103);
  [4] the gap check counts only passages from sources about this incident (D-104)."""
from __future__ import annotations

import datetime as dt
import json
import time

import tests.test_model_rows as base  # same offline setup (temp data dir, network guard)

check, PASS, FAIL, H = base.check, base.PASS, base.FAIL, base.H


def job(cid, status="done", stage="done", state=None, kind="research", params=None):
    from app import db
    return db.insert("jobs", {"case_id": cid, "kind": kind, "stage": stage, "status": status, "progress": 0,
                              "params_json": json.dumps(params or {}), "state_json": json.dumps(state or {}),
                              "created_at": time.time(), "updated_at": time.time()})


def src(cid, n, ok=True, origin="search", rel="relevant", reason="target year mentioned", label=None, text="x"):
    from app import db
    sid = db.insert("sources", {"case_id": cid, "url": f"https://ex.org/{cid}/{n}", "final_url": f"https://ex.org/{cid}/{n}",
                                "title": f"S{n}", "fetch_status": "ok" if ok else "failed", "relevance_status": rel,
                                "relevance_reason": reason, "excluded": 0, "origin": origin, "incident_label": label,
                                "retrieved_at": time.time()})
    if ok:
        db.insert("passages", {"case_id": cid, "source_id": sid, "seq": 1, "text": text})
    return sid


def main():
    from app import batches, db, research, server
    from app.dates import date_problems, replace_year
    db.conn()
    server.bootstrap_schema()

    print("[1] Dates (D-101)")
    today = dt.date(2026, 12, 10)
    check("1 two different years without a range are flagged", any("two different years" in p for p in
          date_problems("4/7/2021 2017", today)), date_problems("4/7/2021 2017", today))
    for ok in ("2020-2025", "2025-07-03 to 2025-07-05", "July 4, 2025", "2024-12-05", "between 2016 and 2017", "2018/01/13",
               "2021年7月15日", ""):
        check(f"2 no warning for '{ok}'", date_problems(ok, today) == [], date_problems(ok, today))
    check("3 a future year is flagged", any("future" in p for p in date_problems("2027-01-01", today)))
    check("4 an impossible day is flagged (year-month-day and month/day/year)",
          date_problems("2021-02-30", today) and date_problems("13/40/2020", today))
    check("5 a valid but wrong date cannot be caught from the text (documented limit)", date_problems("2018/11/08", today) == [])
    check("6 the chosen year replaces the single typed year", replace_year("4/7/2021", "2017") == ("4/7/2017", True))
    check("7 no year typed: the chosen year is added", replace_year("April 7", "2017") == ("April 7 2017", False))
    check("8 the chosen year already present: nothing changes", replace_year("2017-04-07", "2017") == ("2017-04-07", False))
    check("9 date check API (free, read-only)", server.api_date_check(H(), {"date_text": "4/7/2021 2017"})["problems"])
    c = server.api_new_case(H(), {"name": "Dallas Siren Hack", "location": "Dallas, TX", "date_text": "4/7/2021",
                                  "run_mode": "search_only", "start": False})
    jid = job(c["id"], status="needs_input", stage="identify", state={"awaiting": "identity", "done": []})
    server.api_resume(H(), str(jid), {"identity_year": "2017"})
    row = db.q1("SELECT date_text FROM cases WHERE id=?", (c["id"],))
    check("10 choosing the 2017 incident turns 4/7/2021 into 4/7/2017 (never '4/7/2021 2017')",
          row["date_text"] == "4/7/2017", row)
    log = db.q("SELECT message FROM job_log WHERE job_id=?", (jid,))
    check("11 the date change is logged", any("date changed from '4/7/2021' to '4/7/2017'" in r["message"] for r in log), log)
    bad = server.api_new_case(H(), {"name": "Old case", "date_text": "4/7/2021 2017", "run_mode": "search_only", "start": False})
    check("12 the case page carries the date warning", server.api_case(H(), bad["id"])["date_problems"])
    check("13 a correct date has no warning on the case page", server.api_case(H(), c["id"])["date_problems"] == [])
    parsed = batches.parse_rows("Dallas Siren Hack\tDallas, TX\t4/7/2021 2017\nCamp Fire\tButte County, CA\t11/8/2018", None, None)
    w = [r.get("warning") or "" for r in parsed["rows"]]
    check("14 batch preview warns about the doubled year, not about the good row", "two different years" in w[0] and not w[1], w)

    print("[2] What a paused batch case waits for (D-102)")
    out = server.api_new_batch(H(), {"name": "B", "rows": [{"name": n, "date_text": "2020"} for n in ("A", "B", "C", "D")],
                                     "run_mode": "search_only", "start": False})
    a, b, cc, d = out["case_ids"]
    job(a, "needs_input", "identify", {"awaiting": "identity"})
    job(b, "needs_input", "coding", {"awaiting": "coding_approval"})
    job(cc, "needs_input", "fetch", {})
    job(d, "done")
    ov = batches.batch_overview(db.q1("SELECT * FROM batches WHERE id=?", (out["id"],)))
    check("15 counts by status unchanged", ov["counts"] == {"needs_input": 3, "done": 1}, ov["counts"])
    check("16 reasons: choose the incident / approve / add sources",
          ov["waiting"] == {"identity": 1, "approval": 1, "sources": 1}, ov["waiting"])
    by = {r["id"]: (r["job"] or {}).get("waiting_for") for r in ov["cases"]}
    check("17 each case row says what it waits for", by == {a: "identity", b: "approval", cc: "sources", d: None}, by)
    js = (base.ROOT / "web" / "app.js").read_text(encoding="utf-8")
    check("18 the batch page no longer calls every paused case 'waiting for approval'",
          'needs_input: ["等待批准", "waiting for approval"]' not in js and "choose the incident" in js)

    print("[3] Search warning (D-103)")
    def case_with(n_ok, n_fail, own_fail=0, limits=False):
        k = server.api_new_case(H(), {"name": "S", "date_text": "2024", "run_mode": "search_only", "start": False})["id"]
        job(k, "done", "done", {"done": ["identify", "search", "fetch"], "limits_hit": ["max_fetch"] if limits else []},
            params={"search_only": True})
        for i in range(n_ok):
            src(k, i)
        for i in range(n_fail):
            src(k, 100 + i, ok=False)
        for i in range(own_fail):
            src(k, 200 + i, ok=False, origin="manual_url")
        return server.case_statuses(k)
    s1 = case_with(10, 3)
    check("19 a few unreadable search pages: complete, counted, no warning",
          s1["search"] == "complete" and s1["n_unread"] == 3 and s1["partial_reasons"] == [], s1)
    s2 = case_with(10, 1, own_fail=2)
    check("20 the researcher's own links unreadable: warning", s2["search"] == "partial"
          and s2["partial_reasons"] == ["your_links"] and s2["n_own_unread"] == 2, s2)
    s3 = case_with(2, 5)
    check("21 most pages unreadable: warning", s3["search"] == "partial" and "most_unread" in s3["partial_reasons"], s3)
    s4 = case_with(5, 0, limits=True)
    check("22 a limit stopped the search: warning", s4["search"] == "partial" and s4["partial_reasons"] == ["limits"], s4)
    check("23 the interface explains unreadable pages without a warning badge",
          "pages unreadable" in js and "of your links unreadable" in js)

    print("[4] Gap check counts only sources about this incident (D-104)")
    from app.retrieval import gap_counting_sources
    k = server.api_new_case(H(), {"name": "Gap", "location": "San Mateo County, CA", "date_text": "2024-12-05",
                                  "run_mode": "search_analyze", "start": False})["id"]
    s_this = src(k, 1, label="this_incident")
    s_bg = src(k, 2, label="background")
    s_rel = src(k, 3)
    s_old = src(k, 4, reason="only earlier years mentioned (1960, 1964)")
    s_unc = src(k, 5, rel="uncertain")
    s_own = src(k, 6, origin="upload", rel="uncertain")
    s_uns = src(k, 7, label="unsure")
    got = gap_counting_sources(k)
    check("24 this-incident, own uploads and unlabelled relevant sources count",
          {s_this, s_own, s_rel} <= got, got)
    check("25 background, unsure, other-year-only and unlabelled uncertain sources do not count",
          not ({s_bg, s_old, s_unc, s_uns} & got), got)
    # a long general document with every variable's words: before D-104 it made every variable look covered
    from app.coding import model_coded, schema_for_case
    case = db.q1("SELECT * FROM cases WHERE id=?", (k,))
    fields = [f for f in schema_for_case(case)["fields"] if model_coded(f)]
    general = " ".join(f"{f['name'].replace('_', ' ').lower()} {(f.get('definition') or '')[:200]}" for f in fields)
    k2 = server.api_new_case(H(), {"name": "Gap2", "location": "San Mateo County, CA", "date_text": "2024-12-05",
                                   "run_mode": "search_analyze", "start": False})["id"]
    big = src(k2, 1, label="background", text=general)
    for i in range(1, 30):
        db.insert("passages", {"case_id": k2, "source_id": big, "seq": i + 1, "text": general})
    src(k2, 2, label="this_incident", text="On December 5, 2024 a tsunami warning was issued for the San Mateo County coast.")
    jid2 = job(k2, "running", "gaps", {"done": ["identify", "search", "fetch"]})
    ctx = research.Ctx(db.q1("SELECT * FROM jobs WHERE id=?", (jid2,)))
    gaps = research.stage_gaps(ctx)
    check("26 a background document no longer hides the gaps (most variables weak)", len(gaps) > len(fields) // 2,
          (len(gaps), len(fields)))
    check("27 the log says which passages counted", any("counting only the 1 passages from 1 sources" in r["message"]
          for r in db.q("SELECT message FROM job_log WHERE job_id=?", (jid2,))))
    db.update("sources", big, {"incident_label": "this_incident"})
    gaps2 = research.stage_gaps(research.Ctx(db.q1("SELECT * FROM jobs WHERE id=?", (jid2,))))
    check("28 the same text, when it IS about this incident, covers the variables", len(gaps2) < len(gaps), (len(gaps2), len(gaps)))

    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
