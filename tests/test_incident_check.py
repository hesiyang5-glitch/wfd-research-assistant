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
    provider, model = "anthropic", "claude-haiku-4-5"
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
            elif "population" in body:
                res.append({"source": f"S{sid}", "label": "background", "other_incident": "", "quote": "", "reason": "county facts"})
            else:
                res.append({"source": f"S{sid}", "label": "this_incident", "other_incident": "", "quote": "", "reason": "the 2024 warning"})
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
          row[s_wrong]["excluded"] == 1 and "claude-haiku-4-5" in row[s_wrong]["exclude_reason"]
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
          and db.cache_get(ic._cache_key("claude-haiku-4-5", case6, r6["content_hash"])) is None)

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
