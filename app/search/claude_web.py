"""Claude web search and web fetch (D-080, owner decision 2026-12-04).

Search: one Messages API request per planned query, with Anthropic's server-side `web_search` tool limited to ONE
search. Claude may make the query more specific to the incident (name, place, year) but returns no answer; we keep only
the result list (URL, title, page age). The app still downloads and stores every page itself, so passages, quote
checking and the shared evidence snapshot (D-036) are unchanged: both models still code the same stored sources.

Fetch: when our own download of a page fails, one request with the server-side `web_fetch` tool (one fetch) asks
Anthropic to read the page. The full text (or the PDF) comes back in the reply and is stored as an ordinary source.

Cost rules (CLAUDE.md): the caller checks the per-case budget with the worst-case reserve before each request; a request
that may already have been billed is never retried and is recorded at its worst-case cost; failed or cut-off replies are
never cached."""
from __future__ import annotations

import base64
import time

import httpx

from ..llm.clients import NOT_SENT, RETRY_STATUS_ANTHROPIC, cost_usd

API_URL = "https://api.anthropic.com/v1/messages"
DEFAULT_MODEL = "claude-haiku-5-5"
SEARCH_TOOL = "web_search_20250305"
FETCH_TOOL = "web_fetch_20250910"
SEARCH_FEE_USD = 0.01          # $10 per 1,000 searches (Anthropic pricing page, checked 2026-12-04)
FETCH_MAX_CONTENT_TOKENS = 30000  # keeps a text page well under Haiku 5.5's 100K-token price step (PDFs are not capped)
TIMEOUT = httpx.Timeout(120.0, connect=15.0)

SEARCH_SYSTEM = ("You run web searches for researchers who document public warning failures. Call the web_search tool "
                 "exactly once. Use the query you are given; you may make it more specific to the incident under study "
                 "(its name, place and year), but keep its purpose and its language. Do not answer, summarise or "
                 "comment. After the search, reply with the single word: done")
FETCH_SYSTEM = ("Fetch the URL the user gives with the web_fetch tool, exactly once. Do not summarise, quote or comment "
                "on it. After fetching, reply with the single word: done")


class ClaudeWebError(Exception):
    """possibly_billed=True: the request may have reached Anthropic and been charged; never retried."""

    def __init__(self, msg: str, possibly_billed: bool = False, cost_usd: float | None = None,
                 usage: dict | None = None):
        super().__init__(msg)
        self.possibly_billed = possibly_billed
        self.cost_usd = cost_usd
        self.usage = usage or {}


