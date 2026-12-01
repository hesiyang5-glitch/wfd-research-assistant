"""Near-duplicate copies of a document count as ONE source when evidence is selected (D-075). Run:
    python -m tests.test_near_duplicate_family

Offline, no network, no model call. Builds a case with an original report, a near-identical copy (e.g. the same FCC
report as PDF and as text), a copy of the copy, a news article that adds its own text, and an independent source.
"""
from __future__ import annotations

import json
import os
import socket
import sys
import tempfile
import time
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="wfdnd_"))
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


TEXTS = [f"The county did not send a wireless emergency alert and evacuation warnings reached residents late, report {i}."
         for i in range(10)]


def main():
    from app import coding, db, server
    db.conn()
    server.bootstrap_schema()
    schema = coding.active_schema()
    cid = db.insert("cases", {"name": "Test fire", "location": "Test County, CA", "date_text": "2025-01-07", "details": "",
                              "known_links": "", "aliases": "", "schema_version_id": schema["id"], "status": "new",
                              "identity_json": "{}", "settings_json": "{}", "created_at": time.time(),
                              "updated_at": time.time()})

    def source(title, near=None, texts=()):
        sid = db.insert("sources", {"case_id": cid, "url": f"https://x.org/{title}", "final_url": f"https://x.org/{title}",
                                    "title": title, "fetch_status": "ok", "relevance_status": "relevant", "excluded": 0,
                                    "origin": "search", "near_duplicate_of": near, "retrieved_at": time.time()})
        for i, t in enumerate(texts):
            db.insert("passages", {"id": f"S{sid}-P{i + 1}", "case_id": cid, "source_id": sid, "seq": i + 1, "page": 1,
                                   "para": i + 1, "text": t})
        return sid

    orig = source("original", texts=TEXTS)
    copy = source("copy-pdf-as-text", near=orig, texts=[t.upper() + "  " for t in TEXTS])  # same words, other spacing/case
    copy2 = source("copy-of-copy", near=copy, texts=TEXTS[:5])
    news = source("news-reprint", near=orig, texts=TEXTS[:2] + [
        "Residents told reporters the county wireless emergency alert arrived after the evacuation warning deadline."])
    other = source("independent", texts=[f"An independent review found the wireless emergency alert was sent late {i}."
                                         for i in range(4)])

    fam = coding.source_families(cid)
    check("1 families: copy, copy-of-copy and the reprint all belong to the original; others to themselves",
          fam[copy] == orig and fam[copy2] == orig and fam[news] == orig and fam[orig] == orig and fam[other] == other, fam)

    case = db.q1("SELECT * FROM cases WHERE id=?", (cid,))
    fields = [f for f in coding.schema_for_case(case)["fields"] if f.get("field_class") in coding.MODEL_CLASSES
              and not f.get("rule_missing")][:8]
    _, pmap, _, per_var = coding.build_batches(cid, fields, {"passages_per_variable": 8, "max_passages_per_call": 40})
    src = {p["id"]: p["source_id"] for p in db.q("SELECT id, source_id FROM passages WHERE case_id=?", (cid,))}
    txt = {p["id"]: coding._norm_text(p["text"]) for p in db.q("SELECT id, text FROM passages WHERE case_id=?", (cid,))}
    fam_counts = [sum(1 for pid in ids if fam[src[pid]] == orig) for ids in per_var.values()]
    check("2 no variable gets more than 3 passages from the original and its copies together",
          any(per_var.values()) and max(fam_counts) <= 3, fam_counts)
    check("3 the same text never appears twice for one variable (a copy's identical passage is skipped)",
          all(len({txt[p] for p in ids}) == len(ids) for ids in per_var.values()), per_var)
    check("4 the places freed go to other sources (the independent source now gets places)",
          any(any(src[p] == other for p in ids) for ids in per_var.values()), per_var)

    # a copy's own new text can still be chosen (within the shared allowance)
    for x in (other, orig, copy, copy2):
        db.update("sources", x, {"excluded": 1})
    _, _, _, per_var2 = coding.build_batches(cid, fields, {"passages_per_variable": 8, "max_passages_per_call": 40})
    uniq = f"S{news}-P3"
    check("5 a copy's own extra passage (text not in the original) is still usable",
          any(uniq in ids for ids in per_var2.values()), per_var2)
    for x in (other, orig, copy, copy2):
        db.update("sources", x, {"excluded": 0})

    # switch off: behaviour before D-075 (per-source cap only)
    coding.NEAR_DUPLICATE_FAMILY = False
    try:
        _, _, _, per_var_off = coding.build_batches(cid, fields, {"passages_per_variable": 8, "max_passages_per_call": 40})
    finally:
        coding.NEAR_DUPLICATE_FAMILY = True
    off_counts = [sum(1 for pid in ids if fam[src[pid]] == orig) for ids in per_var_off.values()]
    check("6 without the rule (as before) copies filled extra places — the problem this fixes",
          max(off_counts) > 3, off_counts)

    spec = db.q1("SELECT batching_json FROM analysis_specs WHERE id=?", (coding.analysis_spec("cb", {}),))
    snap = db.q1("SELECT retrieval_json FROM evidence_snapshots WHERE id=?",
                 (coding.evidence_snapshot(cid, pmap, coding.source_meta(cid), "cb", {}, None),))
    check("7 the analysis version and evidence version record the rule (new results are told apart from old ones)",
          '"near_duplicate_family": true' in spec["batching_json"] and '"near_duplicate_family": true' in snap["retrieval_json"],
          f"{spec} {snap}")

    # no loop on a damaged chain (a -> b -> a)
    a = source("loop-a")
    b = source("loop-b", near=a)
    db.update("sources", a, {"near_duplicate_of": b})
    fam2 = coding.source_families(cid)
    check("8 a damaged copy chain (a→b→a) does not hang and still gives one family", fam2[a] in (a, b) and fam2[b] in (a, b))
    check("9 nothing is deleted or changed in the stored sources",
          db.q1("SELECT COUNT(*) n FROM passages WHERE case_id=?", (cid,))["n"] == 10 + 10 + 5 + 3 + 4
          and db.q1("SELECT excluded FROM sources WHERE id=?", (copy,))["excluded"] == 0)
    check("10 no network access was attempted", not NET, str(NET))
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("FAILED:", *FAIL, sep="\n  ")
        sys.exit(1)


if __name__ == "__main__":
    main()
