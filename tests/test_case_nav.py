"""D-066: previous / next case of the same batch on the case page. Run:  python -m tests.test_case_nav
Offline + browser: position and neighbours from the API, buttons keep the tab, first / last disabled, no buttons for
a case outside a batch."""
from __future__ import annotations

import os
import subprocess
import sys
import time
import urllib.request

import tests.test_model_rows as base  # same offline setup (temp data dir, network guard)

check, PASS, FAIL, H, TMP, ROOT = base.check, base.PASS, base.FAIL, base.H, base.TMP, base.ROOT


def main():
    from app import db, server
    db.conn()
    server.bootstrap_schema()
    rows = [{"name": n, "location": "CA", "date_text": "2018"} for n in ("Camp Fire", "Carr Fire", "Eaton Fire")]
    out = server.api_new_batch(H(), {"name": "Fires", "rows": rows, "run_mode": "search_only", "start": False})
    c1, c2, c3 = out["case_ids"]
    made = server.create_case({"name": "Marshall Fire", "location": "CO", "date_text": "2021"}, {}, "search_only",
                              "single", False, None)
    single = made.get("id") or made.get("case_id") if isinstance(made, dict) else made

    print("[1] API")
    b2 = server.api_case(H(), c2)["batch"]
    check("1 middle case: position 2 of 3, previous and next", b2["pos"] == 2 and b2["n"] == 3 and b2["prev"] == c1
          and b2["next"] == c3, b2)
    b1, b3 = server.api_case(H(), c1)["batch"], server.api_case(H(), c3)["batch"]
    check("2 first case has no previous, last case has no next", b1["prev"] is None and b3["next"] is None, (b1, b3))

    print("[2] Browser")
    port = 8795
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
            pg.goto(f"http://127.0.0.1:{port}/#/case/{c2}/review")
            pg.wait_for_selector("#nextCase")
            pg.screenshot(path=str(TMP / "case_nav.png"))
            pg.click("#nextCase")
            pg.wait_for_selector("h1:text-is('Eaton Fire')")
            check("3 Next opens the next case on the same tab", pg.evaluate("location.hash") == f"#/case/{c3}/review")
            check("4 Next is disabled on the last case", pg.is_disabled("#nextCase"))
            pg.click("#prevCase")
            pg.wait_for_selector("h1:text-is('Carr Fire')")
            pg.click("#prevCase")
            pg.wait_for_selector("h1:text-is('Camp Fire')")
            check("5 Previous works and is disabled on the first case", pg.is_disabled("#prevCase"))
            if single:
                pg.goto(f"http://127.0.0.1:{port}/#/case/{single}/progress")
                pg.wait_for_selector("h1:text-is('Marshall Fire')")
                check("6 a case outside a batch shows no previous / next buttons", pg.locator("#nextCase").count() == 0)
            check("7 no JavaScript errors", not errors, errors)
            b.close()
    finally:
        srv.terminate()
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed  (screenshot: {TMP / 'case_nav.png'})")
    if FAIL:
        print("FAILED:", FAIL)
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
