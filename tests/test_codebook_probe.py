"""Codebook-only probe tool (tools/codebook_probe.py). Run:  python -m tests.test_codebook_probe

Offline: stand-in model clients, network guard. Checks the request content (codebook entry word for word, none of the
app's extra rules, same retrieval), forced choice, citation checks, cost recording, and that NOTHING is stored as a
suggestion / cached / exported.
"""
from __future__ import annotations

import io
import json
import os
import socket
import sys
import tempfile
import time
from contextlib import redirect_stdout
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="wfdcp_"))
os.environ["WFD_DATA_DIR"] = str(TMP / "data")
for k in ("ANTHROPIC_API_KEY", "TAVILY_API_KEY", "BRAVE_API_KEY", "OPENAI_API_KEY", "OPENAI_BASE_URL", "WFD_TEST_FIXTURE"):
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


class Fake:
    def __init__(self, provider, model, reply, settings):
        self.provider, self.model, self.reply, self.settings, self.calls = provider, model, reply, settings, []
        self.structured = bool(settings.get("claude_structured_output", True)) if provider == "anthropic" else False

    def complete(self, system, user, max_tokens=4000, **kw):
        self.calls.append({"system": system, "user": user, "max_tokens": max_tokens, "kw": kw})
        return {"text": json.dumps(self.reply), "input_tokens": 2000, "output_tokens": 300, "request_id": "req_x",
                "stop_reason": "end_turn"}


def main():
    from app import coding, db, server
    from app.llm import clients as cl
    import tools.codebook_probe as probe

    db.conn()
    server.bootstrap_schema()
    cid = db.insert("cases", {"name": "Probe fire", "location": "Boulder County, Colorado", "date_text": "2021-12-30",
                              "details": "", "settings_json": "{}"})
    sid = db.insert("sources", {"case_id": cid, "title": "AAR", "url": "https://x.test/aar.pdf", "source_type": "aar",
                                "fetch_status": "ok", "excluded": 0, "relevance_status": "relevant"})
    texts = ["The alert was issued only in English, and no data were collected on whether non-English speaking "
             "residents understood or acted on the warning.",
             "Older adults and persons with disabilities had limited access to information during the evacuation.",
             "The fire spread quickly through grassland driven by high winds."]
    for i, t in enumerate(texts, 1):
        db.ex("INSERT INTO passages (id, case_id, source_id, seq, page, para, text) VALUES (?,?,?,?,?,?,?)",
                   (f"S{sid}-P{i}", cid, sid, i, 1, i, t))
    n_sug = lambda: db.q1("SELECT COUNT(*) n FROM suggestions")["n"]
    n_cache = lambda: db.q1("SELECT COUNT(*) n FROM cache")["n"]
    before = (n_sug(), n_cache())
    made = {}
    replies = {"anthropic": {"code": "3", "citations": [{"id": f"S{sid}-P1", "quote": "The alert was issued only in English"}],
                             "why": "Language raised; effect unknown.", "closest_other_code": "0", "why_not_other": "It is mentioned."},
               "openai": {"code": "0", "citations": [{"id": f"S{sid}-P2", "quote": "persons with disabilities had full access"}],
                          "why": "Not about the alert.", "closest_other_code": "3", "why_not_other": "No alert link."}}

    def fake_make(provider, model, settings=None):
        made[provider] = Fake(provider, model or "gpt-x", replies[provider], settings or {})
        return made[provider]

    probe_make = cl.make_client
    cl.make_client = fake_make
    try:
        sys.argv = ["x", str(cid), "--yes"]
        out = io.StringIO()
        with redirect_stdout(out):
            rc = probe.main()
    finally:
        cl.make_client = probe_make
    text = out.getvalue()
    check("1 runs and both models answer", rc == 0 and "anthropic" in text and "openai" in text, text[-500:])
    a, o = made["anthropic"].calls[0], made["openai"].calls[0]
    check("2 one request per model per case", len(made["anthropic"].calls) == 1 and len(made["openai"].calls) == 1)
    check("3 Claude's coding reply schema is NOT attached (plain JSON)", made["anthropic"].structured is False)
    schema = coding.active_schema()
    f = next(x for x in schema["fields"] if x["name"] == "ACCESSIBILITY_ATTRIBUTES")
    check("4 the codebook entry is sent word for word (definition + every code label)",
          f["definition"] in a["user"] and all(f"- {c['code']} = {c['label']}" in a["user"] for c in f["codes"]), a["user"][:600])
    check("5 none of the app's extra rules are sent (no Absence code / -9 / evidence-status rules)",
          not any(w in a["user"] + a["system"] for w in ("Absence code", "Not documented", "-9", "INSUFFICIENT", "evidence_status")),
          a["system"])
    check("6 forced choice is asked for", "MUST choose exactly one" in a["system"])
    check("7 both models get the identical request (independent, neither sees the other)",
          a["user"] == o["user"] and a["system"] == o["system"] and "openai" not in a["user"].lower())
    _, _, _, per_var = coding.build_batches(cid, [f], {**coding.DEFAULT_SETTINGS})
    check("8 the same passages a normal run retrieves are sent", all(f"[{pid}]" in a["user"] for pid in per_var[f["name"]]))
    check("9 codes are reported", "code: 3" in text and "code: 0" in text, text)
    check("10 a non-verbatim quote is flagged", "(quote NOT verbatim)" in text and f"S{sid}-P1," not in text.split("openai")[0][-1:],
          text)
    check("11 NOTHING stored as a suggestion and nothing cached", (n_sug(), n_cache()) == before, ((n_sug(), n_cache()), before))
    u = db.q("SELECT * FROM usage WHERE case_id=?", (cid,))
    check("12 cost recorded under the case, labelled 'codebook probe'",
          len(u) == 2 and all(r["note"] == "codebook probe ACCESSIBILITY_ATTRIBUTES" and (r["cost_usd"] or 0) >= 0 for r in u), u)

    replies["anthropic"] = {"code": "-9", "citations": [], "why": "x"}
    cl.make_client = fake_make
    try:
        sys.argv = ["x", str(cid), "--yes"]
        out = io.StringIO()
        with redirect_stdout(out):
            probe.main()
    finally:
        cl.make_client = probe_make
    check("13 a code outside the codebook list is flagged", "NOT a listed code" in out.getvalue(), out.getvalue()[-400:])

    cl.make_client = fake_make
    try:
        sys.argv = ["x", str(cid)]
        import builtins
        real_input = builtins.input
        builtins.input = lambda *_: "no"
        made.clear()
        out = io.StringIO()
        with redirect_stdout(out):
            probe.main()
        builtins.input = real_input
    finally:
        cl.make_client = probe_make
    check("14 without YES nothing is sent", all(not c.calls for c in made.values()) and "Nothing sent" in out.getvalue())
    sys.argv = ["x", "--list"]
    out = io.StringIO()
    with redirect_stdout(out):
        probe.main()
    check("15 --list shows cases and sends nothing", "Probe fire" in out.getvalue())
    check("16 no network access attempted", not NET, NET)
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("FAILED:", FAIL)
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
