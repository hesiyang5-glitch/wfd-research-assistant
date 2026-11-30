"""D-057: batch entry of cases. Run:  python -m tests.test_batches
Offline: parsing (paste / CSV / XLSX), creation with shared choices, batch overview, Analyze whole batch eligibility,
combined export, migration; then a browser click-through (Playwright) on a local server without search or model keys."""
from __future__ import annotations

import base64
import io
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="wfdbt_"))
os.environ["WFD_DATA_DIR"] = str(TMP / "data")
for k in ("ANTHROPIC_API_KEY", "TAVILY_API_KEY", "BRAVE_API_KEY", "OPENAI_API_KEY", "OPENAI_BASE_URL", "WFD_TEST_FIXTURE",
          "EMBEDDING_MODEL"):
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


class H:
    user = "researcher1"


def main():
    import openpyxl
    from app import batches, db, jobs, research, server
    from app import migrations

    db.conn()
    server.bootstrap_schema()

    print("[1] Reading pasted rows and files (preview creates nothing)")
    tsv = ("Incident\tLocation\tDate\tAliases\n"
           "Marshall Fire\tBoulder County, Colorado\t2021-12-30\tMarshall wildfire\n"
           "Camp Fire\tButte County, California\t2018-11-08\t\n"
           "\tNowhere\t2020\t\n"
           "Marshall Fire\tBoulder County, Colorado\t2021-12-30\t\n")
    r = batches.parse_rows(tsv)
    check("1 pasted Excel rows (tab-separated) with a header row are read by column name",
          r["header_detected"] and [x["name"] for x in r["rows"]][:2] == ["Marshall Fire", "Camp Fire"]
          and r["rows"][0]["aliases"] == "Marshall wildfire" and r["rows"][1]["location"] == "Butte County, California", r)
    check("2 a row without an incident name is flagged, not created", "incident name is missing" in r["rows"][2]["problems"])
    check("3 a repeated incident/place/date is flagged as a duplicate of the earlier line",
          any("same incident, place and date as line 2" in p for p in r["rows"][3]["problems"]))
    check("4 counts: 2 ready, 2 with problems", r["n_ok"] == 2 and r["n_bad"] == 2, (r["n_ok"], r["n_bad"]))
    r2 = batches.parse_rows("Ahr valley flood,Rhineland-Palatinate Germany,2021-07-14\nHawaii missile alert,Hawaii,2018-01-13\n")
    check("5 CSV without a header: name, location, date in that order",
          not r2["header_detected"] and r2["rows"][1]["name"] == "Hawaii missile alert" and r2["rows"][1]["date_text"] == "2018-01-13")
    r3 = batches.parse_rows("Event Name,Place,When,Notes\nTexas floods,\"Kerr County, Texas\",July 2025,camp\n")
    check("6 common header words are recognised (Event Name / Place / When / Notes) and quoted commas kept",
          r3["header_detected"] and r3["rows"][0]["location"] == "Kerr County, Texas" and r3["rows"][0]["details"] == "camp", r3)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Incident", "Location", "Date"])
    import datetime as dt
    ws.append(["Marshall Fire", "Boulder County, Colorado", dt.date(2021, 12, 30)])
    ws.append([None, None, None])
    ws.append(["Camp Fire", "Butte County, California", "2018-11-08"])
    buf = io.BytesIO(); wb.save(buf)
    r4 = batches.parse_rows(filename="cases.xlsx", data_b64=base64.b64encode(buf.getvalue()).decode())
    check("7 an uploaded .xlsx is read; Excel dates become YYYY-MM-DD; empty rows skipped",
          [x["name"] for x in r4["rows"]] == ["Marshall Fire", "Camp Fire"] and r4["rows"][0]["date_text"] == "2021-12-30", r4)
    r5 = batches.parse_rows(filename="cases.csv", data_b64=base64.b64encode("Incident,Location,Date\nA,B,2020\n".encode("utf-8-sig")).decode())
    check("8 an uploaded .csv (with Excel's BOM) is read", r5["rows"][0]["name"] == "A" and r5["header_detected"])
    try:
        batches.parse_rows(filename="cases.pdf", data_b64=base64.b64encode(b"x").decode())
        ok = False
    except ValueError as e:
        ok = "unsupported file type" in str(e)
    check("9 other file types are refused with a clear message", ok)
    # D-059: owner's real paste (no header): Incident | State | County | Date
    own = batches.parse_rows("Campfire\tCA\tButte County\t11/8/2018\n"
                             "Texas Hill Country Floods (Kerr County)\tTX\tKerr County\t7/4/2025\n"
                             "Northern California Tubb Wildfires\tCA\tSonoma County\t10/8/2017\n")
    o = own["rows"]
    check("10a no header, Incident|State|County|Date: the date comes from the date column, not the County column",
          [x["date_text"] for x in o] == ["11/8/2018", "7/4/2025", "10/8/2017"], [x["date_text"] for x in o])
    check("10b state and county are joined into one location (code last), nothing lands in aliases",
          o[1]["location"] == "Kerr County, TX" and o[0]["location"] == "Butte County, CA" and not any(x["aliases"] for x in o),
          [(x["location"], x["aliases"]) for x in o])
    check("10c the column map is reported for the preview",
          own["column_map"] == {"0": "name", "1": "location", "2": "location", "3": "date_text"}, own.get("column_map"))
    hdr = batches.parse_rows("Incident,State,County,Date,Notes\nCamp Fire,CA,Butte County,2018-11-08,Paradise\n")
    check("10d header with State and County: both kept as one location",
          hdr["rows"][0]["location"] == "Butte County, CA" and hdr["rows"][0]["date_text"] == "2018-11-08"
          and hdr["rows"][0]["details"] == "Paradise", hdr["rows"][0])
    nd = batches.parse_rows("Some flood,Texas,Kerr County\nOther fire,CA,July 2020\n")
    check("10e a row with no year is warned about (search may ask which incident), not blocked",
          "may stop and ask" in (nd["rows"][0].get("warning") or "") and not nd["rows"][0]["problems"]
          and "may stop and ask" not in (nd["rows"][1].get("warning") or ""), nd["rows"])
    lk = batches.parse_rows("Fire A\tCA\t2018\thttps://example.org/a\nFire B\tOR\t2019\thttps://example.org/b\n")
    check("10f a links column is recognised as links", lk["rows"][0]["known_links"] == "https://example.org/a"
          and lk["rows"][0]["date_text"] == "2018", lk["rows"][0])
    # D-060: tabs lost on the way (owner's second paste arrived as single spaces)
    sp = batches.parse_rows("Campfire CA Butte County 11/8/2018\nTexas Hill Country Floods (Kerr County) TX Kerr County 7/4/2025\n")
    check("10g one column only: the trailing date becomes the date, and a notice explains the lost tabs (not blocking)",
          [x["date_text"] for x in sp["rows"]] == ["11/8/2018", "7/4/2025"] and sp["notices"] and "tab" in sp["notices"][0]
          and not sp["issues"] and sp["n_ok"] == 2, sp)
    sp2 = batches.parse_rows("Campfire    CA    Butte County    11/8/2018\nTubbs Fire   CA   Sonoma County   10/8/2017\n")
    check("10h columns separated by several spaces are recognised like tabs",
          sp2["rows"][0]["location"] == "Butte County, CA" and sp2["rows"][1]["date_text"] == "10/8/2017"
          and not sp2["notices"], sp2["rows"])
    da = batches.parse_rows("Texas Blue Alert\tTX\t-\t-\t10/4/2024\nTsunami warning\t-\t-\t-\t2/6/2018\n")
    check("10j placeholder dashes are not kept as places", da["rows"][0]["location"] == "TX" and da["rows"][1]["location"] == "",
          [x["location"] for x in da["rows"]])
    # D-061: the owner's standing layout Incident | State | County | City | Date
    of = batches.parse_rows("Marshall Fire\tCO\tBoulder County\tSuperior, Louisville\t12/30/2021\n"
                            "Mississippi Freeze\tMS\tMulti-County\tMulti-City\t1/23/2026\n"
                            "Snowmageddon\tCA\tSan Bernardino County\tBig Bear Lake; Crestline; Wrightwood\t2/23/2023\n"
                            "ShakeAlert False Alert\tNV\tCarson City\tCarson City\t12/4/2025\n"
                            "2021 Texas Amber Alert (Chucky)\tTX\t-\t-\t1/29/2021\n")
    ofr = of["rows"]
    check("10k owner layout: places most specific first, state code last",
          ofr[0]["location"] == "Superior, Louisville, Boulder County, CO" and ofr[0]["date_text"] == "12/30/2021", ofr[0])
    check("10l extent words (Multi-County / Multi-City) leave the location and are kept as background details",
          ofr[1]["location"] == "MS" and "Extent: Multi-County" in ofr[1]["details"] and "Multi-City" in ofr[1]["details"], ofr[1])
    check("10m a list of 3+ places leaves the location and is kept as background details",
          ofr[2]["location"] == "San Bernardino County, CA" and ofr[2]["details"].startswith("Places: Big Bear Lake"), ofr[2])
    check("10n a repeated place is written once; dashes dropped",
          ofr[3]["location"] == "Carson City, NV" and ofr[4]["location"] == "TX" and ofr[4]["details"] == "", ofr[3:5])
    one = batches.parse_rows("Incident,Location,Date\nTexas floods,\"Kerr County, Texas, USA\",2025\n")
    check("10o a single Location column is kept exactly as written", one["rows"][0]["location"] == "Kerr County, Texas, USA",
          one["rows"][0])
    check("10i ordinary CSV and tab pastes get no lost-tab notice", not own["notices"] and not r2["notices"])
    big = batches.parse_rows("\n".join(f"Case {i},Place,2020" for i in range(101)))
    check("10 more than 100 rows is reported", big["issues"] and "at most 100" in big["issues"][0])
    check("11 preview created nothing", db.q1("SELECT COUNT(*) n FROM cases")["n"] == 0
          and db.q1("SELECT COUNT(*) n FROM batches")["n"] == 0)

    print("\n[2] Creating a batch")
    rows = [x for x in r["rows"] if not x["problems"]]
    out = server.api_new_batch(H(), {"name": "Spring fires", "rows": rows, "run_mode": "search_only", "start": True,
                                     "settings": {"budget_usd": 8, "max_fetch": 40}})
    cs = db.q("SELECT * FROM cases WHERE batch_id=? ORDER BY id", (out["id"],))
    check("12 one ordinary case per row, linked to the batch", out["n_cases"] == 2 and len(cs) == 2
          and [c["name"] for c in cs] == ["Marshall Fire", "Camp Fire"])
    st = [json.loads(c["settings_json"]) for c in cs]
    check("13 the form's shared choices are copied into every case (run mode, budget, reading limit)",
          all(s_["run_mode"] == "search_only" and s_["budget_usd"] == 8 and s_["max_fetch"] == 40 for s_ in st), st[0])
    js = [db.q1("SELECT * FROM jobs WHERE case_id=?", (c["id"],)) for c in cs]
    check("14 each case gets its own queued research job (Search only)",
          all(j and j["status"] == "queued" and json.loads(j["params_json"]).get("search_only") for j in js), js)
    b = db.q1("SELECT * FROM batches WHERE id=?", (out["id"],))
    check("15 the batch records its name, creator, run mode and settings",
          b["name"] == "Spring fires" and b["created_by"] == "researcher1" and b["run_mode"] == "search_only"
          and json.loads(b["settings_json"])["budget_usd"] == 8)
    check("16 a duplicate of an existing case is now warned about in a new preview",
          "already exists" in (batches.parse_rows(tsv)["rows"][0].get("warning") or ""))
    try:
        server.api_new_batch(H(), {"name": "x", "rows": rows, "run_mode": "search_analyze", "mode": "openai_only"})
        ok = False
    except server.ApiError as e:
        ok = e.status == 400
    n_after = db.q1("SELECT COUNT(*) n FROM batches")["n"]
    check("17 an unavailable model choice is refused before anything is created", ok and n_after == 1, n_after)
    for bad, why in (({"rows": []}, "no rows"), ({"rows": [{"name": f"c{i}"} for i in range(101)]}, "at most 100"),
                     ({"rows": rows, "settings": {"budget_usd": float("inf")}}, "limit")):
        try:
            server.api_new_batch(H(), {"run_mode": "search_only", **bad})
            ok = False
        except server.ApiError as e:
            ok = e.status == 400
        except Exception:  # noqa: BLE001
            ok = False
        check(f"18 refused, nothing created: {why}", ok and db.q1("SELECT COUNT(*) n FROM batches")["n"] == 1)
    single = server.api_new_case(H(), {"name": "Single case", "run_mode": "search_only", "start": False})
    check("19 the single-case form still works and is not in any batch",
          db.q1("SELECT batch_id FROM cases WHERE id=?", (single["id"],))["batch_id"] is None)

    print("\n[3] Batch page data, case link back, Analyze whole batch")
    ov = server.api_batch(H(), str(out["id"]))
    check("20 batch overview: each case with job status, sources, spent and cap; status counts",
          ov["n_cases"] == 2 and ov["counts"].get("queued") == 2 and all("spent_usd" in c and c["budget_usd"] == 8 for c in ov["cases"]))
    lst = server.api_batches(H())
    check("21 batch list for the Cases page (without per-case detail)", lst and lst[0]["id"] == out["id"] and "cases" not in lst[0])
    check("22 a case page knows its batch (for the link back)",
          server.api_case(H(), str(cs[0]["id"]))["batch"] == {"id": out["id"], "name": "Spring fires"})
    for j in js:  # finish the search jobs without running them
        db.update("jobs", j["id"], {"status": "done"})
    research.ingest_manual(cs[0]["id"], "text", {"title": "Marshall Fire note",
                                                   "text": "During the Marshall Fire in Boulder County, Colorado on December 30, 2021 "
                                                           "the county sent alerts late. " * 20})
    res = server.api_batch_analyze(H(), str(out["id"]), {})
    check("23 Analyze whole batch: cases with source text are queued (recode), cases without text are skipped and named",
          [x["id"] for x in res["started"]] == [cs[0]["id"]]
          and res["skipped"] and res["skipped"][0]["why"] == "no usable source text yet", res)
    j2 = db.q1("SELECT * FROM jobs WHERE case_id=? ORDER BY id DESC", (cs[0]["id"],))
    check("24 the queued job is an ordinary re-analysis of that case (its own budget applies)",
          j2["kind"] == "recode" and j2["status"] == "queued")
    res2 = server.api_batch_analyze(H(), str(out["id"]), {})
    check("25 a second click does not queue it twice (job already queued)",
          not res2["started"] and any("already queued" in x["why"] for x in res2["skipped"]), res2)
    try:
        server.api_batch_analyze(H(), str(out["id"]), {"mode": "dual_independent"})
        ok = False
    except server.ApiError as e:
        ok = e.status == 400
    check("26 an unavailable model choice for the whole batch is refused, nothing queued", ok)

    print("\n[4] Combined export")
    data = batches.batch_xlsx(out["id"])
    wbx = openpyxl.load_workbook(io.BytesIO(data))
    check("27 workbook sheets: README, Batch_Summary, Case_Rows, Results_Long",
          wbx.sheetnames == ["README", "Batch_Summary", "Case_Rows", "Results_Long"], wbx.sheetnames)
    cr = list(wbx["Case_Rows"].iter_rows(values_only=True))
    from app.export import case_results
    hdr = ["Case #", "Incident"] + [x["raw_header"] for x in case_results(cs[0]["id"])["rows"]]
    check("28 Case_Rows: workbook headers once, then one row per case in order",
          [v or "" for v in cr[0]] == [v or "" for v in hdr] and [x[0] for x in cr[1:]] == [c["id"] for c in cs],
          [x[:2] for x in cr])
    sm = list(wbx["Batch_Summary"].iter_rows(values_only=True))
    check("29 Batch_Summary lists each case with status, sources, spent", len(sm) == 3 and sm[1][1] == "Marshall Fire")
    check("30 README says reviewed values only by default",
          "Human-reviewed values only" in str(list(wbx["README"].iter_rows(values_only=True))))
    u = openpyxl.load_workbook(io.BytesIO(batches.batch_xlsx(out["id"], True)))
    check("31 the unreviewed export says so", "UNREVIEWED" in str(list(u["README"].iter_rows(values_only=True))))

    print("\n[5] Migration")
    import sqlite3
    c2 = sqlite3.connect(str(TMP / "data" / "wfd.sqlite3")) if (TMP / "data" / "wfd.sqlite3").exists() else db.conn()
    cols = [r_[1] for r_ in db.q("PRAGMA table_info(cases)") and [(0, k) for k in db.q1("SELECT * FROM cases").keys()]]
    check("32 cases.batch_id and the batches table exist", "batch_id" in cols
          and db.q1("SELECT name FROM sqlite_master WHERE name='batches'") is not None)
    again = migrations.migrate(db.conn()) if hasattr(db, "conn") else []
    check("33 migration is repeatable (second run changes nothing)", again == [], again)

    print("\n[6] Browser")
    ui_check()
    check("99 no network access attempted (outside local servers)", not NET, NET)
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("FAILED:", FAIL)
    sys.exit(1 if FAIL else 0)


