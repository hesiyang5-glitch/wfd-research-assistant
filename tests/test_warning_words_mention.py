"""D-105 / D-106 / D-107: case #38 (West Virginia floods, 2016) offline reconstruction. Run:
    python -m tests.test_warning_words_mention
- D-105: warning-system variables also search with the hazard's warning words, so an NWS passage "issued a flash flood
  watch" becomes a candidate for SYSTEM_INVOLVED / ALERTING_AUTHORITY_NAME.
- D-106: passages from general (background) or very long sources fill a place only when they mention the incident.
- D-107: prompt rule 9 (code the issued warning when no failure is documented), new prompt version."""
from __future__ import annotations

import time

import tests.test_model_rows as base

check, PASS, FAIL = base.check, base.PASS, base.FAIL

GENERIC = ("FEMA added more than 200 agencies to the list of state, local, territorial and tribal alerting authorities "
           "with access to the Integrated Public Alert and Warning System IPAWS, WEA and EAS platform software {i}.")
PLAN = ("Alerting authority platform: the county mass notification system, wireless emergency alert and emergency "
        "alert system are the official public alerting system used by the emergency management agency {i}.")
PLAN_2016 = ("In June 2016 flooding in Kanawha County destroyed homes; the alerting authority and emergency management "
             "agency opened shelters in Clendenin.")
NWS = ["The first watches hit the streets early Wednesday morning, June 22. RLX issued a flash flood watch at 4:26 am "
       "for the northern half of its county warning area.",
       "The Charleston forecast office began issuing flash flood warnings as heavy rain moved over Kanawha County.",
       "Rainfall totals of 8 to 10 inches fell in less than 12 hours in Greenbrier County."]


def main():
    from app import coding, db, server
    db.conn()
    server.bootstrap_schema()
    F = {f["name"]: f for f in coding.active_schema()["fields"]}

    cid = server.create_case({"name": "West Virginia Floods", "location": "Kanawha County, Clendenin, WV",
                              "date_text": "6/23/2016"}, {}, None, "search_only", start=False)["id"]

    def src(title, stype, label, texts):
        sid = db.insert("sources", {"case_id": cid, "url": f"https://{title}.x/", "final_url": f"https://{title}.x/",
                                    "title": title, "fetch_status": "ok", "relevance_status": "relevant",
                                    "excluded": 0, "origin": "search", "source_type": stype,
                                    "incident_label": label, "retrieved_at": time.time()})
        for i, t in enumerate(texts):
            db.insert("passages", {"id": f"S{sid}-P{i + 1}", "case_id": cid, "source_id": sid, "seq": i + 1,
                                   "page": 1, "para": i + 1, "text": t})
        return sid
    hearing = src("senate-fema-hearing", "government", "this_incident",
                  [GENERIC.format(i=i) for i in range(90)])  # long, labelled this incident, generic passages
    plan = src("hazard-mitigation-plan", "government", "background",
               [PLAN.format(i=i) for i in range(40)] + [PLAN_2016])
    nws = src("nws-summary-report", "government", "this_incident", NWS)
    news = src("news", "media", "this_incident",
               ["West Virginia flooding killed 23 people in June 2016, the governor said, as Clendenin was underwater."])
    src_of = {p["id"]: p["source_id"] for p in db.q("SELECT id, source_id FROM passages WHERE case_id=?", (cid,))}
    settings = {**coding.DEFAULT_SETTINGS}

    # D-105
    crow = db.q1("SELECT * FROM cases WHERE id=?", (cid,))
    ww = coding.hazard_warning_words(crow)
    check("1 flood case gets flood warning words", "flash flood watch" in ww and "forecast office" in ww, ww)
    check("2 a tornado case gets tornado words, not flood words",
          "tornado warning" in coding.hazard_warning_words({"name": "Belton tornado notification"})
          and "flash flood" not in coding.hazard_warning_words({"name": "Belton tornado notification"}))
    check("3 general warning words are always added", coding.GENERAL_WARNING_WORDS in coding.hazard_warning_words({"name": "x"}))

    diag = []
    fields = [F["SYSTEM_INVOLVED"], F["ALERTING_AUTHORITY_NAME"], F["HARM_LOSS_INDICATORS"],
              F["REGULATORY_OR_POLICY_FRAMEWORK"]]
    _, _, _, per = coding.build_batches(cid, fields, settings, diag)
    for v in ("SYSTEM_INVOLVED", "ALERTING_AUTHORITY_NAME"):
        got = [p for p in per[v] if src_of[p] == nws]
        check(f"4 {v}: the NWS 'issued a flash flood watch' passage is selected", f"S{nws}-P1" in got, per[v])
    # D-106
    for v in ("SYSTEM_INVOLVED", "ALERTING_AUTHORITY_NAME", "HARM_LOSS_INDICATORS"):
        bad = [p for p in per[v] if src_of[p] == hearing]
        check(f"5 {v}: no generic passage from the long hearing transcript", not bad, bad)
        plan_sel = [p for p in per[v] if src_of[p] == plan]
        check(f"6 {v}: from the background plan only the passage that mentions 2016 + Kanawha",
              set(plan_sel) <= {f"S{plan}-P41"}, plan_sel)
    check("7 HARM_LOSS: the news passage with the deaths is selected", f"S{news}-P1" in per["HARM_LOSS_INDICATORS"])
    reg = [p for p in per["REGULATORY_OR_POLICY_FRAMEWORK"] if src_of[p] == plan]
    check("8 context variable may still use the background plan's general passages", len(reg) >= 1, per["REGULATORY_OR_POLICY_FRAMEWORK"])
    whys = {d["why"] for d in diag if not d["selected"]}
    check("9 diagnostics say why a passage was left out", any("does not mention the incident" in w for w in whys), whys)
    # the filter itself
    t = coding.incident_mention_terms(crow)
    check("10 year + place mentions the incident", coding.passage_mentions_incident("Kanawha County, June 2016", t))
    check("11 place without year does not", not coding.passage_mentions_incident("Kanawha County mitigation plan", t))
    check("12 year without place / name does not", not coding.passage_mentions_incident("FEMA budget 2016 for Vermont", t))
    check("13 a case without a year is not filtered",
          coding.incident_mention_terms({"name": "Some alert", "location": "Denver, CO", "date_text": ""}) is None
          and coding.passage_mentions_incident("anything", None))
    with_alias = coding.incident_mention_terms({"name": "West Virginia Floods", "location": "Kanawha County, WV",
                                                "date_text": "2016", "aliases": "Thousand-year flood"})
    check("14 an alias alone mentions the incident", coding.passage_mentions_incident("the thousand-year flood", with_alias))
    # spec / snapshot record the change
    spec = db.q1("SELECT * FROM analysis_specs WHERE id=?", (coding.analysis_spec("cb", settings),))
    check("15 analysis version records D-105/D-106", '"warning_words"' in spec["batching_json"]
          and '"incident_mention_filter"' in spec["batching_json"])
    # D-107
    check("16 prompt rule 9 present and new prompt version",
          "Issued warning:" in coding.PROMPT_RULES and "never creates a failure" in coding.PROMPT_RULES
          and coding.PROMPT_VERSION == "wfd-prompt-2026-12-10")
    check("17 both providers share rule 9 (Claude JSON and structured prompts)",
          "Issued warning:" in coding.SYSTEM_PROMPT and "Issued warning:" in coding.STRUCTURED_SYSTEM_PROMPT)
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("FAILED:\n  " + "\n  ".join(FAIL))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
