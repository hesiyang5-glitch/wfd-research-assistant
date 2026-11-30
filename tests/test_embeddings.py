"""Embeddings groundwork (D-051). Run:  python -m tests.test_embeddings

Offline: a local stand-in /embeddings server (127.0.0.1), a network guard for everything else. Checks: off by default;
cost recorded under the case at the configured price; per-case cap checked before sending; vectors cached by text
(passages and queries); no automatic retry; no silent fallback to LSA; possibly billed failures counted at estimate;
unreadable replies never cached; evidence version distinguishes embeddings from LSA; the key never stored.
"""
from __future__ import annotations

import hashlib
import json
import os
import socket
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="wfdemb_"))
os.environ["WFD_DATA_DIR"] = str(TMP / "data")
for k in ("ANTHROPIC_API_KEY", "TAVILY_API_KEY", "BRAVE_API_KEY", "OPENAI_API_KEY", "OPENAI_BASE_URL", "WFD_TEST_FIXTURE",
          "EMBEDDING_MODEL", "EMBEDDING_BASE_URL", "EMBEDDING_API_KEY"):
    os.environ.pop(k, None)
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
PASS, FAIL, NET = [], [], []
_real = socket.socket.connect
KEY = "sk-test-embeddings-0123456789abcdef"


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


STATE = {"mode": "ok", "requests": [], "auth": []}


