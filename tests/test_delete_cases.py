"""D-096: Edit → small × deletes a case (moves it to "Deleted cases"; nothing erased; restorable). Offline.
Run:  python -m tests.test_delete_cases"""
from __future__ import annotations

import os
import subprocess
import sys
import time
import urllib.request

import tests.test_model_rows as base  # same offline setup (temp data dir, network guard)

check, PASS, FAIL = base.check, base.PASS, base.FAIL
ROOT, TMP = base.ROOT, base.TMP


class H:
    user = "coder1"


def main():
    from app import db, server
    from app.server import ApiError
    db.conn()
    server.bootstrap_schema()
    cols = [r["name"] for r in db.q("PRAGMA table_info(cases)")]
    check("1 migration adds deleted_at / deleted_by / deleted_batch_id", {"deleted_at", "deleted_by", "deleted_batch_id"} <= set(cols))

    def mk(name):
        return server.create_case({"name": name, "location": "CO", "date_text": "2025-01-01"}, {}, None, "search_only",
                                  start=False)["id"]
    a, b, c = mk("Alpha Flood"), mk("Bravo Fire"), mk("Charlie Storm")
    db.insert("sources", {"case_id": a, "url": "https://a.x/", "title": "A", "fetch_status": "ok", "excluded": 0})
    db.insert("reviews", {"case_id": a, "variable": "SUMMARY", "value": "kept", "action": "edited", "reviewer": "x",
                          "updated_at": time.time()})
    bid = db.insert("batches", {"name": "B1", "created_at": time.time()})
    db.update("cases", c, {"batch_id": bid})

    def ids(q=None):
        return [x["id"] for x in server.api_cases(H(), query=q or {})]
    server.api_delete_case(H(), str(a))
    check("2 a deleted case leaves the case list", a not in ids() and b in ids())
    check("3 it is listed under Deleted cases", ids({"deleted": ["1"]}) == [a])
    check("4 nothing is erased (sources, reviews kept)",
          db.q1("SELECT COUNT(*) n FROM sources WHERE case_id=?", (a,))["n"] == 1
          and db.q1("SELECT COUNT(*) n FROM reviews WHERE case_id=?", (a,))["n"] == 1)
    check("5 who and when recorded", (db.q1("SELECT deleted_by, deleted_at FROM cases WHERE id=?", (a,)) or {})["deleted_by"] == "coder1")
    for fn, nm in ((server.api_research, "research"), (server.api_recode, "recode")):
        try:
            fn(H(), str(a), {})
            ok = False
        except ApiError as e:
            ok = e.status == 409
        check(f"6 a deleted case cannot be run ({nm})", ok)
    server.api_restore_case(H(), str(a))
    check("7 restore brings it back", a in ids() and not ids({"deleted": ["1"]}))

    server.api_delete_case(H(), str(c))
    check("8 a batch case leaves its batch when deleted", not db.q1("SELECT batch_id FROM cases WHERE id=?", (c,))["batch_id"])
    server.api_restore_case(H(), str(c))
    check("9 restore puts it back in its batch", db.q1("SELECT batch_id FROM cases WHERE id=?", (c,))["batch_id"] == bid)

    jid = db.insert("jobs", {"case_id": b, "kind": "research", "status": "running", "created_at": time.time()})
    try:
        server.api_delete_case(H(), str(b))
        ok = False
    except ApiError as e:
        ok = e.status == 409
    check("10 a case with a running job cannot be deleted", ok and b in ids())
    db.update("jobs", jid, {"status": "done"})

    print("[browser]")
    port = 8798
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
            pg.wait_for_selector("#editCases")
            check("11 no × before Edit", pg.locator("button[data-del]").count() == 0)
            pg.click("#editCases")
            pg.wait_for_selector("button[data-del]")
            check("12 Edit shows a × on each case", pg.locator("button[data-del]").count() == 2)  # a and b (c is in a batch)
            pg.screenshot(path=str(TMP / "cases_edit.png"))
            pg.click(f"button[data-del='{b}']")
            pg.wait_for_selector("#dlgCancel")
            pg.click("#dlgCancel")
            time.sleep(0.3)
            check("13 Cancel keeps the case", b in ids())
            pg.click(f"button[data-del='{b}']")
            pg.wait_for_selector("#dlgOk")
            pg.click("#dlgOk")
            pg.wait_for_selector(f"button[data-restore='{b}']")
            check("14 Delete moves it to Deleted cases", b not in ids() and b in ids({"deleted": ["1"]}))
            pg.screenshot(path=str(TMP / "cases_deleted.png"))
            pg.click(f"button[data-restore='{b}']")
            pg.wait_for_selector(f"button[data-del='{b}']")
            check("15 Restore from the page", b in ids())
            pg.click("#editCases")
            time.sleep(0.3)
            check("16 Done hides the × and the deleted list", pg.locator("button[data-del]").count() == 0
                  and pg.locator("button[data-restore]").count() == 0)
            check("17 no JavaScript errors", not errors, errors)
            br.close()
    finally:
        srv.terminate()
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed  (screenshots in {TMP})")
    if FAIL:
        print("FAILED:", FAIL)
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