def _post(key: str, body: dict, post=None) -> dict:
    """Send once. Retries only when the request certainly did not reach Anthropic (connection failure) or was refused
    before processing (429/529). Anything after sending raises possibly_billed and is not retried."""
    post = post or httpx.post
    last = ""
    for attempt in range(3):
        try:
            r = post(API_URL, json=body, timeout=TIMEOUT,
                     headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
        except NOT_SENT as e:
            last = f"could not connect: {type(e).__name__}"
            time.sleep(2 ** attempt)
            continue
        except httpx.HTTPError as e:
            raise ClaudeWebError(f"network error after the request was sent ({type(e).__name__}); not retried because "
                                 f"it may already have been billed", possibly_billed=True) from e
        if r.status_code in RETRY_STATUS_ANTHROPIC:
            last = f"HTTP {r.status_code}"
            time.sleep(3 * (attempt + 1))
            continue
        if r.status_code >= 500:
            raise ClaudeWebError(f"HTTP {r.status_code} from Anthropic; not retried because it may already have been "
                                 f"billed", possibly_billed=True)
        if r.status_code != 200:
            raise ClaudeWebError(f"HTTP {r.status_code}: {r.text[:300]}")
        return r.json()
    raise ClaudeWebError(last or "failed after retries")


def _usage(j: dict, model: str) -> dict:
    u = j.get("usage") or {}
    stu = u.get("server_tool_use") or {}
    in_tok = int(u.get("input_tokens") or 0) + int(u.get("cache_read_input_tokens") or 0) + \
        int(u.get("cache_creation_input_tokens") or 0)
    out_tok = int(u.get("output_tokens") or 0)
    searches = int(stu.get("web_search_requests") or 0)
    fetches = int(stu.get("web_fetch_requests") or 0)
    tok_cost = cost_usd(model, in_tok, out_tok)
    cost = None if tok_cost is None else round(tok_cost + searches * SEARCH_FEE_USD, 5)
    return {"model": model, "input_tokens": in_tok, "output_tokens": out_tok, "searches": searches,
            "fetches": fetches, "cost_usd": cost, "stop_reason": j.get("stop_reason"), "response_id": j.get("id")}


def claude_search(key: str, query: str, context: str = "", model: str = DEFAULT_MODEL, post=None) -> tuple[list, dict]:
    """One web search. Returns (results, usage). results: [{url, title, snippet, published, rank}]; usage includes the
    query Claude actually sent (`used_query`) and the real cost (search fee + tokens)."""
    body = {"model": model, "max_tokens": 400, "system": SEARCH_SYSTEM,
            "tools": [{"type": SEARCH_TOOL, "name": "web_search", "max_uses": 1}],
            "messages": [{"role": "user", "content": (context.strip() + "\n\n" if context.strip() else "")
                          + f"Query: {query}"}]}
    j = _post(key, body, post)
    usage = _usage(j, model)
    used, results, err = None, [], None
    for b in j.get("content") or []:
        if b.get("type") == "server_tool_use" and b.get("name") == "web_search" and used is None:
            used = (b.get("input") or {}).get("query")
        if b.get("type") == "web_search_tool_result":
            c = b.get("content")
            if isinstance(c, dict) and c.get("type") == "web_search_tool_result_error":
                err = c.get("error_code") or "error"
                continue
            for it in c or []:
                if isinstance(it, dict) and it.get("type") == "web_search_result" and it.get("url"):
                    results.append({"url": it["url"], "title": it.get("title") or "", "snippet": "",
                                    "published": it.get("page_age") or "", "rank": len(results) + 1})
    usage["used_query"] = used or query
    if err and not results:
        raise ClaudeWebError(f"Claude web search error: {err}", cost_usd=usage["cost_usd"], usage=usage)
    if used is None and not results:
        raise ClaudeWebError("Claude did not run the search", cost_usd=usage["cost_usd"], usage=usage)
    return results, usage


def claude_fetch(key: str, url: str, model: str = DEFAULT_MODEL, max_content_tokens: int = FETCH_MAX_CONTENT_TOKENS,
                 post=None) -> tuple[dict, dict]:
    """One web fetch. Returns (doc, usage). doc: {kind: 'text'|'pdf', text | pdf_bytes, title, url, retrieved_at}.
    Raises ClaudeWebError (with the cost already incurred) when Anthropic could not read the page."""
    body = {"model": model, "max_tokens": 200, "system": FETCH_SYSTEM,
            "tools": [{"type": FETCH_TOOL, "name": "web_fetch", "max_uses": 1, "max_content_tokens": int(max_content_tokens)}],
            "messages": [{"role": "user", "content": f"URL: {url}"}]}
    j = _post(key, body, post)
    usage = _usage(j, model)
    for b in j.get("content") or []:
        if b.get("type") != "web_fetch_tool_result":
            continue
        c = b.get("content") or {}
        if c.get("type") == "web_fetch_tool_result_error":
            raise ClaudeWebError(f"Claude web fetch error: {c.get('error_code') or 'error'}", cost_usd=usage["cost_usd"],
                                 usage=usage)
        doc = c.get("content") or {}
        src = doc.get("source") or {}
        base = {"url": c.get("url") or url, "title": doc.get("title") or "", "retrieved_at": c.get("retrieved_at") or ""}
        if src.get("type") == "base64" and src.get("media_type") == "application/pdf":
            try:
                return {**base, "kind": "pdf", "pdf_bytes": base64.b64decode(src.get("data") or "")}, usage
            except Exception as e:
                raise ClaudeWebError(f"Claude web fetch returned an unreadable PDF ({type(e).__name__})",
                                     cost_usd=usage["cost_usd"], usage=usage) from e
        if src.get("type") == "text" and (src.get("data") or "").strip():
            return {**base, "kind": "text", "text": src["data"]}, usage
        raise ClaudeWebError(f"Claude web fetch returned no readable content ({src.get('type') or 'empty'})",
                             cost_usd=usage["cost_usd"], usage=usage)
    raise ClaudeWebError("Claude did not run the fetch", cost_usd=usage["cost_usd"], usage=usage)