def ui_check():
    port = 8796
    env = {**os.environ, "WFD_DATA_DIR": str(TMP / "ui"), "WFD_PORT": str(port)}
    srv = subprocess.Popen([sys.executable, "-m", "app.server"], cwd=str(ROOT), env=env, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT)
    time.sleep(2.5)
    base = f"http://127.0.0.1:{port}"
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("  SKIP browser test: Playwright not installed")
        srv.terminate()
        return
    try:
        with sync_playwright() as p:
            b = p.chromium.launch()
            pg = b.new_page(viewport={"width": 1400, "height": 950})
            errors = []
            pg.on("pageerror", lambda e: errors.append(str(e)))
            pg.goto(f"{base}/#/")
            pg.wait_for_selector("#entryTabs")
            check("40 New research shows Single case / Batch tabs; Single is the default",
                  pg.is_visible("#f_name") and pg.is_hidden("#batchFields"))
            pg.click("#entryTabs a[data-entry=batch]")
            check("41 Batch tab shows batch name, paste box and file upload; single fields hidden",
                  pg.is_visible("#b_text") and pg.is_visible("#b_file") and pg.is_hidden("#f_name"))
            pg.fill("#b_name", "UI batch")
            pg.fill("#b_text", "Incident\tLocation\tDate\nMarshall Fire\tBoulder County, Colorado\t2021-12-30\n"
                               "Camp Fire\tButte County, California\t2018-11-08\n\tNo name\t2020\n")
            pg.click("#b_previewBtn")
            pg.wait_for_selector("#b_previewBox table")
            prev = pg.inner_text("#b_previewBox")
            check("42 preview table: 2 ready, the row without a name flagged",
                  "Marshall Fire" in prev and "Camp Fire" in prev and ("2" in prev) and
                  ("incident name is missing" in prev), prev[:300])
            check("43 Start button names the number of cases", "2" in pg.inner_text("#startBtn"), pg.inner_text("#startBtn"))
            pg.goto(f"{base}/#/cases"); pg.wait_for_timeout(400)
            pg.goto(f"{base}/#/"); pg.wait_for_selector("#entryTabs"); pg.wait_for_timeout(500)
            check("44 batch entries are kept when visiting another page (D-056): Batch tab, name and rows restored",
                  pg.is_visible("#b_text") and pg.input_value("#b_name") == "UI batch" and "Camp Fire" in pg.input_value("#b_text"))
            pg.click("#startBtn")
            pg.wait_for_selector("#cbOk")
            dlg = pg.inner_text(".modal")
            check("45 confirmation shows the number of cases, per-case cap and the whole-batch ceiling",
                  "2" in dlg and ("hard ceiling" in dlg.lower() or "硬性上限" in dlg), dlg[:400])
            pg.click("#cbOk")
            pg.wait_for_url("**/#/batch/*", timeout=10000)
            pg.wait_for_selector("#batchAnalyzeBtn")
            bt = pg.inner_text("#app")
            check("46 batch page lists both cases with status, and offers Analyze whole batch + batch export",
                  "Marshall Fire" in bt and "Camp Fire" in bt and pg.is_visible("#batchAnalyzeBtn")
                  and pg.locator("a[href$='/export']").count() >= 1)
            pg.goto(f"{base}/#/cases"); pg.wait_for_selector("tr[data-batch]")
            check("47 Cases page shows the batch as one group (not its cases one by one)",
                  pg.locator("tr[data-batch]").count() == 1 and "UI batch" in pg.inner_text("#app")
                  and pg.locator("tr[data-id]").count() == 0)
            pg.click("tr[data-batch]")
            pg.wait_for_selector("tr[data-id]")
            pg.click("tr[data-id] >> nth=0")
            pg.wait_for_selector("#tabBody")
            pg.wait_for_timeout(500)
            check("48 a case opens the normal case pages, with a link back to its batch",
                  pg.locator("a[href^='#/batch/']").count() >= 1 and pg.locator(".tabs a").count() >= 5)
            pg.goto(f"{base}/#/"); pg.wait_for_selector("#entryTabs"); pg.wait_for_timeout(400)
            check("49 after starting, the form is empty again", pg.input_value("#b_text") == "" and pg.input_value("#f_name") == "")
            check("50 no script errors", not errors, errors)
            b.close()
    finally:
        srv.terminate()


if __name__ == "__main__":
    main()
