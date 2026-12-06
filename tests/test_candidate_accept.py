"""D-085: a provider's uncertain candidate values are shown in the review row and can be accepted in one click.
Run:  python -m tests.test_candidate_accept   (offline)"""
from __future__ import annotations

import json
import time

import tests.test_model_rows as base  # same offline setup (temp data dir, network guard)

check, PASS, FAIL, H, ROOT = base.check, base.PASS, base.FAIL, base.H, base.ROOT


def main():
    from app import coding, db, export, server
    db.conn()
    server.bootstrap_schema()
    cid = server.create_case({"name": "Amber alert", "location": "TX", "date_text": "1/29/2021"}, {}, None, "search_only",
                             start=False)["id"]
    run = db.insert("runs", {"case_id": cid, "mode": "model"})

    def put(var, prov, value, es, alts):
        return db.insert("suggestions", {
            "case_id": cid, "run_id": run, "variable": var, "value": value,
            "status": "suggested" if value else "insufficient_evidence", "evidence_status": es, "rationale": "x",
            "evidence_json": "[]", "counter_json": "[]", "validation_json": "{}", "raw_json": "{}", "basis": "model",
            "provider": prov, "created_at": time.time(),
            "alternatives_json": json.dumps([{"value": v, "evidence": [{"id": "S1-P1"}]} for v in alts])})

    a = put("INTERAGENCY_COORDINATION", "anthropic", "", "AMBIGUOUS", ["2", "1"])
    o = put("INTERAGENCY_COORDINATION", "openai", "", "INSUFFICIENT", [])
    put("SYSTEM_LEVEL", "anthropic", "3", "SUPPORTED", ["2"])
    put("SYSTEM_LEVEL", "openai", "3", "SUPPORTED", [])
    rows = {r["name"]: r for r in export.case_results(cid)["rows"]}

    print("[1] candidates in the row")
    ic = rows["INTERAGENCY_COORDINATION"]["cells"]
    check("1 a blank cell lists its provider's candidate values", ic["anthropic"]["candidates"] == ["2", "1"]
          and ic["openai"]["candidates"] == [])
    check("2 a cell with a value shows no candidates", rows["SYSTEM_LEVEL"]["cells"]["anthropic"]["candidates"] == [])
    check("3 candidates do not change the display, category or export",
          rows["INTERAGENCY_COORDINATION"]["suggestion"]["value"] == ""
          and export.export_value(rows["INTERAGENCY_COORDINATION"], True) == ("", "blank"))

    print("\n[2] accepting one")
    for body, name in (({"suggestion_id": a, "value": "3"}, "4 a value that is not this provider's candidate is refused"),
                       ({"value": "2"}, "5 the provider must be named (suggestion id)"),
                       ({"suggestion_id": o, "value": "2"}, "6 another provider's row cannot lend its candidate")):
        try:
            server.api_review(H(), cid, {"variable": "INTERAGENCY_COORDINATION", "action": "accept_candidate", **body})
            check(name, False)
        except server.ApiError:
            check(name, db.q1("SELECT COUNT(*) n FROM reviews WHERE case_id=?", (cid,))["n"] == 0)
    server.api_review(H(), cid, {"variable": "INTERAGENCY_COORDINATION", "action": "accept_candidate", "suggestion_id": a,
                                 "value": "2"})
    r = db.q1("SELECT * FROM reviews WHERE case_id=? AND variable='INTERAGENCY_COORDINATION'", (cid,))
    check("7 accepted as a human value, from Claude, with the evidence status in the reason",
          r["value"] == "2" and r["action"] == "accepted" and r["source_provider"] == "anthropic"
          and "AMBIGUOUS" in (r["reason"] or ""), dict(r))
    h = db.q1("SELECT * FROM review_history WHERE case_id=? AND variable='INTERAGENCY_COORDINATION'", (cid,))
    check("8 recorded in the review history", h and h["new_value"] == "2" and h["action"] == "accepted")
    rows = {x["name"]: x for x in export.case_results(cid)["rows"]}
    check("9 exported as the human value; the row no longer offers candidates",
          export.export_value(rows["INTERAGENCY_COORDINATION"], False) == ("2", "reviewed")
          and rows["INTERAGENCY_COORDINATION"]["category"] == "confirmed")
    db.ex("UPDATE suggestions SET alternatives_json=? WHERE id=?", (json.dumps([{"value": "9"}]), a))
    try:
        server.api_review(H(), cid, {"variable": "INTERAGENCY_COORDINATION", "action": "accept_candidate",
                                     "suggestion_id": a, "value": "9"})
        check("10 a candidate that is not a codebook code is refused", False)
    except server.ApiError:
        check("10 a candidate that is not a codebook code is refused", True)

    print("\n[3] interface")
    js = open(ROOT / "web" / "app.js").read()
    check("11 one-click buttons send accept_candidate with the provider's suggestion id",
          "data-cand-sid" in js and 'action: "accept_candidate"' in js and 'L("可能", "possible")' in js)

    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("FAILED:\n  " + "\n  ".join(FAIL))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
