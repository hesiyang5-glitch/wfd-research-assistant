"""D-094: SUMMARY's evidence search also uses the incident's own name / "what happened" / aliases, so the source that
describes the named event (case #78: the mistaken all-clear message) is chosen. Offline. Run:
python -m tests.test_summary_query"""
from __future__ import annotations

import time

import tests.test_model_rows as base

check, PASS, FAIL = base.check, base.PASS, base.FAIL


def main():
    from app import coding, db, server
    db.conn()
    server.bootstrap_schema()
    F = {f["name"]: f for f in coding.active_schema()["fields"]}
    summ, ft = F["SUMMARY"], F["FAILURE_TYPE"]
    cid = server.create_case({"name": "Tsunami Warning and Erroneous All-Clear", "location": "San Mateo County, CA",
                              "date_text": "2024-12-05"}, {}, None, "search_only", start=False)["id"]

    def src(title, texts):
        sid = db.insert("sources", {"case_id": cid, "url": f"https://{title}.x/", "final_url": f"https://{title}.x/",
                                    "title": title, "fetch_status": "ok", "relevance_status": "relevant", "excluded": 0,
                                    "origin": "search", "source_type": "media", "incident_label": "this_incident",
                                    "retrieved_at": time.time()})
        for i, t in enumerate(texts):
            db.insert("passages", {"id": f"S{sid}-P{i + 1}", "case_id": cid, "source_id": sid, "seq": i + 1, "page": 1,
                                   "para": i + 1, "text": t})
        return sid
    # many sources written like a summary (narrative, circumstances, consequences) but about the forum afterwards
    for n in range(8):
        src(f"forum{n}", [f"A concise narrative of the circumstances and consequences: residents at the forum discussed "
                          f"the response, the nature of the warning and lessons learned {n}.{j}" for j in range(3)])
    key = src("chronicle", ["The county posted an erroneous all-clear saying there was no tsunami warning while the "
                            "warning was still in effect; the mistaken message reached thousands."])

    def chosen(fields):
        _, _, _, per = coding.build_batches(cid, fields, {**coding.DEFAULT_SETTINGS})
        return per
    src_of = {p["id"]: p["source_id"] for p in db.q("SELECT id, source_id FROM passages WHERE case_id=?", (cid,))}
    per = chosen([summ, ft])
    check("1 SUMMARY's evidence includes the source describing the named event", any(src_of[p] == key for p in per["SUMMARY"]),
          per["SUMMARY"])
    saved = coding.INCIDENT_QUERY_VARS
    coding.INCIDENT_QUERY_VARS = ()
    try:
        old = chosen([summ])
    finally:
        coding.INCIDENT_QUERY_VARS = saved
    check("2 before the fix it was left out (reproduces #78)", not any(src_of[p] == key for p in old["SUMMARY"]), old["SUMMARY"])
    check("3 only SUMMARY's search changes (FAILURE_TYPE same as without the fix)",
          coding.INCIDENT_QUERY_VARS == ("SUMMARY",))
    db.update("cases", cid, {"details": "county sent a mistaken all-clear message"})
    check("4 the researcher's 'what happened' text is used too", any(src_of[p] == key for p in chosen([summ])["SUMMARY"]))
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("FAILED:\n  " + "\n  ".join(FAIL))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
