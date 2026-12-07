"""D-091: re-fit and check the relevance-score v2 weights on the sources the incident check has labelled (free, no
model, reads the database only; writes nothing).

    python3 -m tools.relevance_fit            # uses the database in WFD_DATA_DIR (default ./data)

Labels: this_incident / kept_by_reviewer = 1; background / different_incident / unrelated = 0; "unsure" left out.
Validation leaves one whole case out at a time. Prints AUC and, per threshold, how many sources are selected, the share
about this incident and the share of this-incident sources missed — compare with DECISIONS D-091 before changing the
constants in app/relevance.py.
"""
from __future__ import annotations

import math

from app import db, relevance

FEATS = ["date", "together", "learned", "routine", "many_years"]


def rows() -> list[dict]:
    out = []
    srcs = db.q("SELECT id, case_id, title, url, final_url, incident_label FROM sources WHERE fetch_status='ok' "
                "AND duplicate_of IS NULL AND incident_label IN ('this_incident','kept_by_reviewer','background',"
                "'different_incident','unrelated')")
    cases = {c["id"]: c for c in db.q("SELECT * FROM cases")}
    for s in srcs:
        learned = relevance.case_learned_terms(s["case_id"], exclude_sid=s["id"])
        f = relevance.features(relevance.source_text(s["id"]), s["title"] or "", s["final_url"] or s["url"] or "",
                               cases[s["case_id"]], learned)
        out.append({"cid": s["case_id"], "y": int(s["incident_label"] in ("this_incident", "kept_by_reviewer")), **f})
    return out


def fit(rs, feats, l2=0.5, it=3000, lr=0.3):
    w = [0.0] * (len(feats) + 1)
    for _ in range(it):
        g = [0.0] * len(w)
        for r in rs:
            x = [1.0] + [r[f] for f in feats]
            p = 1 / (1 + math.exp(-sum(a * b for a, b in zip(x, w))))
            for i, xi in enumerate(x):
                g[i] += (p - r["y"]) * xi
        w = [wi - lr * (g[i] / len(rs) + (l2 * wi / len(rs) if i else 0)) for i, wi in enumerate(w)]
    return w


def auc(rs, key):
    pos = [key(r) for r in rs if r["y"]]
    neg = [key(r) for r in rs if not r["y"]]
    if not pos or not neg:
        return float("nan")
    return sum(1.0 if a > b else 0.5 if a == b else 0.0 for a in pos for b in neg) / (len(pos) * len(neg))


def main():
    rs = rows()
    print(f"{len(rs)} labelled sources, {sum(r['y'] for r in rs)} about this incident, "
          f"{len({r['cid'] for r in rs})} cases")
    if len({r["cid"] for r in rs}) < 2:
        return
    for name, feats, sub in (("with learned words", FEATS, [r for r in rs if r["_learned_used"]]),
                             ("cold (no learned words)", [f for f in FEATS if f != "learned"], rs)):
        pred = {}
        for c in {r["cid"] for r in sub}:
            w = fit([r for r in sub if r["cid"] != c], feats)
            for r in sub:
                if r["cid"] == c:
                    pred[id(r)] = 1 / (1 + math.exp(-(w[0] + sum(wi * r[f] for wi, f in zip(w[1:], feats)))))
        wall = fit(sub, feats)
        print(f"\n{name}: n={len(sub)}  AUC {auc(sub, lambda r: pred[id(r)]):.3f}  weights "
              + ", ".join(f"{k} {v:+.2f}" for k, v in zip(["bias"] + feats, wall)))
        pos = sum(r["y"] for r in sub) or 1
        for th in (0.05, 0.08, 0.1, 0.2, 0.3, 0.5, 0.7):
            sel = [r for r in sub if pred[id(r)] >= th]
            tp = sum(r["y"] for r in sel)
            print(f"  >= {th:<4}: {len(sel):4d} selected, {tp / max(1, len(sel)):.0%} about this incident, "
                  f"{1 - tp / pos:.1%} of this-incident sources below")


if __name__ == "__main__":
    main()
