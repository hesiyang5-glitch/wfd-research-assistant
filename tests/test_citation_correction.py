"""D-052: wrong passage ids re-attached when the exact quote is found in exactly one passage of the batch; rejected and
corrected citations (with quotes) in the Excel export. Run:  python -m tests.test_citation_correction   (offline)"""
from __future__ import annotations

import io
import os
import socket
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="wfdcc_"))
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


def main():
    import openpyxl
    from app import coding, db, export, server
    from app import evidence_status as es_mod
    from app.validator import validate

    db.conn()
    server.bootstrap_schema()
    F = {f["name"]: f for f in coding.active_schema()["fields"]}
    Q = "We used the media coverage and emergency notifications records"
    P = {"S762-P22": {"text": f"Methods. {Q} to reconstruct the timeline of alerts.", "source_id": 762, "page": 21, "para": 22},
         "S762-P19": {"text": "Data were collected from Twitter and the Everbridge Public Warning platform for the county.",
                      "source_id": 762, "page": 21, "para": 19},
         "S752-P21": {"text": "3.1. Rapid Onset Combined with Inconsistent Emergency Notifications", "source_id": 752,
                      "page": 3, "para": 21},
         "S5-P1": {"text": "The county sheriff said alerts were sent to registered landline and cell phone users.",
                   "source_id": 5, "page": 1, "para": 1},
         "S6-P1": {"text": "The county sheriff said alerts were sent to registered landline and cell phone users.",
                   "source_id": 6, "page": 1, "para": 1}}

    def run(name, ev, value, status="INFERRED", **extra):
        item = {"variable": name, "value": value, "evidence": ev, "evidence_status": status, "rationale": "r",
                "missing_evidence": "m", **extra}
        v = validate(F[name], item, P)
        return v, es_mod.resolve(F[name], item, v, P, validate)

    print("[1] Re-attaching a wrong passage id")
    good = {"id": "S762-P19", "quote": "collected from Twitter and the Everbridge Public Warning platform", "stance": "supports"}
    wrong_id = {"id": "S752-P22", "quote": Q, "stance": "supports"}  # the Marshall case: id not in the batch
    v, r = run("MESSAGE_ARCHIVAL_STATUS", [good, wrong_id], "1")
    check("1 id not supplied + exact quote in exactly one batch passage → re-attached to that passage",
          [e["id"] for e in v["evidence"]] == ["S762-P19", "S762-P22"]
          and v["evidence"][1]["corrected_from"] == "S752-P22", v["evidence"])
    check("2 the correction is recorded (from, to, quote, reason) and reported",
          v["corrected_citations"] == [{"from": "S752-P22", "to": "S762-P22", "quote": Q, "reason": "evidence_id_not_supplied"}]
          and "citation_id_corrected" in v["reason_codes"]
          and any("S752-P22 → S762-P22" in e for e in v["errors"]), v)
    check("3 a value relying on a corrected citation goes to human review (partially_valid), value kept",
          v["ok"] and v["outcome"] == "partially_valid" and r["status"] == "partially_valid" and r["value"] == "1",
          (v["outcome"], r["status"]))
    wrong_p = {"id": "S752-P21", "quote": Q, "stance": "supports"}  # id exists but the quote is elsewhere
    v, r = run("MESSAGE_ARCHIVAL_STATUS", [wrong_p], "1")
    check("4 id supplied but quote in another passage → re-attached; ONLY citation, still review-only",
          v["ok"] and v["evidence"][0]["id"] == "S762-P22" and v["corrected_citations"][0]["reason"] == "quote_not_found"
          and r["status"] == "partially_valid", v)
    v, r = run("SUMMARY", [{"id": "S752-P22", "quote": Q, "stance": "supports"}], "A summary.", "SUPPORTED")
    check("5 also for free text, and SUPPORTED never becomes plain 'suggested'", r["status"] == "partially_valid", r["status"])

    print("\n[2] What is never repaired")
    v, r = run("MESSAGE_ARCHIVAL_STATUS", [good, {"id": "S9-P9", "quote": "a sentence that is in no passage of this batch at all",
                                                 "stance": "supports"}], "1")
    check("6 quote found nowhere → rejected as before (value kept on the other citation, D-049)",
          v["outcome"] == "partially_valid" and not v["corrected_citations"] and v["rejected_citations"][0]["id"] == "S9-P9"
          and v["rejected_citations"][0]["quote"].startswith("a sentence that is in no passage"), v)
    dup = {"id": "S9-P9", "quote": "alerts were sent to registered landline and cell phone users", "stance": "supports"}
    v, r = run("MESSAGE_ARCHIVAL_STATUS", [good, dup], "1")
    check("7 quote found in TWO passages (e.g. syndicated copies) → ambiguous, rejected, not guessed",
          not v["corrected_citations"] and v["rejected_citations"][0]["reason"] == "evidence_id_not_supplied", v)
    short = {"id": "S752-P22", "quote": "Everbridge Public", "stance": "supports"}
    v, r = run("MESSAGE_ARCHIVAL_STATUS", [good, short], "1")
    check("8 short quote (< 30 characters) → too ambiguous to move, rejected", not v["corrected_citations"]
          and v["rejected_citations"], v)
    v, r = run("MESSAGE_ARCHIVAL_STATUS", [wrong_id], "99")
    check("9 an invented code stays invalid even with a corrected citation", not v["ok"] and "invalid_code" in v["reason_codes"],
          v["reason_codes"])
    v, r = run("MESSAGE_ARCHIVAL_STATUS", [good], "1")
    check("10 all citations correct → unchanged: plain valid, nothing corrected",
          v["outcome"] == "valid" and v["corrected_citations"] == [] and "citation_id_corrected" not in v["reason_codes"])
    cnt = {"id": "S752-P22", "quote": Q, "stance": "alternative"}
    v, r = run("MESSAGE_ARCHIVAL_STATUS", [good, cnt], "1")
    check("11 counter/alternative evidence is corrected the same way and still flags review",
          v["counter"] and v["counter"][0]["id"] == "S762-P22" and v["outcome"] == "partially_valid", v)

    print("\n[3] Multi-select")
    ms = next(n for n, f in F.items() if f.get("multi") and f.get("type") == "categorical" and len(f.get("codes") or []) >= 2
              and not f.get("rule_missing"))
    c0, c1 = F[ms]["codes"][0]["code"], F[ms]["codes"][1]["code"]
    item = {"variable": ms, "value": f"{c0}, {c1}", "evidence": [good], "evidence_status": "SUPPORTED", "rationale": "r",
            "options": [{"code": c0, "evidence_status": "SUPPORTED", "evidence": [good]},
                        {"code": c1, "evidence_status": "SUPPORTED", "evidence": [wrong_id]}]}
    v = validate(F[ms], item, P)
    check("12 multi-select: a selection's corrected citation keeps the code and flags the variable for review",
          v["ok"] and set(map(str.strip, v["value"].split(","))) == {c0, c1} and v["outcome"] == "partially_valid"
          and v["corrected_citations"], (v["value"], v["outcome"], v["errors"]))

    print("\n[4] Stored and exported")
    cid = db.insert("cases", {"name": "Citation correction", "location": "Boulder County, Colorado", "date_text": "2021-12-30",
                              "details": ""})
    v, r = run("MESSAGE_ARCHIVAL_STATUS", [good, wrong_id, {"id": "S9-P9", "quote": "an invented sentence about archives",
                                                            "stance": "supports"}], "1")
    vrec = {"errors": v["errors"] + r["errors"], "warnings": v["warnings"], "reason_codes": v["reason_codes"],
            "proposed_value": "1", "rejected_citations": v["rejected_citations"],
            "corrected_citations": v["corrected_citations"]}
    coding._store(cid, None, "MESSAGE_ARCHIVAL_STATUS", r["value"], r["status"], "r", v["evidence"], v["counter"], "", vrec,
                  meta={"evidence_status": "INFERRED", "validation_status": r["validation_status"], "provider": "anthropic"})
    row = {x["name"]: x for x in export.case_results(cid)["rows"]}["MESSAGE_ARCHIVAL_STATUS"]
    d = export.validation_detail(row["suggestion"] or {})
    check("13 export column lists the rejected quote (id + exact words) and the correction (from → to + quote)",
          'REJECTED evidence_id_not_supplied S9-P9: "an invented sentence about archives"' in d[3]
          and f'CORRECTED S752-P22 → S762-P22: "{Q}"' in d[3], d[3])
    wb = openpyxl.load_workbook(io.BytesIO(export.xlsx(cid, include_unreviewed=True)))
    ph = [c.value for c in wb["Provider_Suggestions"][1]]
    check("14 Provider_Suggestions has the 'Rejected / corrected citations' column", "Rejected / corrected citations" in ph, ph)
    hdr = [c.value for c in wb["Results"][1]]
    res = {x[0]: dict(zip(hdr, x)) for x in wb["Results"].iter_rows(min_row=2, values_only=True)}
    check("15 the review-only value is not exported as a value", res["MESSAGE_ARCHIVAL_STATUS"]["Value"] in (None, ""))
    check("16 older records without these fields still export (empty cell)",
          export.validation_detail({"validation": {"rejected_citations": [{"reason": "quote_not_found",
                                                                           "message": "value: quote not found verbatim in S1-P1"}]}})[3]
          == "REJECTED quote_not_found  (value: quote not found verbatim in S1-P1)")
    check("17 no network access attempted", not NET, NET)
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("FAILED:", FAIL)
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
