"""D-100: false-block check of the passage-level jurisdiction check on the researchers' own coding (free, no model,
reads the workbook only; writes nothing).

    python3 -m tools.jurisdiction_workbook_check "MASTER_WFD_Pilot_Workbook_v1.9.xlsx"

Every sentence researchers wrote about a case (SUMMARY, LOCATION_DETAILS, TECHNICAL_NOTES, AUTHORITY_COMMUNICATION_NOTES,
REGULATORY_OR_POLICY_FRAMEWORK, comments) is about THAT case, so the check should block (almost) none of them: each
block printed here is a likely false block. The case's alerting authority (ALERTING_AUTHORITY_NAME, read as the title
of an after-action report) should never be "another jurisdiction". The case location is built from the workbook's
COUNTY_OR_PARISH, CITY_OR_TOWN and STATE_OR_TERRITORY as a researcher would type it on the form.
This measures false blocks only; whether wrong passages are caught needs passages a researcher judged wrong (#78 audit).
"""
from __future__ import annotations

import re
import sys

import openpyxl

from app import jurisdiction as jur

TEXT = ["SUMMARY", "LOCATION_DETAILS", "TECHNICAL_NOTES", "AUTHORITY_COMMUNICATION_NOTES",
        "REGULATORY_OR_POLICY_FRAMEWORK", "COMMENT_ANALYST", "ANALYST_COMMENTS"]


def cases(path: str):
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    rows = list(wb["WFD_Cases"].iter_rows(values_only=True))
    h = [str(x or "").strip() for x in rows[0]]
    col = {n: i for i, n in enumerate(h)}
    for r in rows[1:]:
        if not r[0]:
            continue
        g = lambda k: str(r[col[k]] or "").strip() if k in col else ""  # noqa: E731
        loc = ", ".join(x for x in (g("COUNTY_OR_PARISH"), g("CITY_OR_TOWN"), g("STATE_OR_TERRITORY"))
                        if x and x not in ("-", "None"))
        yield {"id": str(r[0]).strip(), "case": {"location": loc, "date_text": g("EVENT_DATE")[:10], "name": ""},
               "texts": {k: g(k) for k in TEXT if g(k) and g(k) != "None"}, "authority": g("ALERTING_AUTHORITY_NAME")}


def run(path: str, out=print) -> dict:
    n_sent = n_block = n_cases = 0
    blocks, homes = [], []
    for c in cases(path):
        case = c["case"]
        own = jur.case_places(case)
        if not own:
            continue
        n_cases += 1
        cy, states, county = jur.years(case["date_text"]), jur.case_states(case), jur.case_has_county(case)
        for a in re.split(r"[;/]", c["authority"]):
            if a.strip():
                hm = jur.source_home({"title": a.strip() + " After Action Report", "url": "", "source_type": "aar"},
                                     a.strip(), own, county, states)
                if hm:
                    homes.append((c["id"], case["location"], a.strip(), hm))
        for field, text in c["texts"].items():
            for s in re.split(r"(?<=[.!?])\s+", text):
                if len(s) < 25:
                    continue
                n_sent += 1
                rec = jur.passage_scope(s, None, own, cy, states, county)
                if jur.blocks(rec, "POLICY_OR_ADMINISTRATIVE_ACTIONS", "block"):
                    n_block += 1
                    blocks.append((c["id"], field, rec["scope"], rec["other_event"], s))
    for b in blocks:
        out(f"BLOCK {b[0]} {b[1]}: {b[2]}{' other-year' if b[3] else ''} :: {b[4][:220]}")
    for hm in homes:
        out(f"AUTHORITY AS ANOTHER JURISDICTION {hm}")
    out(f"{n_cases} cases with a specific place; {n_sent} researcher sentences; {n_block} blocked "
        f"({n_block / max(n_sent, 1):.1%}); {len(homes)} alerting authorities read as another jurisdiction")
    return {"cases": n_cases, "sentences": n_sent, "blocked": n_block, "authority_other": len(homes)}


if __name__ == "__main__":
    run(sys.argv[1])


def cross(path: str, out=print) -> dict:
    """Catch rate: case A's sentences read as if they were evidence for case B (a different place). As news text (no
    home) only sentences naming A's place can be caught; as A's own after-action report cited in B (the #78 pattern:
    home = A's place) every sentence about A's own actions should be blocked, regional facts may pass."""
    cs = [c for c in cases(path) if jur.case_places(c["case"])]
    res = {"news": [0, 0], "report": [0, 0]}
    for i, a in enumerate(cs):
        b = cs[(i + 1) % len(cs)]
        own_b = jur.case_places(b["case"])
        if set(jur.case_places(a["case"])) & set(own_b):
            continue
        home = jur.case_places(a["case"])[0]
        cy, states = jur.years(b["case"]["date_text"]), jur.case_states(b["case"])
        county = jur.case_has_county(b["case"])
        for text in a["texts"].values():
            for s in re.split(r"(?<=[.!?])\s+", text):
                if len(s) < 25:
                    continue
                for kind, h in (("news", None), ("report", home)):
                    rec = jur.passage_scope(s, h, own_b, cy, states, county)
                    res[kind][0] += 1
                    res[kind][1] += int(jur.blocks(rec, "POLICY_OR_ADMINISTRATIVE_ACTIONS", "block"))
    for k, (n, blk) in res.items():
        out(f"cross-case ({'as news, no home' if k == 'news' else 'as the other place own report'}): "
            f"{blk} of {n} wrong-case sentences blocked ({blk / max(n, 1):.0%})")
    return res


if __name__ == "__main__" and len(sys.argv) > 2 and sys.argv[2] == "--cross":
    cross(sys.argv[1])
