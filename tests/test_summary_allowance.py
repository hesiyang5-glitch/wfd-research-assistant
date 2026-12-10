"""D-099: SUMMARY counts as 3 variables when a batch's output allowance is set (it was cut off at one variable's
allowance in batch coding, #31 and #19). Offline: scripted stand-in models through the real pipeline.
Run:  python -m tests.test_summary_allowance"""
from __future__ import annotations

import json
import time

import tests.test_bulk_agreement as base  # sets a temporary data dir; scripted stand-in models

check, PASS, FAIL = base.check, base.PASS, base.FAIL


class Rec(base.Model):
    MAX: list = []

    def complete(self, system, user, max_tokens=4000):
        names = [l.split("### ")[1].split("  (")[0] for l in user.splitlines() if l.startswith("### ")]
        Rec.MAX.append((self.provider, tuple(names), max_tokens))
        return super().complete(system, user, max_tokens)


class _OpenAISpec:
    provider, model = "openai", "gpt-6.1-sol"


class _ClaudeSpec:
    provider, model = "anthropic", "claude-sonnet-5-5"


def main():
    from app import coding, db, research, server
    from app.config import DEFAULT_SETTINGS
    db.conn()
    server.bootstrap_schema()
    schema = coding.active_schema()

    print("\n[1] weights and allowances")
    check("1 SUMMARY counts as 3 variables", coding.out_units([{"name": "SUMMARY"}]) == 3 == coding.OUT_VAR_WEIGHTS["SUMMARY"])
    check("2 every other variable counts as 1", coding.out_units([{"name": "FAILURE_TYPE"}, {"name": "EVENT_DATE"}]) == 2)
    check("3 SUMMARY's usual batch (SUMMARY + INCLUSION_CRITERIA_INDICATORS) gets 4 variables' allowance",
          coding.provider_max_tokens(_ClaudeSpec(), coding.out_units([{"name": "SUMMARY"}, {"name": "INCLUSION_CRITERIA_INDICATORS"}]),
                                     DEFAULT_SETTINGS) == coding.OUT_BASE_TOKENS + 4 * coding.OUT_TOKENS_PER_VAR == 6300)
    st = dict(DEFAULT_SETTINGS)
    o_old = coding.provider_max_tokens(_OpenAISpec(), 2, st)
    o_new = coding.provider_max_tokens(_OpenAISpec(), 4, st)
    check("4 OpenAI also gets the larger allowance, still under its hard cap",
          o_new == o_old + 2 * coding.OUT_TOKENS_PER_VAR and o_new <= int(st.get("openai_max_output_tokens", 32000)), (o_old, o_new))

    print("\n[2] batching")
    fake = [{"name": f"V{i}", "section": "S"} for i in range(11)]
    check("5 twelve ordinary variables still fit in one call", coding.out_units(fake + [{"name": "V11"}]) <= coding.MAX_VARS_PER_CALL)
    check("6 a batch holding SUMMARY is split before its weighted size passes 12",
          coding.out_units(fake[:10] + [{"name": "SUMMARY"}]) > coding.MAX_VARS_PER_CALL)

    def new_case(sources):
        s = {**DEFAULT_SETTINGS, "max_search_rounds": 0, "budget_usd": 50, "openai_budget_usd": 50,
             "whole_incident_channel": False}
        cid = db.insert("cases", {"name": "Tsunami Warning and Erroneous All-Clear", "location": "San Mateo County, CA",
                                  "date_text": "2024-12-05", "details": "", "known_links": "", "aliases": "",
                                  "schema_version_id": schema["id"], "status": "new", "identity_json": "{}",
                                  "settings_json": json.dumps(s), "created_at": time.time(), "updated_at": time.time()})
        for title, text in sources:
            research.ingest_manual(cid, "text", {"title": title, "text": text})
        return cid, s

    CHRON = ("San Mateo County posted a mistaken message saying there was no tsunami danger while the National Weather "
             "Service warning was still in effect, and thousands received it. ") * 4
    cid, s = new_case([("Chronicle", CHRON)])
    VARS = ["SUMMARY", "INCLUSION_CRITERIA_INDICATORS", "FAILURE_TYPE"]
    pol = {"SUMMARY": "San Mateo County sent a mistaken all-clear during a tsunami warning.", "FAILURE_TYPE": "3"}
    prep = coding.prepare(db.q1("SELECT * FROM cases WHERE id=?", (cid,)), s, VARS)
    groups = [[f["name"] for f in fs] for fs, _ in prep["batches"]]
    check("7 batch composition unchanged: SUMMARY stays with its section", ["SUMMARY", "INCLUSION_CRITERIA_INDICATORS"] in groups, groups)

    print("\n[3] the real pipeline sends the larger allowance")
    plan = [(Rec("anthropic", "claude-sonnet-5-5", pol), "independent"), (Rec("openai", "gpt-6.1-sol", pol), "independent")]
    Rec.MAX.clear()
    coding.run_coding_plan(db.q1("SELECT * FROM cases WHERE id=?", (cid,)), s, plan, None, lambda *a: None, 50, VARS,
                           mode="dual_independent")
    sent = {(p, n): m for p, n, m in Rec.MAX}
    summ_c = sent.get(("anthropic", ("SUMMARY", "INCLUSION_CRITERIA_INDICATORS")))
    fail_c = sent.get(("anthropic", ("FAILURE_TYPE",)))
    check("8 Claude's SUMMARY batch is sent with 4 variables' allowance", summ_c == coding.batch_max_tokens(4), sent)
    check("9 a batch without SUMMARY keeps its old allowance", fail_c == coding.batch_max_tokens(1), sent)
    summ_o = sent.get(("openai", ("SUMMARY", "INCLUSION_CRITERIA_INDICATORS")))
    check("10 OpenAI's SUMMARY batch gets the larger allowance too", summ_o == coding.provider_max_tokens(_OpenAISpec(), 4, s), sent)
    mc = db.q("SELECT provider, variables_json, max_output_tokens FROM model_calls WHERE case_id=? AND provider='anthropic'", (cid,))
    rec = [m["max_output_tokens"] for m in mc if "SUMMARY" in json.loads(m["variables_json"])]
    check("11 the run log records the allowance used (the worst-case budget reserve uses it)", rec == [coding.batch_max_tokens(4)], rec)
    ok = db.q("SELECT variable, validation_status FROM suggestions WHERE case_id=? AND variable='SUMMARY'", (cid,))
    check("12 SUMMARY suggestions are stored and validated as before", len(ok) == 2 and all(r["validation_status"] == "valid" for r in ok),
          [dict(r) for r in ok])

    print("\n[4] estimate, cache and analysis version")
    from app.llm.clients import cost_usd
    est = coding.estimate(db.q1("SELECT * FROM cases WHERE id=?", (cid,)), s, VARS, plan)
    check("13a the exact estimate still lists both providers", len(est["providers"]) == 2, est["providers"])
    pre = coding.preliminary_estimate(s, "anthropic_only")
    cl = next(p for p in pre["providers"] if p["provider"] == "anthropic")
    coded = [f for f in schema["fields"] if coding.model_coded(f)]
    n_units = coding.out_units(coded)
    check("13b the schema's coded variables count 2 extra units for SUMMARY",
          n_units == len(coded) + (2 if any(f["name"] == "SUMMARY" for f in coded) else 0), (n_units, len(coded)))
    out_hi = cl["calls_high"] * coding.OUT_BASE_TOKENS + coding.OUT_TOKENS_PER_VAR * n_units
    want = cost_usd(cl["model"], int(cl["calls_high"] * coding._per_call_input_tokens(s) * 1.25), out_hi)
    check("13c the preliminary worst case for Claude counts SUMMARY's larger allowance", abs(cl["cost_high"] - want) < 1e-9,
          (cl["cost_high"], want))
    Rec.MAX.clear()
    coding.run_coding_plan(db.q1("SELECT * FROM cases WHERE id=?", (cid,)), s, plan, None, lambda *a: None, 50, VARS,
                           mode="dual_independent")
    check("14 a re-run reuses the validated replies (allowance is not part of the cache key)", not Rec.MAX, Rec.MAX)
    spec = db.q1("SELECT batching_json FROM analysis_specs ORDER BY id DESC LIMIT 1")
    check("15 analysis version unchanged: no new batching key (matched-version comparisons keep matching)",
          set(json.loads(spec["batching_json"])) <= {"passages_per_variable", "max_passages_per_call", "max_vars_per_call",
                                                     "max_passages_per_source", "near_duplicate_family"}, spec["batching_json"])
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("FAILED:\n  " + "\n  ".join(FAIL))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
