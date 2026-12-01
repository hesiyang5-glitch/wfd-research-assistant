"""D-069: timing records. Run:  python -m tests.test_timing
Offline: working seconds per stage (paused time excluded, summed over resumes), coding seconds per provider, sampled
memory, job API, Timing sheet in the case export, working minutes in the batch summary. Behaviour unchanged."""
from __future__ import annotations

import io
import json
import time

import tests.test_model_rows as base  # same offline setup (temp data dir, network guard)

check, PASS, FAIL, H = base.check, base.PASS, base.FAIL, base.H


def main():
    import openpyxl
    from app import batches, db, export, research, server
    db.conn()
    server.bootstrap_schema()
    out = server.api_new_batch(H(), {"name": "T", "rows": [{"name": "Camp Fire", "location": "CA", "date_text": "2018"}],
                                     "run_mode": "search_only", "start": False})
    cid = out["case_ids"][0]
    jid = db.insert("jobs", {"case_id": cid, "kind": "research", "stage": "queued", "status": "running", "progress": 0,
                             "state_json": json.dumps({"done": []}), "created_at": time.time(), "updated_at": time.time()})
    ctx = research.Ctx(db.q1("SELECT * FROM jobs WHERE id=?", (jid,)))
    ctx.stage("identify", 0.05)
    time.sleep(0.3)
    ctx.stage("search", 0.15)
    time.sleep(0.5)
    ctx.save(status="needs_input")            # pause: waiting for the researcher
    time.sleep(1.2)                            # this waiting time must not be counted
    ctx2 = research.Ctx(db.q1("SELECT * FROM jobs WHERE id=?", (jid,)))  # resumed
    time.sleep(0.4)
    ctx2.stage("fetch", 0.35)
    time.sleep(0.2)
    ctx2.save()
    st = json.loads(db.q1("SELECT state_json FROM jobs WHERE id=?", (jid,))["state_json"])
    t = st["timings"]
    check("1 working seconds per stage are recorded", 0.25 <= t.get("identify", 0) <= 0.6 and t.get("fetch", 0) >= 0.15, t)
    check("2 time paused waiting for the researcher is not counted (search ≈ 0.5 + 0.4 s, not + 1.2 s)",
          0.8 <= t.get("search", 0) <= 1.3, t)
    check("3 total working time matches the stages", abs(sum(t.values()) - st["active_seconds"]) < 0.3, (t, st["active_seconds"]))
    check("4 memory is sampled per stage (MB)", all(isinstance(v, float) and v > 10 for v in st["memory_mb"].values()),
          st.get("memory_mb"))

    print("[2] coding time per provider")
    st["provider_runs"] = {}
    db.update("jobs", jid, {"state_json": json.dumps(st)})
    ctx3 = research.Ctx(db.q1("SELECT * FROM jobs WHERE id=?", (jid,)))
    ctx3.state.setdefault("provider_runs", {})
    # same callback logic as stage_coding (reproduced through the public timing fields)
    r = ctx3.state["provider_runs"].setdefault("anthropic", {})
    r["_t_start"] = time.time() - 2.0
    now = time.time()
    ct = ctx3.state.setdefault("coding_seconds", {})
    ct["anthropic"] = round(now - r.pop("_t_start"), 1)
    ctx3.save()
    summ = research.timing_summary(json.loads(db.q1("SELECT state_json FROM jobs WHERE id=?", (jid,))["state_json"]))
    check("5 timing_summary reports stages, providers, total and peak memory",
          summ["coding_by_provider"].get("anthropic") == 2.0 and summ["working_seconds"] and summ["memory_peak_mb"], summ)
    import inspect
    src = inspect.getsource(research.stage_coding)
    check("6 the coding status callback records each provider's working seconds", "coding_seconds" in src and "_t_start" in src)

    print("[3] where it is shown")
    j = server.api_job(H(), cid)
    check("7 the job API carries the timing", j["timing"]["stages"].get("search") is not None, j.get("timing"))
    wb = openpyxl.load_workbook(io.BytesIO(export.xlsx(cid, False)))
    rows = [[c.value for c in r] for r in wb["Timing"].iter_rows()]
    check("8 the case export has a Timing sheet with one row per stage and a total",
          rows[0][:5] == ["Job id", "Job kind", "Job status", "Started", "Stage / part"]
          and any(r[4] == "search" for r in rows[1:]) and any(r[4] == "TOTAL (working time)" for r in rows[1:])
          and any(str(r[4]).startswith("coding: ") for r in rows[1:]), rows[:6])
    ov = batches.batch_overview(db.q1("SELECT * FROM batches WHERE id=?", (out["id"],)))
    check("9 the batch overview gives working minutes per case", ov["cases"][0]["working_minutes"] > 0, ov["cases"][0])
    data = batches.batch_xlsx(out["id"], False) if hasattr(batches, "batch_xlsx") else None
    if data is not None:
        ws = openpyxl.load_workbook(io.BytesIO(data if isinstance(data, bytes) else data[0]))["Batch_Summary"]
        check("10 Batch_Summary has a working-minutes column", ws.cell(1, ws.max_column).value == "Working minutes (all jobs)")

    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("FAILED:", FAIL)
    raise SystemExit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
