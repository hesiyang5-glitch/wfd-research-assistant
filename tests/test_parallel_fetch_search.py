"""Faster reading and searching (D-079). Run:  python -m tests.test_parallel_fetch_search
Offline: downloads and the search service are stand-ins that wait a little (to measure overlap); network guard.
  F1–F7  downloads in parallel, ≤2 per website, read and saved in ranked order (same sources as one at a time),
         reading limit respected, unused downloads deleted, failures recorded as before
  S1–S7  searches in parallel, used in order, query limit and budget respected, paid-but-unused searches recorded,
         cached searches not re-sent
"""
from __future__ import annotations

import json
import os
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="wfdpf_"))
os.environ["WFD_DATA_DIR"] = str(TMP / "data")
for k in ("ANTHROPIC_API_KEY", "TAVILY_API_KEY", "BRAVE_API_KEY", "OPENAI_API_KEY", "WFD_TEST_FIXTURE", "EMBEDDING_MODEL"):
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
    print(("  PASS " if cond else "  FAIL ") + name + (f"  — {detail}" if detail and not cond else ""))


class Counter:
    def __init__(self):
        self.now = self.peak = 0
        self.per_host: dict = {}
        self.peak_host = 0
        self.lock = threading.Lock()
        self.calls = []

    def enter(self, key, host=None):
        with self.lock:
            self.calls.append(key)
            self.now += 1
            self.peak = max(self.peak, self.now)
            if host:
                self.per_host[host] = self.per_host.get(host, 0) + 1
                self.peak_host = max(self.peak_host, self.per_host[host])

    def leave(self, host=None):
        with self.lock:
            self.now -= 1
            if host:
                self.per_host[host] -= 1


