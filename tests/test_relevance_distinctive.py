"""D-070: "relevant" needs at least half of the distinctive name words; a state-only location weighs less.
Run:  python -m tests.test_relevance_distinctive   (offline; reproduces the owner's 'Northern California False
Earthquake Alert Series' export, where red-flag, coastal-flood and PG&E news was read as relevant)."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ["WFD_DATA_DIR"] = str(Path(tempfile.mkdtemp(prefix="wfdrd_")) / "data")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("  PASS " if cond else "  FAIL ") + name + ("" if cond else f"  -- {detail}"))


def status(score):
    return "relevant" if score >= 0.6 else ("uncertain" if score >= 0.4 else "irrelevant")


def main():
    from app import research as r
    nc = r.case_terms({"name": "Northern California False Earthquake Alert Series", "location": "CA", "date_text": "3/23/2026"})
    check("1 a state-code location is marked state-only", nc["state_only"] is True)
    for title in ("Red flag warning issued as Northern California hot weather continues 2026",
                  "Northern California storm outages: How to report PG&E, SMUD 2026",
                  "Coastal flood warning in place for Northern California 2026"):
        s, why = r.identity_score(title, nc)
        check(f"2 not 'relevant' any more: {title[:45]}…", status(s) != "relevant", (s, why))
    s, why = r.identity_score("USGS glitch triggers false earthquake alerts across Northern California, March 2026", nc)
    check("3 a real source for the incident is still 'relevant'", status(s) == "relevant", (s, why))
    ch = r.case_terms({"name": "2021 Texas Amber Alert (Chucky)", "location": "TX", "date_text": "1/29/2021"})
    check("4 distinctive words drop generic ones ('amber', 'alert')", ch["distinctive"] == ["chucky"], ch["distinctive"])
    s, why = r.identity_score("After Action Report February 2021 Winter Storm Texas Department of Emergency Management", ch)
    check("5 the Texas winter-storm report is not 'relevant'", status(s) != "relevant", (s, why))
    s, _ = r.identity_score("Texas DPS issues Amber Alert featuring Chucky doll by mistake, January 2021", ch)
    check("6 the real Chucky source stays 'relevant'", status(s) == "relevant", s)
    mf = r.case_terms({"name": "Marshall Fire", "location": "Boulder County, Colorado", "date_text": "12/30/2021"})
    check("7 a county location is not state-only", mf["state_only"] is False)
    s, why = r.identity_score("Boulder County Colorado wildfire evacuation 2021 East Troublesome fire", mf)
    check("8 a same-county source without the distinctive word ('Marshall') is at most 'uncertain'",
          status(s) != "relevant" and "at most uncertain" in why, (s, why))
    s, _ = r.identity_score("Marshall Fire destroys homes in Superior and Louisville, Boulder County, Colorado 2021", mf)
    check("9 the real Marshall Fire source stays 'relevant'", status(s) == "relevant", s)
    ahr = r.case_terms({"name": "Ahr valley flood", "location": "germany Ahr valley", "date_text": "2021",
                        "identity_json": '{"auto_aliases": ["Ahrtal"]}'})
    s, why = r.identity_score("Ahrtal Hochwasser Warnung 2021 Deutschland", ahr)
    check("10 a found local name (alias) still makes a source relevant (D-043 case)", status(s) == "relevant", (s, why))
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("FAILED:", FAIL)
    raise SystemExit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
