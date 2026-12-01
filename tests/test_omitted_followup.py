"""D-055: a complete reply that leaves variables out gets ONE follow-up request for just those variables.
Run:  python -m tests.test_omitted_followup   (offline: stand-in model, network guard)"""
from __future__ import annotations

import json
import os
import socket
import sys
import tempfile
import time
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="wfdof_"))
os.environ["WFD_DATA_DIR"] = str(TMP / "data")
for k in ("ANTHROPIC_API_KEY", "TAVILY_API_KEY", "BRAVE_API_KEY", "OPENAI_API_KEY", "OPENAI_BASE_URL", "WFD_TEST_FIXTURE",
          "EMBEDDING_MODEL"):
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
    print(("  PASS " if cond else "  FAIL ") + name + ("" if cond else f"  -- {detail}"))


VARS = ["COUNTRY", "CITY_OR_TOWN"]  # coded together in one batch


class Fake:
    """Answers every variable blank/INSUFFICIENT, except that it leaves out the names in `drop[n]` on its n-th call."""
    provider, model = "anthropic", "claude-sonnet-5-5"
    supports_schema = False

    def __init__(self, drop: dict, mode: str = "ok"):
        self.drop, self.mode, self.calls = drop, mode, []

    def generation_settings(self):
        return {"api": "messages"}

    def complete(self, system, user, max_tokens=4000):
        n = len(self.calls)
        names = [l.split("### ")[1].split("  (")[0].strip() for l in user.splitlines() if l.startswith("### ")]
        self.calls.append(names)
        keep = [x for x in names if x not in self.drop.get(n, set())]
        if self.mode == "followup_truncated" and n >= 1:
            return {"text": '{"results": [', "input_tokens": 500, "output_tokens": max_tokens, "stop_reason": "max_tokens"}
        body = {"results": [{"variable": x, "value": "", "evidence_status": "INSUFFICIENT", "evidence": [],
                             "rationale": "No passage addresses this.", "missing_evidence": "x"} for x in keep]}
        return {"text": json.dumps(body), "input_tokens": 1000, "output_tokens": 200, "stop_reason": "end_turn"}


