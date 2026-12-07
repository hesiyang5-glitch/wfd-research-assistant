"""D-093: the incident check accepts a headline quote for "this incident"; earlier results are repaired for free.
Offline: a temporary SQLite database, no network, no model."""
from __future__ import annotations

import json
import os
import tempfile
import time

os.environ.setdefault("WFD_DATA_DIR", tempfile.mkdtemp(prefix="wfd-titleq-"))

from app import db, incident_check as ic  # noqa: E402

FAILS, PASSES = [], []


def check(name, ok, detail=""):
    (PASSES if ok else FAILS).append(name)
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f" — {detail}"))


TITLE = "Mistaken message on tsunami danger sent to thousands in Bay Area, highlighting region's messy response"
BODY = "After someone likely mistakenly read the wrong message from the tsunami center website, the department double-checked."


def reply(label, quote, sid=1):
    return json.dumps({"results": [{"source": f"S{sid}", "label": label, "quote": quote, "reason": "r"}]})


def main():
    batch = [{"id": 1}]
    ex = {1: BODY}
    ti = {1: TITLE}
    head = "Mistaken message on tsunami danger sent to thousands in Bay Area"
    check("this_incident with a headline quote is kept", ic.parse_reply(reply("this_incident", head), batch, ex, ti)[1]["label"]
          == "this_incident")
    check("this_incident with a body quote is kept", ic.parse_reply(reply("this_incident", "mistakenly read the wrong message"),
                                                                   batch, ex, ti)[1]["label"] == "this_incident")
    r = ic.parse_reply(reply("this_incident", "a sentence that is nowhere at all"), batch, ex, ti)[1]
    check("invented quote still becomes unsure", r["label"] == "unsure" and r["reason"].startswith(ic.NO_QUOTE), r)
    check("without titles (old callers) the headline is not accepted",
          ic.parse_reply(reply("this_incident", head), batch, ex)[1]["label"] == "unsure")
    check("different_incident still needs a body quote (title not enough to exclude)",
          ic.parse_reply(reply("different_incident", head), batch, ex, ti)[1]["label"] == "unsure")
    check("very short quote not accepted", ic.parse_reply(reply("this_incident", "Bay"), batch, ex, ti)[1]["label"] == "unsure")

    # cached result made before the fix → read as this_incident, no request
    old = {"label": "unsure", "other": "", "quote": head, "reason": ic.NO_QUOTE + "Directly describes the erroneous post."}
    rep = ic.title_repair(old, TITLE)
    check("cached pre-fix result repaired", rep["label"] == "this_incident" and rep["reason"].startswith("(quote is the document's title)"), rep)
    check("cached unsure for another reason untouched", ic.title_repair({**old, "reason": "no readable answer"}, TITLE)["label"] == "unsure")
    check("cached unsure whose quote is not the title untouched", ic.title_repair({**old, "quote": "something else entirely"}, TITLE)
          ["label"] == "unsure")

    # stored labels repaired in the database
    cid = db.insert("cases", {"name": "Tsunami Warning and Erroneous All-Clear", "location": "San Mateo County, California",
                              "date_text": "2024-12-05", "known_links": "", "aliases": "", "status": "new",
                              "identity_json": "{}", "settings_json": "{}", "created_at": time.time(), "updated_at": time.time()})

    def src(note, quote, title=TITLE, label="unsure"):
        return db.insert("sources", {"case_id": cid, "url": f"https://x.test/{time.time_ns()}", "title": title,
                                     "fetch_status": "ok", "origin": "manual_url", "relevance_status": "irrelevant",
                                     "excluded": 0, "n_passages": 1, "incident_label": label, "incident_note": note,
                                     "incident_quote": quote, "incident_model": "claude-haiku-5-5"})

    a = src(ic.NO_QUOTE + "Directly describes the erroneous post.", head)
    b = src("Only general tsunami preparedness advice.", head)                   # unsure for another reason
    c = src(ic.NO_QUOTE + "x", "a quote found nowhere")                         # quote not in title
    d = src("set by reviewer: unsure", head, label="unsure")                     # reviewer's own label
    logs = []
    fixed = ic.repair_title_quotes(cid, lambda lv, m: logs.append(m))
    ra = db.q1("SELECT * FROM sources WHERE id=?", (a,))
    check("repair: only the headline-quote source changes", fixed == [a], fixed)
    check("repair: label this_incident, note says title, quote kept",
          ra["incident_label"] == "this_incident" and ra["incident_note"].startswith("(quote is the document's title)")
          and ra["incident_quote"] == head, dict(ra))
    check("repair: a low word score is rescued to relevant (as for any this-incident source)", ra["relevance_status"] == "relevant")
    check("repair: others untouched", all(db.q1("SELECT incident_label FROM sources WHERE id=?", (i,))["incident_label"] == "unsure"
                                          for i in (b, c, d)))
    check("repair is logged", logs and "S%d" % a in logs[0], logs)
    check("repair runs once (second call changes nothing)", ic.repair_title_quotes(cid) == [])

    print(f"\n{len(PASSES)} passed, {len(FAILS)} failed")
    if FAILS:
        raise SystemExit("FAILED: " + str(FAILS))


if __name__ == "__main__":
    main()
