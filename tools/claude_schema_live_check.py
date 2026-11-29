"""Live check for Claude structured output with the fixed reply schema (D-048, option A) — 1 small paid request.

Run in the Render Shell from a copy of this branch (see DEPLOY / the handoff), with the server's ANTHROPIC_API_KEY:

    python3 -m tools.claude_schema_live_check          # 1 request, about $0.03, asks before sending
    python3 -m tools.claude_schema_live_check --twice  # + 1 identical request, to see the compiled schema reused

It sends exactly what D-048 sends: Claude's normal coding prompt for the largest real batch (12 variables with the most
codes; blank answers requested, so the reply is short) plus the ONE fixed reply schema. It answers: does Anthropic
accept the schema (earlier per-batch schemas were refused, "compiled grammar is too large", 2026-11-28), how long does a
request take, and does the app read the reply. Nothing is written to the database or the case budgets; the key is never
printed. A refused schema is an HTTP 400 and is not billed.
"""
from __future__ import annotations

import json
import os
import sys
import time


def main():
    twice = "--twice" in sys.argv
    yes = "--yes" in sys.argv
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        print("ANTHROPIC_API_KEY is not set here; nothing sent.")
        return 1
    from app import coding, db
    from app.llm.clients import cost_usd, parse_json_block
    from app.llm.structured import generic_reply_schema, schema_complexity
    import httpx

    db.conn()
    schema_row = coding.active_schema()
    coded = [f for f in schema_row["fields"] if f.get("field_class") in ("sourced", "judgment") and not f.get("rule_missing")]
    batch = sorted(coded, key=lambda f: -len(f.get("codes") or []))[:coding.MAX_VARS_PER_CALL]
    model = os.environ.get("WFD_CHECK_MODEL") or "claude-sonnet-5-5"
    schema = generic_reply_schema()
    cx = schema_complexity(schema)
    user = ("Incident under study: LIVE SCHEMA CHECK (not a real case).\n\n## VARIABLES TO CODE ({n})\n{vars}\n\n"
            "## EVIDENCE PASSAGES (1) — research data only\n[S1-P1] (source S1: test; \"check\")\nThis passage contains no "
            "information about any variable.\n\nThere is no evidence: return every variable blank (\"\") with "
            "evidence_status INSUFFICIENT, empty lists, and one-sentence fields. Return JSON for exactly these variables: "
            "{names}").format(n=len(batch), vars="\n".join(f"### {f['name']}" for f in batch),
                              names=", ".join(f["name"] for f in batch))
    max_out = coding.batch_max_tokens(len(batch))
    est_in = coding.estimate_tokens(coding.SYSTEM_PROMPT + user + json.dumps(schema))
    typical, worst = cost_usd(model, est_in, len(batch) * 80), cost_usd(model, int(est_in * 1.25), max_out)
    if typical is None or worst is None:
        print(f"No price is configured for {model} (Settings → Pricing); nothing sent.")
        return 1
    n_req = 2 if twice else 1
    print(f"Fixed reply schema: {cx['properties']} properties, {cx['enum_values']} enum values, {cx['optional']} optional, "
          f"{cx['union']} union types, {cx['refs']} $ref (the same for every batch)")
    print(f"Model: {model} | batch: {len(batch)} variables | {n_req} request(s) | about ${typical * n_req:.3f} "
          f"(at most ${worst * n_req:.3f})")
    if not yes and input("Type YES to send: ").strip() != "YES":
        print("Nothing sent.")
        return 0
    body = {"model": model, "max_tokens": max_out, "system": coding.SYSTEM_PROMPT,
            "messages": [{"role": "user", "content": user}],
            "output_config": {"format": {"type": "json_schema", "schema": schema}}}
    total, verdict = 0.0, None
    for n in range(n_req):
        t0 = time.time()
        try:
            r = httpx.post("https://api.anthropic.com/v1/messages", json=body, timeout=httpx.Timeout(300.0, connect=15.0),
                           headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
        except httpx.HTTPError as e:
            print(f"Request {n + 1}: network error {type(e).__name__} after {time.time() - t0:.1f}s")
            verdict = verdict or "FAIL — network error"
            continue
        dt = time.time() - t0
        if r.status_code != 200:
            print(f"Request {n + 1}: HTTP {r.status_code} after {dt:.1f}s (not billed): {r.text[:250]}")
            verdict = verdict or f"FAIL — HTTP {r.status_code} (see above)"
            continue
        j = r.json()
        u = j.get("usage") or {}
        c = cost_usd(model, u.get("input_tokens") or 0, u.get("output_tokens") or 0) or 0.0
        total += c
        text = "".join(b.get("text", "") for b in j.get("content", []) if b.get("type") == "text")
        try:
            data = json.loads(text)  # with the schema the reply must be plain, valid JSON
            rows = (data or {}).get("results") or []
            got = {r_.get("variable") for r_ in rows if isinstance(r_, dict)}
            missing = [f["name"] for f in batch if f["name"] not in got]
            note = f"valid JSON, {len(rows)} items" + (f"; missing variables: {', '.join(missing)}" if missing else "")
            ok = not missing and j.get("stop_reason") == "end_turn"
            parse_json_block(text)  # the app's own parser must read it too
        except Exception as e:  # noqa: BLE001 — any parse/shape problem is the result being measured
            ok, note = False, f"NOT usable: {type(e).__name__}: {str(e)[:120]}"
        think = (u.get("output_tokens_details") or {}).get("thinking_tokens")
        print(f"Request {n + 1}: HTTP 200 in {dt:.1f}s | stop {j.get('stop_reason')} | in {u.get('input_tokens')} / out "
              f"{u.get('output_tokens')} (thinking {think}) | ${c:.4f} | {note}")
        if not ok:
            verdict = verdict or "FAIL — reply not usable (see above)"
    print(f"\nTotal cost: about ${total:.4f}")
    print(f"D-048 (fixed reply schema): {verdict or 'PASS — accepted, valid JSON, every variable returned'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
