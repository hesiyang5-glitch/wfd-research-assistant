"""D-049 (2026-11-28, Marshall Fire test): PDF tables read row by row, single values kept on their valid citations,
validation reasons in the export. Run:  python -m tests.test_validation_fixes

Offline (no model, no search, network guard). Fixture: tests/fixtures/aar_table.pdf — a ruled "AAR Improvement Plan"
table with wrapped multi-line cells, laid out like the Marshall Fire Operational AAR (Boulder County) whose plain text
extraction interleaved the columns. Set WFD_TEST_PDFS to also check that pages WITHOUT tables give exactly the old text.
"""
from __future__ import annotations

import io
import os
import socket
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="wfdvf_"))
os.environ["WFD_DATA_DIR"] = str(TMP / "data")
for k in ("ANTHROPIC_API_KEY", "TAVILY_API_KEY", "BRAVE_API_KEY", "OPENAI_API_KEY", "OPENAI_BASE_URL", "WFD_TEST_FIXTURE"):
    os.environ.pop(k, None)
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
FIX = ROOT / "tests" / "fixtures" / "aar_table.pdf"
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
    import pdfplumber
    import openpyxl
    from app import coding, db, export, ingest, server
    from app import evidence_status as es_mod
    from app.validator import quote_in_passage, validate

    print("[1] PDF tables are read row by row")
    with pdfplumber.open(str(FIX)) as pdf:
        old = pdf.pages[0].extract_text()
    check("1 fixture reproduces the problem: plain extraction interleaves the columns",
          "Develop policy surrounding Boulder County" in old and "autonomy of dispatchers to streamline approval" not in old,
          old[:300])
    ex = ingest.extract_pdf(FIX)
    paras = [p for pg in ex["pages"] for p in pg["paragraphs"]]
    row = next((p for p in paras if p.startswith("Sheriff 911 Communications Center |")), "")
    check("2 a table row becomes one paragraph 'cell | cell | ...'", bool(row), paras)
    check("3 each cell's text is whole and in order",
          "| Develop policy surrounding autonomy of dispatchers to streamline approval |" in row
          and "| Multiple radio channels, multiple phones and other communication channels allowed for information to be missed. |" in row,
          row)
    check("4 the header row is its own paragraph",
          "Capability | Observation | Corrective Action | Responsible Agency | POC | Start Date | Completion Date" in paras, paras)
    check("5 text before and after the table is kept, in reading order",
          paras[0].startswith("AAR Improvement Plan") and paras[-1].startswith("Communications to fire command was excellent"),
          paras)
    check("6 no internal row marker leaks into the text", not any("\x00" in p for p in paras))
    passages = ingest.make_passages(ex)
    check("7 passages are built from the rows (nothing lost)",
          any("autonomy of dispatchers to streamline approval" in p["text"] for p in passages)
          and sum(len(p["text"]) for p in passages) >= sum(len(p) for p in paras), [p["text"][:80] for p in passages])
    check("8 the sensible quote a model writes is now found verbatim",
          quote_in_passage("Develop policy surrounding autonomy of dispatchers to streamline approval", row))
    check("9 a quote running across two cells without the ' | ' is also accepted",
          quote_in_passage("Sheriff Operations Steve Silbermann May 2022", next(p for p in paras if p.startswith("Alert & Warning"))))
    check("10 an invented quote is still rejected",
          not quote_in_passage("Develop policy giving dispatchers full autonomy", row))

    pdfdir = os.environ.get("WFD_TEST_PDFS")
    if pdfdir and Path(pdfdir).is_dir():
        same, n = True, 0
        for f in sorted(Path(pdfdir).glob("*.pdf")):
            with pdfplumber.open(str(f)) as pdf:
                for pg in pdf.pages:
                    if [t for t in pg.find_tables() if len(t.rows) >= 2]:
                        continue
                    n += 1
                    same = same and ingest._page_text_with_tables(pg) == (pg.extract_text() or "")
        check(f"11 pages without tables give exactly the old text ({n} pages of the sample PDFs)", same and n > 0)
    else:
        print("  SKIP 11 (set WFD_TEST_PDFS to compare pages without tables)")

    print("\n[2] Single values: a failed citation no longer voids a value with another valid supporting citation")
    db.conn()
    server.bootstrap_schema()
    schema = coding.active_schema()
    F = {f["name"]: f for f in schema["fields"]}
    P = {"S1-P1": {"text": "One dispatcher and one dispatch supervisor sent the alerts after coordinating with incident "
                           "commanders.", "source_id": 1, "page": 3, "para": 1},
         "S2-P1": {"text": ex["pages"][0]["paragraphs"][0], "source_id": 2, "page": 1, "para": 1}}
    good = {"id": "S1-P1", "quote": "One dispatcher and one dispatch supervisor sent the alerts", "stance": "supports"}
    bad = {"id": "S2-P1", "quote": "this sentence is not in the passage at all", "stance": "supports"}
    # D-052: a real quote under a wrong id is re-attached; this one is in no passage, so it is dropped and reported
    unknown_id = {"id": "S9-P9", "quote": "A sentence that appears in no passage of this batch", "stance": "supports"}

    def run(name, item):
        v = validate(F[name], item, P)
        return v, es_mod.resolve(F[name], item, v, P, validate)

    item = {"variable": "ALERT_INITIATION_AUTHORITY", "value": "3", "evidence": [good, bad], "evidence_status": "AMBIGUOUS",
            "rationale": "r", "missing_evidence": "m"}
    v, r = run("ALERT_INITIATION_AUTHORITY", item)
    check("12 categorical: one good + one non-verbatim citation → value kept, partially_valid",
          v["ok"] and v["outcome"] == "partially_valid" and v["value"] == "3" and r["validation_status"] == "partially_valid",
          (v["outcome"], v["errors"], r["validation_status"]))
    check("13 the failed citation is dropped and reported (errors, reason codes, rejected_citations)",
          [e["id"] for e in v["evidence"]] == ["S1-P1"] and "quote_not_found" in v["reason_codes"]
          and "citation_rejected" in v["reason_codes"] and v["rejected_citations"]
          and any("quote not found verbatim in S2-P1" in e for e in v["errors"]), v)
    check("14 stored status goes to human review (partially_valid, not 'suggested')", r["status"] == "partially_valid", r["status"])
    item_s = {**item, "evidence_status": "SUPPORTED"}
    _, r2 = run("ALERT_INITIATION_AUTHORITY", item_s)
    check("15 also with SUPPORTED: status partially_valid (never plain 'suggested')", r2["status"] == "partially_valid", r2["status"])
    v, r = run("ALERT_INITIATION_AUTHORITY", {**item_s, "evidence": [good, unknown_id]})
    check("16 an unknown passage id is treated the same way (dropped, reported, value kept for review)",
          v["outcome"] == "partially_valid" and "evidence_id_not_supplied" in v["reason_codes"], v["reason_codes"])
    v, r = run("SUMMARY", {"variable": "SUMMARY", "value": "A summary.", "evidence": [good, bad],
                           "evidence_status": "SUPPORTED", "rationale": "r"})
    check("17 free text (Marshall SUMMARY case): kept as partially_valid", v["outcome"] == "partially_valid" and v["value"] == "A summary.",
          v["outcome"])
    v, r = run("ALERT_INITIATION_AUTHORITY", {**item_s, "evidence": [bad]})
    check("18 only failed citations → still invalid (a value needs one valid supporting citation)",
          not v["ok"] and r["status"] == "validation_failed" and r["value"] == "", (v["outcome"], r["status"]))
    v, r = run("ALERT_INITIATION_AUTHORITY", {**item_s, "value": "9", "evidence": [good, bad]})
    check("19 an invented code stays invalid even with a valid citation", not v["ok"] and "invalid_code" in v["reason_codes"]
          and r["value"] == "", v["reason_codes"])
    v, r = run("HARM_LOSS_INDICATORS", {"variable": "HARM_LOSS_INDICATORS", "value": ">1000", "evidence": [good, bad],
                                        "evidence_status": "INFERRED", "rationale": "r"})
    check("20 a non-number stays invalid (Marshall '>1000' case)", not v["ok"] and "not_a_number" in v["reason_codes"], v)
    alt_only = {"id": "S1-P1", "quote": "One dispatcher and one dispatch supervisor", "stance": "alternative"}
    v, r = run("GEOCODE_SPECIFICITY", {"variable": "GEOCODE_SPECIFICITY", "value": "0", "evidence": [alt_only],
                                       "evidence_status": "INFERRED", "rationale": "r"})
    check("21 no 'supports' citation stays invalid (Marshall GEOCODE case)", not v["ok"] and r["status"] == "validation_failed",
          v["reason_codes"])
    v, r = run("ALERT_INITIATION_AUTHORITY", {**item_s, "evidence": [good]})
    check("22 all citations valid → plain 'valid' / 'suggested' as before",
          v["outcome"] == "valid" and not v["errors"] and r["status"] == "suggested", (v["outcome"], r["status"]))
    v, r = run("ALERT_INITIATION_AUTHORITY", {**item_s, "evidence": [good],
                                              "options": [{"code": "3", "evidence": [good, bad]}]})
    check("23 option evidence with one failed citation → partially_valid, kept", v["outcome"] == "partially_valid"
          and v["value"] == "3", (v["outcome"], v["errors"]))
    v, r = run("ALERT_INITIATION_AUTHORITY", {**item_s, "evidence": [good], "options": [{"code": "3", "evidence": [bad]}]})
    check("24 option with no valid support → still invalid", not v["ok"], v["outcome"])

    print("\n[3] Review, agreement, export")
    cid = db.insert("cases", {"name": "Validation fixes", "location": "Boulder County, Colorado", "date_text": "2021-12-30",
                              "details": ""})
    v, r = run("ALERT_INITIATION_AUTHORITY", item_s)
    coding._store(cid, None, "ALERT_INITIATION_AUTHORITY", r["value"], r["status"], "r", v["evidence"], v["counter"], "",
                  {"errors": v["errors"] + r["errors"], "warnings": v["warnings"], "reason_codes": v["reason_codes"],
                   "proposed_value": "3", "rejected_citations": v["rejected_citations"]},
                  meta={"evidence_status": "SUPPORTED", "validation_status": r["validation_status"], "provider": "anthropic"})
    vf, rf = run("HARM_LOSS_INDICATORS", {"variable": "HARM_LOSS_INDICATORS", "value": ">1000", "evidence": [good],
                                         "evidence_status": "INFERRED", "rationale": "r"})
    coding._store(cid, None, "HARM_LOSS_INDICATORS", rf["value"], rf["status"], "r", vf["evidence"], vf["counter"], "",
                  {"errors": vf["errors"] + rf["errors"], "reason_codes": vf["reason_codes"], "proposed_value": ">1000"},
                  meta={"evidence_status": "INFERRED", "validation_status": "invalid", "provider": "openai"})
    rows = {r_["name"]: r_ for r_ in export.case_results(cid)["rows"]}
    check("25 review category: partially valid single value is 'pending' (human decision)",
          rows["ALERT_INITIATION_AUTHORITY"]["category"] == "pending", rows["ALERT_INITIATION_AUTHORITY"].get("category"))
    wb = openpyxl.load_workbook(io.BytesIO(export.xlsx(cid, include_unreviewed=True)))
    hdr = [c.value for c in wb["Results"][1]]
    res = {r_[0]: dict(zip(hdr, r_)) for r_ in wb["Results"].iter_rows(min_row=2, values_only=True)}
    check("26 a partially valid value is NOT exported as a value, even with unreviewed suggestions included",
          res["ALERT_INITIATION_AUTHORITY"]["Value"] in (None, ""), res["ALERT_INITIATION_AUTHORITY"])
    ph = [c.value for c in wb["Provider_Suggestions"][1]]
    check("27 Provider_Suggestions has the three validation columns",
          all(h in ph for h in ("Proposed value (before validation)", "Validation reason codes", "Validation errors")), ph)
    psr = [dict(zip(ph, r_)) for r_ in wb["Provider_Suggestions"].iter_rows(min_row=2, values_only=True)]
    hl = next((p for p in psr if p["Variable"] == "HARM_LOSS_INDICATORS"), None)
    if hl is None:  # rows without a run are not listed as provider results; check the helper on the stored row instead
        s = rows["HARM_LOSS_INDICATORS"]["suggestion"] or {}
        d = export.validation_detail(s)
        check("28 failed row: proposed value, reason code and message are shown",
              d[0] == ">1000" and "not_a_number" in d[1] and "is not a number" in d[2], d)
    else:
        check("28 failed row: proposed value, reason code and message are shown",
              hl["Proposed value (before validation)"] == ">1000" and "not_a_number" in (hl["Validation reason codes"] or "")
              and "is not a number" in (hl["Validation errors"] or ""), hl)
    check("29 rows without a validation record give empty cells", export.validation_detail({}) == ["", "", "", ""])
    check("30 Case_Row still has one column per workbook header",
          len([c.value for c in wb["Case_Row"][1]]) == len(schema["fields"]))
    check("31 no network access attempted", not NET, NET)

    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("FAILED:", FAIL)
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
