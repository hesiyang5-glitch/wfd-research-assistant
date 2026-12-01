"""Both providers code at the same time (DECISIONS D-073). Run:
    python -m tests.test_parallel_providers

Fully offline: model providers are scripted stand-ins that wait a little on every request (to make the overlap
measurable), search is the labelled TEST-FIXTURE provider, and a network guard makes any non-local connection fail.
  R1–R6   reservations: the combined budget and attempt limits stay strict under concurrency
  X1–X12  dual coding runs both providers at the same time; results, prompts, stop, failures, timing unchanged
"""
from __future__ import annotations

import json
import os
import re
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="wfdpar_"))
os.environ["WFD_DATA_DIR"] = str(TMP / "data")
for k in ("ANTHROPIC_API_KEY", "TAVILY_API_KEY", "BRAVE_API_KEY", "OPENAI_API_KEY", "OPENAI_BASE_URL", "OPENAI_MODEL",
          "WFD_TEST_FIXTURE", "WFD_PASSWORD", "WFD_PROVIDER_PARALLEL"):
    os.environ.pop(k, None)
os.environ["WFD_INCIDENT_CHECK"] = "0"  # D-078 incident check is tested in tests/test_incident_check.py, not here
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

PASS, FAIL = [], []
NET = {"blocked": []}


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("  PASS " if cond else "  FAIL ") + name + (f"  — {detail}" if detail and not cond else ""))


_real_connect = socket.socket.connect


def _guard(self, addr):
    host = addr[0] if isinstance(addr, tuple) else str(addr)
    if host not in ("127.0.0.1", "localhost", "::1"):
        NET["blocked"].append(host)
        raise OSError(f"network access blocked in tests: {host}")
    return _real_connect(self, addr)


socket.socket.connect = _guard

CORPUS = ("Hill Country flash flood, Kerr County, Texas, July 4, 2025. Kerr County officials did not send a CodeRED "
          "alert to residents along the Guadalupe River before the water rose. The National Weather Service issued a "
          "flash flood warning and Wireless Emergency Alerts reached some phones. The county emergency management "
          "office later said the local alerting system was not activated in time. ")
DELAY = 0.25
STATE = {"fail": set(), "crash": set(), "stop_after": {}, "job_id": None}
CALLS: list = []
CALLS_LOCK = threading.Lock()
POLICY = {"anthropic": {"SYSTEM_LEVEL": "3", "FAILURE_TYPE": "6"}, "openai": {"SYSTEM_LEVEL": "3", "FAILURE_TYPE": "2"}}


class Slow:
    """Scripted provider stand-in that takes DELAY seconds per request and records when each request ran."""
    supports_schema = False

    def __init__(self, provider, model):
        self.provider, self.model = provider, model

    def generation_settings(self):
        return {"stand_in": self.provider}

    def check_available(self):
        return None

    def complete(self, system, user, max_tokens=4000):
        from app import db
        from app.llm.clients import LLMError
        t0 = time.time()
        time.sleep(DELAY)
        with CALLS_LOCK:
            CALLS.append({"provider": self.provider, "user": user, "start": t0, "end": time.time(),
                          "thread": threading.current_thread().name})
            n = sum(1 for c in CALLS if c["provider"] == self.provider)
        if self.provider in STATE["crash"]:
            raise RuntimeError(f"unexpected failure inside {self.provider} (test)")
        if self.provider in STATE["fail"]:
            raise LLMError("HTTP 500 from provider (test)", possibly_billed=True, attempts=1)
        if STATE["stop_after"].get(self.provider) == n and STATE["job_id"]:
            db.ex("INSERT OR REPLACE INTO provider_controls (job_id, provider, stop_requested, requested_by, requested_at) "
                  "VALUES (?,?,1,'tester',?)", (STATE["job_id"], self.provider, time.time()))
        names = [l.split("### ")[1].split("  (")[0] for l in user.splitlines() if l.startswith("### ")]
        ps = re.findall(r"^\[(S\d+-P\d+)\] \(source[^\n]*\)\n([^\n]+)", user, re.M)
        res = []
        for nm in names:
            v = POLICY[self.provider].get(nm)
            if v is None or not ps:
                res.append({"variable": nm, "value": "", "status": "insufficient_evidence",
                            "evidence_status": "INSUFFICIENT", "evidence": []})
                continue
            pid, text = ps[0]
            res.append({"variable": nm, "value": v, "status": "suggested", "evidence_status": "SUPPORTED",
                        "rationale": f"{self.provider} rationale", "unresolved": "",
                        "evidence": [{"id": pid, "quote": text.strip()[:60], "stance": "supports"}]})
        return {"text": json.dumps({"results": res}), "input_tokens": 1000, "output_tokens": 200, "stop_reason": "end_turn"}


