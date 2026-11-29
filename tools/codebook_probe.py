"""Codebook-only probe (owner experiment, 2026-11-29): how do the models read a variable's codebook entry when they MUST
pick one code? Default variable: ACCESSIBILITY_ATTRIBUTES (0 = Not mentioned vs 3 = Unknown / no data).

    python3 -m tools.codebook_probe --list                  # cases with sources (free, no request)
    python3 -m tools.codebook_probe 12,15,18                # asks before sending; Claude + GPT, one request each per case
    python3 -m tools.codebook_probe 12 --var EQUITY_IMPACT

What it sends: the case header, the SAME passages a normal run retrieves for that variable (same retrieval, same
setting for passages per variable), and the variable's codebook entry WORD FOR WORD (definition, codes, codebook notes)
— none of the app's extra coding rules. The models must choose exactly one listed code and explain it.

What it does NOT do: it is an experiment, not coding. Nothing is stored as a suggestion, nothing appears in review or
the Excel export, human-approved values are untouched, nothing is cached. Only the cost is recorded (usage table, note
"codebook probe", so the case budget stays true). Each provider answers on its own and never sees the other's answer.
Model agreement is not verification; the result informs a codebook decision (PI), it is not a coding rule.
"""
from __future__ import annotations

import json
import sys
import time

SYSTEM = ("You are helping a research team understand how a codebook entry is read. You are given passages about one "
          "incident and ONE variable's codebook entry, exactly as written in the codebook. Read the entry as written; "
          "the team has deliberately not added any further guidance. You MUST choose exactly one of the listed codes, "
          "even if the passages say little or nothing about the variable. Use only the passages as evidence about the "
          "incident. Reply with JSON only, no other text: {\"code\": \"<one listed code>\", \"citations\": [{\"id\": "
          "\"<passage id>\", \"quote\": \"<exact words from that passage>\"}], \"why\": \"<2-3 sentences: why this "
          "code>\", \"closest_other_code\": \"<the code you nearly chose>\", \"why_not_other\": \"<1-2 sentences>\"}. "
          "Citations may be an empty list if no passage bears on the variable.")


def codebook_entry(f: dict) -> str:
    lines = [f"Variable: {f['name']}", f"Definition: {f.get('definition') or ''}"]
    if f.get("codes"):
        lines.append("Values:")
        lines += [f"- {c['code']} = {c['label']}" for c in f["codes"]]
    if f.get("notes"):
        lines.append(f"Coding notes: {f['notes']}")
    return "\n".join(lines)


