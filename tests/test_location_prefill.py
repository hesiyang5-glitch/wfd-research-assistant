"""D-084: LAT/LONG and GEOCODE_SPECIFICITY researcher-entered; county and city prefilled from the form location.
Run:  python -m tests.test_location_prefill   (offline)"""
from __future__ import annotations

import time

import tests.test_model_rows as base  # same offline setup (temp data dir, network guard)

check, PASS, FAIL, H, ROOT = base.check, base.PASS, base.FAIL, base.H, base.ROOT


def main():
    from app import coding, db, export, server
    db.conn()
    server.bootstrap_schema()
    F = {f["name"]: f for f in coding.active_schema()["fields"]}

    print("[1] coordinates are researcher-entered")
    check("1 LAT/LONG and GEOCODE_SPECIFICITY are researcher-entered and not model-coded",
          {"LAT/LONG", "GEOCODE_SPECIFICITY"} <= set(coding.MANUAL_ONLY)
          and not coding.model_coded(F["LAT/LONG"]) and not coding.model_coded(F["GEOCODE_SPECIFICITY"]))
    check("2 county and city are still model-coded", coding.model_coded(F["COUNTY_OR_PARISH"])
          and coding.model_coded(F["CITY_OR_TOWN"]))

    print("\n[2] parsing the form location (copied as typed, nothing invented)")
    cases = {
        "Kent County, Hartly, DE": ("Kent County", "Hartly"),
        "Florida, Leon County, Tallahassee": ("Leon County", "Tallahassee"),
        "Boulder County, Superior, Louisville, CO": ("Boulder County", "Superior; Louisville"),
        "Jefferson Parish, LA": ("Jefferson Parish", ""),
        "TX": ("", ""),
        "Statewide, Texas": ("", ""),
        "Denver, Colorado, USA": ("", "Denver"),
        "": ("", ""),
    }
    for raw, (cty, city) in cases.items():
        got = coding.form_location({"location": raw})
        check(f"3 {raw!r} → county {cty!r}, city {city!r}", (got["COUNTY_OR_PARISH"], got["CITY_OR_TOWN"]) == (cty, city), got)

    print("\n[3] prefill only when no model gives a value; review and export")
    cid = server.create_case({"name": "Delaware tornado", "location": "Kent County, Hartly, DE", "date_text": "2026"},
                             {}, None, "search_only", start=False)["id"]
    run = db.insert("runs", {"case_id": cid, "mode": "model"})
    for prov in ("anthropic", "openai"):
        db.insert("suggestions", {"case_id": cid, "run_id": run, "variable": "COUNTY_OR_PARISH", "value": "",
                                  "status": "insufficient_evidence", "evidence_status": "INSUFFICIENT", "rationale": "x",
                                  "evidence_json": "[]", "counter_json": "[]", "validation_json": "{}", "raw_json": "{}",
                                  "basis": "model", "provider": prov, "created_at": time.time()})
        db.insert("suggestions", {"case_id": cid, "run_id": run, "variable": "CITY_OR_TOWN", "value": "Dover",
                                  "status": "suggested", "evidence_status": "SUPPORTED", "rationale": "x",
                                  "evidence_json": "[]", "counter_json": "[]", "validation_json": "{}", "raw_json": "{}",
                                  "basis": "model", "provider": prov, "created_at": time.time()})
    sets = coding.suggestion_sets(cid)
    c, t = sets["COUNTY_OR_PARISH"], sets["CITY_OR_TOWN"]
    check("4 both models blank → the form county is offered, model cells kept",
          c["display"]["display_kind"] == "form_prefill" and c["display"]["value"] == "Kent County" and len(c["members"]) == 2)
    check("5 a model value is never replaced by the form value", t["display"]["value"] == "Dover"
          and t["display"].get("display_kind") != "form_prefill")
    rows = {r["name"]: r for r in export.case_results(cid)["rows"]}
    check("6 the prefill waits for review and is not exported", rows["COUNTY_OR_PARISH"]["category"] == "pending"
          and export.export_value(rows["COUNTY_OR_PARISH"], True) == ("", "blank")
          and coding.current_value(cid, "COUNTY_OR_PARISH")[0] == "")
    server.api_review(H(), cid, {"variable": "COUNTY_OR_PARISH", "action": "accept"})
    r = db.q1("SELECT * FROM reviews WHERE case_id=? AND variable='COUNTY_OR_PARISH'", (cid,))
    check("7 accepting it stores a human value from no provider, even though both models were insufficient",
          r["value"] == "Kent County" and r["action"] == "accepted" and not r["source_provider"], dict(r))
    rows = {x["name"]: x for x in export.case_results(cid)["rows"]}
    check("8 then it is exported", export.export_value(rows["COUNTY_OR_PARISH"], False) == ("Kent County", "reviewed"))
    c2 = server.create_case({"name": "x", "location": "TX", "date_text": "2021"}, {}, None, "search_only", start=False)["id"]
    check("9 a state-only location gives no county/city prefill", not (coding.suggestion_sets(c2).get("COUNTY_OR_PARISH") or {}))

    print("\n[4] interface")
    js = open(ROOT / "web" / "app.js").read()
    check("10 the row shows the form value and Accept is enabled for it",
          'L("表单预填：", "form: ")' in js and 's.display_kind === "form_prefill" ||' in js)

    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("FAILED:\n  " + "\n  ".join(FAIL))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
