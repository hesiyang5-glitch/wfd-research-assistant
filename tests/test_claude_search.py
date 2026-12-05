"""Claude web search and web fetch replace Tavily (DECISIONS D-080). Run:  python -m tests.test_claude_search

Offline, no network: Anthropic's replies are fakes in the documented shapes (web_search_tool_result,
web_fetch_tool_result, usage.server_tool_use). Checks:
  [1] provider choice: automatic = Claude web search when ANTHROPIC_API_KEY is set; Tavily only when chosen explicitly;
      WFD_CLAUDE_WEB=0 switches Claude web search off
  [2] request: one web_search (max_uses 1) by claude-haiku-5-5, incident context included; reply parsed into results
  [3] cost: $0.01 per search + tokens recorded exactly; Haiku 5.5 price step above 100K input tokens
  [4] caching: only complete successful replies; a repeated query costs nothing; failures are never cached
  [5] failures: tool error -> tokens still recorded, no results; HTTP 5xx -> worst case recorded, NOT retried;
      429 -> retried (refused before processing)
  [6] budget: a query is not sent when the worst-case reserve would pass the case budget
  [7] fetch fallback: our download fails -> Claude web fetch reads text or PDF; stored as an ordinary source with
      passages; marked "read via Claude web fetch"; cost recorded as kind 'fetch'
  [8] fetch fallback limits: per-case count, budget reserve, setting off, TEST-FIXTURE runs -> not tried
  [9] usage API and estimate report the new costs
"""
from __future__ import annotations

import base64
import json
import os
import sys
import tempfile
import time
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="wfdcs_"))
os.environ["WFD_DATA_DIR"] = str(TMP / "data")
for k in ("ANTHROPIC_API_KEY", "TAVILY_API_KEY", "BRAVE_API_KEY", "SEARXNG_URL", "OPENAI_API_KEY", "WFD_PASSWORD",
          "WFD_TEST_FIXTURE", "WFD_CLAUDE_WEB", "WFD_CLAUDE_SEARCH_MODEL", "EMBEDDING_MODEL"):
    os.environ.pop(k, None)
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("  PASS " if cond else "  FAIL ") + name + (f"  — {detail}" if detail and not cond else ""))


class Resp:
    def __init__(self, status, body):
        self.status_code = status
        self._b = body
        self.text = json.dumps(body)

    def json(self):
        return self._b


SENT = []
QUEUE = []


def fake_post(url, json=None, timeout=None, headers=None):
    SENT.append(json)
    item = QUEUE.pop(0)
    if isinstance(item, Exception):
        raise item
    return item


def search_reply(results, query="refined query", in_tok=3000, out_tok=50, error=None):
    content = [{"type": "server_tool_use", "id": "srvtoolu_1", "name": "web_search", "input": {"query": query}}]
    if error:
        content.append({"type": "web_search_tool_result", "tool_use_id": "srvtoolu_1",
                        "content": {"type": "web_search_tool_result_error", "error_code": error}})
    else:
        content.append({"type": "web_search_tool_result", "tool_use_id": "srvtoolu_1",
                        "content": [{"type": "web_search_result", "url": u, "title": t, "encrypted_content": "x",
                                     "page_age": "June 29, 2022"} for u, t in results]})
    content.append({"type": "text", "text": "done"})
    return Resp(200, {"id": "msg_1", "content": content, "stop_reason": "end_turn",
                      "usage": {"input_tokens": in_tok, "output_tokens": out_tok,
                                "server_tool_use": {"web_search_requests": 0 if error else 1}}})


def fetch_reply(doc=None, error=None, in_tok=8000, out_tok=5, url="https://example.org/a"):
    if error:
        c = {"type": "web_fetch_tool_result_error", "error_code": error}
    else:
        c = {"type": "web_fetch_result", "url": url, "content": doc, "retrieved_at": "2026-12-04T10:00:00Z"}
    return Resp(200, {"id": "msg_f", "content": [
        {"type": "server_tool_use", "id": "srvtoolu_f", "name": "web_fetch", "input": {"url": url}},
        {"type": "web_fetch_tool_result", "tool_use_id": "srvtoolu_f", "content": c},
        {"type": "text", "text": "done"}], "stop_reason": "end_turn",
        "usage": {"input_tokens": in_tok, "output_tokens": out_tok, "server_tool_use": {"web_fetch_requests": 1}}})


