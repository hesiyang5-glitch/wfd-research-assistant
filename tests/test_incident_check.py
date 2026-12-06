"""Incident check before analysis (D-078). Run:  python -m tests.test_incident_check

Offline: the checking model and both analysis models are scripted stand-ins; a network guard blocks everything else.
  I1–I12  labels, verified exclusion, manual sources, budget, failures, caching, cut-off replies, setting off
  P1–P7   inside a real job: runs before analysis, excluded evidence never reaches the analysis models, pause-before-
          coding is respected, re-analysis does not re-check, export columns, migration repeatable
"""
from __future__ import annotations

import json
import os
import re
import socket
import sys
import tempfile
import time
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="wfdic_"))
os.environ["WFD_DATA_DIR"] = str(TMP / "data")
for k in ("ANTHROPIC_API_KEY", "TAVILY_API_KEY", "BRAVE_API_KEY", "OPENAI_API_KEY", "OPENAI_BASE_URL", "WFD_TEST_FIXTURE",
          "EMBEDDING_MODEL", "WFD_PASSWORD"):
    os.environ.pop(k, None)
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
PASS, FAIL, NET = [], [], []
_real = socket.socket.connect


def _guard(self, addr):
    host = addr[0] if isinstance(addr, tuple) else str(addr)
    if host not in ("127.0.0.1", "localhost", "::1"):
        NET.append(host)
        raise OSError("network blocked in tests")
    return _real(self, addr)


socket.socket.connect = _guard


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("  PASS " if cond else "  FAIL ") + name + (f"  — {detail}" if detail and not cond else ""))


RIGHT = ("Ferndale earthquake December 5, 2024: a magnitude 7.0 offshore quake triggered a tsunami warning sent to "
         "millions of phones across Northern California; officials canceled it an hour later. ")
WRONG = ("The 2022 Ferndale earthquake struck on December 20, 2022, killing two people; Humboldt County opened shelters "
         "and Caltrans closed roads. ")
BACKGROUND = "Humboldt County is a county on the North Coast of California with a population of about 136,000. "


class Checker:
    """Stand-in for Claude Haiku: labels by keywords, quotes exact text (or a fake quote when told to)."""
    provider, model = "anthropic", "claude-haiku-5-5"
    calls: list = []
    mode = {"fake_quote": False, "fail": False, "cut": False}

    def complete(self, system, user, max_tokens=4000, max_attempts=4, schema=None):
        from app.llm.clients import LLMError
        Checker.calls.append(user)
        if Checker.mode["fail"]:
            raise LLMError("HTTP 500 from provider (test)", possibly_billed=True, attempts=1)
        res = []
        for sid, body in re.findall(r"=== S(\d+) ===.*?TEXT:\n(.*?)(?=\n=== S|\nAnswer for:)", user, re.S):
            if "2022" in body:
                q = "struck on December 20, 2022" if not Checker.mode["fake_quote"] else "a sentence that is not there"
                res.append({"source": f"S{sid}", "label": "different_incident", "other_incident": "2022 Ferndale earthquake",
                            "quote": q, "reason": "about the 2022 quake"})
            elif "clearing volumes" in body:
                res.append({"source": f"S{sid}", "label": "unrelated", "other_incident": "", "quote": "",
                            "reason": "a financial clearing report"})
            elif "population" in body:
                res.append({"source": f"S{sid}", "label": "background", "other_incident": "", "quote": "", "reason": "county facts"})
            else:
                q = "triggered a tsunami warning sent to millions of phones" if not Checker.mode.get("no_this_quote") else ""
                res.append({"source": f"S{sid}", "label": "this_incident", "other_incident": "", "quote": q, "reason": "the 2024 warning"})
        return {"text": json.dumps({"results": res}), "input_tokens": 800, "output_tokens": 120,
                "stop_reason": "max_tokens" if Checker.mode["cut"] else "end_turn"}


