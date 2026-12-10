"""D-100: passage-level jurisdiction check + incident check before the gap check. Run:  python -m tests.test_jurisdiction

Offline. The #78 fixture is a RECONSTRUCTION, not the real report: 16 passages written to match the owner's audit of the
City of Berkeley after-action report cited in case #78 (San Mateo County) - 5 valid, 3 partly valid, 8 not valid
(Berkeley's own reviews, reforms, sirens, lessons). The expected labels are the assistant's reading of that audit. The
real check needs the 16 real passage ids: tools/jurisdiction_audit.py compares against them.
  J1-J9   labels: case places, source home, 16 passages = 5 / 3 / 8, news, other event, state-only case, city inside
          the county, city-only case, the case's own report
  B1-B7   evidence selection: blocked passages never selected, warnings in the prompt, modes, snapshot identity
  W1-W3   researchers' own sentences (reference workbook): no false blocks; catch rate across cases
  T1      audit tool against an answer key (CSV)
  G1-G4   gap check ignores blocked passages; incident check runs before each gap check; pause-before-coding respected
"""
from __future__ import annotations

import json
import os
import re
import time
from collections import Counter

import tests.test_model_rows as base

check, PASS, FAIL = base.check, base.PASS, base.FAIL

AAR_TITLE = "City of Berkeley After Action Report: December 5, 2024 Tsunami Warning"
AAR_URL = "https://berkeleyca.gov/sites/default/files/documents/2025-tsunami-after-action-report.pdf"
# (text, expected audit class, expected scope)
AAR = [
    ("At 10:44 a.m. the National Weather Service's National Tsunami Warning Center issued a tsunami warning for the "
     "coast from Davenport to the Oregon border after a magnitude 7.0 earthquake off Cape Mendocino.", "valid", "shared"),
    ("A Wireless Emergency Alert was sent by the NTWC through IPAWS to phones across the Bay Area.", "valid", "shared"),
    ("Residents also received a message from San Mateo County stating the warning was lifted, which conflicted with "
     "the warning still in effect.", "valid", "own"),
    ("The NWS cancelled the tsunami warning at 11:55 a.m.", "valid", "shared"),
    ("Confusion grew after San Mateo County's all-clear post on X was shared widely.", "valid", "own"),
    ("After the NWS warning arrived, the City activated its Emergency Operations Center and ordered evacuation of "
     "Zone 1.", "partly", "mixed"),
    ("The WEA reached most phones, but City staff could not confirm whether visitors at the Marina received it.",
     "partly", "mixed"),
    ("The tsunami warning center's message gave no arrival times, so the Police Department relied on its own "
     "estimates.", "partly", "mixed"),
    ("The City will review its evacuation procedures and update the tsunami evacuation map.", "not", "other"),
    ("Outdoor sirens were not sounded because the City's siren system was decommissioned in 2016.", "not", "other"),
    ("Lesson learned: the City needs a pre-scripted message for tsunami evacuations.", "not", "other"),
    ("Recommendation 4: train EOC staff on AC Alert message templates.", "not", "other"),
    ("The City Council directed the City Manager to report back on warning reforms within 90 days.", "not", "other"),
    ("Berkeley Police officers went door-to-door in the waterfront area.", "not", "other"),
    ("Corrective action: the Fire Department will purchase additional public address systems.", "not", "other"),
    ("The City's after-action review found that its own message reached only 3,000 subscribers.", "not", "other"),
]
NEWS = [
    ("San Mateo County sent an erroneous all-clear message while the tsunami warning was still in effect.", "own", False),
    ("Berkeley officials ordered an evacuation of the waterfront and City of Berkeley police closed the Marina.",
     "other_named", False),
    ("In 2005, a tsunami warning also confused residents along the coast.", "neutral", True),
    ("Residents said the messages were confusing and many did not know whether to leave.", "neutral", False),
]


