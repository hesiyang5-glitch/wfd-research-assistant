"""D-100: what the passage-level jurisdiction check would do to a case's CITED passages (free, no model, reads the
database only; writes nothing).

    python3 -m tools.jurisdiction_audit 78                  # every passage cited by the case's current suggestions
    python3 -m tools.jurisdiction_audit 78 --source 4247    # only one source (e.g. the Berkeley after-action report)
    python3 -m tools.jurisdiction_audit 78 --key audit.csv  # compare with a researcher's audit

Uses the database in WFD_DATA_DIR (default ./data). The answer key is a CSV with columns `passage_id,expected`, expected
one of valid / partly / not (the owner's judgement of the citation). A passage counts as agreeing when: valid -> kept
without warning, partly -> kept with a warning, not -> blocked. Prints one line per cited passage (variable(s), scope,
decision, reason) and, with a key, the agreement table. Compare before changing the word lists in app/jurisdiction.py.
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import Counter

from app import coding, db, jurisdiction as jur
from app.retrieval import load_case_passages


def decision(rec: dict | None, variables: list[str], mode: str = "block") -> str:
    if rec and all(jur.blocks(rec, v, mode) for v in variables):
        return "blocked"
    if rec and (rec["scope"] in ("mixed", "other", "other_named") or rec.get("other_event")):
        return "warned"
    return "kept"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("case_id", type=int)
    ap.add_argument("--source", type=int)
    ap.add_argument("--key")
    a = ap.parse_args(argv)
    case = db.q1("SELECT * FROM cases WHERE id=?", (a.case_id,))
    if not case:
        raise SystemExit(f"case {a.case_id} not found in this database")
    passages = load_case_passages(a.case_id, include_excluded=True)
    scopes = jur.case_scopes(case, passages, coding.source_meta(a.case_id))
    print(f"case {a.case_id}: own places {jur.case_places(case)}; {len(passages)} passages; scopes {jur.summary(scopes)}")
    cited: dict[str, set] = {}
    for s in db.q("SELECT variable, evidence_json FROM suggestions WHERE case_id=? AND stale=0", (a.case_id,)):
        for ev in json.loads(s["evidence_json"] or "[]"):
            if ev.get("id") and (a.source is None or ev.get("source_id") == a.source):
                cited.setdefault(ev["id"], set()).add(s["variable"])
    key = {}
    if a.key:
        with open(a.key, newline="", encoding="utf-8") as f:
            key = {r["passage_id"].strip(): r["expected"].strip().lower() for r in csv.DictReader(f)}
        for pid in key:
            cited.setdefault(pid, set())
    text = {p["id"]: p["text"] for p in passages}
    want_of = {"valid": "kept", "partly": "warned", "not": "blocked"}
    table = Counter()
    for pid in sorted(cited):
        rec = scopes.get(pid)
        vs = sorted(cited[pid]) or ["POLICY_OR_ADMINISTRATIVE_ACTIONS"]
        d = decision(rec, vs)
        exp = key.get(pid)
        if exp:
            table[(exp, d)] += 1
        print(f"{pid:>12}  {d:7}  {(rec or {}).get('scope', '-'):11}  {'other-year ' if (rec or {}).get('other_event') else ''}"
              f"{(rec or {}).get('why', '')}{'  | expected ' + exp if exp else ''}\n"
              f"{'':14}{', '.join(vs)[:110]}\n{'':14}{(text.get(pid) or '(passage not found)')[:160]!r}")
    if key:
        agree = sum(n for (e, d), n in table.items() if want_of.get(e) == d)
        print(f"\nagreement with the key: {agree} of {sum(table.values())}")
        for (e, d), n in sorted(table.items()):
            print(f"  expected {e:6} -> {d:7}: {n}")


if __name__ == "__main__":
    main()