def _vec(text: str) -> list[float]:
    v = [0.0] * 64
    for w in text.lower().split():
        v[int(hashlib.md5(w.strip(".,;:").encode()).hexdigest(), 16) % 64] += 1.0
    return v


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        STATE["requests"].append(body)
        STATE["auth"].append(self.headers.get("Authorization"))
        mode = STATE["mode"]
        if mode == "500":
            self.send_response(500); self.end_headers(); self.wfile.write(b"server error"); return
        if mode == "400":
            self.send_response(400); self.end_headers(); self.wfile.write(b'{"error":"bad model"}'); return
        if mode == "garbage":
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
            self.wfile.write(b'{"data": []}'); return
        data = [{"index": i, "embedding": _vec(t)} for i, t in enumerate(body["input"])]
        tok = sum(len(t.split()) for t in body["input"])
        out = json.dumps({"data": data, "usage": {"prompt_tokens": tok, "total_tokens": tok}}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json")
        self.send_header("x-request-id", "req_emb_1"); self.end_headers(); self.wfile.write(out)


def main():
    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}/v1"
    from app import coding, db, server
    from app import retrieval
    from app.config import DEFAULT_SETTINGS
    from app.llm import embeddings as emb

    db.conn()
    server.bootstrap_schema()

    def new_case(texts):
        cid = db.insert("cases", {"name": "Emb test", "location": "Kerr County, Texas", "date_text": "2025-07-04",
                                  "details": "", "settings_json": "{}"})
        sid = db.insert("sources", {"case_id": cid, "title": "AAR", "url": f"https://x.test/{cid}", "source_type": "aar",
                                    "fetch_status": "ok", "excluded": 0, "relevance_status": "relevant"})
        for i, t in enumerate(texts, 1):
            db.ex("INSERT INTO passages (id, case_id, source_id, seq, page, para, text) VALUES (?,?,?,?,?,?,?)",
                  (f"S{sid}-P{i}", cid, sid, i, 1, i, t))
        return cid

    T = ["The county did not send a wireless emergency alert before the river rose.",
         "Camp counselors had no phone signal and did not receive the warning.",
         "The sheriff's office posted an evacuation notice on social media at 4 a.m.",
         "Officials said the siren system had been discussed but never funded."]

    print("[1] Off by default")
    cid = new_case(T)
    idx = retrieval.CorpusIndex(retrieval.load_case_passages(cid), case_id=cid)
    check("1 no EMBEDDING_MODEL → LSA, no request sent", idx.semantic_method.startswith("LSA") and not STATE["requests"],
          idx.semantic_method)
    check("2 setting default: embedding cap $0.50 per case", DEFAULT_SETTINGS.get("max_embedding_usd_per_case") == 0.50)
    snap_lsa = idx.semantic_method

    print("\n[2] Configured: cost recorded, cached by text, queries too")
    os.environ.update({"EMBEDDING_MODEL": "text-embedding-3-small", "EMBEDDING_BASE_URL": base, "EMBEDDING_API_KEY": KEY})
    cid = new_case(T)
    idx = retrieval.CorpusIndex(retrieval.load_case_passages(cid), case_id=cid)
    check("3 index uses embeddings and says so", idx.semantic_method == "embeddings (text-embedding-3-small)", idx.semantic_method)
    u = db.q("SELECT * FROM usage WHERE case_id=? AND kind='embedding'", (cid,))
    tok = sum(len(t.split()) for t in T)
    check("4 one request for 4 passages, recorded under the case at $0.02 / 1M tokens (real token count)",
          len(STATE["requests"]) == 1 and len(u) == 1 and u[0]["input_tokens"] == tok
          and abs(u[0]["cost_usd"] - tok / 1e6 * 0.02) < 1e-9 and u[0]["estimated"] == 0 and u[0]["request_id"] == "req_emb_1", u)
    hits = idx.search("phone signal warning not received", k=2)
    check("5 semantic search works; the query is embedded and charged to the case",
          hits and "phone signal" in hits[0]["text"] and len(STATE["requests"]) == 2
          and db.q1("SELECT COUNT(*) n FROM usage WHERE case_id=? AND kind='embedding' AND note LIKE '%query%'", (cid,))["n"] == 1,
          hits)
    idx.search("phone signal warning not received", k=2)
    check("6 the same query again is served from the cache (no request, no cost)", len(STATE["requests"]) == 2)
    idx2 = retrieval.CorpusIndex(retrieval.load_case_passages(cid), case_id=cid)
    check("7 rebuilding the index reuses cached passage vectors (no request)", len(STATE["requests"]) == 2
          and idx2.semantic_method.startswith("embeddings"))
    cid2 = new_case(T[:3] + ["A brand-new passage about outdoor sirens in Kerrville."])
    retrieval.CorpusIndex(retrieval.load_case_passages(cid2), case_id=cid2)
    check("8 cache is keyed by text: another case with 3 known texts sends only the 1 new one",
          len(STATE["requests"]) == 3 and STATE["requests"][-1]["input"] == ["A brand-new passage about outdoor sirens in Kerrville."],
          STATE["requests"][-1])
    check("9 coding spend for the case includes embeddings (case budget sees them)",
          abs(coding.case_spent(cid) - sum(r["cost_usd"] for r in db.q("SELECT cost_usd FROM usage WHERE case_id=?", (cid,)))) < 1e-12
          and coding.case_spent(cid) > 0)
    check("10 the key is sent as a bearer token but never stored",
          STATE["auth"][0] == f"Bearer {KEY}" and KEY not in json.dumps(db.q("SELECT * FROM usage"))
          and KEY not in json.dumps(db.q("SELECT key FROM cache")))

    print("\n[3] Failures: no retry, no silent LSA fallback")
    for mode, billed, name in (("500", True, "HTTP 500"), ("400", False, "HTTP 400"), ("garbage", True, "unreadable reply")):
        STATE["mode"] = mode
        n0 = len(STATE["requests"])
        c = new_case([f"Unique passage {mode} one about warnings.", f"Unique passage {mode} two about sirens."])
        try:
            retrieval.get_index(c)
            raised = None
        except emb.EmbeddingError as e:
            raised = str(e)
        rows = db.q("SELECT * FROM usage WHERE case_id=? AND kind='embedding'", (c,))
        cached = db.q1("SELECT COUNT(*) n FROM cache WHERE key LIKE 'emb2:%' AND value LIKE '%'")["n"]
        check(f"11 {name}: stops with a clear error (no LSA fallback), exactly 1 request (no retry)",
              raised and len(STATE["requests"]) == n0 + 1, raised)
        check(f"12 {name}: {'recorded at the estimate (may have been billed)' if billed else 'not billed, nothing recorded'}",
              (len(rows) == 1 and rows[0]["estimated"] == 1 and rows[0]["cost_usd"] > 0) if billed else not rows, rows)
        try:
            retrieval.get_index(c)
        except emb.EmbeddingError:
            pass
        check(f"13 {name}: a failed index is not kept (the next attempt tries again, it is not cached as LSA)",
              len(STATE["requests"]) == n0 + 2)
    STATE["mode"] = "ok"
    garbage_texts = ["Unique passage garbage one about warnings.", "Unique passage garbage two about sirens."]
    check("14 an unreadable reply's vectors are never cached",
          not any(db.cache_get(emb._key("text-embedding-3-small", t)) for t in garbage_texts[:0])
          and db.q1("SELECT COUNT(*) n FROM cache WHERE key=?", (emb._key("text-embedding-3-small", garbage_texts[0]),))["n"] == 0)

    os.environ["EMBEDDING_BASE_URL"] = "http://127.0.0.1:1/v1"  # nothing listens: connection never opened
    c = new_case(["Connect-error passage one.", "Connect-error passage two."])
    try:
        retrieval.get_index(c)
        ok = False
    except emb.EmbeddingError as e:
        ok = "could not reach" in str(e)
    check("15 endpoint unreachable → clear error, nothing recorded (never reached: not billed)",
          ok and not db.q("SELECT * FROM usage WHERE case_id=?", (c,)))
    os.environ["EMBEDDING_BASE_URL"] = base

    print("\n[4] Price and cap are checked before sending")
    os.environ["EMBEDDING_MODEL"] = "unknown-embedding-model"
    n0 = len(STATE["requests"])
    c = new_case(["No-price passage one.", "No-price passage two."])
    try:
        retrieval.get_index(c)
        msg = ""
    except emb.EmbeddingError as e:
        msg = str(e)
    check("16 no configured price → nothing sent, clear message", "no price" in msg and len(STATE["requests"]) == n0, msg)
    os.environ["EMBEDDING_MODEL"] = "text-embedding-3-small"
    db.set_setting("defaults", {**(db.get_setting("defaults", {}) or {}), "max_embedding_usd_per_case": 0.0})
    c = new_case(["Cap passage one about alerts.", "Cap passage two about sirens."])
    try:
        retrieval.get_index(c)
        msg = ""
    except emb.EmbeddingError as e:
        msg = str(e)
    check("17 per-case cap reached → nothing sent, clear message naming the setting",
          "max_embedding_usd_per_case" in msg and len(STATE["requests"]) == n0, msg)
    db.set_setting("defaults", {**(db.get_setting("defaults", {}) or {}), "max_embedding_usd_per_case": 0.50})
    from app import server as srv_mod
    try:
        srv_mod.api_put_settings(None, {"max_embedding_usd_per_case": "inf"})
        bad = False
    except Exception as e:  # noqa: BLE001
        bad = "between" in str(e)
    check("18 the cap cannot be set to infinity or removed (Settings API)", bad)

    print("\n[5] Evidence version and shared retrieval")
    pmap = {p["id"]: p for p in retrieval.load_case_passages(cid)}
    smeta = coding.source_meta(cid)
    s_emb = coding.evidence_snapshot(cid, pmap, smeta, "1:x", DEFAULT_SETTINGS, idx)

    class L:
        semantic_method = snap_lsa
    s_lsa = coding.evidence_snapshot(cid, pmap, smeta, "1:x", DEFAULT_SETTINGS, L())
    check("19 embeddings and LSA give different evidence versions for the same passages", s_emb != s_lsa)
    f = [x for x in coding.active_schema()["fields"] if x.get("field_class") in ("sourced", "judgment")][:3]
    b1 = coding.build_batches(cid, f, DEFAULT_SETTINGS)[3]
    b2 = coding.build_batches(cid, f, DEFAULT_SETTINGS)[3]
    check("20 retrieval is one shared step: identical passages per variable every time (both providers read the same)",
          b1 == b2)

    print("\n[6] Progress page: which run and stage embeddings belong to (D-054)")
    from app import research
    cj = new_case(["Stage passage one about wireless emergency alerts in Kerr County.",
                   "Stage passage two about outdoor sirens along the Guadalupe River."])
    jid = db.insert("jobs", {"case_id": cj, "kind": "research", "status": "running", "stage": "", "params_json": "{}",
                             "state_json": json.dumps({"done": []}), "created_at": 0, "updated_at": 0})
    ctx = research.Ctx(db.q1("SELECT * FROM jobs WHERE id=?", (jid,)))
    ctx.stage("gaps", 0.55, "gap check")
    check("22 entering a stage tells the embeddings module which job and stage are running",
          emb.current_context() == (jid, "gaps"))
    retrieval.INDEX_CACHE.clear() if hasattr(retrieval, "INDEX_CACHE") else None
    ix = retrieval.CorpusIndex(retrieval.load_case_passages(cj), case_id=cj)
    ctx.stage("coding", 0.85, "coding")
    ix.search("which sirens sounded along the river", k=1)
    rows = db.q("SELECT job_id, note FROM usage WHERE case_id=? AND kind='embedding' ORDER BY id", (cj,))
    check("23 each embedding cost row records its job and phase (passages in the search phase, query in coding)",
          len(rows) == 2 and all(r["job_id"] == jid for r in rows) and "phase search (stage gaps)" in rows[0]["note"]
          and "phase coding (stage coding)" in rows[1]["note"], rows)
    summ = server.retrieval_summary(cj, jid)
    check("24 Progress summary: method, this run split by phase, case total",
          summ["configured_model"] == "text-embedding-3-small" and summ["this_run"]["search"]["requests"] == 1
          and summ["this_run"]["coding"]["requests"] == 1 and summ["case_total"]["requests"] == 2
          and summ["case_total"]["usd"] > 0, summ)
    other = server.retrieval_summary(cj, jid + 999)
    check("25 another run of the same case does not claim these costs (case total still counts them)",
          other["this_run"]["search"]["requests"] == 0 and other["case_total"]["requests"] == 2)
    snap = coding.evidence_snapshot(cj, {p["id"]: p for p in retrieval.load_case_passages(cj)}, coding.source_meta(cj),
                                    "cb", DEFAULT_SETTINGS, ix)
    check("26 the method actually used is read from the case's latest evidence version",
          server.retrieval_summary(cj, jid)["method_last_index"] == "embeddings (text-embedding-3-small)", snap)
    js = (ROOT / "web" / "app.js").read_text()
    check("27 Progress page shows 'Retrieval method' and embeddings for this run and the case, bilingual",
          "function retrievalRows" in js and "Retrieval method" in js and "检索方式" in js
          and "Embeddings (this run)" in js and "向量检索（本案例合计）" in js and "${retrievalRows(j.retrieval)}" in js)
    os.environ.pop("EMBEDDING_MODEL")
    cl = new_case(["LSA passage one.", "LSA passage two."])
    s_lsa = server.retrieval_summary(cl, 0)
    check("28 embeddings not configured: no model, nothing counted (page shows BM25 + LSA)",
          s_lsa["configured_model"] is None and s_lsa["case_total"]["requests"] == 0)
    os.environ["EMBEDDING_MODEL"] = "text-embedding-3-small"
    emb.set_context(None, None)
    check("29 no network access outside the local stand-in", not NET, NET)
    srv.shutdown()
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("FAILED:", FAIL)
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
