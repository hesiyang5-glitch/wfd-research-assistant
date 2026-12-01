"""Claude's follow-up request for omitted variables requires an entry for each of them (D-074). Run:
    python -m tests.test_claude_followup_required

Offline: the real AnthropicClient with its HTTP endpoint replaced by scripted replies, a network guard, no paid call.
Background: D-055 sends ONE follow-up request when a complete Claude reply leaves variables out. With D-048's fixed reply
schema Claude could leave them out again (Northern California case: 5 variables omitted twice). The follow-up now
carries a small schema in which each omitted variable is a required entry; if Anthropic refuses it (HTTP 400 before any
generation, not billed), the fixed schema is used as before, then none.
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

TMP = Path(tempfile.mkdtemp(prefix="wfdfur_"))
os.environ["WFD_DATA_DIR"] = str(TMP / "data")
for k in ("TAVILY_API_KEY", "BRAVE_API_KEY", "OPENAI_API_KEY", "OPENAI_BASE_URL", "WFD_TEST_FIXTURE", "WFD_PASSWORD",
          "EMBEDDING_MODEL"):
    os.environ.pop(k, None)
os.environ["ANTHROPIC_API_KEY"] = "sk-ant-test-0000"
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
VARS = ["SYSTEM_LEVEL", "POPULATION_SCOPE", "COUNTRY"]


class FakeResp:
    def __init__(self, status, payload=None, text=None):
        self.status_code = status
        self._p = payload
        self.text = text if text is not None else json.dumps(payload)
        self.headers = {"request-id": "req_test"}

    def json(self):
        return self._p


def item_for(n, pid):
    if n == "SYSTEM_LEVEL":
        return {"variable": n, "value": "3", "evidence_status": "SUPPORTED", "rule_unclear": False,
                "evidence": [{"id": pid, "quote": Q, "stance": "supports"}], "options": [], "alternatives": [],
                "missing_evidence": "", "rationale": "r", "unresolved": ""}
    return {"variable": n, "value": "", "evidence_status": "INSUFFICIENT", "rule_unclear": False, "evidence": [],
            "options": [], "alternatives": [], "missing_evidence": "not stated", "rationale": "r", "unresolved": ""}


def main():
    from app import coding, db, research, server
    from app.config import DEFAULT_SETTINGS
    from app.llm import clients
    from app.llm.clients import LLMError
    from app.llm.structured import (generic_reply_schema, normalize_structured, prop_key, required_reply_schema,
                                    schema_complexity)
    db.conn()
    server.bootstrap_schema()
    schema = coding.active_schema()
    fmap = {f["name"]: f for f in schema["fields"]}

    print("\n[A] The required-variable schema")
    fs = [fmap["POPULATION_SCOPE"], fmap["COUNTRY"]]
    rs = required_reply_schema(fs)
    res = rs["properties"]["results"]
    keys = [prop_key(i, f["name"]) for i, f in enumerate(fs)]
    check("A1 one REQUIRED entry per omitted variable; nothing else allowed",
          res["type"] == "object" and res["required"] == keys and set(res["properties"]) == set(keys)
          and res["additionalProperties"] is False)
    check("A2 each entry names its variable exactly (one-value enum) and has the same fields as Claude's fixed schema",
          all(res["properties"][k]["properties"]["variable"]["enum"] == [f["name"]] for k, f in zip(keys, fs))
          and all(res["properties"][k]["required"] == generic_reply_schema()["properties"]["results"]["items"]["required"]
                  for k in keys))
    txt = json.dumps(rs)
    cx = schema_complexity(rs)
    codes = [str(c["code"]) for f in fs for c in (f.get("codes") or [])]
    check("A3 small: no code lists, no passage ids, no optional properties, no union types",
          not re.search(r'"S\d+-P\d+"', txt) and cx["optional"] == 0 and cx["union"] == 0 and cx["refs"] == 0
          and cx["enum_values"] <= 30 * len(fs), str(cx))
    obj = {"results": {k: item_for(f["name"], "S1-P1") for k, f in zip(keys, fs)}}
    check("A4 a reply in this shape is read into the usual item list", [r["variable"] for r in
                                                                       normalize_structured(obj, fs)] == [f["name"] for f in fs])

    print("\n[B] Client")
    sent, script = [], {"replies": []}

    def fake_post(url, json=None, headers=None, **kw):
        sent.append({"json": json})
        r = script["replies"].pop(0) if script["replies"] else script["default"]
        return r(json) if callable(r) else r
    orig = clients.httpx.post
    ok = FakeResp(200, {"id": "m", "stop_reason": "end_turn", "usage": {"input_tokens": 5, "output_tokens": 5},
                        "content": [{"type": "text", "text": '{"results": []}'}]})
    c_on = clients.make_client("anthropic", "claude-sonnet-5-5", {})
    clients.httpx.post = fake_post
    try:
        script["default"] = ok
        out = c_on.complete("sys", "user", max_tokens=100, schema=rs)
        check("B1 a request with a schema sends that schema", sent[-1]["json"]["output_config"]["format"]["schema"] == rs
              and not out.get("structured_fallback"))
        sent.clear()
        c_on.complete("sys", "user", max_tokens=100)
        check("B2 without one, the fixed schema exactly as before (D-048 unchanged)",
              sent[-1]["json"]["output_config"]["format"]["schema"] == generic_reply_schema() and len(sent) == 1)
        sent.clear()
        script["replies"] = [FakeResp(400, text=TOO_LARGE)]
        out = c_on.complete("sys", "user", max_tokens=100, schema=rs)
        check("B3 required-variable schema refused (HTTP 400, not billed) → same request with the fixed schema; flagged",
              len(sent) == 2 and sent[0]["json"]["output_config"]["format"]["schema"] == rs
              and sent[1]["json"]["output_config"]["format"]["schema"] == generic_reply_schema()
              and sent[0]["json"]["messages"] == sent[1]["json"]["messages"]
              and "required-variable schema refused" in (out.get("structured_fallback") or ""))
        sent.clear()
        script["replies"] = [FakeResp(400, text=TOO_LARGE), FakeResp(400, text=TOO_LARGE)]
        out = c_on.complete("sys", "user", max_tokens=100, schema=rs)
        check("B4 both refused → sent once without a schema; at most 3 sends, the first two not billed",
              len(sent) == 3 and "output_config" not in sent[2]["json"]
              and "sent without a schema" in (out.get("structured_fallback") or ""))
        sent.clear()
        script["replies"] = [FakeResp(400, text='{"error":{"message":"Your credit balance is too low"}}')]
        try:
            c_on.complete("sys", "user", max_tokens=100, max_attempts=1, schema=rs)
            err = None
        except LLMError as e:
            err = e
        check("B5 any other error is raised once, never re-sent", err is not None and len(sent) == 1)
    finally:
        clients.httpx.post = orig
        script["replies"] = []

    print("\n[C] Through the coding pipeline")
    settings = {**DEFAULT_SETTINGS, "max_search_rounds": 0, "budget_usd": 50}

    def new_case(name):
        cid = db.insert("cases", {"name": name, "location": "Kerr County, Texas", "date_text": "July 4, 2025",
                                  "details": "", "known_links": "", "aliases": "", "schema_version_id": schema["id"],
                                  "status": "new", "identity_json": "{}", "settings_json": json.dumps(settings),
                                  "created_at": time.time(), "updated_at": time.time()})
        research.ingest_manual(cid, "text", {"title": "County statement", "text": TEXT * 3})
        return cid

    def claude(omit=(), omit_in_followup=False, once=False):
        """First request: list reply that leaves out `omit`. A request carrying the required-variable schema: object
        reply keyed as the schema says (or with an entry dropped, to test the guard). once=True: each variable is
        omitted only the first time it is asked for."""
        seen = set()

        def r(body):
            user = body["messages"][0]["content"]
            pid = PX.findall(user)[0]
            sch = ((body.get("output_config") or {}).get("format") or {}).get("schema") or {}
            rp = (sch.get("properties") or {}).get("results") or {}
            if rp.get("type") == "object":
                entries = {k: item_for(v["properties"]["variable"]["enum"][0], pid) for k, v in rp["properties"].items()}
                if omit_in_followup:
                    entries.pop(sorted(entries)[-1])
                text = json.dumps({"results": entries})
            else:
                names = [l.split("### ")[1].split("  (")[0] for l in user.splitlines() if l.startswith("### ")]
                drop = {n for n in names if n in omit and not (once and n in seen)}
                seen.update(names)
                text = json.dumps({"results": [item_for(n, pid) for n in names if n not in drop]})
            return FakeResp(200, {"id": "msg", "stop_reason": "end_turn", "usage": {"input_tokens": 900, "output_tokens": 400},
                                  "content": [{"type": "text", "text": text}]})
        return r

    logs = []

    def run(cid, default, first=(), st=None):
        script["default"], script["replies"] = default, list(first)
        sent.clear()
        clients.httpx.post = fake_post
        try:
            case = db.q1("SELECT * FROM cases WHERE id=?", (cid,))
            s = st or settings
            cl = clients.make_client("anthropic", "claude-sonnet-5-5", s)
            coding.run_coding_plan(case, s, [(cl, "independent")], None, lambda *a: logs.append(a), None, VARS,
                                   mode="anthropic_only")
        finally:
            clients.httpx.post = orig
        sug = {r["variable"]: r for r in db.q("SELECT * FROM suggestions WHERE case_id=? AND provider='anthropic' "
                                               "ORDER BY id", (cid,))}
        calls = [r["status"] for r in db.q("SELECT status FROM model_calls WHERE case_id=? AND provider='anthropic' "
                                            "ORDER BY id", (cid,))]
        return sug, calls

    def schema_of(i):
        return ((sent[i]["json"].get("output_config") or {}).get("format") or {}).get("schema")

    def kinds():
        """For every request sent: (variables in the prompt, 'fixed' / 'required' / 'none', required variables)."""
        out = []
        for i, s in enumerate(sent):
            u = s["json"]["messages"][0]["content"]
            names = [l.split("### ")[1].split("  (")[0] for l in u.splitlines() if l.startswith("### ")]
            sch = schema_of(i)
            if sch is None:
                out.append((names, "none", []))
            elif sch == generic_reply_schema():
                out.append((names, "fixed", []))
            else:
                req = [v["properties"]["variable"]["enum"][0] for v in sch["properties"]["results"]["properties"].values()]
                out.append((names, "required", req))
        return out

    def statuses(cid):
        return {v: (r or {}).get("status") for v, r in
                {v: db.q1("SELECT status FROM suggestions WHERE case_id=? AND variable=? AND provider='anthropic' "
                          "ORDER BY id DESC LIMIT 1", (cid, v)) for v in VARS}.items()}

    OMIT = ("POPULATION_SCOPE", "COUNTRY")
    c1 = new_case("follow-up required")
    sug, calls = run(c1, claude(omit=OMIT))
    k = kinds()
    first = [x for x in k if x[1] != "required"]
    fu = [x for x in k if x[1] == "required"]
    check("C1 ordinary requests unchanged: each sent with the fixed schema",
          first and all(x[1] == "fixed" for x in first), str(k))
    check("C2 one follow-up per omitting batch; each requires exactly the variables that batch omitted, and its prompt "
          "asks only for them", sorted(v for x in fu for v in x[2]) == sorted(OMIT)
          and all(sorted(x[0]) == sorted(x[2]) for x in fu), str(k))
    st1 = statuses(c1)
    check("C3 every variable ends with a normal, validated result (no model error)",
          all(st1[v] and st1[v] != "model_error" for v in VARS) and sug["SYSTEM_LEVEL"]["value"] == "3", str(st1))
    u = db.q("SELECT note FROM usage WHERE case_id=? AND kind='model' ORDER BY id", (c1,))
    check("C4 every request's cost is in the ledger; follow-ups labelled as such",
          len(u) == len(k) and sum("follow-up for variables omitted" in (x["note"] or "") for x in u) == len(fu))

    n_omitting = len(fu)
    sug, calls = run(c1, claude(omit=OMIT))
    k2 = kinds()
    hits = db.q1("SELECT COUNT(*) n FROM model_calls WHERE case_id=? AND status='cache_hit'", (c1,))["n"]
    check("C5 re-analysis: only the batches whose reply omitted variables are sent again (never cached); complete "
          "replies, including the follow-ups, come from the cache at no charge",
          len(k2) == n_omitting and all(x[1] == "fixed" for x in k2) and hits == (len(VARS) - n_omitting) + len(fu),
          f"{k2} hits={hits}")

    c2 = new_case("follow-up refused")
    logs.clear()
    script_first = []

    def refuse_required(body):
        sch = schema_of_body(body)
        if sch is not None and sch != generic_reply_schema():
            return FakeResp(400, text=TOO_LARGE)
        return inner(body)
    inner = claude(omit=("COUNTRY",), once=True)

    def schema_of_body(body):
        return ((body.get("output_config") or {}).get("format") or {}).get("schema")
    sug, calls = run(c2, refuse_required)
    k = kinds()
    i_req = [i for i, x in enumerate(k) if x[1] == "required"]
    check("C6 required-variable schema refused → the same follow-up sent with the fixed schema; result read as before; "
          "warning logged", len(i_req) == 1 and i_req[0] + 1 < len(k) and k[i_req[0] + 1][1] == "fixed"
          and k[i_req[0] + 1][0] == k[i_req[0]][0] and statuses(c2)["COUNTRY"] != "model_error"
          and any("required-variable schema refused" in str(a) for a in logs), f"{k} {statuses(c2)}")

    c3 = new_case("follow-up malformed")
    sug, calls = run(c3, claude(omit=OMIT, omit_in_followup=True))
    k = kinds()
    nc = db.q1("SELECT COUNT(*) n FROM model_calls WHERE case_id=? AND status='schema_error'", (c3,))["n"]
    fu3 = [x for x in k if x[1] == "required"]
    st3 = statuses(c3)
    check("C7 a follow-up reply that still lacks an entry is rejected (schema error → model error), never cached, no "
          "third request for that batch", nc == len(fu3) and nc >= 1 and all(st3[v] == "model_error" for v in OMIT)
          and len(k) == len(VARS) + len(fu3), f"{k} {st3} schema_errors={nc}")

    c4 = new_case("setting off")
    off = {**settings, "claude_structured_output": False}
    sug, calls = run(c4, claude(omit=("COUNTRY",), once=True), st=off)
    k = kinds()
    check("C8 with Claude structured output switched off, every request (follow-up too) is sent as before, no schema",
          all(x[1] == "none" for x in k) and len(k) == len(VARS) + 1 and statuses(c4)["COUNTRY"] != "model_error", str(k))

    c5 = new_case("nothing omitted")
    sug, calls = run(c5, claude())
    k = kinds()
    check("C9 complete replies: no follow-up (unchanged)", all(x[1] == "fixed" for x in k) and len(k) == len(VARS), str(k))

    check("C10 no network access was attempted", not NET, str(NET))
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("FAILED:", *FAIL, sep="\n  ")
        sys.exit(1)


if __name__ == "__main__":
    main()
