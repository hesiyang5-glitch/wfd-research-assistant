"""D-100: re-run a batch as a new batch ("new folder"). Run:  python -m tests.test_batch_rerun

Offline (the shared network guard blocks any outside connection; the free provider availability check is replaced by a stand-in): the original batch and
everything of its cases stay exactly as they were; the new batch has one new case per case still in the batch, with the
same incident inputs, Search & analyze and the chosen providers, queued in order; hand-added sources are copied (with
their passages, under new ids, without incident-check labels); searched sources, model suggestions and human reviews
are not; the chosen caps apply; a refused provider choice creates nothing.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import time

import tests.test_model_rows as base  # same offline setup (temp data dir, network guard)

check, PASS, FAIL, H = base.check, base.PASS, base.FAIL, base.H


def fingerprint(db, case_ids, batch_id):
    """Every row that belongs to the original batch and its cases, as one hash per table."""
    marks = ",".join("?" * len(case_ids))
    out = {"batches": hashlib.sha256(json.dumps(db.q("SELECT * FROM batches WHERE id=?", (batch_id,)),
                                                sort_keys=True, default=str).encode()).hexdigest()}
    for t in ("cases", "sources", "passages", "suggestions", "reviews", "usage", "jobs", "runs"):
        try:
            col = "id" if t == "cases" else "case_id"
            rows = db.q(f"SELECT * FROM {t} WHERE {col} IN ({marks}) ORDER BY 1", tuple(case_ids))
        except Exception:  # noqa: BLE001 - a table this database does not have
            continue
        out[t] = (len(rows), hashlib.sha256(json.dumps(rows, sort_keys=True, default=str).encode()).hexdigest())
    return out


def main():
    from app import db, jobs, server
    db.conn()
    server.bootstrap_schema()
    os.environ["ANTHROPIC_API_KEY"] = "test-not-a-real-key"
    os.environ["OPENAI_API_KEY"] = "test-not-a-real-key"
    orig_checks = server.provider_checks
    server.provider_checks = lambda mode, s: {p: {"ok": True, "reason": ""} for p in ("anthropic", "openai")}

    rows = [{"name": n, "location": "CA", "date_text": "2018", "aliases": a, "details": d, "known_links": k}
            for n, a, d, k in (("Camp Fire", "Paradise fire", "Evacuation alerts late", "https://x.org/camp"),
                               ("Carr Fire", "", "", ""), ("Eaton Fire", "", "Alerts in west Altadena late", ""),
                               ("Oroville Dam", "", "", ""))]
    out = server.api_new_batch(H(), {"name": "Fires", "rows": rows, "run_mode": "search_only", "start": False,
                                     "settings": {"budget_usd": 6}})
    bid = out["id"]
    c1, c2, c3, c4 = out["case_ids"]
    server.api_delete_case(H(), c4, {}) if hasattr(server, "api_delete_case") else None
    deleted = bool(db.q1("SELECT deleted_at FROM cases WHERE id=?", (c4,))["deleted_at"])
    s_search = db.insert("sources", {"case_id": c1, "url": "https://x.org/a", "final_url": "https://x.org/a", "title": "found",
                                     "fetch_status": "ok", "relevance_status": "relevant", "excluded": 0, "origin": "search",
                                     "retrieved_at": time.time(), "content_hash": "h1", "n_passages": 1})
    db.insert("passages", {"id": f"S{s_search}-P1", "case_id": c1, "source_id": s_search, "seq": 1, "page": 1, "para": 1,
                           "text": "Searched text"})
    s_up = db.insert("sources", {"case_id": c1, "url": "", "title": "County AAR (upload)", "fetch_status": "ok",
                                 "relevance_status": "relevant", "excluded": 0, "origin": "upload", "source_type": "aar",
                                 "retrieved_at": time.time(), "content_hash": "h2", "n_passages": 2, "file_path": "/data/u/aar.pdf",
                                 "incident_label": "this_incident", "incident_hash": "b1:x"})
    for i in (1, 2):
        db.insert("passages", {"id": f"S{s_up}-P{i}", "case_id": c1, "source_id": s_up, "seq": i, "page": i, "para": 1,
                               "text": f"After-action text {i}"})
    s_paste_x = db.insert("sources", {"case_id": c3, "url": "", "title": "Pasted, excluded by researcher", "fetch_status": "ok",
                                      "relevance_status": "relevant", "excluded": 1, "exclude_reason": "not this fire",
                                      "origin": "paste", "retrieved_at": time.time(), "content_hash": "h3", "n_passages": 1})
    db.insert("passages", {"id": f"S{s_paste_x}-P1", "case_id": c3, "source_id": s_paste_x, "seq": 1, "page": 1, "para": 1,
                           "text": "Pasted text"})
    db.insert("usage", {"case_id": c1, "kind": "search", "provider": "t", "units": 1, "cost_usd": 0.5, "estimated": 1,
                        "at": time.time(), "note": "q"})
    try:
        db.insert("reviews", {"case_id": c1, "variable": "FAILURE_TYPE", "value": "6", "status": "approved",
                              "reviewer": "coder1", "at": time.time()})
    except Exception:  # noqa: BLE001 - review columns differ; the fingerprint still covers the table
        pass
    live = [c1, c2, c3] if deleted else [c1, c2, c3, c4]
    before = fingerprint(db, [c1, c2, c3, c4], bid)
    n_batches = db.q1("SELECT COUNT(*) n FROM batches")["n"]

    print("[1] Refused choice creates nothing")
    server.provider_checks = lambda mode, s: {"openai": {"ok": False, "reason": "OpenAI model not available (test)"}}
    try:
        server.api_batch_rerun_new(H(), bid, {"mode": "dual_independent"})
        check("1 a refused provider choice is an error", False)
    except server.ApiError:
        check("1 a refused provider choice is an error and creates nothing",
              db.q1("SELECT COUNT(*) n FROM batches")["n"] == n_batches)
    server.provider_checks = lambda mode, s: {p: {"ok": True, "reason": ""} for p in ("anthropic", "openai")}
    try:
        server.api_batch_rerun_new(H(), 999999, {"mode": "dual_independent"})
        check("2 unknown batch → not found", False)
    except server.ApiError:
        check("2 unknown batch → not found", True)

    print("[2] Re-run as a new batch")
    r = server.api_batch_rerun_new(H(), bid, {"mode": "dual_independent", "name": "Fires — re-run",
                                               "settings": {"budget_usd": 9, "openai_budget_usd": 4}})
    nb = db.q1("SELECT * FROM batches WHERE id=?", (r["id"],))
    new = db.q("SELECT * FROM cases WHERE batch_id=? ORDER BY id", (r["id"],))
    check("3 a new batch, named as asked, records which batch it re-runs",
          r["id"] != bid and nb["name"] == "Fires — re-run" and json.loads(nb["settings_json"])["rerun_of_batch"] == bid)
    check("4 one new case per case still in the batch (deleted cases left out), in the same order",
          [m["from"] for m in r["cases"]] == live and len(new) == len(live), (deleted, r["cases"]))
    same = all(n[k] == db.q1("SELECT * FROM cases WHERE id=?", (m["from"],))[k] for n, m in zip(new, r["cases"])
               for k in ("name", "location", "date_text", "aliases", "details", "known_links"))
    check("5 the same incident inputs (name, place, date, aliases, what happened, known links)", same)
    st = [json.loads(n["settings_json"]) for n in new]
    check("6 Search & analyze with the chosen providers and caps; each case records the case it was copied from",
          all(x["run_mode"] == "search_analyze" and x["coding_mode"] == "dual_independent" and x["budget_usd"] == 9
              and x["openai_budget_usd"] == 4 for x in st) and [x["copied_from_case"] for x in st] == live, st[0])
    js = [db.q1("SELECT * FROM jobs WHERE case_id=?", (n["id"],)) for n in new]
    check("7 each new case has one queued research job with the chosen providers, queued in order",
          all(j and j["kind"] == "research" and j["status"] == "queued"
              and json.loads(j["params_json"] or "{}").get("mode") == "dual_independent" for j in js)
          and [j["id"] for j in js] == sorted(j["id"] for j in js))

    n1 = new[0]["id"]
    srcs = db.q("SELECT * FROM sources WHERE case_id=? ORDER BY id", (n1,))
    check("8 hand-added sources are copied; searched sources are not (the new run searches again)",
          [s["title"] for s in srcs] == ["County AAR (upload)"] and r["manual_sources_copied"] == 2, [s["title"] for s in srcs])
    cp = srcs[0]
    ps = db.q("SELECT * FROM passages WHERE source_id=? ORDER BY seq", (cp["id"],))
    check("9 with their passages under new ids, the same text, type and file",
          [p["id"] for p in ps] == [f"S{cp['id']}-P1", f"S{cp['id']}-P2"] and all(p["case_id"] == n1 for p in ps)
          and [p["text"] for p in ps] == ["After-action text 1", "After-action text 2"] and cp["source_type"] == "aar"
          and cp["file_path"] == "/data/u/aar.pdf" and f"copied from case #{c1}" in cp["found_via"])
    check("10 the copy has no incident-check label (checked again in the new case)", cp["incident_label"] is None
          and not cp["incident_hash"])
    px = db.q1("SELECT * FROM sources WHERE case_id=?", (new[2]["id"],))
    check("11 a researcher's exclusion of a hand-added source is kept", px and px["excluded"] == 1
          and px["exclude_reason"] == "not this fire")
    n_rev = 0
    try:
        n_rev = db.q1("SELECT COUNT(*) n FROM reviews WHERE case_id IN (%s)" % ",".join(str(n["id"]) for n in new))["n"]
    except Exception:  # noqa: BLE001
        pass
    check("12 nothing reviewed, suggested or spent is copied (new cases start unreviewed, at $0)", n_rev == 0
          and db.q1("SELECT COUNT(*) n FROM usage WHERE case_id=?", (n1,))["n"] == 0
          and db.q1("SELECT COUNT(*) n FROM suggestions WHERE case_id=?", (n1,))["n"] == 0)
    check("13 the original batch and every record of its cases are unchanged", fingerprint(db, [c1, c2, c3, c4], bid) == before)

    r2 = server.api_batch_rerun_new(H(), bid, {"mode": "dual_independent", "copy_manual_sources": False})
    check("14 'copy hand-added sources' off: no source is copied; default name says re-run",
          r2["manual_sources_copied"] == 0 and db.q1("SELECT COUNT(*) n FROM sources WHERE case_id IN (%s)" % ",".join(
              str(m["id"]) for m in r2["cases"]))["n"] == 0 and "re-run" in db.q1("SELECT name FROM batches WHERE id=?", (r2["id"],))["name"])
    check("15 a new batch's own page lists only its new cases", sorted(c["id"] for c in server.api_batch(H(), r["id"])["cases"])
          == sorted(n["id"] for n in new))
    js_src = open(os.path.join(os.path.dirname(__file__), "..", "web", "app.js"), encoding="utf-8").read()
    check("16 the batch page has the button and the dialog shows the hard cap for the whole batch",
          "batchRerunBtn" in js_src and "rerun_new" in js_src and "rnTotal" in js_src and "rerun_of_batch" in js_src)
    server.provider_checks = orig_checks
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