def main():
    from app import coding, db, jurisdiction as jur, research, server
    from app.config import DEFAULT_SETTINGS
    db.conn()
    server.bootstrap_schema()
    F = {f["name"]: f for f in coding.active_schema()["fields"]}

    def make(location="San Mateo County, CA", name="Tsunami Warning and Erroneous All-Clear"):
        cid = server.create_case({"name": name, "location": location, "date_text": "2024-12-05"}, {}, None,
                                 "search_only", start=False)["id"]

        def src(title, url, stype, label, texts):
            sid = db.insert("sources", {"case_id": cid, "url": url, "final_url": url, "title": title,
                                        "fetch_status": "ok", "relevance_status": "relevant", "excluded": 0,
                                        "origin": "search", "source_type": stype, "incident_label": label,
                                        "retrieved_at": time.time()})
            for i, t in enumerate(texts):
                db.insert("passages", {"id": f"S{sid}-P{i + 1}", "case_id": cid, "source_id": sid, "seq": i + 1,
                                       "page": 1, "para": i + 1, "text": t})
            return sid
        aar = src(AAR_TITLE, AAR_URL, "aar", "this_incident", [t for t, _, _ in AAR])
        news = src("Mistaken message sent during tsunami warning", "https://news.example/tsunami", "media",
                   "this_incident", [t for t, _, _ in NEWS])
        return db.q1("SELECT * FROM cases WHERE id=?", (cid,)), aar, news

    print("[J] Labels")
    case, aar, news = make()
    check("J1 the case's own place comes from the form location", jur.case_places(case) == ["san mateo"],
          jur.case_places(case))
    passages = db.q("SELECT p.*, s.title, s.url, s.source_type FROM passages p JOIN sources s ON s.id=p.source_id "
                    "WHERE p.case_id=? ORDER BY p.source_id, p.seq", (case["id"],))
    scopes = jur.case_scopes(case, passages, coding.source_meta(case["id"]))
    check("J2 the after-action report's home jurisdiction is Berkeley; the news article has none",
          scopes[f"S{aar}-P1"]["home"] == "berkeley" and scopes[f"S{news}-P1"]["home"] is None)
    got = [scopes[f"S{aar}-P{i + 1}"]["scope"] for i in range(len(AAR))]
    want = [s for _, _, s in AAR]
    check("J3 all 16 report passages get the expected scope", got == want,
          [(i + 1, g, w) for i, (g, w) in enumerate(zip(got, want)) if g != w])
    blocked = Counter(c for (t, c, _), i in zip(AAR, range(len(AAR)))
                      if jur.blocks(scopes[f"S{aar}-P{i + 1}"], "POLICY_OR_ADMINISTRATIVE_ACTIONS", "block"))
    check("J4 audit 5 / 3 / 8: exactly the 8 'not valid' passages are blocked, valid and partly valid are kept",
          blocked == Counter({"not": 8}), blocked)
    nscope = [(scopes[f"S{news}-P{i + 1}"]["scope"], scopes[f"S{news}-P{i + 1}"]["other_event"]) for i in range(len(NEWS))]
    check("J5 news: case place kept, another town's actions and another year's event recognised",
          nscope == [(s, e) for _, s, e in NEWS], nscope)
    st_case, _, _ = make(location="California")
    check("J6 a case located only by a state: no places, the check does nothing", jur.case_places(st_case) == [] and
          jur.case_scopes(st_case, passages, {}) == {})

    hmb = {"title": "City of Half Moon Bay After Action Report", "url": "https://hmb.example/aar.pdf", "source_type": "aar"}
    check("J7 a city document that places itself inside the case's county is not another jurisdiction",
          jur.source_home(hmb, "The City of Half Moon Bay, in San Mateo County, activated its EOC.", ["san mateo"]) is None)
    kent = {"title": "Kent County Department of Public Safety After Action Report", "url": "https://kent.example/",
            "source_type": "aar"}
    check("J8 a case located by a city only: the county's own report is not 'another jurisdiction'",
          jur.source_home(kent, "Kent County Emergency Management sent the alert.", ["hartly"], case_has_county=False) is None
          and jur.source_home(kent, "Kent County Emergency Management sent the alert.", ["hartly"]) == "kent")
    own_aar = {"title": "County of San Mateo After Action Report", "url": "https://smcgov.org/aar.pdf", "source_type": "aar"}
    check("J9 the case's own county report has no 'other' home (its passages are never blocked as another's)",
          jur.source_home(own_aar, "The County of San Mateo Office of Emergency Services and the City of Pacifica...",
                          ["san mateo"]) is None)

    print("[B] Evidence selection")
    settings = {**DEFAULT_SETTINGS}
    blocked_ids = {f"S{aar}-P{i + 1}" for i, (_, c, _) in enumerate(AAR) if c == "not"} | {f"S{news}-P2", f"S{news}-P3"}
    strict = [F["POLICY_OR_ADMINISTRATIVE_ACTIONS"], F["FAILURE_VERIFICATION_SOURCE"], F["LESSONS_IDENTIFIED"],
              F["REDUNDANCY_AND_CHANNEL_BEHAVIOR"]]
    diag = []
    batches, pmap, _, per = coding.build_batches(case["id"], strict + [F["TRIGGER_OR_HAZARD_CONTEXT"]], settings, diag)
    sel = {v: set(ids) for v, ids in per.items()}
    check("B1 no blocked passage is selected for a jurisdiction-specific variable",
          all(not (sel[f["name"]] & blocked_ids) for f in strict), {k: sorted(v & blocked_ids) for k, v in sel.items()})
    check("B2 the diagnostics say why a passage was not selected",
          any(d["why"].startswith("not selected (D-100)") and "Berkeley" in d["why"] for d in diag))
    prompt = "\n".join(coding.passage_block(pmap[i], coding.source_meta(case["id"])) for i in pmap)
    check("B3 partly valid passages reach the models with a warning naming both places",
          "ANOTHER JURISDICTION'S DOCUMENT (Berkeley)" in coding.passage_block(pmap[f"S{aar}-P6"], coding.source_meta(case["id"]))
          and "San Mateo County's own actions" in prompt)
    check("B4 a passage naming the case's place carries no warning", not pmap[f"S{aar}-P3"].get("jflags"))
    _, _, _, perf = coding.build_batches(case["id"], strict, {**settings, "passage_jurisdiction_check": "flag"})
    check("B5 mode 'flag' blocks nothing (warnings only)",
          any(set(v) & blocked_ids for v in perf.values()), perf)
    smeta = coding.source_meta(case["id"])
    _, pm_off, idx, _ = coding.build_batches(case["id"], strict, {**settings, "passage_jurisdiction_check": "off"})
    check("B6 mode 'off': no warnings", not any(p.get("jflags") for p in pm_off.values()))
    s_off = coding.evidence_snapshot(case["id"], pm_off, smeta, "cb", settings, idx)
    s_on = coding.evidence_snapshot(case["id"], pmap, smeta, "cb", settings, idx)
    _, pm_st, idx_st, _ = coding.build_batches(st_case["id"], strict, settings)
    check("B7 evidence identity changes only where the check marked something (a state-only case keeps its identity)",
          s_off != s_on and not any(p.get("jflags") for p in pm_st.values()))

    print("[W] Researchers' own coding (reference workbook): false blocks and catch rate")
    from tools import jurisdiction_workbook_check as wbc
    wbpath = str(base.ROOT / "reference" / "MASTER_WFD_Pilot_Workbook_v1.7.xlsx")
    quiet = []
    w = wbc.run(wbpath, out=quiet.append)
    check("W1 no sentence researchers wrote about a case is blocked for that case", w["sentences"] > 300 and
          w["blocked"] == 0, quiet[-6:])
    check("W2 the case's own alerting authority is read as another jurisdiction at most once (Buncombe for Yancey "
          "County, Helene: a scope question)", w["authority_other"] <= 1, quiet)
    x = wbc.cross(wbpath, out=quiet.append)
    check("W3 another place's own report: most of its sentences are blocked when cited for a different case (>= 65 %)",
          x["report"][1] >= 0.65 * x["report"][0], x)

    print("[T] Audit tool")
    import contextlib
    import io
    from tools import jurisdiction_audit
    db.insert("suggestions", {"case_id": case["id"], "run_id": 0, "variable": "POLICY_OR_ADMINISTRATIVE_ACTIONS",
                              "value": "1", "status": "suggested", "stale": 0, "created_at": time.time(),
                              "evidence_json": json.dumps([{"id": f"S{aar}-P{i + 1}", "source_id": aar}
                                                           for i in range(len(AAR))])})
    key = base.TMP / "key.csv"
    key.write_text("passage_id,expected\n" + "".join(f"S{aar}-P{i + 1},{c}\n" for i, (_, c, _) in enumerate(AAR)))
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        jurisdiction_audit.main([str(case["id"]), "--source", str(aar), "--key", str(key)])
    check("T1 the audit tool reads the database and scores an answer key (16 of 16 on the reconstruction)",
          "agreement with the key: 16 of 16" in out.getvalue(), out.getvalue()[-400:])

    print("[G] Gap check and order")
    from app import incident_check as ic
    from app.llm import clients
    order = []
    os.environ["ANTHROPIC_API_KEY"] = "test-not-a-real-key"
    fx = base.TMP / "fx.json"
    fx.write_text(json.dumps({"results": []}))
    os.environ["WFD_TEST_FIXTURE"] = str(fx)

    class H:
        user = "coder1"

    class Checker:
        provider, model = "anthropic", "claude-haiku-5-5"

        def complete(self, system, user, max_tokens=4000, max_attempts=4, schema=None):
            order.append("check")
            res = [{"source": f"S{sid}", "label": "this_incident", "quote": body.strip()[:40], "reason": "t"}
                   for sid, body in re.findall(r"=== S(\d+) ===.*?TEXT:\n(.*?)(?=\n=== S|\nAnswer for:)", user, re.S)]
            return {"text": json.dumps({"results": res}), "input_tokens": 500, "output_tokens": 80, "stop_reason": "end_turn"}
    real_gaps, real_coding, real_client = research.stage_gaps, research.stage_coding, clients.AnthropicClient
    captured = {}

    def gaps(ctx):
        order.append("gaps")
        g = real_gaps(ctx)
        captured.setdefault("gaps", {g_["name"] for g_ in g})
        return g
    research.stage_gaps = gaps
    research.stage_coding = lambda ctx: order.append("coding")
    clients.AnthropicClient = lambda model, key, structured=False: Checker()
    try:
        def run(extra):
            r = server.api_new_case(H(), {"name": "Tsunami Warning and Erroneous All-Clear",
                                          "location": "San Mateo County, CA", "date_text": "12/5/2024",
                                          "mode": "anthropic_only", "start": True,
                                          "settings": {"max_search_rounds": 1, "budget_usd": 8, **extra}})
            sid = db.insert("sources", {"case_id": r["id"], "url": AAR_URL, "final_url": AAR_URL, "title": AAR_TITLE,
                                        "fetch_status": "ok", "relevance_status": "relevant", "excluded": 0,
                                        "origin": "search", "source_type": "aar", "content_hash": f"h{r['id']}",
                                        "n_passages": 8, "text_chars": 900, "retrieved_at": time.time()})
            for i, (t, _, _) in enumerate(AAR[8:]):
                db.insert("passages", {"id": f"S{sid}-P{i + 1}", "case_id": r["id"], "source_id": sid, "seq": i + 1,
                                       "page": 1, "para": i + 1, "text": t})
            order.clear()
            captured.clear()
            research.run_research(db.q1("SELECT * FROM jobs WHERE id=?", (r["job_id"],)))
            return r
        run({})
        check("G1 the incident check runs before the first gap check", order[:2] == ["check", "gaps"], order)
        check("G2 a variable whose only passages are another jurisdiction's own actions stays a gap",
              "POLICY_OR_ADMINISTRATIVE_ACTIONS" in captured.get("gaps", set()), sorted(captured.get("gaps", []))[:8])
        run({"passage_jurisdiction_check": "flag"})
        check("G2b control: with warnings only, the same passages hide that gap (so G2 is the check's doing)",
              "POLICY_OR_ADMINISTRATIVE_ACTIONS" not in captured.get("gaps", set()))
        run({"pause_before_coding": True})
        check("G3 'pause before coding': no incident check before the gap check either", "check" not in order, order)
        run({"incident_check_before_gaps": False})
        check("G4 setting off: the check runs only before coding, as before",
              order and order[0] == "gaps" and "check" in order, order)
    finally:
        research.stage_gaps, research.stage_coding, clients.AnthropicClient = real_gaps, real_coding, real_client

    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("FAILED:\n  " + "\n  ".join(FAIL))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
