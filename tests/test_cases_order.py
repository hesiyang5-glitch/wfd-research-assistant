"""D-098: the Cases list is ordered by latest activity (a case run again moves to the top) and shows the run number.
Offline. Run:  python -m tests.test_cases_order"""
from __future__ import annotations

import os
import subprocess
import sys
import time
import urllib.request

import tests.test_model_rows as base  # temp data dir, network guard

check, PASS, FAIL = base.check, base.PASS, base.FAIL
ROOT, TMP = base.ROOT, base.TMP


class H:
    user = "coder1"


def main():
    from app import db, server
    db.conn()
    server.bootstrap_schema()

    def mk(name):
        return server.create_case({"name": name, "location": "CO", "date_text": "2025-01-01"}, {}, None, "search_only",
                                  start=False)["id"]
    a = mk("Alpha Flood")
    time.sleep(0.01)
    b = mk("Bravo Fire")
    time.sleep(0.01)
    c = mk("Charlie Storm")
    now = time.time()

    def job(cid, kind, at):
        db.insert("jobs", {"case_id": cid, "kind": kind, "status": "done", "created_at": at, "updated_at": at})
    job(a, "research", now + 1)
    job(b, "research", now + 2)
    job(c, "research", now + 3)
    ids = [x["id"] for x in server.api_cases(H())]
    check("1 newest first when each case ran once", ids[:3] == [c, b, a], ids)
    job(a, "recode", now + 10)  # the oldest case is analysed again
    rows = server.api_cases(H())
    ids = [x["id"] for x in rows]
    check("2 a case run again moves to the top", ids[0] == a, ids)
    ra = next(x for x in rows if x["id"] == a)
    check("3 run number counts research + re-coding runs", ra["n_runs"] == 2 and ra["n_research_runs"] == 1
          and ra["n_recode_runs"] == 1, ra)
    check("4 last run time recorded", abs((ra["last_run_at"] or 0) - (now + 10)) < 1e-3)
    d = mk("Delta Quake")  # created now, never run → still ordered by its creation time
    ids = [x["id"] for x in server.api_cases(H())]
    check("5 a new case without runs sits by its creation time", ids.index(d) > ids.index(a), ids)
    bid = db.insert("batches", {"name": "Batch A", "created_at": time.time()})
    db.update("cases", c, {"batch_id": bid})
    db.insert("usage", {"case_id": a, "kind": "model", "cost_usd": 1.25, "at": time.time()})
    db.insert("usage", {"case_id": a, "kind": "search", "cost_usd": 0.25, "at": time.time()})
    db.insert("usage", {"case_id": c, "kind": "model", "cost_usd": 0.4, "at": time.time()})
    sp = server.api_spending(H())
    check("6a spending: per case total of all runs, highest first", sp["cases"][0]["id"] == a and sp["cases"][0]["spent_usd"] == 1.5, sp["cases"][:2])
    check("6b spending: batch total and grand total", sp["batches"] == [{"id": bid, "name": "Batch A", "spent_usd": 0.4, "n_cases": 1}]
          and abs(sp["total_usd"] - 1.9) < 1e-9, sp)
    server.api_delete_case(H(), str(b))
    check("6 deleted cases still listed separately", [x["id"] for x in server.api_cases(H(), query={"deleted": ["1"]})] == [b])

    print("[browser]")
    port = 8799
    env = {**os.environ, "WFD_PORT": str(port)}
    env.pop("WFD_PASSWORD", None)
    srv = subprocess.Popen([sys.executable, "-m", "app.server"], cwd=str(ROOT), env=env, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT)
    try:
        for _ in range(60):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=1)
                break
            except Exception:
                time.sleep(0.5)
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            br = p.chromium.launch()
            pg = br.new_page(viewport={"width": 1400, "height": 900})
            errors = []
            pg.on("pageerror", lambda e: errors.append(str(e)))
            pg.goto(f"http://127.0.0.1:{port}/#/cases")
            pg.wait_for_selector("tr.click[data-id]")
            first = pg.locator("tr.click[data-id]").first
            check("7 the re-run case is the first single-case row", first.get_attribute("data-id") == str(a))
            txt = first.inner_text()
            check("8 its number shows the run (第 2 次 / run 2) and the last run time",
                  ("第 2 次" in txt or "run 2" in txt) and ("最近运行" in txt or "last run" in txt), txt)
            other = pg.locator(f"tr.click[data-id='{d}']").inner_text()
            check("9 a case never run has no run tag", "第 1 次" not in other and "run 1" not in other, other)
            pg.screenshot(path=str(TMP / "cases_order.png"))
            heads = " ".join(pg.locator("th").all_inner_texts())
            check("9b no spending column on the Cases page (batches or cases)", "已花费" not in heads and "Spent" not in heads, heads)
            pg.goto(f"http://127.0.0.1:{port}/#/batch/{bid}")
            pg.wait_for_selector("#mrAll")
            bheads = " ".join(pg.locator("th").all_inner_texts())
            check("9c no spending column on the batch page", "已花费" not in bheads and "Spent" not in bheads, bheads)
            pg.goto(f"http://127.0.0.1:{port}/#/settings")
            pg.wait_for_selector("#spendBox table")
            sb = pg.locator("#spendBox").inner_text()
            check("9d Settings shows the spending table (total, batch, cases)", "1.9" in sb and "Batch A" in sb and "Alpha Flood" in sb, sb)
            pg.locator("#spendBox").scroll_into_view_if_needed()
            pg.screenshot(path=str(TMP / "settings_spending.png"))
            check("10 no JavaScript errors", not errors, errors)
            br.close()
    finally:
        srv.terminate()
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed  (screenshot in {TMP})")
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