def fake_make_client(provider, model, settings=None):
    from app.config import env
    if provider == "anthropic" and env("ANTHROPIC_API_KEY"):
        return Slow("anthropic", "claude-sonnet-5-5")
    if provider == "openai" and env("OPENAI_API_KEY"):
        return Slow("openai", "gpt-6.1-sol")
    return None


def overlap(provider_a="anthropic", provider_b="openai"):
    a = [c for c in CALLS if c["provider"] == provider_a]
    b = [c for c in CALLS if c["provider"] == provider_b]
    return any(x["start"] < y["end"] and y["start"] < x["end"] for x in a for y in b)


def main():
    from app import coding, db, research, server
    from app.llm import clients
    clients.make_client = fake_make_client
    clients.get_client = lambda p, m, s=None: next((c for c in (fake_make_client(x, m, s) for x in
                                                     ([p] if p not in ("auto", "", None) else ["anthropic", "openai"])) if c), None)
    os.environ["ANTHROPIC_API_KEY"] = "test-not-a-real-key"
    os.environ["OPENAI_API_KEY"] = "test-not-a-real-key"
    db.conn()
    server.bootstrap_schema()
    fx = TMP / "fx.json"
    fx.write_text(json.dumps({"results": []}))
    os.environ["WFD_TEST_FIXTURE"] = str(fx)

    class H:
        user = "coder1"

    def create(label, start=True, extra=None):
        body = {"name": "Hill Country flash flood", "location": "Kerr County, Texas", "date_text": "July 4, 2025",
                "details": label, "start": start, "mode": "dual_independent",
                "settings": {"max_search_rounds": 0, "budget_usd": 50, "openai_budget_usd": 50, **(extra or {})}}
        r = server.api_new_case(H(), body)
        research.ingest_manual(r["id"], "text", {"title": "County statement", "text": CORPUS * 4})
        return r

    def run_job(jid):
        STATE["job_id"] = jid
        research.run_research(db.q1("SELECT * FROM jobs WHERE id=?", (jid,)))
        return db.q1("SELECT * FROM jobs WHERE id=?", (jid,))

    def provs(cid, var="SYSTEM_LEVEL"):
        return {r["provider"]: r["value"] for r in db.q(
            "SELECT provider, value FROM suggestions WHERE case_id=? AND variable=? AND provider IS NOT NULL", (cid, var))}

    # ------------------------------------------------------------------------------------- R: reservations
    print("\n[R] Reservations keep the combined limits strict")
    lim = coding.CaseLimits(999001, {"max_model_attempts_per_case": 100, "max_openai_attempts_per_case": 50,
                                     "openai_budget_usd": 100}, budget_cap=1.0)
    granted, barrier = [], threading.Barrier(10)

    def grab():
        barrier.wait()
        why, tok, _n = lim.reserve("anthropic", 0.4, 4)
        if not why:
            granted.append(tok)

    ts = [threading.Thread(target=grab) for _ in range(10)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    check("R1 ten simultaneous requests of $0.40 against a $1.00 budget: only two are allowed",
          len(granted) == 2, f"granted {len(granted)}")
    for t in granted:
        lim.release(t)
    check("R2 releasing the reservations frees the budget again", lim.reserve("anthropic", 0.4, 4)[0] is None)
    coding._RESERVED.clear()
    lim2 = coding.CaseLimits(999002, {"max_model_attempts_per_case": 5, "max_openai_attempts_per_case": 50,
                                      "openai_budget_usd": 100}, budget_cap=None)
    w1, t1, n1 = lim2.reserve("anthropic", 0.0, 4)
    w2, t2, n2 = lim2.reserve("openai", 0.0, 3)
    w3, t3, n3 = lim2.reserve("openai", 0.0, 3)
    check("R3 attempts are reserved too: 4 + 1 of a 5-attempt limit, the third request is refused",
          (w1, n1, w2, n2) == (None, 4, None, 1) and w3 and "attempt limit" in w3, f"{(w1, n1, w2, n2, w3)}")
    coding._RESERVED.clear()
    lim3 = coding.CaseLimits(999003, {"max_model_attempts_per_case": 100, "max_openai_attempts_per_case": 50,
                                      "openai_budget_usd": 0.5}, budget_cap=10.0)
    a = lim3.reserve("openai", 0.3, 3)
    b = lim3.reserve("openai", 0.3, 3)
    c = lim3.reserve("anthropic", 0.3, 4)
    check("R4 the OpenAI budget counts OpenAI requests in flight; Claude is not blocked by it",
          a[0] is None and b[0] and "OpenAI case budget" in b[0] and c[0] is None, f"{a[0]} | {b[0]} | {c[0]}")
    coding._RESERVED.clear()
    lim4 = coding.CaseLimits(999004, {}, budget_cap=1.0)
    check("R5 with nothing in flight the check is the same as before (sequential behaviour unchanged)",
          lim4.check("anthropic", 0.9) is None and lim4.check("anthropic", 1.1) is not None)

    # watch every grant during a real dual run: ledger + all reservations never above the cap
    orig_reserve = coding.CaseLimits.reserve
    seen = {"max_ratio": 0.0, "grants": 0, "worst": []}

    def watched(self, provider, worst_cost, default_attempts):
        out = orig_reserve(self, provider, worst_cost, default_attempts)
        if out[0] is None and self.cap is not None:
            with coding._RES_LOCK:
                tot = coding.case_spent(self.case_id) + self._reserved()[0]
            seen["max_ratio"] = max(seen["max_ratio"], tot / self.cap)
            seen["grants"] += 1
        seen["worst"].append(worst_cost)
        return out

    coding.CaseLimits.reserve = watched

    # ------------------------------------------------------------------------------------- X: dual runs
    print("\n[X] Both providers at the same time")
    CALLS.clear()
    r1 = create("X1")
    t0 = time.time()
    j1 = run_job(r1["job_id"])
    wall = time.time() - t0
    st = json.loads(j1["state_json"] or "{}")
    check("X1 dual run finishes with both providers' results", j1["status"] == "done"
          and set(provs(r1["id"])) == {"anthropic", "openai"}, f"{j1['status']} {j1['message']}")
    check("X2 Claude and OpenAI requests overlap in time (they ran at the same time)", overlap())
    na = sum(1 for c in CALLS if c["provider"] == "anthropic")
    no = sum(1 for c in CALLS if c["provider"] == "openai")
    cs = st.get("coding_seconds") or {}
    check("X3 coding took about as long as one provider, not the two added together",
          na == no and na >= 2 and (st.get("timings", {}).get("coding", 0) or 0) < 0.8 * (cs.get("anthropic", 0) + cs.get("openai", 0)),
          f"calls {na}/{no}, coding stage {st.get('timings', {}).get('coding')}, per provider {cs}")
    pa = sorted(c["user"] for c in CALLS if c["provider"] == "anthropic")
    po = sorted(c["user"] for c in CALLS if c["provider"] == "openai")
    check("X4 both providers received identical prompts (same evidence, same rules; D-036)", pa == po)
    check("X5 neither provider saw the other's answer (no 'PRIOR SUGGESTIONS' block in any prompt)",
          not any("PRIOR SUGGESTIONS" in c["user"] for c in CALLS))
    runs = db.q("SELECT * FROM runs WHERE case_id=? AND provider IS NOT NULL", (r1["id"],))
    check("X6 separate runs, same evidence snapshot and analysis version for both",
          len(runs) == 2 and len({(r.get("evidence_snapshot_id"), r.get("analysis_spec_id")) for r in runs}) == 1,
          f"{[(r.get('evidence_snapshot_id'), r.get('analysis_spec_id')) for r in runs]}")
    pr = st.get("provider_runs") or {}
    check("X7 both providers recorded as done with working seconds each (D-069 timing still per provider)",
          all((pr.get(p) or {}).get("status") == "done" for p in ("anthropic", "openai"))
          and cs.get("anthropic", 0) > 0 and cs.get("openai", 0) > 0, f"{pr} {cs}")
    logs = " ".join(r["message"] for r in db.q("SELECT message FROM job_log WHERE job_id=?", (r1["job_id"],)))
    check("X8 the job log says the providers were processed at the same time", "processed at the same time" in logs)
    check("X9 no reservation is left over after the run", not coding._RESERVED)

    # budget under concurrency, end to end (job_id None: direct coding call with an explicit cap)
    w = max(seen["worst"]) if seen["worst"] else 0
    case2 = db.q1("SELECT * FROM cases WHERE id=?", (create("X10", start=False)["id"],))
    seen.update(max_ratio=0.0, grants=0)
    plan = [(Slow("anthropic", "claude-sonnet-5-5"), "independent"), (Slow("openai", "gpt-6.1-sol"), "independent")]
    cap = 1.05 * w  # two large batches cannot both be in flight; the cap must bind
    STATE["job_id"] = None
    s2 = json.loads(case2.get("settings_json") or "{}")
    coding.run_coding_plan(case2, {**s2, "budget_usd": cap, "openai_budget_usd": 50},
                           plan, None, lambda *a: None, cap, mode="dual_independent")
    spent = coding.case_spent(case2["id"])
    skipped = db.q1("SELECT COUNT(*) n FROM model_calls WHERE case_id=? AND status='skipped_limit'", (case2["id"],))["n"]
    check("X10 tight budget with both providers at once: at every send, spent + all requests in flight stayed within "
          "the cap; later batches were skipped, not sent",
          w > 0 and seen["grants"] >= 2 and seen["max_ratio"] <= 1.0 + 1e-9 and spent <= cap + 1e-9 and skipped > 0,
          f"worst {w:.4f} cap {cap:.4f} grants {seen['grants']} max ratio {seen['max_ratio']:.3f} spent {spent:.4f} skipped {skipped}")
    coding.CaseLimits.reserve = orig_reserve

    # stop one provider while both run
    CALLS.clear()
    STATE["stop_after"] = {"openai": 1}
    r3 = create("X11")
    j3 = run_job(r3["job_id"])
    STATE["stop_after"] = {}
    pr3 = (json.loads(j3["state_json"] or "{}").get("provider_runs") or {})
    check("X11 stopping OpenAI during a dual run stops only OpenAI; Claude finishes; nothing unsent is charged",
          (pr3.get("openai") or {}).get("status") == "stopped" and (pr3.get("anthropic") or {}).get("status") == "done"
          and db.q1("SELECT COUNT(*) n FROM model_calls WHERE job_id=? AND provider='openai' AND status='stopped' "
                    "AND COALESCE(cost_usd,0)=0", (r3["job_id"],))["n"] > 0, f"{pr3}")

    # one provider's requests fail (possibly billed): the other is unaffected, failures counted at worst case
    CALLS.clear()
    STATE["fail"] = {"openai"}
    r4 = create("X12")
    j4 = run_job(r4["job_id"])
    STATE["fail"] = set()
    billed = db.q1("SELECT COUNT(*) n FROM usage WHERE job_id=? AND provider='openai' AND estimated=1", (r4["job_id"],))["n"]
    check("X12 OpenAI failing does not affect Claude's results; failed calls are counted at worst case, never retried "
          "automatically", provs(r4["id"]).get("anthropic") == "3" and provs(r4["id"]).get("openai") == ""
          and db.q1("SELECT COUNT(*) n FROM suggestions WHERE case_id=? AND provider='openai' AND status='model_error'",
                    (r4["id"],))["n"] > 0 and billed > 0
          and not coding._RESERVED, f"{provs(r4['id'])} billed rows {billed} job {j4['status']}")

    # an unexpected error in the second thread reaches the job (not swallowed); the other provider finished
    CALLS.clear()
    STATE["crash"] = {"openai"}
    r5 = create("X13")
    j5 = run_job(r5["job_id"])
    STATE["crash"] = set()
    check("X13 an unexpected error in one provider's thread is reported by the job (not lost); Claude's results kept",
          j5["status"] not in ("done",) and "unexpected failure inside openai" in (j5["message"] or "") + " ".join(
              r["message"] for r in db.q("SELECT message FROM job_log WHERE job_id=?", (r5["job_id"],)))
          and provs(r5["id"]).get("anthropic") == "3" and not coding._RESERVED,
          f"{j5['status']} {j5['message']} {provs(r5['id'])}")

    # switch off: one after another
    os.environ["WFD_PROVIDER_PARALLEL"] = "0"
    CALLS.clear()
    r6 = create("X14")
    j6 = run_job(r6["job_id"])
    os.environ.pop("WFD_PROVIDER_PARALLEL")
    logs6 = " ".join(r["message"] for r in db.q("SELECT message FROM job_log WHERE job_id=?", (r6["job_id"],)))
    check("X14 WFD_PROVIDER_PARALLEL=0 runs the providers one after another (no overlap), same results",
          j6["status"] == "done" and not overlap() and provs(r6["id"]) == provs(r1["id"])
          and "processed one after another" in logs6, f"{j6['status']} {provs(r6['id'])}")

    check("X15 no network access was attempted", not NET["blocked"], f"{NET['blocked']}")
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("FAILED:", *FAIL, sep="\n  ")
        sys.exit(1)


if __name__ == "__main__":
    main()
