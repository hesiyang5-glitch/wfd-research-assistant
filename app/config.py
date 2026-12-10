"""Configuration. Secrets come only from environment variables / the server-side .env file; they are never sent to the browser."""
from __future__ import annotations

import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("WFD_DATA_DIR", ROOT / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
(DATA_DIR / "files").mkdir(exist_ok=True)
(DATA_DIR / "schemas").mkdir(exist_ok=True)
DB_PATH = DATA_DIR / "wfd.sqlite3"
CONFIG_DIR = ROOT / "config"
REFERENCE_DIR = ROOT / "reference"


def load_dotenv(path: Path = ROOT / ".env") -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        os.environ.setdefault(k, v)


load_dotenv()


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def secret_status() -> dict:
    """What is configured — booleans only, never the values."""
    return {
        "BRAVE_API_KEY": bool(env("BRAVE_API_KEY")),
        "TAVILY_API_KEY": bool(env("TAVILY_API_KEY")),
        "SEARXNG_URL": bool(env("SEARXNG_URL")),
        "ANTHROPIC_API_KEY": bool(env("ANTHROPIC_API_KEY")),
        "OPENAI_API_KEY": bool(env("OPENAI_API_KEY")),
        "OPENAI_BASE_URL": bool(env("OPENAI_BASE_URL")),
        "EMBEDDINGS": bool(env("EMBEDDING_MODEL")),
    }


def load_pricing() -> dict:
    """Edited prices live in the data folder (persistent across updates); config/pricing.json is the shipped default.
    D-080: the two are merged entry by entry (an edited entry wins), so a price shipped later (e.g. claude-haiku-5-5,
    Claude web search) is not hidden by an older edited file."""
    out = {"models": {}, "search": {}}
    for p in (CONFIG_DIR / "pricing.json", DATA_DIR / "pricing.json"):
        if p.exists():
            d = json.loads(p.read_text(encoding="utf-8"))
            for k, v in d.items():
                if isinstance(v, dict) and isinstance(out.get(k), dict):
                    out[k] = {**out[k], **v}
                else:
                    out[k] = v
    return out


DEFAULT_SETTINGS = {
    "whole_incident_channel": True,  # D-095: second channel for SUMMARY (reads every confirmed source)
    "search_provider": "auto",          # auto (= claude, D-080) | claude | brave | tavily | searxng | none
    "model_provider": "auto",           # auto | anthropic | openai | none
    "model_name": "claude-sonnet-5-5",
    "max_search_rounds": 3,             # follow-up rounds after the initial sweep
    "max_queries": 40,
    "results_per_query": 10,
    "pages_per_query": 2,               # go beyond the first results page
    "max_fetch": 60,
    "time_limit_minutes": 20,
    "budget_usd": 5.00,                 # cap on paid model + search spend per CASE, summed across all runs (D-034; was 3.00)
    "follow_links": True,
    "passages_per_variable": 8,
    "max_passages_per_call": 40,        # batching size, NOT a cap: more evidence = more calls
    "language": "zh",
    "require_approval_over_budget": True,
    # --- model providers (OpenAI support, 2026-10-01). The OpenAI model comes from the OPENAI_MODEL environment variable.
    "coding_mode": "single",            # single (original: one provider via model_provider) | anthropic_only | openai_only |
                                        # dual_independent | anthropic_primary_openai_review | openai_primary_anthropic_review
    "claude_structured_output": True,           # D-048: Claude replies constrained by one fixed reply schema (off = JSON-in-text)
    "incident_check": True,                     # D-078: before analysis, a small model labels each source; "different incident" excluded
    "incident_check_model": "claude-haiku-5-5", # D-078/D-081: model used for the incident check (price in config/pricing.json)
    "incident_check_in_search_only": False,
    "incident_check_before_gaps": True,         # D-100: label sources before each evidence-gap check, not only before coding
    "passage_jurisdiction_check": "block",      # D-100: block | flag | off — passages about another jurisdiction / event     # D-081: also run the incident check in Search only (paid; owner to decide)
    "max_embedding_usd_per_case": 0.50,         # D-051: cap on embedding spend per case (all runs); used only if EMBEDDING_MODEL is set
    "openai_reasoning_effort": "medium",        # low | medium | high | xhigh | max (gpt-6.1-sol default: medium)
    "openai_reasoning_reserve_tokens": 16000,   # added to the visible-output allowance (reasoning counts as output)
    "openai_max_output_tokens": 32000,          # hard cap on max_output_tokens per OpenAI request
    "openai_timeout_seconds": 600,              # per-request read timeout; a timeout is never retried
    "openai_budget_usd": 3.00,                  # cap on OpenAI model spend per CASE (inside the overall budget_usd)
    "max_openai_attempts_per_case": 50,         # every request sent to OpenAI, incl. retries and re-runs
    "max_model_attempts_per_case": 100,         # every request sent to any model provider
    "pause_before_coding": False,
    # D-080: when our own download of a page fails, ask Claude's web fetch to read it (Haiku 5.5, worst-case cost reserved
    # first, never retried). Counted per case across all runs.
    "claude_fetch_fallback": True,
    "missing_type_search": True,  # D-090: one targeted search per missing kind of source
    "max_claude_fetches_per_case": 15,
    # D-045: "search_only" stops after source discovery and retrieval (no gap check, no follow-up, no coding);
    # "search_analyze" is the full pipeline. Cases created by older clients (no run_mode) keep the full pipeline.
    "run_mode": "search_analyze",               # first research run: pause after research, before any paid model request
}

# Limits that an approval may raise — always to an explicit number, never to "unlimited".
RAISABLE_LIMITS = ("budget_usd", "openai_budget_usd", "max_openai_attempts_per_case", "max_model_attempts_per_case", "max_fetch")
# max_fetch counts every page read for the case (all runs); ceiling protects the 512 MB server (K-17), D-044
MAX_FETCH_CEILING = 300
