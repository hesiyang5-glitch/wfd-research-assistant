"""D-099: no coding from unchecked sources; labels re-checked when the incident description changes; the incident check
runs before each evidence-gap check. Run:  python -m tests.test_label_recheck

Offline: the checking model and both analysis models are scripted stand-ins (from tests/test_incident_check.py); a
network guard blocks everything else.
  R1–R8  label basis: stored, legacy labels re-checked from the cache for free, description / aliases changes re-check,
         reviewer decisions never re-checked, cut-off replies stay unchecked, which sources count for coding
  G1–G4  inside a job: stop before coding when sources are unchecked (no coding request), continue after a successful
         check, switched-off check still codes (with a warning), stop message in the job
  O1–O2  order: the incident check runs before every gap check; a wrong-incident source is excluded before it
"""
from __future__ import annotations

import json
import os
import sys

from tests import test_incident_check as base  # sets data dir, removes keys, installs the network guard

check, PASS, FAIL, NET, Checker = base.check, base.PASS, base.FAIL, base.NET, base.Checker
RIGHT, WRONG = base.RIGHT, base.WRONG


def main():
    from app import db, research, server
    from app.config import DEFAULT_SETTINGS
    from app import incident_check as ic
    db.conn()
    server.bootstrap_schema()

    class H:
        user = "coder1"

    def new_case(name="Tsunami/Earthquake Early Warning", extra=None, **fields):
        r = server.api_new_case(H(), {"name": name, "location": "Humboldt County, Ferndale, CA", "date_text": "12/5/2024",
                                      "start": False, "run_mode": "search_only", **fields,
                                      "settings": {"budget_usd": 8, **(extra or {})}})
        return db.q1("SELECT * FROM cases WHERE id=?", (r["id"],))

    def add(cid, title, text, origin="search"):
        sid = research.ingest_manual(cid, "text", {"title": title, "text": (text + f" ({title}) ") * 6})
        db.update("sources", sid, {"relevance_status": "relevant", **({} if origin == "paste" else {"origin": origin})})
        return sid

    def reload(cid):
        return db.q1("SELECT * FROM cases WHERE id=?", (cid,))

    settings = {**DEFAULT_SETTINGS, "budget_usd": 8}
    logs = []
    log = lambda lvl, m: logs.append(m)

    print("[R] Label basis")
    case = new_case("Ferndale tsunami warning (recheck)")
    s_right = add(case["id"], "Tsunami warning canceled", RIGHT)
    s_wrong = add(case["id"], "2022 Ferndale earthquake", WRONG)
    Checker.calls.clear()
    ic.run_incident_check(case, settings, None, log, 8.0, client=Checker())
    row = db.q1("SELECT * FROM sources WHERE id=?", (s_right,))
    check("R1 a label stores its basis (check version + incident description + text); nothing is pending afterwards",
          row["incident_hash"] == ic.label_basis(case, row["content_hash"]) and not ic.pending_sources(case["id"]), row["incident_hash"])

    db.update("sources", s_right, {"incident_hash": row["content_hash"]})  # a label saved before D-099
    check("R2a a label saved before D-099 (basis = text only) is out of date", [s["id"] for s in ic.pending_sources(case["id"])] == [s_right])
    Checker.calls.clear()
    r = ic.run_incident_check(case, settings, None, log, 8.0, client=Checker())
    row = db.q1("SELECT * FROM sources WHERE id=?", (s_right,))
    check("R2b ... and is re-checked from the cache: no request, no cost, same label, basis now stored",
          not Checker.calls and r["cache_hits"] == 1 and r["cost_usd"] == 0 and row["incident_label"] == "this_incident"
          and row["incident_hash"] == ic.label_basis(case, row["content_hash"]), r)

    db.update("cases", case["id"], {"details": "A tsunami warning reached phones in San Francisco by mistake."})
    case = reload(case["id"])
    pend = [s["id"] for s in ic.pending_sources(case["id"])]
    Checker.calls.clear()
    ic.run_incident_check(case, settings, None, log, 8.0, client=Checker())
    check("R3 changing 'what happened' makes the kept labels out of date; they are checked again (new request) with the "
          "new description", pend == [s_right] and len(Checker.calls) == 1 and "San Francisco by mistake" in Checker.calls[0],
          (pend, len(Checker.calls)))

    db.update("cases", case["id"], {"aliases": "Humboldt tsunami alert"})
    case = reload(case["id"])
    Checker.calls.clear()
    ic.run_incident_check(case, settings, None, log, 8.0, client=Checker())
    check("R4 changing the aliases re-checks too, and the aliases are shown to the checking model",
          len(Checker.calls) == 1 and "ALSO KNOWN AS: Humboldt tsunami alert" in Checker.calls[0])

    import hashlib
    plain = new_case("No alias case")
    old_identity = hashlib.sha256(f"{plain['name']}|{plain['location']}|{plain['date_text']}|{plain['details'] or ''}"
                                  .encode()).hexdigest()[:16]
    check("R5 a case without aliases keeps the identity used before D-099 (earlier cache entries stay valid, nothing re-paid)",
          ic._identity(plain) == old_identity and "ALSO KNOWN AS" not in ic.build_prompt(plain, [], {}))

    kept = add(case["id"], "Restored by reviewer", WRONG)
    db.update("sources", kept, {"incident_label": "kept_by_reviewer", "incident_hash": "whatever"})
    db.update("cases", case["id"], {"details": "changed again"})
    case = reload(case["id"])
    check("R6 a reviewer's own decision (kept by reviewer) is never re-checked",
          kept not in [s["id"] for s in ic.pending_sources(case["id"])])

    cut = new_case("Cut-off recheck case")
    s_cut = add(cut["id"], "Tsunami warning canceled", RIGHT)
    Checker.mode["cut"] = True
    ic.run_incident_check(cut, settings, None, log, 8.0, client=Checker())
    Checker.mode["cut"] = False
    rc = db.q1("SELECT * FROM sources WHERE id=?", (s_cut,))
    check("R7 a label from a cut-off reply has no basis: the source still counts as unchecked for coding",
          rc["incident_label"] == "unsure" and not rc["incident_hash"]
          and [s["id"] for s in ic.unchecked_for_coding(cut)] == [s_cut])

    mix = new_case("Which sources count")
    m_search = add(mix["id"], "Found by search", RIGHT)
    add(mix["id"], "Pasted by researcher", RIGHT, origin="paste")
    m_irr = add(mix["id"], "Low score", RIGHT)
    db.update("sources", m_irr, {"relevance_status": "irrelevant"})
    check("R8 only sources the analysis would use count: hand-added and 'irrelevant' sources do not",
          [s["id"] for s in ic.unchecked_for_coding(mix)] == [m_search])

    print("[G] Stop before coding")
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

    orig_make, orig_anth = clients.make_client, clients.AnthropicClient
    clients.make_client = lambda provider, model, settings=None: Coder(provider, "claude-sonnet-5-5" if provider == "anthropic" else "gpt-6.1-sol")
    clients.AnthropicClient = lambda model, key, structured=False: Checker()
    fx = base.TMP / "fx_recheck.json"
    fx.write_text(json.dumps({"results": []}))
    os.environ["WFD_TEST_FIXTURE"] = str(fx)
    orig_check, orig_gaps = ic.run_incident_check, research.stage_gaps
    try:
        r = server.api_new_case(H(), {"name": "Tsunami/Earthquake Early Warning", "location": "Humboldt County, CA",
                                      "date_text": "12/5/2024", "mode": "single", "start": True,
                                      "settings": {"max_search_rounds": 0, "budget_usd": 8}})
        cid = r["id"]
        add(cid, "Tsunami warning canceled", RIGHT)
        Checker.mode["fail"] = True
        coding_prompts.clear()
        research.run_research(db.q1("SELECT * FROM jobs WHERE id=?", (r["job_id"],)))
        Checker.mode["fail"] = False
        job = db.q1("SELECT * FROM jobs WHERE id=?", (r["job_id"],))
        check("G1 the check failed, so the sources are unchecked: the run stops before coding, no coding request is made",
              job["status"] == "needs_input" and not coding_prompts and "Stopped before coding" in (job["message"] or ""),
              f"{job['status']} {job['message']}")
        check("G2 the message names the sources, the reason and what to do", "S" in job["message"] and "Re-analyze" in job["message"]
              and "reason:" in job["message"])
        rr = server.api_recode(H(), cid, {"mode": "single"})
        research.run_research(db.q1("SELECT * FROM jobs WHERE id=?", (rr["job_id"],)))
        job2 = db.q1("SELECT * FROM jobs WHERE id=?", (rr["job_id"],))
        check("G3 Re-analyze checks the sources first, then codes", job2["status"] == "done" and coding_prompts,
              f"{job2['status']} {job2['message']}")

        r3 = server.api_new_case(H(), {"name": "Check off", "location": "Humboldt County, CA", "date_text": "12/5/2024",
                                       "mode": "single", "start": True,
                                       "settings": {"max_search_rounds": 0, "budget_usd": 8, "incident_check": False}})
        add(r3["id"], "Tsunami warning canceled", RIGHT)
        coding_prompts.clear()
        research.run_research(db.q1("SELECT * FROM jobs WHERE id=?", (r3["job_id"],)))
        j3 = db.q1("SELECT * FROM jobs WHERE id=?", (r3["job_id"],))
        lg = " ".join(x["message"] for x in db.q("SELECT message FROM job_log WHERE job_id=?", (r3["job_id"],)))
        check("G4 incident check switched off for the case: coding goes ahead (researcher's choice), with a warning",
              j3["status"] == "done" and coding_prompts and "without an incident check" in lg, j3["message"])

        print("[O] Order")
        events = []

        def rec_check(case, *a, **k):
            events.append("check")
            return orig_check(case, *a, **k)

        def rec_gaps(ctx):
            from app.retrieval import load_case_passages
            ids = {p["source_id"] for p in load_case_passages(ctx.case["id"])}
            events.append(("gaps", ids))
            return orig_gaps(ctx)

        ic.run_incident_check = rec_check
        research.stage_gaps = rec_gaps
        r4 = server.api_new_case(H(), {"name": "Tsunami/Earthquake Early Warning", "location": "Humboldt County, CA",
                                       "date_text": "12/5/2024", "mode": "single", "start": True,
                                       "settings": {"max_search_rounds": 2, "budget_usd": 8}})
        add(r4["id"], "Tsunami warning canceled", RIGHT)
        bad = add(r4["id"], "2022 Ferndale earthquake", WRONG)
        research.run_research(db.q1("SELECT * FROM jobs WHERE id=?", (r4["job_id"],)))
        gi = [i for i, e in enumerate(events) if isinstance(e, tuple)]
        check("O1 the incident check runs before every evidence-gap check",
              gi and all(events[i - 1] == "check" for i in gi), [e if isinstance(e, str) else e[0] for e in events])
        check("O2 the wrong-incident source is already excluded when the gap check looks at the evidence",
              gi and all(bad not in events[i][1] for i in gi))
    finally:
        clients.make_client, clients.AnthropicClient = orig_make, orig_anth
        ic.run_incident_check, research.stage_gaps = orig_check, orig_gaps

    check("N no network access was attempted", not NET, NET)
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
