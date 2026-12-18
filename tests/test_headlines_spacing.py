"""D-053: (A) spacing-only fallback in the verbatim quote check; (B) news headlines citable for
MEDIA_FRAMING_AND_PUBLIC_RESPONSE only, from 'media' sources, labelled HEADLINE. Run:
python -m tests.test_headlines_spacing   (offline, network guard)"""
from __future__ import annotations

import io
import os
import socket
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="wfdhs_"))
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
    from app.validator import HEADLINE_VARIABLES, quote_in_passage, validate

    print("[A] Spacing-only fallback")
    cell = ("Incident Command | Communication throughout the event was difficult. | Louisville Police and Louisville "
            "Fire Boulder County Communicatio ns Center | Chief Dave Hayes")
    check("1 a word split inside a table cell matches (Marshall S748-P78: 'Communications Center')",
          quote_in_passage("Boulder County Communications Center", cell))
    check("2 letters must still match in order (a changed word is rejected)",
          not quote_in_passage("Boulder County Communication Centre", cell))
    check("3 short quotes get no spacing fallback (< 15 characters, e.g. 'the rapist' / 'therapist')",
          not quote_in_passage("the rapist", "the therapist was there"))
    check("4 ordinary exact quotes unchanged; paraphrase still rejected",
          quote_in_passage("Communication throughout the event was difficult", cell)
          and not quote_in_passage("Communication was hard throughout the event", cell))
    check("5 missing or extra punctuation is still not ignored beyond the old normalisation",
          not quote_in_passage("Boulder County Communications-Center!", cell))

    print("\n[B] Headlines for media framing only")
    db.conn()
    server.bootstrap_schema()
    F = {f["name"]: f for f in coding.active_schema()["fields"]}
    HL = "Marshall fire evacuation alerts only reached 1 in 5 people"
    P = {"S796-P2": {"text": "As few as 1 in 10 of the 50,000 people who were in the path of the flames actually received "
                             "personal alerts.", "source_id": 796, "page": 1, "para": 2,
                     "source_title": HL, "source_type": "media"},
         "S752-P5": {"text": "Survey respondents described losing pets during the evacuation.", "source_id": 752, "page": 2,
                     "para": 5, "source_title": "Pet Loss in an Urban Firestorm - PMC", "source_type": "academic"}}
    MF = "MEDIA_FRAMING_AND_PUBLIC_RESPONSE"
    check("6 only MEDIA_FRAMING_AND_PUBLIC_RESPONSE may cite headlines", HEADLINE_VARIABLES == {MF})

    def run(name, ev, value="2", status="INFERRED"):
        item = {"variable": name, "value": value, "evidence": ev, "evidence_status": status, "rationale": "r",
                "missing_evidence": "m"}
        v = validate(F[name], item, P)
        return v, es_mod.resolve(F[name], item, v, P, validate)

    hl_cite = {"id": "S796-P2", "quote": HL, "stance": "supports"}
    v, r = run(MF, [hl_cite])
    check("7 media framing: the headline of a media source is accepted, recorded as location 'headline'",
          v["ok"] and v["evidence"][0].get("location") == "headline" and r["value"] == "2", (v["outcome"], v["errors"]))
    v, r = run(MF, [{"id": "S796-P2", "quote": "alerts only reached 1 in 5", "stance": "supports"}])
    check("8 part of the headline is accepted too", v["ok"] and v["evidence"][0].get("location") == "headline")
    v, r = run(MF, [{"id": "S796-P2", "quote": "As few as 1 in 10 of the 50,000 people", "stance": "supports"}])
    check("9 a body quote is still an ordinary citation (no headline label)", v["ok"] and "location" not in v["evidence"][0])
    v, r = run("DELIVERY_COVERAGE", [hl_cite], "20")
    check("10 DELIVERY_COVERAGE: the same headline ('1 in 5') is rejected — the body says 1 in 10",
          not v["ok"] and "quote_not_found" in v["reason_codes"], v["reason_codes"])
    v, r = run(MF, [{"id": "S752-P5", "quote": "Pet Loss in an Urban Firestorm", "stance": "supports"}])
    check("11 media framing: a title of a NON-media source (academic) is not a headline → rejected", not v["ok"], v["outcome"])
    v, r = run(MF, [{"id": "S796-P2", "quote": "Marshall fire alerts reached everyone quickly", "stance": "supports"}])
    check("12 a made-up headline is rejected", not v["ok"])
    v, r = run(MF, [{"id": "S796-P2", "quote": HL, "stance": "alternative"}, {"id": "S796-P2",
                    "quote": "As few as 1 in 10 of the 50,000 people", "stance": "supports"}])
    check("13 a headline can also be cited as alternative/counter evidence for media framing",
          v["ok"] and v["counter"] and v["counter"][0].get("location") == "headline")
    ms_item = {"variable": MF, "value": "2, 4", "evidence": [], "evidence_status": "INFERRED", "rationale": "r",
               "options": [{"code": "2", "evidence_status": "INFERRED", "evidence": [hl_cite]},
                           {"code": "4", "evidence_status": "INFERRED", "evidence": [
                               {"id": "S796-P2", "quote": "As few as 1 in 10 of the 50,000 people", "stance": "supports"}]}]}
    if F[MF].get("multi"):
        v = validate(F[MF], ms_item, P)
        check("14 multi-select media framing: a code supported by the headline is kept",
              v["ok"] and "2" in [c.strip() for c in v["value"].split(",")], (v["value"], v["errors"]))
    else:
        print("  SKIP 14 (MEDIA_FRAMING_AND_PUBLIC_RESPONSE is single-select in this codebook)")

    print("\n[C] Prompt, label, export")
    spec = coding.field_spec_text(F[MF])
    check("15 media framing rules tell the model headlines may be quoted (media sources, cite that passage id)",
          "Headlines:" in spec and "'media'" in spec)
    check("16 no other variable gets the headline line", not any("Headlines:" in coding.field_spec_text(f)
                                                                 for n, f in F.items() if n != MF))
    check("17 shared rules: the [id] header is not passage text and may not be quoted unless a variable's rules say so",
          "header itself (source title, type, date) is not passage text" in coding.SYSTEM_PROMPT)
    smeta = {796: {"source_type": "media", "title": "T" * 250}}
    block = coding.passage_block({"id": "S796-P2", "source_id": 796, "text": "x", "page": 1}, smeta)
    check("18 the header shows the title up to 200 characters (was 90)", ("T" * 200 + '"') in block and "T" * 201 not in block)
    check("19 prompt version bumped (new analysis version)", coding.PROMPT_VERSION in ("wfd-prompt-2026-11-29b", "wfd-prompt-2026-12-06", "wfd-prompt-2026-12-07", "wfd-prompt-2026-12-10"))  # D-082 bumped it
    cid = db.insert("cases", {"name": "Headline", "location": "Boulder County, Colorado", "date_text": "2021-12-30",
                              "details": ""})
    sid = db.insert("sources", {"case_id": cid, "title": HL, "url": "https://coloradosun.com/x", "source_type": "media",
                                "fetch_status": "ok", "excluded": 0, "relevance_status": "relevant"})
    ev = [{"id": f"S{sid}-P2", "quote": HL, "stance": "supports", "source_id": sid, "page": 1, "para": 2,
           "location": "headline"}]
    coding._store(cid, None, MF, "2", "suggested", "r", ev, [], "", {"errors": [], "reason_codes": []},
                  meta={"evidence_status": "INFERRED", "validation_status": "valid", "provider": "anthropic"})
    res = export.case_results(cid)
    row = next(x for x in res["rows"] if x["name"] == MF)
    check("20 the stored citation keeps location 'headline'",
          (row["suggestion"] or {}).get("evidence", [{}])[0].get("location") == "headline")
    js = (ROOT / "web" / "app.js").read_text()
    check("21 review screen shows a HEADLINE badge for such citations",
          'ev.location === "headline"' in js and 'headline: "HEADLINE"' in (ROOT / "web" / "i18n.js").read_text())
    src = (ROOT / "app" / "export.py").read_text()
    check("22 Excel Evidence sheet prefixes such quotes with 'HEADLINE: '",
          '"HEADLINE: " if ev.get("location") == "headline"' in src)

    print("\n[D] Source inventory for the source-assessment variables")
    inv_vars = coding.SOURCE_INVENTORY_VARIABLES
    check("23 inventory variables: SOURCE_VALIDITY_ASSESSMENT and FAILURE_VERIFICATION_SOURCE",
          inv_vars == {"SOURCE_VALIDITY_ASSESSMENT", "FAILURE_VERIFICATION_SOURCE"} and all(n in F for n in inv_vars))
    sm = {10: {"source_type": "aar", "title": "Operational AAR", "published_date": "2025-03"},
          11: {"source_type": "academic", "title": "Pet Loss in an Urban Firestorm", "near_duplicate_of": 12},
          12: {"source_type": "academic", "title": "Tracking the effects", "relevance_status": "uncertain"},
          13: {"source_type": "media", "title": HL}}
    pm = {f"S{sid}-P1": {"id": f"S{sid}-P1", "source_id": sid, "text": f"Passage text {sid}.", "page": 1} for sid in sm}
    inv = coding.source_inventory(pm, sm)
    check("24 inventory lists every source with id, type and title, primary types first",
          inv.splitlines()[1].startswith("S10 | aar") and "S13 | media" in inv and "Pet Loss in an Urban Firestorm" in inv, inv)
    check("25 duplicate and relevance flags are shown; counts summarised",
          "S11 | academic | date unknown | Pet Loss in an Urban Firestorm | NEAR-DUPLICATE/SYNDICATED COPY of S12" in inv
          and "RELEVANCE UNCERTAIN" in inv and inv.startswith("4 sources: aar 1, academic 2, media 1; flagged as "
                                                               "near-duplicate/syndicated copies: 1"), inv)
    fs_inv = [F["SOURCE_VALIDITY_ASSESSMENT"], F["SYSTEM_LEVEL"]]
    pr = coding.make_prompt({"name": "x", "location": "y", "date_text": "z"}, fs_inv, ["S10-P1"], pm, sm)
    check("26 a batch containing a source-assessment variable gets the SOURCE INVENTORY section (not quotable)",
          "## SOURCE INVENTORY" in pr and "not quotable evidence" in pr and "S13 | media" in pr)
    pr2 = coding.make_prompt({"name": "x", "location": "y", "date_text": "z"}, [F["SYSTEM_LEVEL"]], ["S10-P1"], pm, sm)
    check("27 other batches get no inventory (prompt unchanged for them apart from the version)", "SOURCE INVENTORY" not in pr2)
    check("28 the variable's rules say how to use it (independence; context, not evidence)",
          "NOT independent confirmations" in coding.field_spec_text(F["SOURCE_VALIDITY_ASSESSMENT"])
          and "Source inventory:" in coding.field_spec_text(F["FAILURE_VERIFICATION_SOURCE"])
          and "Source inventory:" not in coding.field_spec_text(F["SYSTEM_LEVEL"]))
    big = {i: {"source_type": "media", "title": f"T{i}"} for i in range(1, 131)}
    bpm = {f"S{i}-P1": {"source_id": i, "text": "x"} for i in big}
    binv = coding.source_inventory(bpm, big)
    check("29 long inventories are capped (120 listed, the rest counted)",
          len([l for l in binv.splitlines() if l.startswith("S")]) == 120 and "10 more not listed" in binv)
    cid2 = db.insert("cases", {"name": "Snap", "location": "x", "date_text": "2021", "details": ""})
    s1 = coding.evidence_snapshot(cid2, pm, sm, "cb", {}, None)
    s2 = coding.evidence_snapshot(cid2, pm, {**sm, 11: {**sm[11], "source_type": "media"}}, "cb", {}, None)
    check("30 retyping a source gives a new evidence version (type is shown to the models)", s1 != s2)
    check("31 no network access attempted", not NET, NET)
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("FAILED:", FAIL)
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