def main():
    from app import coding, db, research
    from app.config import DEFAULT_SETTINGS
    from app.server import bootstrap_schema

    db.conn()
    bootstrap_schema()
    schema = coding.active_schema()
    settings = {**DEFAULT_SETTINGS, "max_search_rounds": 0}

    def new_case():
        cid = db.insert("cases", {"name": "Hill Country flash flood", "location": "Kerr County, Texas",
                                  "date_text": "July 4, 2025", "details": "", "known_links": "", "aliases": "",
                                  "schema_version_id": schema["id"], "status": "new", "identity_json": "{}",
                                  "settings_json": json.dumps(settings), "created_at": time.time(), "updated_at": time.time()})
        research.ingest_manual(cid, "text", {"title": "note", "text": ("Kerr County in Texas, United States did not send "
                                             "CodeRED alerts during the July 4, 2025 flash flood in Kerrville. " * 30)})
        return db.q1("SELECT * FROM cases WHERE id=?", (cid,))

    logs = []
    log = lambda lvl, msg: logs.append((lvl, msg))

    print("[1] Omitted variables get one follow-up request")
    case = new_case()
    f = Fake({0: {"COUNTRY"}})
    rep = coding.run_coding(case, settings, f, None, log, 10.0, VARS)
    check("1 two requests: the batch, then a follow-up with ONLY the omitted variables",
          len(f.calls) == 2 and sorted(f.calls[0]) == sorted(VARS) and f.calls[1] == ["COUNTRY"], f.calls)
    rows = {r["variable"]: r for r in db.q("SELECT * FROM suggestions WHERE run_id=?", (rep["run_id"],))}
    check("2 every variable ends with exactly one result, none 'model_error'",
          set(VARS) <= set(rows) and all(rows[v]["status"] != "model_error" for v in VARS)
          and db.q1("SELECT COUNT(*) n FROM suggestions WHERE run_id=? AND variable IN (?,?)",
                    (rep["run_id"], *VARS))["n"] == 2, {v: rows.get(v, {}).get("status") for v in VARS})
    calls = db.q("SELECT batch_no, n_batches, status, variables_json FROM model_calls WHERE run_id=? ORDER BY id",
                 (rep["run_id"],))
    check("3 the follow-up is its own recorded request (ledger: batch 2 of 2, complete)",
          len(calls) == 2 and calls[1]["batch_no"] == 2 and calls[1]["n_batches"] == 2 and calls[1]["status"] == "complete"
          and json.loads(calls[1]["variables_json"]) == ["COUNTRY"], calls)
    u = db.q("SELECT note, cost_usd FROM usage WHERE case_id=? AND kind='model' ORDER BY id", (case["id"],))
    check("4 its cost is recorded and labelled as a follow-up", len(u) == 2 and "follow-up for variables omitted by batch 1"
          in u[1]["note"] and u[1]["cost_usd"] > 0, u)
    check("5 the run log says what happened", any("omitted 1 of 2 variables" in m and "follow-up" in m for _, m in logs), logs[-3:])
    check("6 report counts it", rep["omitted_followups"] == 1 and rep["calls"] == 2)

    print("\n[2] Only once, and caching stays safe")
    case = new_case()
    f = Fake({0: {"COUNTRY"}, 1: {"COUNTRY"}})
    rep = coding.run_coding(case, settings, f, None, log, 10.0, VARS)
    r = db.q1("SELECT status, rationale FROM suggestions WHERE run_id=? AND variable='COUNTRY'", (rep["run_id"],))
    check("7 omitted again in the follow-up → model error, no third request",
          len(f.calls) == 2 and r["status"] == "model_error" and "also in the follow-up" in r["rationale"], (f.calls, r))
    f2 = Fake({})
    rep2 = coding.run_coding(case, settings, f2, None, log, 10.0, VARS)
    check("8 the reply that omitted variables was not cached (re-analysis sends that batch again)",
          len(f2.calls) == 1 and sorted(f2.calls[0]) == sorted(VARS), f2.calls)
    f3 = Fake({})
    coding.run_coding(case, settings, f3, None, log, 10.0, VARS)
    check("9 a complete reply is cached as before (no request on the next run)", f3.calls == [], f3.calls)

    print("\n[3] Never for errors, limits or stops")
    case = new_case()
    f = Fake({0: {"COUNTRY"}}, mode="followup_truncated")
    rep = coding.run_coding(case, settings, f, None, log, 10.0, VARS)
    r = db.q1("SELECT status, rationale FROM suggestions WHERE run_id=? AND variable='COUNTRY'", (rep["run_id"],))
    check("10 a follow-up that is cut off is reported like any cut-off reply, not retried",
          len(f.calls) == 2 and r["status"] == "model_error" and "cut off" in r["rationale"], r)
    case = new_case()
    f = Fake({0: {"COUNTRY"}})
    first = {"n": 0}

    class Cap(coding.CaseLimits):
        def check(self, provider, worst):
            first["n"] += 1
            return None if first["n"] == 1 else "case budget reached (test)"
    real = coding.CaseLimits
    coding.CaseLimits = Cap
    try:
        rep = coding.run_coding(case, settings, f, None, log, 10.0, VARS)
    finally:
        coding.CaseLimits = real
    r = db.q1("SELECT status FROM suggestions WHERE run_id=? AND variable='COUNTRY'", (rep["run_id"],))
    check("11 the follow-up goes through the budget check: over the limit → not sent, 'not coded (limit)'",
          len(f.calls) == 1 and r["status"] == "not_coded_budget" and rep["not_coded_budget"] == ["COUNTRY"], (f.calls, r))
    case = new_case()
    f = Fake({0: {"COUNTRY"}})
    def stop():
        # Stop after the first completed request, regardless of how often safety checks poll.
        return "stopped by the researcher" if f.calls else None
    rep = coding.run_coding(case, settings, f, None, log, 10.0, VARS, stop_check=stop)
    r = db.q1("SELECT status FROM suggestions WHERE run_id=? AND variable='COUNTRY' ORDER BY id DESC", (rep["run_id"],))
    check("12 Stop pressed: the follow-up is not sent (variable marked stopped, nothing billed)",
          len(f.calls) == 1 and r["status"] == "stopped", (f.calls, r))

    print("\n[4] The other provider's batches are untouched")
    case = new_case()
    prep = coding.prepare(case, settings, VARS)
    n_before = len(prep["batches"])
    f = Fake({0: {"COUNTRY"}})
    coding.run_coding(case, settings, f, None, log, 10.0, VARS, prepared=prep)
    check("13 the shared prepared batches are not changed (D-036: both providers get the same batches)",
          len(prep["batches"]) == n_before)
    check("14 no network access attempted", not NET, NET)
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("FAILED:", FAIL)
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
