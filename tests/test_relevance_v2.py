"""D-091: relevance score v2 — features, weights, status thresholds, learned words, re-scoring after the incident check.
Offline: a temporary SQLite database, no network, no model."""
from __future__ import annotations

import os
import tempfile
import time

os.environ.setdefault("WFD_DATA_DIR", tempfile.mkdtemp(prefix="wfd-rel2-"))

from app import db, relevance, research  # noqa: E402

FAILS, PASSES = [], []


def check(name, ok, detail=""):
    (PASSES if ok else FAILS).append(name)
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f" — {detail}"))


CASE = {"name": "Tsunami Warning and Erroneous All-Clear", "location": "San Mateo County, California",
        "date_text": "2024-12-05", "details": ""}

THIS = ("On Dec. 5, 2024 San Mateo County residents received a tsunami warning after a magnitude 7.0 earthquake off "
        "Ferndale in Humboldt County.\nIn Half Moon Bay the sheriff ordered an evacuation and the sirens did not sound.")
BACKGROUND = ("A tsunami is a series of long ocean waves. The county tests its coastside sirens on the first Wednesday "
              "of each month. Learn where the hazard zone is before an emergency.")
ARCHIVE = " ".join(f"Board meeting minutes {y} agenda item." for y in range(2001, 2015))


def main():
    # --- date patterns
    dp = relevance.date_patterns("2024-12-05")
    check("ISO date → day patterns match 'Dec. 5'", any(p.search("on dec. 5 the county") for p in dp["day"]))
    check("M/D/YYYY parsed", relevance.date_patterns("1/29/2021")["year"] == "2021"
          and any(p.search("january 29, 2021") for p in relevance.date_patterns("1/29/2021")["day"]))
    check("'December 5, 2024' parsed", any(p.search("12/5/2024") for p in relevance.date_patterns("December 5, 2024")["day"]))

    # --- features
    f = relevance.features(THIS, "Tsunami warning in San Mateo County", "https://x.test/a", CASE)
    check("this-incident text: event date found", f["date"] == 1.0, f)
    check("this-incident text: place + alert words + date in one paragraph", f["together"] == 1.0, f)
    fb = relevance.features(BACKGROUND, "Tsunamis", "https://x.test/b", CASE)
    check("background text: no event date", fb["date"] == 0.0, fb)
    fa = relevance.features(ARCHIVE, "Minutes", "https://x.test/c", CASE)
    check("archive spanning many years flagged", fa["many_years"] == 1.0)
    check("only other years flagged", fa["only_other_years"] == 1.0)
    fr = relevance.features("Road repairs on Highway 1.", "Road repairs bid notice", "https://smcgov.org/bids/road-repairs", CASE)
    check("routine government business flagged", fr["routine"] == 1.0, fr)

    # --- scores and statuses (cold weights: no confirmed sources yet)
    s_this, s_bg = relevance.score(f), relevance.score(fb)
    check("cold: this-incident text is 'relevant'", relevance.status_for(s_this) == "relevant", s_this)
    check("cold: background text below 'relevant'", relevance.status_for(s_bg) != "relevant", s_bg)
    check("cold: archive page lower than background", relevance.score(fa) < s_bg)
    check("cold weights used without learned words", f["_learned_used"] is False)
    check("thresholds as measured (0.5 / 0.08)", relevance.RELEVANT_AT == 0.5 and relevance.UNCERTAIN_AT == 0.08)
    check("explain() names v2", relevance.explain(f).startswith("v2: "))

    # --- learned words
    lt = relevance.learned_terms([THIS, THIS.replace("Half Moon Bay", "Pacifica")], [BACKGROUND])
    check("learned words come from confirmed sources", "ferndale" in lt and "humboldt" in lt, lt)
    check("learned words exclude words common to background", "tsunami" not in lt, lt)
    fl = relevance.features(BACKGROUND, "Tsunamis", "u", CASE, learned=lt)
    check("learned weights used when learned words given", fl["_learned_used"] is True)
    check("explain() names v2+learned", relevance.explain(fl).startswith("v2+learned: "))
    check("learned: background stays below 'relevant'", relevance.score(fl) < relevance.RELEVANT_AT, relevance.score(fl))

    # --- database: assess_relevance + rescore_case
    sch = db.q1("SELECT id FROM schema_versions LIMIT 1")
    cid = db.insert("cases", {**CASE, "known_links": "", "aliases": "", "schema_version_id": sch["id"] if sch else None,
                              "status": "new", "identity_json": "{}", "settings_json": "{}", "created_at": time.time(),
                              "updated_at": time.time()})

    def add(text, title, origin="search", label=None):
        sid = db.insert("sources", {"case_id": cid, "url": f"https://x.test/{time.time_ns()}", "title": title,
                                    "fetch_status": "ok", "origin": origin, "relevance_status": "unchecked",
                                    "excluded": 0, "n_passages": 1, "incident_label": label})
        db.insert("passages", {"id": f"S{sid}-P1", "case_id": cid, "source_id": sid, "seq": 1, "text": text})
        return sid

    a = add(THIS, "Tsunami warning San Mateo", label="this_incident")
    research.assess_relevance(cid, a, THIS)
    ra = db.q1("SELECT * FROM sources WHERE id=?", (a,))
    check("assess_relevance: status relevant, reason keeps v1", ra["relevance_status"] == "relevant"
          and "v1 word score" in ra["relevance_reason"], ra["relevance_reason"])
    up = add("Tsunami safety flyer.", "flyer", origin="upload")
    research.assess_relevance(cid, up, "Tsunami safety flyer.")
    check("researcher-added source never set irrelevant by the score",
          db.q1("SELECT relevance_status FROM sources WHERE id=?", (up,))["relevance_status"] != "irrelevant")
    rv = add(BACKGROUND, "Tsunamis")
    db.update("sources", rv, {"relevance_status": "relevant", "relevance_reason": "set by reviewer: keep"})
    research.assess_relevance(cid, rv, BACKGROUND)
    check("reviewer setting never overwritten", db.q1("SELECT relevance_reason FROM sources WHERE id=?", (rv,))
          ["relevance_reason"].startswith("set by reviewer"))

    check("no learned words with < 2 confirmed sources", relevance.case_learned_terms(cid) == [])
    check("rescore_case does nothing before 2 confirmed sources", research.rescore_case(cid)["rescored"] == 0)
    add(THIS.replace("Half Moon Bay", "Pacifica"), "Tsunami warning Pacifica", label="this_incident")
    add(BACKGROUND + " Siren test.", "Siren test", label="background")
    unl = add(BACKGROUND, "Tsunami hazard zones")
    rep = research.rescore_case(cid)
    check("rescore_case re-scores only unlabelled sources", rep["rescored"] == 2, rep)  # unl + the uploaded flyer
    ru = db.q1("SELECT * FROM sources WHERE id=?", (unl,))
    check("re-scored reason says v2+learned", ru["relevance_reason"].startswith("v2+learned"), ru["relevance_reason"])
    check("labelled source untouched by re-scoring", db.q1("SELECT relevance_reason FROM sources WHERE id=?", (a,))
          ["relevance_reason"] == ra["relevance_reason"])
    check("learned words exclude the scored source itself",
          relevance.case_learned_terms(cid, exclude_sid=a) == [])  # only one other confirmed source left

    print(f"\n{len(PASSES)} passed, {len(FAILS)} failed")
    if FAILS:
        raise SystemExit("FAILED: " + str(FAILS))


if __name__ == "__main__":
    main()
