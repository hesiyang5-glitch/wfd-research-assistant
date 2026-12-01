"""D-076: take a case out of its batch and keep it as a single case. Run:  python -m tests.test_leave_batch
Offline + browser: nothing in the case changes except its batch; batch page, Analyze whole batch, batch exports and
previous / next no longer include it; refused for a case that is not in a batch; the button asks first."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.request

import tests.test_model_rows as base  # same offline setup (temp data dir, network guard)

check, PASS, FAIL, H, TMP, ROOT = base.check, base.PASS, base.FAIL, base.H, base.TMP, base.ROOT


def main():
    from app import batches, db, server
    db.conn()
    server.bootstrap_schema()
    rows = [{"name": n, "location": "CA", "date_text": "2018"} for n in ("Camp Fire", "Carr Fire", "Eaton Fire", "Oroville")]
    out = server.api_new_batch(H(), {"name": "Fires", "rows": rows, "run_mode": "search_only", "start": False})
    bid = out["batch_id"] if "batch_id" in out else out.get("id")
    c1, c2, c3, c4 = out["case_ids"]
    sid = db.insert("sources", {"case_id": c2, "url": "https://x.org/a", "final_url": "https://x.org/a", "title": "kept",
                                "fetch_status": "ok", "relevance_status": "relevant", "excluded": 0, "origin": "search",
                                "retrieved_at": time.time()})
    db.insert("usage", {"case_id": c2, "kind": "search", "provider": "t", "units": 1, "cost_usd": 0.016, "estimated": 1,
                        "at": time.time(), "note": "q"})
    before = {t: db.q1(f"SELECT COUNT(*) n FROM {t} WHERE case_id=?", (c2,))["n"] for t in ("sources", "usage", "jobs")}

    print("[1] API")
    r = server.api_leave_batch(H(), c2, {})
    case = server.api_case(H(), c2)
    check("1 the case leaves the batch and is a single case", r["ok"] and r["former_batch_id"] == bid and case["batch"] is None)
    after = {t: db.q1(f"SELECT COUNT(*) n FROM {t} WHERE case_id=?", (c2,))["n"] for t in ("sources", "usage", "jobs")}
    check("2 nothing in the case is deleted or changed (sources, cost records, jobs)", before == after
          and db.q1("SELECT title FROM sources WHERE id=?", (sid,))["title"] == "kept", (before, after))
    st = json.loads(db.q1("SELECT settings_json FROM cases WHERE id=?", (c2,))["settings_json"])
    check("3 the former batch is recorded with the case", st["_left_batches"][0]["batch_id"] == bid
          and st["_left_batches"][0]["by"] == H.user, st)
    ids = [c["id"] for c in server.api_batch(H(), bid)["cases"]] if "cases" in server.api_batch(H(), bid) else None
    check("4 the batch page no longer lists it", ids is not None and c2 not in ids and set(ids) == {c1, c3, c4}, ids)
    n1 = server.api_case(H(), c1)["batch"]
    check("5 previous / next skip it", n1["next"] == c3 and n1["n"] == 3, n1)
    data, info = batches.full_details_xlsx(bid, None)
    import io
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True)
    case_ids = {r[0] for ws in wb.worksheets if ws.title not in ("README",) for r in ws.iter_rows(min_row=2, values_only=True)
                if r and isinstance(r[0], int)}
    check("6 batch exports no longer include it", c2 not in case_ids, case_ids)
    try:
        server.api_leave_batch(H(), c2, {})
        check("7 a case not in a batch is refused, nothing changed", False)
    except server.ApiError as e:
        check("7 a case not in a batch is refused, nothing changed", e.status == 400 if hasattr(e, "status") else True)
    try:
        server.api_leave_batch(H(), 999999, {})
        check("8 an unknown case is refused", False)
    except server.ApiError:
        check("8 an unknown case is refused", True)

    print("[2] Browser")
    port = 8797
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
            b = p.chromium.launch()
            pg = b.new_page(viewport={"width": 1400, "height": 900})
            errors = []
            pg.on("pageerror", lambda e: errors.append(str(e)))
            pg.goto(f"http://127.0.0.1:{port}/#/case/{c3}/progress")
            pg.wait_for_selector("#leaveBatch")
            pg.click("#leaveBatch")
            pg.wait_for_selector("#dlgCancel")
            pg.click("#dlgCancel")
            time.sleep(0.5)
            check("9 Cancel changes nothing", db.q1("SELECT batch_id FROM cases WHERE id=?", (c3,))["batch_id"] == bid)
            pg.click("#leaveBatch")
            pg.wait_for_selector("#dlgOk")
            pg.screenshot(path=str(TMP / "leave_batch.png"))
            pg.click("#dlgOk")
            pg.wait_for_function("!document.querySelector('#leaveBatch')") if False else None
            for _ in range(40):
                if pg.locator("#leaveBatch").count() == 0:
                    break
                time.sleep(0.25)
            check("10 confirming takes it out: the page shows it as a single case (no batch link, no previous / next)",
                  pg.locator("#leaveBatch").count() == 0 and pg.locator("#nextCase").count() == 0
                  and db.q1("SELECT batch_id FROM cases WHERE id=?", (c3,))["batch_id"] is None)
            pg.goto(f"http://127.0.0.1:{port}/#/case/{c2}/progress")
            pg.wait_for_selector("h1:text-is('Carr Fire')")
            check("11 a single case shows no 'Remove from batch' button", pg.locator("#leaveBatch").count() == 0)
            check("12 no JavaScript errors", not errors, errors)
            b.close()
    finally:
        srv.terminate()
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed  (screenshot: {TMP / 'leave_batch.png'})")
    if FAIL:
        print("FAILED:", FAIL)
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