def main():
    import httpx
    from app import db, research, server, jobs
    from app.config import DEFAULT_SETTINGS
    from app.llm.clients import cost_usd
    from app.search import claude_web, providers
    claude_web.time.sleep = lambda s: None
    real_post = httpx.post
    httpx.post = fake_post  # claude_web uses httpx.post at call time
    try:
        db.conn()
        server.bootstrap_schema()

        # [1] provider choice
        os.environ["TAVILY_API_KEY"] = "test-not-a-real-key"
        check("1a no Anthropic key: automatic choice is none (Tavily is not chosen automatically)",
              providers.get_provider("auto") is None)
        os.environ["ANTHROPIC_API_KEY"] = "test-not-a-real-key"
        p = providers.get_provider("auto")
        check("1b automatic choice = Claude web search", p is not None and p.name == "claude" and p.model == "claude-haiku-5-5")
        check("1c Tavily still available when chosen explicitly", providers.get_provider("tavily").name == "tavily")
        os.environ["WFD_CLAUDE_WEB"] = "0"
        check("1d WFD_CLAUDE_WEB=0 switches Claude web search off", providers.get_provider("auto") is None)
        os.environ.pop("WFD_CLAUDE_WEB")
        os.environ.pop("TAVILY_API_KEY")

        # case + job
        s = {**DEFAULT_SETTINGS, "budget_usd": 1.00}
        cid = db.insert("cases", {"name": "Tennessee Blue Alert", "location": "Tennessee", "date_text": "6/28/2022",
                                  "details": "duplicate notifications", "known_links": "", "aliases": "",
                                  "schema_version_id": 1, "status": "new", "identity_json": "{}",
                                  "settings_json": json.dumps(s), "created_at": time.time(), "updated_at": time.time()})

        def new_ctx(settings=None):
            if settings is not None:
                db.update("cases", cid, {"settings_json": json.dumps(settings)})
            jid = jobs.enqueue(cid, "research", {"identity_confirmed": True})
            return research.Ctx(db.q1("SELECT * FROM jobs WHERE id=?", (jid,)))

        ctx = new_ctx()
        check("1e research context uses Claude search", ctx.provider.name == "claude")

        # [2] + [3] request and cost
        SENT.clear()
        QUEUE.append(search_reply([("https://knoxnews.com/a", "TBI apologizes for duplicate Blue Alert"),
                                   ("https://wvlt.tv/b", "TBI addresses frustrations")], query="Tennessee Blue Alert duplicate 2022"))
        out = research.run_query(ctx, "Blue Alert duplicate notifications", "test", 0)
        body = SENT[0]
        tool = body["tools"][0]
        check("2a one web_search, max_uses 1", tool["type"] == "web_search_20250305" and tool["max_uses"] == 1
              and tool["name"] == "web_search")
        check("2b model is claude-haiku-5-5", body["model"] == "claude-haiku-5-5")
        check("2c incident context and the planned query are in the request",
              "Tennessee Blue Alert" in body["messages"][0]["content"] and "Query: Blue Alert duplicate notifications"
              in body["messages"][0]["content"])
        check("2d results parsed (url, title, page age)", [r["url"] for r in out] == ["https://knoxnews.com/a", "https://wvlt.tv/b"]
              and out[0]["published"] == "June 29, 2022")
        u = db.q("SELECT * FROM usage WHERE case_id=? AND kind='search'", (cid,))
        exp = round(0.01 + cost_usd("claude-haiku-5-5", 3000, 50), 5)
        check("3a real cost recorded: $0.01 search fee + tokens", len(u) == 1 and abs(u[0]["cost_usd"] - exp) < 1e-9
              and u[0]["provider"] == "claude" and u[0]["model"] == "claude-haiku-5-5" and u[0]["estimated"] == 0,
              str(u))
        check("3b the refined query is recorded", "Tennessee Blue Alert duplicate 2022" in (u[0]["note"] or ""))
        check("3c Haiku 5.5 price step: over 100K input tokens costs 5x",
              abs(cost_usd("claude-haiku-5-5", 150000, 100) - (150000 * 0.5 + 100 * 2.5) / 1e6) < 1e-9
              and abs(cost_usd("claude-haiku-5-5", 90000, 100) - (90000 * 0.1 + 100 * 0.5) / 1e6) < 1e-9)

        # [4] caching
        n = len(SENT)
        out2 = research.run_query(ctx, "Blue Alert duplicate notifications", "test", 0)
        check("4a repeated query answered from cache: no request, no charge",
              len(SENT) == n and len(out2) == 2 and
              db.q1("SELECT COUNT(*) n FROM usage WHERE case_id=? AND kind='search'", (cid,))["n"] == 1)

        # [5] failures
        QUEUE.append(search_reply([], error="unavailable", in_tok=900, out_tok=20))
        out3 = research.run_query(ctx, "query that errors", "test", 0)
        rows = db.q("SELECT * FROM usage WHERE case_id=? AND kind='search' ORDER BY id", (cid,))
        check("5a tool error: no results; tokens still recorded; not cached",
              out3 == [] and len(rows) == 2 and abs(rows[-1]["cost_usd"] - cost_usd("claude-haiku-5-5", 900, 20)) < 1e-9
              and "FAILED" in rows[-1]["note"] and db.cache_get("search:claude:query that errors:1:10") is None)
        SENT.clear()
        QUEUE.append(Resp(500, {"error": "server"}))
        out4 = research.run_query(ctx, "query that hits a 500", "test", 0)
        rows = db.q("SELECT * FROM usage WHERE case_id=? AND kind='search' ORDER BY id", (cid,))
        check("5b HTTP 500: sent once (not retried), worst case $0.03 recorded as estimated",
              out4 == [] and len(SENT) == 1 and abs(rows[-1]["cost_usd"] - 0.03) < 1e-9 and rows[-1]["estimated"] == 1)
        SENT.clear()
        QUEUE.extend([Resp(429, {"error": "rate"}), search_reply([("https://x.org/c", "Blue Alert Tennessee")])])
        out5 = research.run_query(ctx, "query rate limited once", "test", 0)
        check("5c HTTP 429 retried (refused before processing), one charge", len(SENT) == 2 and len(out5) == 1)
        SENT.clear()
        QUEUE.append(httpx.ReadTimeout("slow"))
        out6 = research.run_query(ctx, "query that times out", "test", 0)
        rows = db.q("SELECT * FROM usage WHERE case_id=? AND kind='search' ORDER BY id", (cid,))
        check("5d timeout after sending: not retried, worst case recorded", out6 == [] and len(SENT) == 1
              and abs(rows[-1]["cost_usd"] - 0.03) < 1e-9)

        # [6] budget
        spent = research.Ctx.spent(ctx)
        ctx2 = new_ctx({**s, "budget_usd": round(spent + 0.02, 4)})
        SENT.clear()
        blocked = False
        try:
            research.run_query(ctx2, "one more query", "test", 0)
        except research.Budget:
            blocked = True
        check("6a query not sent when the $0.03 reserve would pass the budget", blocked and len(SENT) == 0)

        # [7] fetch fallback
        ctx3 = new_ctx({**s, "budget_usd": 5.00})

        def fail_fetch(url):
            raise research.FetchError("access restricted (HTTP 403)")
        research.fetch_url = fail_fetch
        text = ("TBI apologizes for duplicate Blue Alert notifications sent across Tennessee on June 28, 2022.\n\n"
                "The Tennessee Bureau of Investigation said a technical issue caused phones to receive the Blue Alert "
                "several times overnight.\n\nResidents complained to the agency about repeated alerts.")
        SENT.clear()
        QUEUE.append(fetch_reply({"type": "document", "source": {"type": "text", "media_type": "text/plain", "data": text},
                                  "title": "TBI apologizes for duplicate Blue Alert"}, url="https://wbir.com/a"))
        n_ok = research.fetch_one(ctx3, "https://wbir.com/a", {"title": "Blue Alert problems", "origin": "search",
                                                                "found_via": "search: media coverage"})
        src = db.q1("SELECT * FROM sources WHERE case_id=? AND url='https://wbir.com/a'", (cid,))
        fb = SENT[0]["tools"][0] if SENT else {}
        check("7a Claude web fetch request: one fetch, URL in the user message, text capped at 30,000 tokens",
              fb.get("type") == "web_fetch_20250910" and fb.get("max_uses") == 1 and fb.get("max_content_tokens") == 30000
              and "https://wbir.com/a" in SENT[0]["messages"][0]["content"])
        check("7b page read via Claude is stored as an ordinary source with passages",
              n_ok == 1 and src and src["fetch_status"] == "ok" and (src["n_passages"] or 0) >= 1
              and db.q1("SELECT COUNT(*) n FROM passages WHERE source_id=?", (src["id"],))["n"] >= 1)
        check("7c marked as read via Claude web fetch", src and "via Claude web fetch" in (src["content_type"] or "")
              and "read via Claude web fetch" in (src["found_via"] or ""))
        fu = db.q("SELECT * FROM usage WHERE case_id=? AND kind='fetch'", (cid,))
        check("7d fetch cost recorded (tokens only, no fee), kind 'fetch'",
              len(fu) == 1 and abs(fu[0]["cost_usd"] - cost_usd("claude-haiku-5-5", 8000, 5)) < 1e-9
              and fu[0]["provider"] == "claude_web_fetch")
        pdf_dir = os.environ.get("WFD_TEST_PDFS")
        pdfs = sorted(Path(pdf_dir).glob("*.pdf")) if pdf_dir else []
        if pdfs:
            data = base64.b64encode(pdfs[0].read_bytes()).decode()
            QUEUE.append(fetch_reply({"type": "document", "source": {"type": "base64", "media_type": "application/pdf",
                                                                     "data": data}}, url="https://sage.example/p.pdf"))
            n_pdf = research.fetch_one(ctx3, "https://sage.example/p.pdf", {"title": "", "origin": "search"})
            ps = db.q1("SELECT * FROM sources WHERE case_id=? AND url='https://sage.example/p.pdf'", (cid,))
            leftovers = list((TMP / "data" / "files").glob("*-claude.pdf")) if (TMP / "data" / "files").exists() else []
            check("7e PDF from Claude web fetch is extracted into passages; the PDF file is not kept",
                  n_pdf == 1 and ps and ps["fetch_status"] == "ok" and (ps["n_passages"] or 0) >= 1 and not leftovers)
        else:
            print("  SKIP 7e (set WFD_TEST_PDFS to run the PDF check)")
        QUEUE.append(fetch_reply(error="url_not_accessible", in_tok=400, out_tok=5, url="https://blocked.example/x"))
        n_bad = research.fetch_one(ctx3, "https://blocked.example/x", {"title": "", "origin": "search"})
        bad = db.q1("SELECT * FROM sources WHERE case_id=? AND url='https://blocked.example/x'", (cid,))
        fu = db.q("SELECT * FROM usage WHERE case_id=? AND kind='fetch' ORDER BY id", (cid,))
        check("7f Claude fetch also fails: source failed with both reasons; its token cost recorded",
              n_bad == 0 and bad["fetch_status"] == "failed" and "403" in bad["fetch_error"]
              and "url_not_accessible" in bad["fetch_error"] and "FAILED" in fu[-1]["note"]
              and abs(fu[-1]["cost_usd"] - cost_usd("claude-haiku-5-5", 400, 5)) < 1e-9)
        SENT.clear()
        QUEUE.append(Resp(502, {"error": "bad gateway"}))
        research.fetch_one(ctx3, "https://flaky.example/y", {"title": "", "origin": "search"})
        fu = db.q("SELECT * FROM usage WHERE case_id=? AND kind='fetch' ORDER BY id", (cid,))
        check("7g fetch HTTP 502: not retried; worst case $0.15 recorded", len(SENT) == 1
              and abs(fu[-1]["cost_usd"] - 0.15) < 1e-9 and fu[-1]["estimated"] == 1)

        # [8] limits on the fallback
        used = db.q1("SELECT COUNT(*) n FROM usage WHERE case_id=? AND kind='fetch'", (cid,))["n"]
        ctx4 = new_ctx({**s, "budget_usd": 5.00, "max_claude_fetches_per_case": used})
        SENT.clear()
        research.fetch_one(ctx4, "https://capped.example/z", {"title": "", "origin": "search"})
        check("8a per-case fetch count reached: Claude fetch not tried", len(SENT) == 0 and
              db.q1("SELECT fetch_status FROM sources WHERE case_id=? AND url='https://capped.example/z'", (cid,))["fetch_status"] == "failed")
        spent = research.Ctx.spent(ctx4)
        ctx5 = new_ctx({**s, "budget_usd": round(spent + 0.10, 4)})
        research.fetch_one(ctx5, "https://budget.example/z", {"title": "", "origin": "search"})
        check("8b budget cannot cover the $0.15 reserve: not tried", len(SENT) == 0)
        ctx6 = new_ctx({**s, "budget_usd": 5.00, "claude_fetch_fallback": False})
        research.fetch_one(ctx6, "https://off.example/z", {"title": "", "origin": "search"})
        check("8c setting off: not tried", len(SENT) == 0)
        fx = TMP / "fx.json"
        fx.write_text(json.dumps({"results": []}))
        os.environ["WFD_TEST_FIXTURE"] = str(fx)
        ctx7 = new_ctx({**s, "budget_usd": 5.00})
        research.fetch_one(ctx7, "https://fixture.example/z", {"title": "", "origin": "search"})
        os.environ.pop("WFD_TEST_FIXTURE")
        check("8d TEST-FIXTURE run: never calls a paid service", len(SENT) == 0 and ctx7.provider.is_test)

        # [3d] an older edited pricing file (without the new prices) does not hide the shipped ones
        from app.config import DATA_DIR, load_pricing
        (DATA_DIR / "pricing.json").write_text(json.dumps({"models": {"claude-sonnet-5-5": {"provider": "anthropic",
            "input_per_mtok": 9.0, "output_per_mtok": 9.0}}, "search": {"tavily": {"usd_per_1000_queries": 16.0}}}))
        pr = load_pricing()
        check("3d edited prices win entry by entry; shipped Haiku 5.5 and Claude search prices stay",
              pr["models"]["claude-sonnet-5-5"]["input_per_mtok"] == 9.0 and "claude-haiku-5-5" in pr["models"]
              and pr["search"]["claude"]["usd_per_1000_queries"] == 30.0)
        (DATA_DIR / "pricing.json").unlink()

        # [9] reporting
        tot = None
        for fn in (server.api_usage,):
            tot = fn(None, cid=str(cid))["totals"]
        fsum = sum(r["cost_usd"] or 0 for r in db.q("SELECT cost_usd FROM usage WHERE case_id=? AND kind='fetch'", (cid,)))
        check("9a usage totals report Claude web fetch separately and include it in the combined total",
              abs(tot["web_fetch_usd"] - fsum) < 1e-9 and tot["web_fetches"] == len(db.q("SELECT id FROM usage WHERE case_id=? AND kind='fetch'", (cid,)))
              and abs(tot["combined_usd"] - research.Ctx.spent(ctx7)) < 1e-6)
        from app.coding import preliminary_estimate
        est = preliminary_estimate({**DEFAULT_SETTINGS}, "dual_independent")
        check("9b estimate: search worst case = max_queries x $0.03 with Claude search",
              est["search_provider"] == "claude" and abs(est["search_cost_max"] - DEFAULT_SETTINGS["max_queries"] * 0.03) < 1e-9,
              f"{est.get('search_provider')} {est.get('search_cost_max')}")
    finally:
        httpx.post = real_post
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
