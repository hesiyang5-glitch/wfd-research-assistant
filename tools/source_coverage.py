"""D-090 (item 7): how many of the researchers' own sources the tool found, read, kept and used.

Free and offline: it compares two JSON files and changes nothing.

    python3 -m tools.source_coverage refs.json sources.json [--csv out.csv]

refs.json    {"<case id>": ["<reference>", ...]}  — what the researchers used: a URL, a document title, or a file name
             from their Drive folder (e.g. "KTVB7.pdf", "Kerr County after-action report.pdf").
sources.json {"<case id>": {"found": ["<url>", ...],          # every search-result address (search log)
                            "sources": [{"url", "final_url", "title", "publisher", "fetch_status", "excluded",
                                         "relevance_status", "duplicate_of", "incident_label", "cited"}]}}
             (the API's /sources and /searches answers, per case).

A reference matches a tool source when the addresses agree (same site and path), or, for titles and file names, when
most of the reference's words appear in the source's title / site / publisher (outlet names such as "KTVB" match the
site ktvb.com). Matching is approximate: the report lists every match so a person can check it.
"""
from __future__ import annotations

import csv
import json
import re
import sys
from urllib.parse import urlparse

STOP = {"the", "and", "for", "with", "from", "pdf", "docx", "html", "htm", "news", "report", "final", "copy", "www",
        "com", "org", "gov", "net", "of", "on", "in", "a", "to", "at", "by", "its", "is", "be"}


def _words(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", (s or "").lower()) if len(w) > 2 and w not in STOP}


def _url_key(u: str) -> str:
    p = urlparse((u or "").strip().lower())
    host = p.netloc[4:] if p.netloc.startswith("www.") else p.netloc
    return host + p.path.rstrip("/")


def match(ref: str, src: dict) -> bool:
    ref = (ref or "").strip()
    if not ref:
        return False
    if ref.lower().startswith("http"):
        k = _url_key(ref)
        return bool(k) and k in {_url_key(src.get("url", "")), _url_key(src.get("final_url", ""))}
    stem = re.sub(r"\.(pdf|docx?|html?|txt|png|jpe?g)$", "", ref, flags=re.I)
    rw = _words(stem)
    if not rw:
        return False
    host = urlparse((src.get("final_url") or src.get("url") or "").lower()).netloc
    hay = _words(f"{src.get('title', '')} {src.get('publisher', '')} {host.replace('.', ' ')}")
    squashed = re.sub(r"\d+$", "", re.sub(r"[^a-z0-9]", "", stem.lower()))  # "KTVB7" → "ktvb", "KPCW2" → "kpcw"
    if len(squashed) >= 3 and len(rw) <= 2 and squashed in re.sub(r"[^a-z0-9]", "", host):
        return True  # an outlet name used as the file name ("KTVB7.pdf" → ktvb.com)
    return len(rw & hay) >= max(2, int(0.6 * len(rw) + 0.999))


def coverage(refs: dict, data: dict) -> list[dict]:
    out = []
    for cid, rl in refs.items():
        d = data.get(str(cid)) or data.get(cid) or {}
        srcs = d.get("sources") or []
        found = d.get("found") or []
        for r in rl:
            hits = [s for s in srcs if match(r, s)]
            in_found = any(match(r, {"url": u, "final_url": u, "title": ""}) for u in found) or bool(hits)
            read = [s for s in hits if s.get("fetch_status") == "ok"]
            kept = [s for s in read if not s.get("excluded") and s.get("relevance_status") != "irrelevant"
                    and not s.get("duplicate_of")]
            out.append({"case": cid, "reference": r, "found": in_found, "read": bool(read), "kept": bool(kept),
                        "cited": any(s.get("cited") for s in kept),
                        "matched": "; ".join(f"S{s.get('id')} {s.get('title', '')[:60]}" for s in hits[:3])})
    return out


def summary(rows: list[dict]) -> dict:
    n = len(rows) or 1
    return {k: round(sum(r[k] for r in rows) / n, 3) for k in ("found", "read", "kept", "cited")} | {"references": len(rows)}


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    refs, data = json.load(open(argv[0])), json.load(open(argv[1]))
    rows = coverage(refs, data)
    print(json.dumps(summary(rows), indent=1))
    if "--csv" in argv:
        path = argv[argv.index("--csv") + 1]
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else ["case"])
            w.writeheader()
            w.writerows(rows)
        print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
