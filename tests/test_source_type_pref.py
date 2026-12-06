"""D-086: per-variable source-type preference in evidence selection. Run:  python -m tests.test_source_type_pref
Offline: for preferred variables up to 3 of the k passages come from preferred source types when the case has them
(even if they rank lower); other variables are selected exactly as before; per-source caps still hold; no preferred
sources → unchanged; diagnostics say why."""
from __future__ import annotations

import time

import tests.test_model_rows as base  # same offline setup (temp data dir, network guard)

check, PASS, FAIL, H = base.check, base.PASS, base.FAIL, base.H


def main():
    from app import coding, db, server
    db.conn()
    server.bootstrap_schema()

    def new_case(name, media=True):
        cid = server.create_case({"name": name, "location": "Butte County, CA", "date_text": "2018"}, {}, None,
                                 "search_only", start=False)["id"]
        def src(title, stype, texts):
            sid = db.insert("sources", {"case_id": cid, "url": f"https://{title}.x/", "final_url": f"https://{title}.x/",
                                        "title": title, "fetch_status": "ok", "relevance_status": "relevant",
                                        "excluded": 0, "origin": "search", "source_type": stype,
                                        "retrieved_at": time.time()})
            for i, t in enumerate(texts):
                db.insert("passages", {"id": f"S{sid}-P{i + 1}", "case_id": cid, "source_id": sid, "seq": i + 1,
                                       "page": 1, "para": i + 1, "text": t})
            return sid
        for n in range(6):  # report passages that match the media-framing query words strongly
            src(f"aar{n}", "aar", [f"Media framing public response outrage coverage human error system issue blame {n} {j}"
                                   for j in range(4)])
        if media:
            src("news", "media", ["Public response: residents told reporters they were angry the warning came late.",
                                  "Coverage: the newspaper said officials blamed a technical glitch.",
                                  "Public response: neighbors described confusion after the evacuation order."])
        return cid, db.q1("SELECT * FROM cases WHERE id=?", (cid,))

    settings = {**coding.DEFAULT_SETTINGS}
    F = {f["name"]: f for f in coding.active_schema()["fields"]}
    mf, sl = F["MEDIA_FRAMING_AND_PUBLIC_RESPONSE"], F["SYSTEM_LEVEL"]
    cid, case = new_case("Camp Fire")
    stype = {r["id"]: r["source_type"] for r in db.q("SELECT id, source_type FROM sources WHERE case_id=?", (cid,))}
    pmap_src = {p["id"]: p["source_id"] for p in db.q("SELECT id, source_id FROM passages WHERE case_id=?", (cid,))}

    diag = []
    _, _, _, per_var = coding.build_batches(cid, [mf, sl], settings, diag)
    media_sel = [p for p in per_var[mf["name"]] if stype[pmap_src[p]] == "media"]
    check("1 media framing gets news passages even though report passages match its words better", len(media_sel) == 3,
          per_var[mf["name"]])
    saved = dict(coding.SOURCE_TYPE_PREFERENCE)
    coding.SOURCE_TYPE_PREFERENCE.clear()
    try:
        _, _, _, plain = coding.build_batches(cid, [mf, sl], settings)
    finally:
        coding.SOURCE_TYPE_PREFERENCE.update(saved)
    check("2 without the preference the news passages were not chosen (the gap this fixes)",
          not [p for p in plain[mf["name"]] if stype[pmap_src[p]] == "media"], plain[mf["name"]])
    check("3 a variable without a preference is selected exactly as before", per_var[sl["name"]] == plain[sl["name"]])
    from collections import Counter
    check("4 at most 3 passages from one source still", max(Counter(pmap_src[p] for p in per_var[mf["name"]]).values()) <= 3)
    check("5 still k passages in total", len(per_var[mf["name"]]) == len(plain[mf["name"]]))
    check("6 diagnostics say 'selected (preferred source type)'",
          sum(d["why"] == "selected (preferred source type)" for d in diag if d["variable"] == mf["name"]) == 3)
    cid2, _ = new_case("Carr Fire", media=False)
    _, _, _, a = coding.build_batches(cid2, [mf], settings)
    coding.SOURCE_TYPE_PREFERENCE.clear()
    try:
        _, _, _, b = coding.build_batches(cid2, [mf], settings)
    finally:
        coding.SOURCE_TYPE_PREFERENCE.update(saved)
    check("7 a case without preferred sources is selected as before", a == b)
    check("8 the mapping names only codebook variables and known source types",
          set(coding.SOURCE_TYPE_PREFERENCE) <= set(F) and all(
              set(v) <= {"aar", "government", "regulatory", "legislative", "legal", "media", "ngo_technical", "academic"}  # + legal (D-090)
              for v in coding.SOURCE_TYPE_PREFERENCE.values()))

    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("FAILED:\n  " + "\n  ".join(FAIL))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
