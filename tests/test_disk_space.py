"""Disk space (D-077): raw downloads deleted after reading, compact embedding cache, clean-up tool. Run:
    python -m tests.test_disk_space
Offline: downloads and the embeddings endpoint are stand-ins; a network guard blocks everything else."""
from __future__ import annotations

import json
import os
import socket
import sys
import tempfile
import time
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="wfdds_"))
os.environ["WFD_DATA_DIR"] = str(TMP / "data")
for k in ("ANTHROPIC_API_KEY", "TAVILY_API_KEY", "BRAVE_API_KEY", "OPENAI_API_KEY", "WFD_TEST_FIXTURE", "EMBEDDING_MODEL",
          "WFD_KEEP_DOWNLOADS"):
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


HTML = b"<html><head><title>County alert report</title></head><body>" + b"<p>The county sent the evacuation alert late. </p>" * 40 + b"</body></html>"


def main():
    from app import db, ingest, research, server
    from app.llm import embeddings as emb
    db.conn()
    server.bootstrap_schema()
    files = ingest.FILES

    print("[1] Raw downloads")
    p = files / "abc.html"
    p.write_bytes(b"x")
    up = files / "upload_123_mine.pdf"
    up.write_bytes(b"%PDF-1.4")
    outside = TMP / "outside.html"
    outside.write_bytes(b"x")
    check("1 a downloaded file is deleted; uploads and files outside the downloads folder are kept",
          ingest.discard_download(str(p)) and not p.exists() and not ingest.discard_download(str(up)) and up.exists()
          and not ingest.discard_download(str(outside)) and outside.exists())
    p.write_bytes(b"x")
    os.environ["WFD_KEEP_DOWNLOADS"] = "1"
    check("2 WFD_KEEP_DOWNLOADS=1 keeps downloads", not ingest.discard_download(str(p)) and p.exists())
    os.environ.pop("WFD_KEEP_DOWNLOADS")
    p.unlink()

    cid = server.api_new_case(type("H", (), {"user": "t"})(), {"name": "County alert", "location": "Test County",
                                                                 "date_text": "2025", "start": False,
                                                                 "run_mode": "search_only"})["id"]
    job = db.insert("jobs", {"case_id": cid, "kind": "research", "stage": "fetch", "status": "running", "progress": 0,
                             "params_json": "{}", "state_json": "{}", "created_at": time.time(), "updated_at": time.time()})
    ctx = research.Ctx(db.q1("SELECT * FROM jobs WHERE id=?", (job,)))
    written = []

    def fake_fetch(url):
        path = files / f"{ingest.url_key(url)}.html"
        path.write_bytes(HTML)
        written.append(path)
        return {"final_url": url, "content_type": "text/html", "path": str(path), "size": len(HTML)}
    orig = research.fetch_url
    research.fetch_url = fake_fetch
    try:
        n = research._fetch_one(ctx, "https://example.org/report", {"url": "https://example.org/report", "origin": "search"})
        src = db.q1("SELECT * FROM sources WHERE case_id=? ORDER BY id DESC LIMIT 1", (cid,))
        check("3 a fetched page is read and saved (text and passages in the database), then its raw file is deleted",
              n == 1 and src["fetch_status"] == "ok" and (src["n_passages"] or 0) > 0 and not written[-1].exists()
              and not src["file_path"], dict(src))

        def boom(_raw, _url):
            raise ValueError("bad html")
        orig_ex = research.extract_html
        research.extract_html = boom
        try:
            research._fetch_one(ctx, "https://example.org/broken", {"url": "https://example.org/broken", "origin": "search"})
        finally:
            research.extract_html = orig_ex
        check("4 a page that cannot be read is recorded as failed and its raw file is still deleted",
              not written[-1].exists() and db.q1("SELECT fetch_status FROM sources WHERE url=?",
                                                 ("https://example.org/broken",))["fetch_status"] == "failed")
    finally:
        research.fetch_url = orig

    print("[2] Compact embedding cache")
    import random
    rnd = random.Random(7)
    vec = [rnd.uniform(-0.08, 0.08) for _ in range(1536)]  # realistic: real embeddings are long decimals
    packed = emb.pack_vector(vec)
    back = emb.unpack_vector(packed)
    check("5 a packed vector reads back with the same values (float32 precision) and is ~4x smaller than JSON",
          len(back) == 1536 and max(abs(a - b) for a, b in zip(vec, back)) < 1e-8
          and len(json.dumps(packed)) < 0.35 * len(json.dumps(vec)), (len(json.dumps(packed)), len(json.dumps(vec))))
    os.environ["EMBEDDING_MODEL"] = "text-embedding-3-small"
    os.environ["OPENAI_API_KEY"] = "test-not-a-real-key"
    db.cache_put(emb._key("text-embedding-3-small", "old text"), vec)  # stored the old way (JSON list)
    calls = []

    class R:
        status_code = 200
        headers = {}

        def __init__(self, n):
            self.n = n

        def json(self):
            return {"data": [{"index": i, "embedding": vec} for i in range(self.n)], "usage": {"prompt_tokens": 10}}
    orig_post = emb.httpx.post
    emb.httpx.post = lambda url, json=None, headers=None, timeout=None: (calls.append(json), R(len(json["input"])))[1]
    try:
        out = emb.embed_texts(["old text", "new text"], case_id=cid)
        raw_new = db.cache_get(emb._key("text-embedding-3-small", "new text"))
        out2 = emb.embed_texts(["new text"], case_id=cid)
    finally:
        emb.httpx.post = orig_post
        os.environ.pop("EMBEDDING_MODEL")
        os.environ.pop("OPENAI_API_KEY")
    check("6 vectors cached the old way are still read (no new request for them)",
          len(calls) == 1 and calls[0]["input"] == ["new text"] and out[0] == vec)
    check("7 new vectors are cached in the compact format", isinstance(raw_new, str) and raw_new.startswith("f32:"))
    check("8 the same vector is returned whether it came from the request or from the cache (results identical)",
          out[1] == out2[0] and len(calls) == 1)

    print("[3] Clean-up tool")
    from app import disk_cleanup
    d1 = files / "dl1.pdf"
    d1.write_bytes(b"%PDF" + b"0" * 5000)
    before = sorted(x.name for x in files.iterdir())
    disk_cleanup.main([])
    check("9 report only: nothing changed", sorted(x.name for x in files.iterdir()) == before)
    disk_cleanup.main(["--delete-downloads"])
    check("10 without --yes nothing is deleted", d1.exists())
    rc = disk_cleanup.main(["--delete-downloads", "--yes"])
    check("11 a running job blocks changes (pause the queue first)", rc == 2 and d1.exists())
    db.update("jobs", job, {"status": "done"})
    disk_cleanup.main(["--delete-downloads", "--compact-embeddings", "--yes"])
    left = db.q1("SELECT value FROM cache WHERE key=?", (emb._key("text-embedding-3-small", "old text"),))["value"]
    check("12 --delete-downloads removes downloads and keeps uploads", not d1.exists() and up.exists())
    check("13 --compact-embeddings rewrites old vectors in the compact format with the same values",
          json.loads(left).startswith("f32:") and max(abs(a - b) for a, b in zip(emb.unpack_vector(json.loads(left)), vec)) < 1e-8)
    disk_cleanup.main(["--vacuum", "--yes"])
    check("14 --vacuum runs when there is room (database still opens and keeps its data)",
          db.q1("SELECT COUNT(*) n FROM sources WHERE case_id=?", (cid,))["n"] == 2)
    check("15 no network access was attempted", not NET, str(NET))
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("FAILED:", *FAIL, sep="\n  ")
        sys.exit(1)


if __name__ == "__main__":
    main()
