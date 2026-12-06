"""D-083: researcher-entered variables. Run:  python -m tests.test_manual_fields
Offline: the models never code the 7 researcher-entered variables (not in batches, gap check or estimate); earlier model
output stays stored but is never the display value, compared, or exported; EVENT_DATE is prefilled from a full form date
and is exported only after a researcher confirms it; the review table folds these rows to one line in place."""
from __future__ import annotations

import time

import tests.test_model_rows as base  # same offline setup (temp data dir, network guard)

check, PASS, FAIL, H, TMP, ROOT = base.check, base.PASS, base.FAIL, base.H, base.TMP, base.ROOT
MANUAL = {"EVENT_DATE", "END_DATE", "DATE_APPROX", "UNCERTAINTY_FLAG", "UNCERTAINTY_TYPE", "RELATED_EVENT_FLAG", "RELATED_ID",
          "SERIES_ID", "LAT/LONG", "GEOCODE_SPECIFICITY"}  # + LAT/LONG, GEOCODE_SPECIFICITY (D-084)


def main():
    from app import coding, db, export, server, validator
    db.conn()
    server.bootstrap_schema()
    F = {f["name"]: f for f in coding.active_schema()["fields"]}

    print("[1] the models never code them")
    check("1 the list is exactly the 10 owner-chosen variables, all in the codebook", set(coding.MANUAL_ONLY) == MANUAL
          and MANUAL <= set(F), sorted(MANUAL - set(F)))
    check("2 none of them is model-coded; other sourced/judgment fields still are",
          not any(coding.model_coded(F[n]) for n in MANUAL)
          and sum(coding.model_coded(f) for f in F.values()) == sum(
              f.get("field_class") in coding.MODEL_CLASSES and not f.get("rule_missing") for f in F.values()) - sum(
              F[n].get("field_class") in coding.MODEL_CLASSES and not F[n].get("rule_missing") for n in MANUAL))
    cid = server.create_case({"name": "Kerr County flood", "location": "Kerr County, TX", "date_text": "July 4, 2025"}, {}, None, "search_only", start=False)
    cid = cid["id"] if isinstance(cid, dict) else cid
    case = db.q1("SELECT * FROM cases WHERE id=?", (cid,))
    prep = coding.prepare(case, server.global_settings())
    names = {f["name"] for f in prep["model_fields"]}
    check("3 not sent to the models (absent from the prepared batches)", not (names & MANUAL) and names, sorted(names & MANUAL))
    src = open(ROOT / "app" / "research.py").read()
    check("4 the evidence-gap check and the cost estimate use the same rule", "model_coded(f)" in src
          and "if model_coded(f))" in open(ROOT / "app" / "coding.py").read())
    check("5 RELATED_EVENT_FLAG is no longer an absence-from-silence variable (D-082 superseded)",
          "RELATED_EVENT_FLAG" not in validator.ABSENCE_FROM_SILENCE and len(validator.ABSENCE_FROM_SILENCE) == 11)

    print("\n[2] form-date prefill")
    for raw, want in (("July 4, 2025", "2025-07-04"), ("2025-07-04", "2025-07-04"), ("4 July 2025", "2025-07-04"),
                      ("2025/7/4", "2025-07-04"), ("7/4/2025", "2025-07-04"), ("1/29/2021", "2021-01-29"), ("13/1/2021", ""), ("July 2025", ""), ("2025", ""), ("Feb 30, 2025", ""), ("", "")):
        check(f"6 form date {raw!r} → {want!r}", coding.form_date({"date_text": raw}) == want)
    check("7 date_start is used first", coding.form_date({"date_start": "2024-12-05", "date_text": "December 2024"}) == "2024-12-05")

    print("\n[3] display, comparison, review, export")
    run = db.insert("runs", {"case_id": cid, "mode": "model"})
    for prov, val in (("anthropic", "1"), ("openai", "0")):
        for var in ("UNCERTAINTY_FLAG", "EVENT_DATE"):
            db.insert("suggestions", {"case_id": cid, "run_id": run, "variable": var,
                                      "value": val if var != "EVENT_DATE" else "2025-07-05", "status": "suggested",
                                      "rationale": "old", "evidence_json": "[]", "counter_json": "[]",
                                      "validation_json": "{}", "raw_json": "{}", "basis": "model", "provider": prov,
                                      "created_at": time.time()})
    sets = coding.suggestion_sets(cid)
    uf, ed = sets["UNCERTAINTY_FLAG"], sets["EVENT_DATE"]
    check("8 earlier model output is kept (openable) but is not the display value and is not compared",
          len(uf["members"]) == 2 and uf["display"] is None and uf["comparison"] is None and uf.get("manual"))
    check("9 EVENT_DATE shows the form-date prefill, not the old model value",
          ed["display"]["status"] == "manual_prefill" and ed["display"]["value"] == "2025-07-04")
    res = export.case_results(cid)
    rows = {r["name"]: r for r in res["rows"]}
    check("10 rows are flagged researcher-entered with their own category; others unchanged",
          all(rows[n]["manual"] and rows[n]["category"] == "manual" for n in MANUAL)
          and not rows["FAILURE_TYPE"]["manual"] and rows["FAILURE_TYPE"]["category"] != "manual")
    from app import agreement
    check("10b never offered for bulk confirmation, even with earlier model output from both providers",
          rows["UNCERTAINTY_FLAG"]["agreement"] is None and all(rows[n]["agreement"] is None for n in MANUAL)
          and agreement.assess(cid, F["UNCERTAINTY_FLAG"], sets["UNCERTAINTY_FLAG"], None) is None)
    check("11 the prefill is not exported until confirmed (not even with unreviewed values)",
          export.export_value(rows["EVENT_DATE"], True) == ("", "blank")
          and export.export_value(rows["UNCERTAINTY_FLAG"], True) == ("", "blank"))
    check("12 current_value gives derived fields nothing before confirmation",
          coding.current_value(cid, "EVENT_DATE")[0] == "")
    server.api_review(H(), cid, {"variable": "EVENT_DATE", "action": "accept"})
    r = db.q1("SELECT * FROM reviews WHERE case_id=? AND variable='EVENT_DATE'", (cid,))
    check("13 accepting stores the prefilled date as a human value, from no provider",
          r["value"] == "2025-07-04" and r["action"] == "accepted" and not r["source_provider"], dict(r))
    rows = {x["name"]: x for x in export.case_results(cid)["rows"]}
    check("14 after confirmation it is exported and feeds derived fields",
          export.export_value(rows["EVENT_DATE"], False) == ("2025-07-04", "reviewed")
          and coding.current_value(cid, "EVENT_DATE") == ("2025-07-04", "reviewed")
          and rows["EVENT_DATE"]["category"] == "confirmed")
    server.api_review(H(), cid, {"variable": "UNCERTAINTY_FLAG", "action": "edit", "value": "1", "reason": "coder"})
    check("15 a researcher can type a codebook value; non-codes still refused",
          db.q1("SELECT value FROM reviews WHERE case_id=? AND variable='UNCERTAINTY_FLAG'", (cid,))["value"] == "1")
    try:
        server.api_review(H(), cid, {"variable": "RELATED_EVENT_FLAG", "action": "edit", "value": "7", "reason": "x"})
        check("15b invalid code refused", False)
    except server.ApiError:
        check("15b invalid code refused", True)
    c2 = server.create_case({"name": "Something", "location": "CO", "date_text": "2019"}, {}, None, "search_only", start=False)
    c2 = c2["id"] if isinstance(c2, dict) else c2
    # hotfix: derived fields read a researcher-entered variable that has model rows but no prefill (job crashed on #39)
    run2 = db.insert("runs", {"case_id": c2 if False else cid, "mode": "model"})
    c3 = server.create_case({"name": "Amber", "location": "TX", "date_text": "January 2021"}, {}, None, "search_only",
                            start=False)["id"]
    r3 = db.insert("runs", {"case_id": c3, "mode": "model"})
    for prov in ("anthropic", "openai"):
        db.insert("suggestions", {"case_id": c3, "run_id": r3, "variable": "EVENT_DATE", "value": "2021-01-29",
                                  "status": "suggested", "rationale": "old", "evidence_json": "[]", "counter_json": "[]",
                                  "validation_json": "{}", "raw_json": "{}", "basis": "model", "provider": prov,
                                  "created_at": time.time()})
    ok = True
    try:
        v = coding.current_value(c3, "EVENT_DATE")
        case3 = db.q1("SELECT * FROM cases WHERE id=?", (c3,))
        sch = coding.schema_for_case(case3)
        coding.derive_fields(case3, sch, r3, sch["fields"])
    except Exception as e:  # noqa: BLE001
        ok, v = False, repr(e)
    check("15c no crash: a researcher-entered variable with old model rows and no prefill gives derived fields nothing",
          ok and v == ("", "suggestion"), str(v))
    check("16 no full date → no prefill, nothing invented", (coding.suggestion_sets(c2).get("EVENT_DATE") or {}).get("display") is None)
    # D-092: END_DATE researcher-entered; prefilled only from a full end date typed for the case, never from EVENT_DATE
    c4 = server.create_case({"name": "Flood", "location": "TX", "date_text": "7/4/2025"}, {}, None, "search_only",
                            start=False)["id"]
    s4 = coding.suggestion_sets(c4)
    check("16b END_DATE is not prefilled from the event date", (s4.get("END_DATE") or {}).get("display") is None
          and (s4.get("EVENT_DATE") or {}).get("display", {}).get("value") == "2025-07-04")
    db.update("cases", c4, {"date_end": "7/6/2025"})
    e4 = coding.suggestion_sets(c4).get("END_DATE") or {}
    check("16c END_DATE prefilled from a full end date, marked researcher-entered",
          (e4.get("display") or {}).get("value") == "2025-07-06" and e4.get("manual") is True, str(e4.get("display")))

    print("\n[4] interface")
    js = open(ROOT / "web" / "app.js").read()
    check("17 folded in place: one-line row, earlier output behind a toggle, fold back, no re-analyze button",
          "manual-row" in js and "manual-group" in js and 'tr[data-mg]' in js and "▸" in js and "data-open" in js and "data-close" in js and "!r.manual ? `<button id=\"recodeVar\"" in js
          and '"manual", ...(WB.data.analyzed' in js)
    i18n = open(ROOT / "web" / "i18n.js").read()
    check("18 bilingual filter label", 'filter_manual: "人工填写"' in i18n and 'filter_manual: "Researcher entry"' in i18n)

    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("FAILED:\n  " + "\n  ".join(FAIL))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