def main():
    from app import coding, db
    from app.config import DEFAULT_SETTINGS
    from app.llm.clients import cost_usd, make_client, parse_json_block, LLMError
    from app.validator import quote_in_passage

    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    var = "ACCESSIBILITY_ATTRIBUTES"
    if "--var" in sys.argv:
        var = sys.argv[sys.argv.index("--var") + 1]
        args = [a for a in args if a != var]
    db.conn()
    if "--list" in sys.argv or not args:
        print("Cases with read sources (id | name | sources):")
        for r in db.q("SELECT c.id, c.name, COUNT(s.id) n FROM cases c JOIN sources s ON s.case_id=c.id "
                      "GROUP BY c.id ORDER BY c.id"):
            print(f"  {r['id']:>4} | {r['name'][:60]} | {r['n']}")
        print("\nRun:  python3 -m tools.codebook_probe <id>,<id>,...")
        return 0
    ids = [int(x) for a in args for x in a.split(",") if x.strip()]
    settings = {**DEFAULT_SETTINGS, **(db.get_setting("defaults", {}) or {})}
    # plain JSON text from both: the app's fixed coding reply schema (D-048) must not shape this different question
    plain = {**settings, "claude_structured_output": False}
    clients = [c for c in (make_client("anthropic", settings.get("model_name", "claude-sonnet-5-5"), plain),
                           make_client("openai", "", plain)) if c]
    if not clients:
        print("No model key is configured here; nothing sent.")
        return 1
    plan = []
    for cid in ids:
        case = db.q1("SELECT * FROM cases WHERE id=?", (cid,))
        if not case:
            print(f"Case {cid} not found; skipped.")
            continue
        case = dict(case)
        cs = {**settings, **json.loads(case.get("settings_json") or "{}")}
        schema = coding.schema_for_case(case)
        f = next((x for x in schema["fields"] if x["name"] == var), None)
        if not f or not f.get("codes"):
            print(f"{var} is not a coded variable in case {cid}'s codebook; skipped.")
            continue
        try:
            _, pmap, _, per_var = coding.build_batches(cid, [f], cs)
        except Exception as e:  # noqa: BLE001
            print(f"Case {cid}: could not load passages ({type(e).__name__}); skipped.")
            continue
        pids = per_var.get(var) or []
        smeta = coding.source_meta(cid)
        ev = "\n\n".join(coding.passage_block(pmap[i], smeta) for i in pids) or "(no passages)"
        user = (f"{coding.case_header(case)}\n\n## CODEBOOK ENTRY\n{codebook_entry(f)}\n\n"
                f"## PASSAGES ({len(pids)})\n{ev}\n\nChoose exactly one code for {var}.")
        plan.append((case, f, pids, pmap, user))
    if not plan:
        return 1
    est = 0.0
    for _, _, _, _, user in plan:
        n_in = coding.estimate_tokens(SYSTEM + user)
        for c in clients:
            est += cost_usd(c.model, int(n_in * 1.25), 2500) or 0.05
    print(f"Variable {var} | {len(plan)} case(s) x {len(clients)} model(s) "
          f"({', '.join(c.model for c in clients)}) = {len(plan) * len(clients)} request(s) | at most about ${est:.2f}")
    print("Nothing is stored as a suggestion; only the cost is recorded under each case.")
    if "--yes" not in sys.argv and input("Type YES to send: ").strip() != "YES":
        print("Nothing sent.")
        return 0
    total, rows = 0.0, []
    for case, f, pids, pmap, user in plan:
        allowed = {str(c["code"]) for c in f["codes"]}
        for c in clients:
            t0 = time.time()
            try:
                r = c.complete(SYSTEM, user, max_tokens=2500)
            except LLMError as e:
                rows.append((case, c, None, f"request failed: {str(e)[:150]}"))
                continue
            cost = cost_usd(c.model, r.get("input_tokens") or 0, r.get("output_tokens") or 0) or 0.0
            total += cost
            db.insert("usage", {"case_id": case["id"], "job_id": None, "kind": "model", "provider": c.provider,
                                "model": c.model, "input_tokens": r.get("input_tokens"),
                                "output_tokens": r.get("output_tokens"), "units": 1, "cost_usd": cost, "estimated": 0,
                                "at": time.time(), "request_id": r.get("request_id"),
                                "reasoning_tokens": r.get("reasoning_tokens"), "note": f"codebook probe {var}"})
            try:
                a = parse_json_block(r.get("text") or "")
                if not isinstance(a, dict):
                    raise ValueError("not an object")
            except Exception as e:  # noqa: BLE001
                rows.append((case, c, None, f"reply not readable: {type(e).__name__}"))
                continue
            code = str(a.get("code", "")).strip()
            cites = a.get("citations") or []
            checked = []
            for ct in cites if isinstance(cites, list) else []:
                if not isinstance(ct, dict):
                    continue
                p = pmap.get(str(ct.get("id")))
                ok = bool(p) and str(ct.get("id")) in pids and quote_in_passage(str(ct.get("quote") or ""), p["text"])
                checked.append(f"{ct.get('id')}{'' if ok else ' (quote NOT verbatim)'}")
            note = "" if code in allowed else f"  [NOT a listed code: allowed {sorted(allowed)}]"
            rows.append((case, c, a, f"{time.time() - t0:.0f}s, ${cost:.4f}{note}", checked))
    print(f"\n===== {var}: codebook-only, forced choice =====")
    for row in rows:
        case, c, a, info = row[0], row[1], row[2], row[3]
        print(f"\nCase {case['id']} {case['name'][:50]} | {c.provider} {c.model} | {info}")
        if a is None:
            continue
        print(f"  code: {a.get('code')}   (nearly: {a.get('closest_other_code')})")
        print(f"  citations: {', '.join(row[4]) or 'none'}")
        print(f"  why: {str(a.get('why'))[:500]}")
        print(f"  why not other: {str(a.get('why_not_other'))[:300]}")
    print(f"\nTotal cost: about ${total:.4f} (recorded under each case as 'codebook probe')")
    return 0


if __name__ == "__main__":
    sys.exit(main())