def main():
    from app import db, ingest, research, server
    from app.search.providers import SearchError
    db.conn()
    server.bootstrap_schema()

    class H:
        user = "t"

    def make_ctx(extra=None):
        r = server.api_new_case(H(), {"name": "Kerr County flood warning", "location": "Kerr County, TX", "date_text": "2025",
                                      "start": False, "run_mode": "search_only",
                                      "settings": {"max_fetch": 60, "max_queries": 40, "budget_usd": 8, **(extra or {})}})
        jid = db.insert("jobs", {"case_id": r["id"], "kind": "research", "stage": "fetch", "status": "running", "progress": 0,
                                 "params_json": "{}", "state_json": json.dumps({"round": 1}), "created_at": time.time(),
                                 "updated_at": time.time()})
        return research.Ctx(db.q1("SELECT * FROM jobs WHERE id=?", (jid,)))

    # ------------------------------------------------------------------ downloads
    print("[F] Downloads")
    dl = Counter()

    def fake_fetch(url):
        host = url.split("/")[2]
        dl.enter(url, host)
        try:
            time.sleep(0.15)
            if "broken" in url:
                raise ingest.FetchError("HTTP 404")
            body = (f"<html><head><title>Kerr County flood warning report {url}</title></head><body>"
                    + f"<p>Kerr County flood warning alert residents Guadalupe River 2025 page {url}.</p>" * 30 + "</body></html>").encode()
            path = ingest.FILES / f"{ingest.url_key(url)}.html"
            path.write_bytes(body)
            return {"final_url": url, "content_type": "text/html", "path": str(path), "size": len(body)}
        finally:
            dl.leave(host)
    orig_fetch = research.fetch_url
    research.fetch_url = fake_fetch

    def cands(n, hosts=4, bad=()):
        out = []
        for i in range(n):
            u = f"https://site{i % hosts}.org/kerr-county-flood-warning-{i}" + ("-broken" if i in bad else "")
            out.append({"url": u, "title": f"Kerr County flood warning {i}", "snippet": "Kerr County flood warning 2025",
                        "identity_score": 0.9 - i * 0.001, "purpose": "test"})
        return out
    try:
        ctx = make_ctx()
        t0 = time.time()
        n = research.fetch_candidates(ctx, cands(12, bad=(5,)))
        par_time = time.time() - t0
        rows = db.q("SELECT url, fetch_status FROM sources WHERE case_id=? ORDER BY id", (ctx.case["id"],))
        check("F1 downloads overlap (more than one at a time, at most 4)", 2 <= dl.peak <= 4, dl.peak)
        check("F2 never more than 2 at a time from one website", dl.peak_host <= 2, dl.peak_host)
        check("F3 sources are saved in the ranked order (same order as one at a time)",
              [r["url"] for r in rows] == [c["url"] for c in cands(12, bad=(5,))], [r["url"][-12:] for r in rows])
        check("F4 a failed download is recorded as failed, the others are read", n == 11
              and sum(1 for r in rows if r["fetch_status"] == "failed") == 1)

        research.FETCH_PARALLEL = 1
        dl2 = Counter()
        dl.__dict__.update(dl2.__dict__)
        ctx1 = make_ctx()
        t0 = time.time()
        research.fetch_candidates(ctx1, cands(12, bad=(5,)))
        seq_time = time.time() - t0
        rows1 = db.q("SELECT fetch_status FROM sources WHERE case_id=? ORDER BY id", (ctx1.case["id"],))
        research.FETCH_PARALLEL = 4
        check("F5 one-at-a-time (WFD_FETCH_PARALLEL=1) gives the same sources; parallel is faster",
              [r["fetch_status"] for r in rows1] == [r["fetch_status"] for r in rows] and dl.peak == 1
              and par_time < seq_time * 0.7, (round(par_time, 2), round(seq_time, 2)))

        ctx2 = make_ctx({"max_fetch": 5})
        dl.__dict__.update(Counter().__dict__)
        try:
            research.fetch_candidates(ctx2, cands(12))
        except research.Budget:
            pass
        n2 = db.q1("SELECT COUNT(*) n FROM sources WHERE case_id=?", (ctx2.case["id"],))["n"]
        check("F6 the reading limit is respected: no more pages downloaded or read than allowed",
              n2 == 5 and len(dl.calls) <= 5, (n2, len(dl.calls)))

        ctx3 = make_ctx()
        dl.__dict__.update(Counter().__dict__)
        stop_after = {"n": 0}
        orig_one = research._fetch_one

        def stopping(ctx_, url, meta):
            stop_after["n"] += 1
            if stop_after["n"] == 2:
                db.update("jobs", ctx_.id, {"cancel_requested": 1})
            return orig_one(ctx_, url, meta)
        research._fetch_one = stopping
        try:
            research.fetch_candidates(ctx3, cands(12))
        except research.Cancelled:
            pass
        finally:
            research._fetch_one = orig_one
        read_urls = {r["url"] for r in db.q("SELECT url FROM sources WHERE case_id=?", (ctx3.case["id"],))}
        downloaded = set(dl.calls)
        stray = [u for u in downloaded - read_urls if (ingest.FILES / f"{ingest.url_key(u)}.html").exists()]
        check("F7 after Stop, pages downloaded but not read are deleted (no stray files); only read pages are sources",
              len(read_urls) == 2 and len(downloaded) > 2 and not stray and not ctx3._downloads,
              (len(read_urls), len(downloaded), stray))
    finally:
        research.fetch_url = orig_fetch

    # ------------------------------------------------------------------ searches
    print("[S] Searches")
    sc = Counter()

    class Prov:
        name, is_test, supports_paging = "stub-search", False, True

        def search(self, q, page=1, count=10):
            sc.enter((q, page))
            try:
                time.sleep(0.15)
                if "fail" in q:
                    raise SearchError("HTTP 500")
                return [{"url": f"https://ex.org/{abs(hash((q, page))) % 10**8}", "title": f"Kerr County flood {q}",
                         "snippet": "Kerr County flood warning 2025", "rank": 1}]
            finally:
                sc.leave()
    ctx = make_ctx()
    ctx.provider, ctx.search_unit = Prov(), 16.0
    templates = [(f"purpose {i}", f"{{core}} term{i}") for i in range(4)] + [("purpose f", "{core} fail")]
    found = research.gather(ctx, templates, 1)
    qs = db.q("SELECT query, page, status FROM search_queries WHERE case_id=? ORDER BY id", (ctx.case["id"],))
    expected = [(t[1].replace("{core}", research.core_query(ctx.case)), p) for t in templates for p in (1, 2)]
    check("S1 searches overlap (more than one at a time, at most 4)", 2 <= sc.peak <= 4, sc.peak)
    check("S2 recorded in the original order, one row each; a failed search is recorded as an error",
          [(q["query"], q["page"]) for q in qs] == expected and sum(q["status"] == "error" for q in qs) == 2, qs[:3])
    paid = db.q1("SELECT COUNT(*) n FROM usage WHERE case_id=? AND kind='search'", (ctx.case["id"],))["n"]
    check("S3 every successful search is in the ledger once", paid == 8 and len(found) == 8, (paid, len(found)))

    sc.__dict__.update(Counter().__dict__)
    research.gather(ctx, templates[:2], 1)
    check("S4 searches already in the cache are not sent again", sc.calls == [], sc.calls)

    ctx2 = make_ctx({"max_queries": 3})
    ctx2.provider, ctx2.search_unit = Prov(), 16.0
    sc.__dict__.update(Counter().__dict__)
    research.gather(ctx2, [(f"p{i}", f"{{core}} other{i}") for i in range(4)], 1)
    n_q = db.q1("SELECT COUNT(*) n FROM search_queries WHERE case_id=?", (ctx2.case["id"],))["n"]
    check("S5 the query limit is respected: never more searches sent than allowed", len(sc.calls) <= 3 and n_q <= 3,
          (len(sc.calls), n_q))

    ctx3 = make_ctx({"budget_usd": 0.05})  # room for 3 searches at $0.016
    ctx3.provider, ctx3.search_unit = Prov(), 16.0
    sc.__dict__.update(Counter().__dict__)
    research.gather(ctx3, [(f"p{i}", f"{{core}} budget{i}") for i in range(4)], 1)
    spent = db.q1("SELECT COALESCE(SUM(cost_usd),0) c FROM usage WHERE case_id=?", (ctx3.case["id"],))["c"]
    n_paid = db.q1("SELECT COUNT(*) n FROM usage WHERE case_id=? AND kind='search'", (ctx3.case["id"],))["n"]
    check("S6 the case budget is respected, and every search actually sent is in the ledger (none unrecorded)",
          spent <= 0.05 + 1e-9 and n_paid == len(sc.calls), (spent, n_paid, len(sc.calls)))

    ctx4 = make_ctx()
    ctx4.provider, ctx4.search_unit = Prov(), 16.0
    sc.__dict__.update(Counter().__dict__)
    orig_q = research.run_query
    calls = {"n": 0}

    def limited(ctx_, q, purpose, round_no, page=1, tv=None):
        calls["n"] += 1
        if calls["n"] == 2:
            raise research.Budget("time limit (test)")
        return orig_q(ctx_, q, purpose, round_no, page, tv)
    research.run_query = limited
    try:
        research.gather(ctx4, [(f"p{i}", f"{{core}} stop{i}") for i in range(3)], 1)
    finally:
        research.run_query = orig_q
    n_paid4 = db.q1("SELECT COUNT(*) n FROM usage WHERE case_id=? AND kind='search'", (ctx4.case["id"],))["n"]
    unused = db.q1("SELECT COUNT(*) n FROM search_queries WHERE case_id=? AND purpose LIKE 'sent in parallel%'",
                   (ctx4.case["id"],))["n"]
    check("S7 a limit stops the round: searches already sent are still recorded (ledger + search log, marked unused)",
          n_paid4 == len(sc.calls) and unused == len(sc.calls) - 1 and not ctx4._search_prefetch,
          (n_paid4, len(sc.calls), unused))
    check("S8 no network access was attempted", not NET, str(NET))
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("FAILED:", *FAIL, sep="\n  ")
        sys.exit(1)


if __name__ == "__main__":
    main()
