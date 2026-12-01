"""D-072: read-only retrieval diagnostics. Run:  python -m tests.test_retrieval_diagnostics
Offline: for every variable, every candidate passage retrieval scored is recorded with its existing scores (combined
rank score, keyword score, meaning similarity), whether it was selected and why not; which passages each provider
cited; recorded once per evidence version; selection, evidence version and prompts are unchanged; exported to Excel."""
from __future__ import annotations

import io
import json
import time

import tests.test_model_rows as base  # same offline setup (temp data dir, network guard)

check, PASS, FAIL, H = base.check, base.PASS, base.FAIL, base.H


def main():
    import openpyxl
    from app import coding, db, export, server
    db.conn()
    server.bootstrap_schema()
    out = server.api_new_batch(H(), {"name": "D", "rows": [{"name": "Camp Fire", "location": "Butte County, CA",
                                                           "date_text": "2018"}], "run_mode": "search_only", "start": False})
    cid = out["case_ids"][0]
    case = db.q1("SELECT * FROM cases WHERE id=?", (cid,))
    big = db.insert("sources", {"case_id": cid, "url": "https://big.org", "final_url": "https://big.org", "title": "Big",
                                "fetch_status": "ok", "relevance_status": "uncertain", "excluded": 0, "origin": "search",
                                "retrieved_at": time.time()})
    for i in range(12):
        db.insert("passages", {"id": f"S{big}-P{i + 1}", "case_id": cid, "source_id": big, "seq": i + 1, "page": 1,
                               "para": i + 1, "text": f"Evacuation warning alert sirens residents notified late {i}"})
    small = db.insert("sources", {"case_id": cid, "url": "https://s.org", "final_url": "https://s.org", "title": "Small",
                                  "fetch_status": "ok", "relevance_status": "relevant", "excluded": 0, "origin": "search",
                                  "retrieved_at": time.time()})
    for i in range(3):
        db.insert("passages", {"id": f"S{small}-P{i + 1}", "case_id": cid, "source_id": small, "seq": i + 1, "page": 1,
                               "para": i + 1, "text": f"Butte County sent an evacuation warning by wireless emergency alert {i}"})
    settings = {**coding.DEFAULT_SETTINGS}
    fields = [f for f in coding.schema_for_case(case)["fields"] if f.get("field_class") in coding.MODEL_CLASSES
              and not f.get("rule_missing")]
    plain = coding.build_batches(cid, fields, settings)          # without diagnostics
    prep = coding.prepare(case, settings)                         # records diagnostics
    check("1 selection is unchanged by the diagnostics", prep["per_var"] == plain[3])
    rows = db.q("SELECT * FROM retrieval_diagnostics WHERE case_id=? AND snapshot_id=?", (cid, prep["evidence_snapshot_id"]))
    by = {}
    for r in rows:
        by.setdefault(r["variable"], []).append(r)
    check("2 every model-coded variable has diagnostics", set(by) == {f["name"] for f in fields}, len(by))
    ok = all(sorted(r["passage_id"] for r in rs if r["selected"]) == sorted(prep["per_var"][v]) for v, rs in by.items())
    check("3 'selected' rows are exactly the passages sent for that variable", ok)
    some = next(rs for rs in by.values() if any(r["passage_id"] for r in rs))
    check("4 existing scores are reused (combined rank score, keyword score, meaning similarity)",
          all(r["fused"] is not None and r["bm25"] is not None and r["semantic"] is not None for r in some if r["passage_id"]))
    cut = [r for r in rows if r["why"].startswith("not selected: 3 passages")]
    check("5 passages cut by the 3-per-source limit say why", bool(cut), [r["why"] for r in rows][:5])
    n = len(rows)
    coding.prepare(case, settings)
    check("6 recorded once per evidence version (a second preparation adds nothing)",
          db.q1("SELECT COUNT(*) n FROM retrieval_diagnostics WHERE case_id=?", (cid,))["n"] == n)
    check("7 the evidence version is the same as before the diagnostics existed",
          prep["evidence_snapshot_id"] == coding.evidence_snapshot(cid, plain[1], coding.source_meta(cid),
                                                                   prep["codebook"], settings, plain[2]))
    empty = db.insert("cases", {"name": "Empty", "location": "CA", "date_text": "2020", "status": "new",
                                "created_at": time.time(), "updated_at": time.time(), "settings_json": "{}"})
    ec = db.q1("SELECT * FROM cases WHERE id=?", (empty,))
    try:
        ep = coding.prepare(ec, settings)
        er = db.q("SELECT * FROM retrieval_diagnostics WHERE case_id=?", (empty,))
        check("8 a variable with no candidate is recorded as 'retrieval evidence insufficient' (no code derived)",
              er and all(r["passage_id"] is None and "retrieval evidence insufficient" in r["why"] for r in er), er[:2])
    except Exception as e:
        check("8 a variable with no candidate is recorded as 'retrieval evidence insufficient' (no code derived)", False, e)

    print("[2] Citations and export")
    var = next(v for v, ids in prep["per_var"].items() if ids)
    pid = prep["per_var"][var][0]
    other = f"S{small}-P3" if f"S{small}-P3" not in prep["per_var"][var] else f"S{big}-P12"
    rid = db.insert("runs", {"case_id": cid, "mode": "model", "model": "claude-sonnet-5-5", "provider": "anthropic",
                             "evidence_snapshot_id": prep["evidence_snapshot_id"], "created_at": time.time()})
    coding._store(cid, rid, var, "1", "suggested", "r", evidence=[{"id": pid, "quote": "x"}, {"id": other, "quote": "y"}],
                  meta={"provider": "anthropic"})
    wb = openpyxl.load_workbook(io.BytesIO(export.xlsx(cid, False)))
    check("9 the export has Retrieval_Diagnostics and Retrieval_Summary", {"Retrieval_Diagnostics", "Retrieval_Summary"}
          <= set(wb.sheetnames), wb.sheetnames)
    d = [[c.value for c in r] for r in wb["Retrieval_Diagnostics"].iter_rows()]
    h = d[0]
    ix = {k: i for i, k in enumerate(h)}
    row = next(r for r in d[1:] if r[ix["Variable"]] == var and r[ix["Passage"]] == pid)
    check("10 a cited, selected passage shows 'Cited by Claude'", row[ix["Cited by Claude"]] == "yes"
          and row[ix["Selected for variable"]] == "yes", row)
    extra = [r for r in d[1:] if r[ix["Variable"]] == var and r[ix["Passage"]] == other]
    check("11 a passage cited for the variable but retrieved for another one is listed and explained",
          extra and "another variable" in (extra[0][ix["Why not selected"]] or "") and extra[0][ix["Cited by Claude"]] == "yes",
          extra)
    check("12 empty columns are left for your own relevance labels", "Researcher label" in h and "Researcher note" in h)
    s = [[c.value for c in r] for r in wb["Retrieval_Summary"].iter_rows()]
    srow = next(r for r in s[1:] if r[1] == var)
    check("13 the summary counts candidates, selected, cited and selected-from-uncertain-sources",
          srow[2] >= srow[3] >= 1 and srow[4] >= 1 and srow[8] is not None, srow)
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("FAILED:", FAIL)
    raise SystemExit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
