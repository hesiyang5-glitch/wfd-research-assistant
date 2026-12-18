"""D-095: second channel for SUMMARY — each provider also reads the opening text of every confirmed this-incident source.
Offline: scripted stand-in models through the real pipeline (run_coding_plan → validator → stored suggestions).
Run:  python -m tests.test_whole_incident"""
from __future__ import annotations

import json
import time

import tests.test_bulk_agreement as base  # sets a temporary data dir; scripted stand-in models

check, PASS, FAIL = base.check, base.PASS, base.FAIL


class Rec(base.Model):
    PROMPTS: list = []

    def complete(self, system, user, max_tokens=4000):
        Rec.PROMPTS.append((self.provider, user))
        return super().complete(system, user, max_tokens)


def main():
    from app import coding, db, export, research, server
    from app.config import DEFAULT_SETTINGS
    db.conn()
    server.bootstrap_schema()
    schema = coding.active_schema()

    def new_case(label, sources):
        st = {**DEFAULT_SETTINGS, "max_search_rounds": 0, "budget_usd": 50, "openai_budget_usd": 50}
        cid = db.insert("cases", {"name": "Tsunami Warning and Erroneous All-Clear", "location": "San Mateo County, CA",
                                  "date_text": "2024-12-05", "details": "", "known_links": "", "aliases": "",
                                  "schema_version_id": schema["id"], "status": "new", "identity_json": "{}",
                                  "settings_json": json.dumps(st), "created_at": time.time(), "updated_at": time.time()})
        ids = []
        for title, text, lab in sources:
            research.ingest_manual(cid, "text", {"title": title, "text": text})
            sid = db.q1("SELECT MAX(id) m FROM sources WHERE case_id=?", (cid,))["m"]
            db.update("sources", sid, {"incident_label": lab})
            ids.append(sid)
        return cid, st, ids

    FORUM = ("Residents met at a town hall forum in Half Moon Bay to discuss the tsunami warning response and lessons "
             "learned for San Mateo County. ") * 4
    CHRON = ("San Mateo County posted a mistaken message saying there was no tsunami danger while the National Weather "
             "Service warning was still in effect, and thousands received it. ") * 4
    GUIDE = ("General tsunami preparedness guidance for coastal residents: know your hazard zone and evacuation "
             "routes. ") * 4
    cid, st, (s_forum, s_chron, s_guide) = new_case("x", [("Forum", FORUM, "this_incident"),
                                                            ("Chronicle", CHRON, "this_incident"),
                                                            ("Guide", GUIDE, "background")])
    pol = {"SUMMARY": "San Mateo County residents received a tsunami warning; a mistaken message followed.",
           "FAILURE_TYPE": "3"}
    plan = [(Rec("anthropic", "claude-sonnet-5-5", pol), "independent"), (Rec("openai", "gpt-6.1-sol", pol), "independent")]
    VARS = ["SUMMARY", "FAILURE_TYPE"]

    print("\n[1] preparation")
    prep = coding.prepare(db.q1("SELECT * FROM cases WHERE id=?", (cid,)), st, VARS)
    wi = sorted(prep["whole_idx"])
    check("1 one whole-incident batch, only SUMMARY", len(wi) == 1 and [f["name"] for f in prep["batches"][wi[0]][0]] == ["SUMMARY"])
    wids = prep["batches"][wi[0]][1]
    srcs = {prep["pmap"][i]["source_id"] for i in wids}
    check("2 it holds every confirmed this-incident source, not background", srcs == {s_forum, s_chron}, srcs)
    check("3 opening text only (≈1,500 characters per source)",
          all(sum(len(prep["pmap"][i]["text"]) for i in wids if prep["pmap"][i]["source_id"] == s) <= coding.WHOLE_INCIDENT_CHARS + 600
              for s in srcs))
    est = coding.estimate(db.q1("SELECT * FROM cases WHERE id=?", (cid,)), st, VARS, plan)
    check("4 the cost estimate counts the extra request per provider",
          all(p["calls"] == len(prep["batches"]) for p in est["providers"]), est["providers"])

    print("\n[2] coding")
    Rec.PROMPTS.clear()
    rep = coding.run_coding_plan(db.q1("SELECT * FROM cases WHERE id=?", (cid,)), st, plan, None, lambda *a: None, 50,
                                 VARS, mode="dual_independent")
    whole_prompts = [u for _p, u in Rec.PROMPTS if "READING MODE: WHOLE INCIDENT" in u]
    check("5 each provider sent one whole-incident request", len(whole_prompts) == 2 and
          sorted(p for p, u in Rec.PROMPTS if "READING MODE" in u) == ["anthropic", "openai"])
    check("6 the whole-incident prompt contains the Chronicle text", all("mistaken message" in u for u in whole_prompts))
    calls = db.q("SELECT interpretation, provider FROM model_calls WHERE case_id=?", (cid,))
    check("7 model calls recorded with interpretation whole_incident", sum(1 for c in calls if c["interpretation"] == "whole_incident") == 2)
    rows = db.q("SELECT * FROM suggestions WHERE case_id=? AND variable='SUMMARY' AND interpretation='whole_incident'", (cid,))
    check("8 two whole-incident SUMMARY suggestions, validated like any other", len(rows) == 2
          and all(r["status"] == "suggested" and r["validation_status"] == "valid" for r in rows), [dict(r) for r in rows])
    check("9 FAILURE_TYPE has no second channel",
          not db.q("SELECT 1 FROM suggestions WHERE case_id=? AND variable='FAILURE_TYPE' AND interpretation='whole_incident'", (cid,)))

    print("\n[3] review and export")
    ss = coding.suggestion_sets(cid)["SUMMARY"]
    check("10 the provider cells keep the usual channel", all((c["row"] or {}).get("interpretation") != "whole_incident"
                                                              for c in ss["cells"].values()))
    check("11 the comparison uses the usual channel only", ss["comparison"] is not None
          and all(m.get("interpretation") != "whole_incident" for m in ss["members"][:2]))
    check("12 both whole-incident rows are shown beside them", sum(1 for m in ss["members"] if m.get("interpretation") == "whole_incident") == 2)
    res = export.case_results(cid)
    row = next(r for r in res["rows"] if r["name"] == "SUMMARY")
    check("13 results list the second channel last with its label",
          [m["interpretation"] for m in row["providers"]][-2:] == ["whole_incident", "whole_incident"]
          and "Whole-incident" in row["providers"][-1]["interpretation_label"])

    class H:
        user = "coder1"
    wrow = rows[0]
    server.api_review(H(), str(cid), {"variable": "SUMMARY", "action": "accept", "suggestion_id": wrow["id"]})
    rv = db.q1("SELECT * FROM reviews WHERE case_id=? AND variable='SUMMARY'", (cid,))
    check("14 a whole-incident suggestion can be accepted as the human value", rv and rv["value"] == wrow["value"], dict(rv or {}))
    import io
    import openpyxl
    x = openpyxl.load_workbook(io.BytesIO(export.xlsx(cid)))
    interp = [r[3] for r in x["Provider_Suggestions"].iter_rows(min_row=2, values_only=True) if r[0] == "SUMMARY"]
    check("15 Excel Provider_Suggestions names the second channel", any("Whole-incident" in (v or "") for v in interp), interp)

    mo = db.q("SELECT max_output_tokens, interpretation FROM model_calls WHERE case_id=? AND provider='anthropic'", (cid,))
    w_mo = [m["max_output_tokens"] for m in mo if m["interpretation"] == "whole_incident"]
    check("15b the whole-incident request gets a larger output allowance (Claude reply was cut off at one variable's)",
          w_mo and w_mo[0] == coding.batch_max_tokens(coding.WHOLE_INCIDENT_OUT_VARS) + coding.CLAUDE_THINKING_RESERVE_TOKENS > coding.batch_max_tokens(1) + coding.CLAUDE_THINKING_RESERVE_TOKENS, (w_mo, mo))

    print("\n[4] cache, limits, settings")
    Rec.PROMPTS.clear()
    coding.run_coding_plan(db.q1("SELECT * FROM cases WHERE id=?", (cid,)), st, plan, None, lambda *a: None, 50, VARS,
                           mode="dual_independent")
    check("16 a re-run with the same sources reuses the validated reply (no new request)", not Rec.PROMPTS, len(Rec.PROMPTS))
    cid2, st2, _ = new_case("y", [("Forum", FORUM, "this_incident"), ("Guide", GUIDE, "background")])
    p2 = coding.prepare(db.q1("SELECT * FROM cases WHERE id=?", (cid2,)), st2, VARS)
    check("17 fewer than 2 confirmed sources: no second channel", not p2["whole_idx"])
    p3 = coding.prepare(db.q1("SELECT * FROM cases WHERE id=?", (cid,)), {**st, "whole_incident_channel": False}, VARS)
    check("18 setting off: no second channel", not p3["whole_idx"])
    p4 = coding.prepare(db.q1("SELECT * FROM cases WHERE id=?", (cid,)), st, ["FAILURE_TYPE"])
    check("19 not requested when SUMMARY is not coded", not p4["whole_idx"])

    print("\n[5] review table shows the second channel when the usual answer is blank (display only)")

    class OnlyWhole(Rec):  # usual channel: no value for SUMMARY; whole-incident reading: a value
        def complete(self, system, user, max_tokens=4000):
            keep = self.policy
            if "READING MODE: WHOLE INCIDENT" not in user:
                self.policy = {k: v for k, v in keep.items() if k != "SUMMARY"}
            try:
                return super().complete(system, user, max_tokens)
            finally:
                self.policy = keep
    cid5, st5, _ = new_case("z", [("Forum", FORUM, "this_incident"), ("Chronicle", CHRON, "this_incident")])
    coding.run_coding_plan(db.q1("SELECT * FROM cases WHERE id=?", (cid5,)), st5,
                           [(OnlyWhole("anthropic", "claude-sonnet-5-5", pol), "independent"),
                            (Rec("openai", "gpt-6.1-sol", pol), "independent")], None, lambda *a: None, 50, VARS,
                           mode="dual_independent")
    import os
    import subprocess
    import sys
    import urllib.request
    port = 8797
    env = {**os.environ, "WFD_PORT": str(port)}
    env.pop("WFD_PASSWORD", None)
    srv = subprocess.Popen([sys.executable, "-m", "app.server"], cwd=str(base.ROOT), env=env, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT)
    try:
        for _ in range(60):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=1)
                break
            except Exception:
                time.sleep(0.5)
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            b = p.chromium.launch()
            pg = b.new_page(viewport={"width": 1500, "height": 900})
            errors = []
            pg.on("pageerror", lambda e: errors.append(str(e)))
            pg.goto(f"http://127.0.0.1:{port}/#/case/{cid5}/review")
            pg.wait_for_selector("td.pc-anthropic")
            row = pg.locator("tr", has=pg.locator("b.var-name", has_text="SUMMARY")).first
            a_txt = row.locator("td.pc-anthropic").inner_text()
            o_txt = row.locator("td.pc-openai").inner_text()
            check("20 Claude's blank usual cell also shows its whole-incident reading, labelled",
                  ("whole-incident" in a_txt or "通读版" in a_txt) and "San Mateo County residents" in a_txt, a_txt)
            check("20b the usual channel's 'no supported value / Insufficient' tags are not shown in that cell",
                  not any(w in a_txt for w in ("无证据支持", "No supported value", "证据不足", "Insufficient")), a_txt)
            check("21 a cell with a usual value shows only that value", "whole-incident" not in o_txt and "通读版" not in o_txt, o_txt)
            ft = pg.locator("tr", has=pg.locator("b.var-name", has_text="FAILURE_TYPE")).first.inner_text()
            check("22 other variables unchanged", "通读版" not in ft and "whole-incident" not in ft.split("\n", 1)[-1], ft)
            pg.screenshot(path=str(base.TMP / "whole_cell.png"))
            check("23 no JavaScript errors", not errors, errors)
            b.close()
    finally:
        srv.terminate()
    ss5 = coding.suggestion_sets(cid5)["SUMMARY"]
    check("24 display only: Claude's cell state stays 'no supported value'", ss5["cells"]["anthropic"]["state"] == "no_supported_value",
          ss5["cells"]["anthropic"]["state"])

    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("FAILED:\n  " + "\n  ".join(FAIL))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
