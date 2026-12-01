"""Optional neural embeddings for the semantic half of evidence retrieval (D-051 groundwork; OFF unless EMBEDDING_MODEL
is set). One OpenAI-compatible /embeddings endpoint (default https://api.openai.com/v1, key EMBEDDING_API_KEY or
OPENAI_API_KEY). Both coding providers keep sharing ONE retrieval (D-036): embeddings change which passages are
retrieved, never who reads them.

Rules (owner decision 2026-11-29, before switching it on):
- Cost is recorded. Every request writes a `usage` row (kind 'embedding') under the case, at the configured price
  (config/pricing.json). No price configured → nothing is sent.
- Per-case cap. `max_embedding_usd_per_case` (default $0.50, all runs together) is checked BEFORE each request at a
  worst-case estimate; the case's overall budget also sees these rows (they are in `usage`).
- Cached by text, not by id. Passage AND query vectors are cached under (model, SHA-256 of the text): re-runs, other
  jobs and both providers reuse them; a changed text is embedded anew.
- No automatic retry. A failed or timed-out request is not repeated; a possibly billed failure is recorded at the
  estimated cost.
- No silent fallback. A failure raises EmbeddingError; retrieval does NOT quietly switch to LSA, so a case is never
  analysed with a different retrieval method than the one configured without being told.
"""
from __future__ import annotations

import hashlib
import time

import httpx

from .. import db
from ..config import env

BATCH = 64
TIMEOUT = 120.0


class EmbeddingError(RuntimeError):
    pass


import threading

_CTX = threading.local()  # which job and stage the current thread is working on (D-054, shown on the Progress page)


def set_context(job_id: int | None, stage: str | None) -> None:
    _CTX.job_id, _CTX.stage = job_id, stage


def current_context() -> tuple[int | None, str]:
    return getattr(_CTX, "job_id", None), getattr(_CTX, "stage", None) or ""


STAGE_PHASE = {"gaps": "search", "followup": "search", "search": "search", "fetch": "search", "identify": "search",
               "coding": "coding", "review": "coding"}


def model_name() -> str:
    return env("EMBEDDING_MODEL")


def pack_vector(v: list[float]) -> str:
    """D-077: vectors are cached as float32 bytes in base64 ('f32:' + text), ~4x smaller than a JSON list of floats.
    float32 keeps ~7 significant digits — far more than retrieval ranking needs."""
    import array
    import base64
    return "f32:" + base64.b64encode(array.array("f", v).tobytes()).decode("ascii")


def unpack_vector(c) -> list[float] | None:
    """Reads both cache formats: a JSON list (before D-077) or a packed 'f32:' string."""
    import array
    import base64
    if isinstance(c, list):
        return c
    if isinstance(c, str) and c.startswith("f32:"):
        a = array.array("f")
        a.frombytes(base64.b64decode(c[4:]))
        return a.tolist()
    return None


def _key(model: str, text: str) -> str:
    return f"emb2:{model}:{hashlib.sha256(text.encode('utf-8')).hexdigest()}"


