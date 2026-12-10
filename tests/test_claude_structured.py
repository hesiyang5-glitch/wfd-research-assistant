"""Claude structured output with ONE fixed reply schema (D-048, option A). Run:  python -m tests.test_claude_structured

Offline: the real AnthropicClient with its HTTP endpoint replaced by scripted replies, a network guard, no paid call.
Background: the live check on 2026-11-28 showed Anthropic refuses our per-batch schema ("compiled grammar is too large").
D-048 therefore sends a single fixed schema — the shape of Claude's existing JSON reply — with every request; prompt and
parsing are unchanged, and the validator checks codes, passage ids and quotes as before. If Anthropic refuses the schema
itself (HTTP 400, not billed), the same request is sent once more without it.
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

TMP = Path(tempfile.mkdtemp(prefix="wfdcso_"))
os.environ["WFD_DATA_DIR"] = str(TMP / "data")
for k in ("TAVILY_API_KEY", "BRAVE_API_KEY", "OPENAI_API_KEY", "OPENAI_BASE_URL", "WFD_TEST_FIXTURE", "WFD_PASSWORD"):
    os.environ.pop(k, None)
FAKE_KEY = "sk-ant-test-0000"
os.environ["ANTHROPIC_API_KEY"] = FAKE_KEY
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


Q = "Kerr County officials did not send a CodeRED alert to residents"
TEXT = f"Hill Country flash flood, Kerr County, Texas, July 4, 2025. {Q} along the Guadalupe River. "
PX = re.compile(r"^\[(S\d+-P\d+)\] \(source[^\n]*\)\n", re.M)
TOO_LARGE = ('{"type":"error","error":{"type":"invalid_request_error","message":"The compiled grammar is too large, which '
             'would cause performance issues. Simplify your tool schemas or reduce the number of strict tools."}}')


class FakeResp:
    def __init__(self, status, payload=None, text=None):
        self.status_code = status
        self._p = payload
        self.text = text if text is not None else json.dumps(payload)
        self.headers = {"request-id": "req_test"}

    def json(self):
        return self._p


def main():
    from app import coding, db, research, server
    from app.config import DEFAULT_SETTINGS
    from app.llm import clients
    from app.llm.clients import LLMError
    from app.llm.structured import generic_reply_schema, schema_complexity, schema_hash
    db.conn()
    server.bootstrap_schema()
    schema = coding.active_schema()

    print("\n[1] The fixed reply schema")
    g = generic_reply_schema()
    gx = schema_complexity(g)
    txt = json.dumps(g)
    names = [f["name"] for f in schema["fields"]]
    check("1 one schema for every request: nothing batch-specific (no variable names, code lists or passage ids)",
          schema_hash(g) == schema_hash(generic_reply_schema()) and not any(n in txt for n in names)
          and not re.search(r'"S\d+-P\d+"', txt))
    check("2 small and simple: 0 optional properties, 0 union types, no $ref, only the fixed status/stance lists",
          gx["optional"] == 0 and gx["union"] == 0 and gx["refs"] == 0 and gx["enum_values"] <= 30, str(gx))

    def all_closed(o):
        if isinstance(o, dict):
            if o.get("type") == "object" and (o.get("additionalProperties") is not False
                                              or set(o.get("required") or []) != set(o.get("properties") or {})):
                return False
            return all(all_closed(v) for v in o.values())
        if isinstance(o, list):
            return all(all_closed(v) for v in o)
        return True
    item = g["properties"]["results"]["items"]
    check("3 every object closed with every property required; results is an array (Claude's existing reply shape)",
          all_closed(g) and g["properties"]["results"]["type"] == "array")
    check("4 the item fields are exactly those the Claude reply format asks for",
          all(f'"{k}"' in coding.JSON_REPLY_FORMAT for k in item["required"])
          and set(item["required"]) == {"variable", "value", "evidence_status", "rule_unclear", "evidence", "options",
                                        "alternatives", "missing_evidence", "rationale", "unresolved"})

    print("\n[2] Client, setting and safety net")
    c_on = clients.make_client("anthropic", "claude-sonnet-5-5", {})
    c_off = clients.make_client("anthropic", "claude-sonnet-5-5", {"claude_structured_output": False})
    check("5 on by default; Claude still uses the JSON-text prompt and parsing (supports_schema stays false)",
          DEFAULT_SETTINGS["claude_structured_output"] is True and c_on.structured
          and not getattr(c_on, "supports_schema", False) and coding.system_prompt_for(c_on) == coding.SYSTEM_PROMPT)
    check("6 off → the earlier client exactly: generation settings {'api': 'messages'} (old cache identity)",
          not c_off.structured and c_off.generation_settings() == {"api": "messages"}
          and c_on.generation_settings() == {"api": "messages", "output": "json_schema"})
    sent = []
    script = {"replies": []}

    def fake_post(url, json=None, headers=None, **kw):
        sent.append({"json": json, "headers": headers or {}})
        r = script["replies"].pop(0) if script["replies"] else script["default"]
        return r(json) if callable(r) else r
    orig_post = clients.httpx.post
    ok_reply = FakeResp(200, {"id": "m", "stop_reason": "end_turn", "usage": {"input_tokens": 5, "output_tokens": 5},
                              "content": [{"type": "text", "text": '{"results": []}'}]})
    clients.httpx.post = fake_post
    try:
        script["default"] = ok_reply
        out = c_on.complete("sys", "user", max_tokens=100)
        b = sent[-1]
        check("7 request: output_config.format = {type: json_schema, schema: the fixed schema}; no beta header; "
              "no thinking / temperature", b["json"].get("output_config") == {"format": {"type": "json_schema", "schema": g}}
              and not any(k.lower() == "anthropic-beta" for k in b["headers"])
              and set(b["json"]) == {"model", "max_tokens", "system", "messages", "output_config"}
              and not out.get("structured_fallback"))
        c_off.complete("sys", "user", max_tokens=100)
        check("8 setting off → request body exactly as before (no output_config)",
              set(sent[-1]["json"]) == {"model", "max_tokens", "system", "messages"})
        sent.clear()
        script["replies"] = [FakeResp(400, text=TOO_LARGE)]
        out = c_on.complete("sys", "user", max_tokens=100)
        check("9 safety net: schema refused ('compiled grammar is too large', HTTP 400, not billed) → the same request "
              "once more without the schema; reply flagged", len(sent) == 2 and "output_config" in sent[0]["json"]
              and "output_config" not in sent[1]["json"] and sent[0]["json"]["messages"] == sent[1]["json"]["messages"]
              and "too large" in (out.get("structured_fallback") or ""))
        for label, resp in (("credit balance", FakeResp(400, text='{"error":{"message":"Your credit balance is too low"}}')),
                            ("5xx", FakeResp(500, text='{"error":{"message":"schema too large"}}'))):
            sent.clear()
            script["replies"] = [resp]
            try:
                c_on.complete("sys", "user", max_tokens=100, max_attempts=1)
                err = None
            except LLMError as e:
                err = e
            check(f"10 no fallback for other errors ({label}): raised once, not re-sent", err is not None and len(sent) == 1,
                  f"{err} sent={len(sent)}")
    finally:
        clients.httpx.post = orig_post
        script["replies"] = []

    print("\n[3] Through the coding pipeline")
    settings = {**DEFAULT_SETTINGS, "max_search_rounds": 0, "budget_usd": 50}
    VARS = ["SYSTEM_LEVEL", "POPULATION_SCOPE"]

    def new_case(name):
        cid = db.insert("cases", {"name": name, "location": "Kerr County, Texas", "date_text": "July 4, 2025",
                                  "details": "", "known_links": "", "aliases": "", "schema_version_id": schema["id"],
                                  "status": "new", "identity_json": "{}", "settings_json": json.dumps(settings),
                                  "created_at": time.time(), "updated_at": time.time()})
        research.ingest_manual(cid, "text", {"title": "County statement", "text": TEXT * 3})
        return cid

    def reply(mutate=None, stop="end_turn", raw_text=None):
        def r(body):
            user = body["messages"][0]["content"]
            pid = PX.findall(user)[0]
            names_ = [l.split("### ")[1].split("  (")[0] for l in user.splitlines() if l.startswith("### ")]
            items = []
            for n in names_:
                it = {"variable": n, "value": "3" if n == "SYSTEM_LEVEL" else "",
                      "evidence_status": "SUPPORTED" if n == "SYSTEM_LEVEL" else "INSUFFICIENT", "rule_unclear": False,
                      "evidence": [{"id": pid, "quote": Q, "stance": "supports"}] if n == "SYSTEM_LEVEL" else [],
                      "options": [], "alternatives": [], "missing_evidence": "" if n == "SYSTEM_LEVEL" else "not stated",
                      "rationale": "r", "unresolved": ""}
                items.append(mutate(n, it) if mutate else it)
            text = raw_text if raw_text is not None else json.dumps({"results": items})
            return FakeResp(200, {"id": "msg", "stop_reason": stop, "usage": {"input_tokens": 900, "output_tokens": 400},
                                  "content": [{"type": "text", "text": text}]})
        return r

    logs = []

    def run(cid, default, first=()):
        script["default"] = default
        script["replies"] = list(first)
        sent.clear()
        clients.httpx.post = fake_post
        try:
            case = db.q1("SELECT * FROM cases WHERE id=?", (cid,))
            cl = clients.make_client("anthropic", "claude-sonnet-5-5", settings)
            coding.run_coding_plan(case, settings, [(cl, "independent")], None, lambda *a: logs.append(a), None, VARS,
                                   mode="anthropic_only")
        finally:
            clients.httpx.post = orig_post
        sug = {r["variable"]: r for r in db.q("SELECT * FROM suggestions WHERE case_id=? AND provider='anthropic' "
                                               "ORDER BY id", (cid,))}
        calls = [r["status"] for r in db.q("SELECT status FROM model_calls WHERE case_id=? AND provider='anthropic' "
                                            "ORDER BY id", (cid,))]
        return sug, calls

    def ok_sl(sug):
        s = sug.get("SYSTEM_LEVEL")
        return s and (s["value"], s["evidence_status"], s["status"]) == ("3", "SUPPORTED", "suggested")

    c1 = new_case("structured ok")
    sug, calls = run(c1, reply())
    req = sent[0]["json"] if sent else {}
    check("11 reply parsed, validated and stored as before (SYSTEM_LEVEL 3, SUPPORTED, suggested)",
          ok_sl(sug) and calls and set(calls) == {"complete"}, str(calls))
    check("12 each request carried the fixed schema and the unchanged Claude prompt",
          sent and all(s["json"].get("output_config", {}).get("format", {}).get("schema") == g for s in sent)
          and req.get("system") == coding.SYSTEM_PROMPT)
    n_before = len(calls)
    sug, calls = run(c1, reply())
    check("13 same input again → cache hits only, no new paid call", set(calls[n_before:]) == {"cache_hit"} and not sent,
          str(calls))

    def caps(n, it):
        it = {**it, "evidence_status": it["evidence_status"].lower()}
        it["evidence"] = [{**e, "stance": "Supports"} for e in it["evidence"]]
        return it
    c2 = new_case("capitalization")
    sug, calls = run(c2, reply(caps))
    check("14 enum capitalization is not guaranteed by Anthropic → status and stance accepted case-insensitively",
          ok_sl(sug), str({k: (v["value"], v["evidence_status"], v["status"]) for k, v in sug.items()}))

    def bad_pid(n, it):
        # D-052: a real quote under a wrong id would be re-attached; here the quote is in no passage, so it is rejected
        return {**it, "evidence": [{"id": "S999-P1", "quote": "a sentence that appears in no passage of this batch",
                                    "stance": "supports"}]} if n == "SYSTEM_LEVEL" else it
    c3 = new_case("unknown passage id")
    sug, calls = run(c3, reply(bad_pid))
    check("15 a passage id that was not sent is rejected by the validator (codes/ids are not in the schema)",
          sug.get("SYSTEM_LEVEL") and sug["SYSTEM_LEVEL"]["status"] == "validation_failed"
          and "S999-P1" in (sug["SYSTEM_LEVEL"]["validation_json"] or ""))

    def bad_code(n, it):
        return {**it, "value": "99"} if n == "SYSTEM_LEVEL" else it
    c4 = new_case("invented code")
    sug, calls = run(c4, reply(bad_code))
    check("16 a code not in the codebook is rejected by the validator", sug.get("SYSTEM_LEVEL")
          and sug["SYSTEM_LEVEL"]["status"] == "validation_failed")

    c5 = new_case("invalid json")
    sug, calls = run(c5, reply(raw_text='{"results": [{"variable": "SYS'))
    check("17 invalid JSON (should not happen with the schema) → still recorded as unusable_reply (as call 298 was), "
          "never cached", calls and set(calls) == {"unusable_reply"} and not any(r["status"] == "suggested" for r in sug.values()), str(calls))
    c6 = new_case("refusal")
    sug, calls = run(c6, reply(stop="refusal", raw_text="I can't help with that."))
    check("18 stop_reason refusal → recorded as refusal, nothing suggested, not cached",
          calls and set(calls) == {"refusal"} and not any(r["status"] == "suggested" for r in sug.values()), str(calls))
    c7 = new_case("cut off")
    sug, calls = run(c7, reply(stop="max_tokens", raw_text='{"results": ['))
    check("19 stop_reason max_tokens → recorded as incomplete, discarded, not cached",
          calls and set(calls) == {"incomplete"} and not any(r["status"] == "suggested" for r in sug.values()), str(calls))

    c8 = new_case("fallback")
    logs.clear()
    sug, calls = run(c8, reply(), first=[FakeResp(400, text=TOO_LARGE)])
    check("20 schema refused in a real run → batch sent once more without it, result stored, warning in the run log",
          ok_sl(sug) and any("schema refused" in str(a) for a in logs) and len(sent) == len(calls) + 1,
          f"{calls} sent={len(sent)}")

    print("\n[4] Versions, the GPT side, estimates, settings")
    a1 = coding.analysis_spec("cb", {**settings, "claude_structured_output": True})
    a2 = coding.analysis_spec("cb", {**settings, "claude_structured_output": False})
    check("21 analysis version and prompt version unchanged by the setting", a1 == a2
          and coding.PROMPT_VERSION in ("wfd-prompt-2026-11-29b", "wfd-prompt-2026-12-06", "wfd-prompt-2026-12-07", "wfd-prompt-2026-12-10"))  # D-082 bumped it
    case = db.q1("SELECT * FROM cases WHERE id=?", (c1,))
    prep = coding.prepare(case, settings, VARS)
    fs0, ids0 = prep["batches"][0]
    prompt = coding.make_prompt(case, fs0, ids0, prep["pmap"], prep["smeta"])

    def key(c):
        return coding.cache_key(c, coding.system_prompt_for(c), prompt, fs0, ids0, prep["pmap"], None, prep["codebook"])
    check("22 Claude's cache key differs between on and off (constrained and free replies are never mixed)",
          key(c_on) != key(c_off))

    class GPTLike:
        provider, model, supports_schema = "openai", "gpt-6.1-sol", True

        def generation_settings(self):
            return {"api": "responses", "reasoning_effort": "medium", "store": False}
    check("23 GPT side unchanged: still its structured prompt and its own per-batch schema path",
          coding.system_prompt_for(GPTLike()) == coding.STRUCTURED_SYSTEM_PROMPT)
    e_on = coding.estimate(case, {**settings, "claude_structured_output": True}, VARS)
    e_off = coding.estimate(case, {**settings, "claude_structured_output": False}, VARS)
    check("24 the cost estimate counts the schema sent to Claude", e_on["input_tokens"] > e_off["input_tokens"],
          f"{e_on['input_tokens']} vs {e_off['input_tokens']}")

    class H:
        user = "t"
    out = server.api_put_settings(H(), {"claude_structured_output": False})
    out2 = server.api_put_settings(H(), {"claude_structured_output": True})
    check("25 Settings: the switch is saved as a true/false value", out["claude_structured_output"] is False
          and out2["claude_structured_output"] is True)
    check("26 the fake API key never appears in stored data",
          FAKE_KEY not in json.dumps([dict(r) for r in db.q("SELECT * FROM model_calls")])
          and FAKE_KEY not in json.dumps([dict(r) for r in db.q("SELECT * FROM suggestions")]))
    check("27 no live or paid API call was attempted", not NET, str(NET))
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("FAILED:", *FAIL, sep="\n  ")
        sys.exit(1)


if __name__ == "__main__":
    main()