def main():
    from app import coding, db, migrations, research, server
    from app.config import DEFAULT_SETTINGS
    from app import incident_check as ic
    db.conn()
    server.bootstrap_schema()

    class H:
        user = "coder1"

    def new_case(name="Tsunami/Earthquake Early Warning", extra=None):
        r = server.api_new_case(H(), {"name": name, "location": "Humboldt County, Ferndale, CA", "date_text": "12/5/2024",
                                      "start": False, "run_mode": "search_only", "settings": {"budget_usd": 8, **(extra or {})}})
        return db.q1("SELECT * FROM cases WHERE id=?", (r["id"],))

    def add(cid, title, text, kind="text"):
        sid = research.ingest_manual(cid, "text", {"title": title, "text": (text + f" ({title}) ") * 6})
        # like the real cases: the first relevance filter let these through as "relevant"
        db.update("sources", sid, {"relevance_status": "relevant", **({} if kind == "paste" else {"origin": "search"})})
        return sid

    settings = {**DEFAULT_SETTINGS, "budget_usd": 8}
    logs = []
    log = lambda lvl, m: logs.append(m)

    print("[I] Labels and exclusion")
    case = new_case()
    s_right = add(case["id"], "Tsunami warning canceled", RIGHT)
    s_wrong = add(case["id"], "2022 Ferndale earthquake", WRONG)
    s_bg = add(case["id"], "Humboldt County", BACKGROUND)
    s_manual = add(case["id"], "Pasted note about 2022", WRONG, kind="paste")
    extra = [add(case["id"], f"Report {i}", RIGHT) for i in range(3)]
    Checker.calls.clear()
    rep = ic.run_incident_check(case, settings, None, log, 8.0, client=Checker())
    row = {s["id"]: s for s in db.q("SELECT * FROM sources WHERE case_id=?", (case["id"],))}
    check("I1 every source gets a label (this incident / different incident / background)",
          row[s_right]["incident_label"] == "this_incident" and row[s_wrong]["incident_label"] == "different_incident"
          and row[s_bg]["incident_label"] == "background", {k: v["incident_label"] for k, v in row.items()})
    check("I2 a verified different-incident source is excluded, with the model, the other incident and the quote in the reason",
          row[s_wrong]["excluded"] == 1 and "claude-haiku-5-5" in row[s_wrong]["exclude_reason"]
          and "2022 Ferndale earthquake" in row[s_wrong]["exclude_reason"] and "December 20, 2022" in row[s_wrong]["exclude_reason"])
    check("I3 this-incident and background sources are kept", row[s_right]["excluded"] == 0 and row[s_bg]["excluded"] == 0)
    check("I4 a source a researcher added by hand is labelled but never excluded automatically",
          row[s_manual]["incident_label"] == "different_incident" and row[s_manual]["excluded"] == 0)
    check("I5 5 sources per request (7 sources → 2 requests), each request's cost in the ledger",
          len(Checker.calls) == 2 and db.q1("SELECT COUNT(*) n FROM usage WHERE case_id=? AND note LIKE 'incident check (%'",
                                            (case["id"],))["n"] == 2 and rep["cost_usd"] > 0, (len(Checker.calls), rep))
    check("I6 the run log says what was checked and what was excluded", any("incident check" in m and f"S{s_wrong}" in m for m in logs))
    Checker.calls.clear()
    ic.run_incident_check(case, settings, None, log, 8.0, client=Checker())
    check("I7 a checked source is not checked again (no new request)", not Checker.calls)

    case2 = new_case("Same incident, second case")
    db.update("cases", case2["id"], {"name": case["name"]})
    case2 = db.q1("SELECT * FROM cases WHERE id=?", (case2["id"],))
    add(case2["id"], "2022 Ferndale earthquake", WRONG)
    Checker.calls.clear()
    r2 = ic.run_incident_check(case2, settings, None, log, 8.0, client=Checker())
    check("I8 the same content for the same incident is reused from the cache (no request, same result)",
          not Checker.calls and r2["cache_hits"] == 1 and len(r2["excluded"]) == 1, r2)

    case3 = new_case("Fake quote case")
    w3 = add(case3["id"], "2022 Ferndale earthquake", WRONG)
    Checker.mode["fake_quote"] = True
    ic.run_incident_check(case3, settings, None, log, 8.0, client=Checker())
    Checker.mode["fake_quote"] = False
    r = db.q1("SELECT * FROM sources WHERE id=?", (w3,))
    check("I9 a 'different incident' whose quote is not in the source becomes 'unsure' and is NOT excluded",
          r["incident_label"] == "unsure" and r["excluded"] == 0 and "quote not found" in (r["incident_note"] or ""), dict(r))

    case4 = new_case("Budget case")
    add(case4["id"], "2022 Ferndale earthquake", WRONG)
    Checker.calls.clear()
    r4 = ic.run_incident_check(case4, settings, None, log, 0.000001, client=Checker())
    check("I10 not enough budget: nothing is sent, nothing excluded, sources stay unchecked",
          not Checker.calls and not r4["excluded"] and "limit reached" in (r4["skipped"] or "")
          and db.q1("SELECT incident_label FROM sources WHERE case_id=?", (case4["id"],))["incident_label"] is None, r4)

    case5 = new_case("Failure case")
    add(case5["id"], "2022 Ferndale earthquake", WRONG)
    Checker.mode["fail"] = True
    Checker.calls.clear()
    r5 = ic.run_incident_check(case5, settings, None, log, 8.0, client=Checker())
    Checker.mode["fail"] = False
    check("I11 a request that fails and may have been billed: counted at worst case, not retried, source kept unchecked",
          len(Checker.calls) == 1 and db.q1("SELECT COUNT(*) n FROM usage WHERE case_id=? AND estimated=1", (case5["id"],))["n"] == 1
          and db.q1("SELECT excluded, incident_label FROM sources WHERE case_id=?", (case5["id"],))["incident_label"] is None)

    case6 = new_case("Cut-off case")
    add(case6["id"], "2022 Ferndale earthquake", WRONG)
    Checker.mode["cut"] = True
    ic.run_incident_check(case6, settings, None, log, 8.0, client=Checker())
    Checker.mode["cut"] = False
    r6 = db.q1("SELECT * FROM sources WHERE case_id=?", (case6["id"],))
    check("I12 a cut-off reply: 'unsure', nothing excluded, not cached",
          r6["incident_label"] == "unsure" and r6["excluded"] == 0
          and db.cache_get(ic._cache_key("claude-haiku-5-5", case6, r6["content_hash"])) is None)

    case7 = new_case("Off case")
    add(case7["id"], "2022 Ferndale earthquake", WRONG)
    Checker.calls.clear()
    r7 = ic.run_incident_check(case7, {**settings, "incident_check": False}, None, log, 8.0, client=Checker())
    check("I13 switched off in settings: nothing sent, nothing labelled", not Checker.calls and r7["skipped"])

    print("[P] Inside a job")
    from app.llm import clients
    os.environ["ANTHROPIC_API_KEY"] = "test-not-a-real-key"
    os.environ["OPENAI_API_KEY"] = "test-not-a-real-key"
    coding_prompts = []

    class Coder:
        supports_schema = False

        def __init__(self, provider, model):
            self.provider, self.model = provider, model

        def generation_settings(self):
            return {"stand_in": self.provider}

        def check_available(self):
            return None

        def complete(self, system, user, max_tokens=4000, max_attempts=4, schema=None):
            coding_prompts.append(user)
            names = [l.split("### ")[1].split("  (")[0] for l in user.splitlines() if l.startswith("### ")]
            return {"text": json.dumps({"results": [{"variable": n, "value": "", "status": "insufficient_evidence",
                                                     "evidence_status": "INSUFFICIENT", "evidence": []} for n in names]}),
                    "input_tokens": 500, "output_tokens": 100, "stop_reason": "end_turn"}

    def fake_make_client(provider, model, settings=None):
        return Coder(provider, "claude-sonnet-5-5" if provider == "anthropic" else "gpt-6.1-sol")
    orig_make, orig_anth = clients.make_client, clients.AnthropicClient
    clients.make_client = fake_make_client
    clients.AnthropicClient = lambda model, key, structured=False: Checker()
    fx = TMP / "fx.json"
    fx.write_text(json.dumps({"results": []}))
    os.environ["WFD_TEST_FIXTURE"] = str(fx)
    try:
        r = server.api_new_case(H(), {"name": "Tsunami/Earthquake Early Warning", "location": "Humboldt County, CA",
                                      "date_text": "12/5/2024", "mode": "dual_independent", "start": True,
                                      "settings": {"max_search_rounds": 0, "budget_usd": 8, "openai_budget_usd": 8}})
        cid = r["id"]
        good = add(cid, "Tsunami warning canceled", RIGHT)
        bad = add(cid, "2022 Ferndale earthquake", WRONG)
        Checker.calls.clear()
        coding_prompts.clear()
        research.run_research(db.q1("SELECT * FROM jobs WHERE id=?", (r["job_id"],)))
        job = db.q1("SELECT * FROM jobs WHERE id=?", (r["job_id"],))
        st = json.loads(job["state_json"] or "{}")
        bad_row = db.q1("SELECT * FROM sources WHERE id=?", (bad,))
        check("P1 the job runs the check before analysis and finishes", job["status"] == "done" and Checker.calls
              and st.get("incident_check", {}).get("checked", 0) >= 2, f"{job['status']} {job['message']} {st.get('incident_check')}")
        check("P2 the different-incident source is excluded before analysis", bad_row["excluded"] == 1)
        check("P3 no passage of the excluded source reaches either analysis model",
              coding_prompts and not any(f"[S{bad}-P" in p for p in coding_prompts)
              and any(f"[S{good}-P" in p for p in coding_prompts), len(coding_prompts))
        n_before = len(Checker.calls)
        rr = server.api_recode(H(), cid, {"mode": "dual_independent"})
        research.run_research(db.q1("SELECT * FROM jobs WHERE id=?", (rr["job_id"],)))
        check("P4 re-analysis does not check the same sources again", len(Checker.calls) == n_before)

        r2 = server.api_new_case(H(), {"name": "Paused case", "location": "Humboldt County, CA", "date_text": "12/5/2024",
                                       "mode": "dual_independent", "start": True,
                                       "settings": {"max_search_rounds": 0, "budget_usd": 8, "openai_budget_usd": 8,
                                                    "pause_before_coding": True}})
        add(r2["id"], "2022 Ferndale earthquake", WRONG)
        Checker.calls.clear()
        research.run_research(db.q1("SELECT * FROM jobs WHERE id=?", (r2["job_id"],)))
        check("P5 'pause before coding': nothing is sent (not even the check) before the owner approves",
              not Checker.calls and db.q1("SELECT status FROM jobs WHERE id=?", (r2["job_id"],))["status"] == "needs_input")
    finally:
        clients.make_client, clients.AnthropicClient = orig_make, orig_anth

    # ---- v2 (D-081): stricter labels, better excerpts, background capped in retrieval ----
    case9 = new_case(name="Ferndale tsunami warning cancellation")
    s9 = add(case9["id"], "Report", RIGHT)
    Checker.calls.clear()
    Checker.mode["no_this_quote"] = True
    ic.run_incident_check(case9, settings, None, log, 8.0, client=Checker())
    Checker.mode["no_this_quote"] = False
    r9 = db.q1("SELECT * FROM sources WHERE id=?", (s9,))
    check("V1 'this incident' without an exact quote describing the incident becomes 'unsure' (never excluded)",
          r9["incident_label"] == "unsure" and r9["excluded"] == 0 and "no exact quote" in (r9["incident_note"] or ""))
    check("V2 the instructions say shared place/alert words are not enough and ask for a quote for 'this incident'",
          "is NOT enough for this_incident" in ic.SYSTEM and "for this_incident: the part describing this" in ic.SYSTEM
          and ic.CHECK_VERSION in ("incident-check-v2", "incident-check-v3", "incident-check-v4"))
    long_cid = case9["id"]
    lsid = research.ingest_manual(long_cid, "text", {"title": "County annual report", "text": "\n\n".join(
        [f"Section {i}: the county budget, parks, roads and staffing were reviewed in detail this year. " * 4
         for i in range(14)] + ["During the Ferndale tsunami warning the county sent alerts that were later cancelled."])})
    ex = ic._excerpt(lsid, ic._name_words(case9))
    check("V3 excerpt = opening text plus a later passage that mentions the incident's name words",
          ex.startswith("Section 0") and "[…]" in ex and "Ferndale tsunami warning" in ex and len(ex) <= ic.EXCERPT_CHARS)
    check("V4 default model is Claude Haiku 5.5, priced", DEFAULT_SETTINGS["incident_check_model"] == "claude-haiku-5-5"
          and __import__("app.llm.clients", fromlist=["cost_usd"]).cost_usd("claude-haiku-5-5", 1000, 100) is not None)

    # background cap in passage selection
    cb = new_case(name="Ferndale tsunami warning cap test")
    cbid = cb["id"]
    bgs = []
    for j in range(3):
        sid = db.insert("sources", {"case_id": cbid, "url": f"https://bg{j}.org", "final_url": f"https://bg{j}.org",
                                    "title": f"Law {j}", "fetch_status": "ok", "relevance_status": "relevant", "excluded": 0,
                                    "origin": "search", "retrieved_at": time.time(), "incident_label": "background"})
        bgs.append(sid)
        for i in range(4):
            db.insert("passages", {"id": f"S{sid}-P{i + 1}", "case_id": cbid, "source_id": sid, "seq": i + 1, "page": 1,
                                   "para": i + 1, "text": f"State law and policy framework for emergency alert and warning "
                                                          f"systems, regulation and statute {j} {i}"})
    for j in range(3):
        sid = db.insert("sources", {"case_id": cbid, "url": f"https://ev{j}.org", "final_url": f"https://ev{j}.org",
                                    "title": f"News {j}", "fetch_status": "ok", "relevance_status": "relevant", "excluded": 0,
                                    "origin": "search", "retrieved_at": time.time(), "incident_label": "this_incident"})
        for i in range(3):
            db.insert("passages", {"id": f"S{sid}-P{i + 1}", "case_id": cbid, "source_id": sid, "seq": i + 1, "page": 1,
                                   "para": i + 1, "text": f"The tsunami warning alert was sent to phones then cancelled {j} {i}"})
    fields = [f for f in coding.schema_for_case(cb)["fields"] if f["name"] in
              ("SUMMARY", "REGULATORY_OR_POLICY_FRAMEWORK", "ALERT_CORRECTION_OR_UPDATE")]
    diag = []
    per_var = coding.build_batches(cbid, fields, {**coding.DEFAULT_SETTINGS}, diag)[3]
    nbg = {v: sum(1 for pid in ids if int(pid.split("-")[0][1:]) in bgs) for v, ids in per_var.items()}
    check("V5 at most 2 passages from general-background sources per variable; context variables up to 4",
          all(n <= 2 for v, n in nbg.items() if v != "REGULATORY_OR_POLICY_FRAMEWORK")
          and nbg.get("REGULATORY_OR_POLICY_FRAMEWORK", 0) <= 4 and nbg.get("REGULATORY_OR_POLICY_FRAMEWORK", 0) >= 3, nbg)
    # D-089: this-incident passages now come first, so background passages beyond the cap may be dropped as "below the
    # top k" before the cap is reached; either way every unselected background passage carries a reason (cap, below top k, or per-source limit)
    bg_rows = [d for d in diag if d["source_id"] in bgs and not d["selected"]]
    check("V6 every unselected background passage is explained in retrieval diagnostics",
          bool(bg_rows) and all((d["why"] or "").startswith("not selected:") for d in bg_rows))
    sm = coding.source_meta(cbid)
    blk = coding.passage_block({"id": f"S{bgs[0]}-P1", "source_id": bgs[0], "page": 1, "text": "x"}, sm)
    check("V7 both models see the background flag with the passage and in the source inventory",
          "GENERAL BACKGROUND" in blk and "GENERAL BACKGROUND" in coding.source_inventory(
              {f"S{bgs[0]}-P1": {"source_id": bgs[0]}}, sm))

    # ---- v3 (D-082): unrelated pages excluded, same event elsewhere in the area, longer replies, reviewer restores ----
    case10 = new_case(name="Ferndale tsunami warning v3")
    s_unrel = add(case10["id"], "Cboe Clear Volumes Report", "Monthly clearing volumes report for European equities. ")
    s_unrel_manual = add(case10["id"], "Pasted clearing report", "Monthly clearing volumes report, pasted. ", kind="paste")
    db.update("sources", s_unrel_manual, {"origin": "paste"})
    Checker.calls.clear()
    ic.run_incident_check(case10, settings, None, log, 8.0, client=Checker())
    u1 = db.q1("SELECT * FROM sources WHERE id=?", (s_unrel,))
    u2 = db.q1("SELECT * FROM sources WHERE id=?", (s_unrel_manual,))
    check("U1 an unrelated page (finance, jobs, software) is excluded with the model's reason; a pasted one is not",
          u1["incident_label"] == "unrelated" and u1["excluded"] == 1 and "unrelated to warnings" in u1["exclude_reason"]
          and u2["incident_label"] == "unrelated" and u2["excluded"] == 0)
    check("U2 instructions: same event elsewhere in the affected area is this_incident; 'unrelated' label; longer replies",
          "focuses on another town, county or agency of the affected area is this_incident" in ic.SYSTEM
          and "- unrelated:" in ic.SYSTEM and ic.MAX_OUT >= 4000 and ic.CHECK_VERSION in ("incident-check-v3", "incident-check-v4"))
    server.api_patch_source(H(), str(s_unrel), {"excluded": False, "reason": "checking it myself"})
    u1 = db.q1("SELECT * FROM sources WHERE id=?", (s_unrel,))
    blk = coding.passage_block({"id": f"S{s_unrel}-P1", "source_id": s_unrel, "page": 1, "text": "x"},
                               coding.source_meta(case10["id"]))
    check("U3 a researcher's restore is recorded (kept by reviewer), never re-excluded by the check, no warning flag to the models",
          u1["excluded"] == 0 and u1["incident_label"] == "kept_by_reviewer" and "Restored by reviewer" in u1["incident_note"]
          and s_unrel not in [r["id"] for r in ic.pending_sources(case10["id"])] and "INCIDENT CHECK" not in blk)

    from app import export
    import io
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(export.xlsx(cid, True)), read_only=True)
    hdr = [c for c in next(wb["Sources"].iter_rows(max_row=1, values_only=True))]
    check("P6 the Sources sheet of the Excel export shows the label, note, quote and model",
          all(k in hdr for k in ("incident_label", "incident_note", "incident_quote", "incident_model")), hdr)
    c = db.conn()
    again = migrations.migrate(c)
    check("P7 the database change is additive and repeatable (second run adds nothing)", again == [], again)
    check("P8 no network access was attempted", not NET, str(NET))
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("FAILED:", *FAIL, sep="\n  ")
        sys.exit(1)


if __name__ == "__main__":
    main()