def estimate_tokens(texts: list[str]) -> int:
    # ~4 characters per token, rounded up, +25 % margin: a worst-case for the cap check, never the recorded cost
    return int(sum(len(t) // 4 + 1 for t in texts) * 1.25) + 1


def _price(model: str):
    from .clients import price_for
    p = price_for(model)
    return None if not p or p.get("input_per_mtok") is None else float(p["input_per_mtok"])


def _cap() -> float:
    from ..config import DEFAULT_SETTINGS
    s = {**DEFAULT_SETTINGS, **(db.get_setting("defaults", {}) or {})}
    return float(s.get("max_embedding_usd_per_case", 0.50))


def case_embedding_spent(case_id: int | None) -> float:
    if case_id is None:
        return 0.0
    r = db.q1("SELECT COALESCE(SUM(cost_usd),0) c FROM usage WHERE case_id=? AND kind='embedding'", (case_id,))
    return float(r["c"] or 0)


def _record(case_id, model, tokens, cost, estimated, note, request_id=None):
    job_id, stage = current_context()
    phase = STAGE_PHASE.get(stage, stage or "other")
    db.insert("usage", {"case_id": case_id, "job_id": job_id, "kind": "embedding", "provider": "openai_embeddings",
                        "model": model, "input_tokens": tokens, "output_tokens": 0, "units": 1, "cost_usd": cost,
                        "estimated": 1 if estimated else 0, "at": time.time(), "request_id": request_id,
                        "note": f"{note} · phase {phase}" + (f" (stage {stage})" if stage else "")})


def embed_texts(texts: list[str], cache_ids: list[str] | None = None, case_id: int | None = None,
                purpose: str = "passages") -> list[list[float]]:
    """Vectors for `texts`, from the cache where possible. `cache_ids` is accepted for compatibility and ignored
    (the cache is keyed by text). Raises EmbeddingError on any problem; never retries."""
    model = model_name()
    if not model:
        raise EmbeddingError("EMBEDDING_MODEL is not set")
    base = env("EMBEDDING_BASE_URL", env("OPENAI_BASE_URL", "https://api.openai.com/v1")).rstrip("/")
    key = env("EMBEDDING_API_KEY", env("OPENAI_API_KEY"))
    out: list = [None] * len(texts)
    todo = []
    for i, t in enumerate(texts):
        c = unpack_vector(db.cache_get(_key(model, t)))
        if c:
            out[i] = c
        else:
            todo.append(i)
    if not todo:
        return out
    price = _price(model)
    if price is None:
        raise EmbeddingError(f"no price is configured for embedding model {model} (config/pricing.json); nothing sent")
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    cap = _cap()
    for start in range(0, len(todo), BATCH):
        batch = todo[start:start + BATCH]
        btexts = [texts[i] for i in batch]
        est_tok = estimate_tokens(btexts)
        worst = est_tok / 1e6 * price  # not rounded: tiny amounts must still count against the cap
        spent = case_embedding_spent(case_id)
        if spent + worst > cap or (cap <= 0 and worst > 0):
            raise EmbeddingError(f"embedding limit for this case reached: ${spent:.4f} spent + ${worst:.4f} needed > "
                                 f"${cap:.2f} (setting max_embedding_usd_per_case); nothing sent")
        try:
            r = httpx.post(f"{base}/embeddings", json={"model": model, "input": btexts}, headers=headers,
                           timeout=httpx.Timeout(TIMEOUT, connect=15.0))
        except httpx.ConnectError as e:  # never reached the server: not billed
            raise EmbeddingError(f"could not reach the embeddings endpoint ({type(e).__name__}); not retried")
        except httpx.HTTPError as e:  # timeout / dropped connection: may have been billed
            _record(case_id, model, est_tok, worst, True, f"embedding {purpose}: failed request that may have been "
                                                           f"billed (counted at estimate)")
            raise EmbeddingError(f"embeddings request failed ({type(e).__name__}); counted at estimate; not retried")
        if r.status_code != 200:
            if r.status_code >= 500:
                _record(case_id, model, est_tok, worst, True, f"embedding {purpose}: HTTP {r.status_code} "
                                                               f"(counted at estimate)")
            raise EmbeddingError(f"embeddings endpoint returned HTTP {r.status_code}: {r.text[:160]}; not retried")
        try:
            j = r.json()
            data = sorted(j["data"], key=lambda d: d.get("index", 0))
            vecs = [d["embedding"] for d in data]
            if len(vecs) != len(batch) or not all(isinstance(v, list) and v for v in vecs):
                raise ValueError("wrong number of vectors")
        except Exception as e:  # noqa: BLE001 — unreadable reply: billed, but never cached
            _record(case_id, model, est_tok, worst, True, f"embedding {purpose}: unreadable reply (counted at estimate)")
            raise EmbeddingError(f"embeddings reply not usable ({type(e).__name__}); not cached, not retried")
        tok = (j.get("usage") or {}).get("prompt_tokens") or (j.get("usage") or {}).get("total_tokens")
        _record(case_id, model, tok or est_tok, (tok or est_tok) / 1e6 * price, tok is None,
                f"embedding {purpose} ({len(batch)} texts)", r.headers.get("x-request-id"))
        for i, v in zip(batch, vecs):
            packed = pack_vector(v)
            out[i] = unpack_vector(packed)  # same float32 values whether the vector came from the cache or not
            db.cache_put(_key(model, texts[i]), packed)
    return out
