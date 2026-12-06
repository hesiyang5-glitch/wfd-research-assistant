"""D-056: the New-research form keeps unsent entries when the researcher opens another page and comes back.
Run:  python -m tests.test_form_draft   (Playwright + Chromium; local server, no network, no model key)"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="wfdfd_"))
PORT = 8797
PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("  PASS " if cond else "  FAIL ") + name + ("" if cond else f"  -- {detail}"))


def main():
    env = {**os.environ, "WFD_DATA_DIR": str(TMP / "data"), "WFD_PORT": str(PORT)}
    for k in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "OPENAI_BASE_URL", "TAVILY_API_KEY", "BRAVE_API_KEY", "WFD_TEST_FIXTURE",
              "EMBEDDING_MODEL"):
        env.pop(k, None)
    srv = subprocess.Popen([sys.executable, "-m", "app.server"], cwd=str(ROOT), env=env, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT)
    time.sleep(2.5)
    base = f"http://127.0.0.1:{PORT}"
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            b = p.chromium.launch()
            pg = b.new_page(viewport={"width": 1400, "height": 950})
            errors = []
            pg.on("pageerror", lambda e: errors.append(str(e)))
            pg.goto(f"{base}/#/")
            pg.wait_for_selector("#f_name")
            check("1 an empty form shows no 'restored' note and no Clear button",
                  pg.is_hidden("#draftNote") and pg.is_hidden("#clearDraftBtn"))
            pg.fill("#f_name", "Marshall Fire")
            pg.fill("#f_location", "Boulder County, Colorado")
            pg.fill("#f_date", "2021-12-30")
            pg.fill("#f_details", "Grass fire driven by 100 mph winds")  # D-090: now always visible
            pg.locator("#s_fetch").locator("xpath=ancestor::details[1]/summary").click()
            pg.fill("#s_fetch", "120")
            pg.check("input[name=rmode][value=search_analyze]")
            budget_default = pg.input_value("#s_budget")
            pg.goto(f"{base}/#/cases")  # another page
            pg.wait_for_timeout(800)
            pg.goto(f"{base}/#/")  # back
            pg.wait_for_selector("#f_name")
            pg.wait_for_timeout(500)
            check("2 typed text is still there after visiting another page",
                  pg.input_value("#f_name") == "Marshall Fire" and pg.input_value("#f_location") == "Boulder County, Colorado"
                  and pg.input_value("#f_date") == "2021-12-30"
                  and pg.input_value("#f_details") == "Grass fire driven by 100 mph winds")
            check("3 a changed limit (pages to retrieve 120) is kept; unchanged limits show the current default",
                  pg.input_value("#s_fetch") == "120" and pg.input_value("#s_budget") == budget_default)
            check("4 the chosen run mode (Search & analyze) is restored with its options visible",
                  pg.is_checked("input[name=rmode][value=search_analyze]")
                  and pg.eval_on_selector("#analyzeOpts", "e => !e.hidden"))
            check("5 a note says entries were restored, with a Clear form button",
                  pg.is_visible("#draftNote") and pg.is_visible("#clearDraftBtn"))
            pg.reload()
            pg.wait_for_selector("#f_name")
            pg.wait_for_timeout(400)
            check("6 also kept after a page reload", pg.input_value("#f_name") == "Marshall Fire")
            # a newer default in Settings is not hidden by the draft (budget was not changed in the form)
            req = urllib.request.Request(f"{base}/api/settings", method="PUT",
                                         data=json.dumps({"budget_usd": 8}).encode(),
                                         headers={"Content-Type": "application/json", "X-Requested-With": "wfd"})
            try:
                urllib.request.urlopen(req, timeout=5).read()
                pg.goto(f"{base}/#/cases"); pg.wait_for_timeout(300)
                pg.goto(f"{base}/#/"); pg.wait_for_selector("#f_name"); pg.wait_for_timeout(500)
                check("7 a new default budget from Settings (8) shows, not the old one from the draft",
                      float(pg.input_value("#s_budget")) == 8.0 and pg.input_value("#f_name") == "Marshall Fire",
                      pg.input_value("#s_budget"))
            except Exception as e:  # noqa: BLE001
                print(f"  SKIP 7 (settings API not writable here: {e})")
            pg.click("#clearDraftBtn")
            pg.wait_for_timeout(500)
            check("8 Clear form empties the form and removes the saved entries",
                  pg.input_value("#f_name") == "" and pg.is_hidden("#draftNote")
                  and pg.evaluate("localStorage.getItem('wfd_new_research_draft_v1')") is None)
            pg.fill("#f_name", "Camp Fire")
            pg.click("#startBtn")
            pg.wait_for_url("**/progress", timeout=10000)
            pg.goto(f"{base}/#/")
            pg.wait_for_selector("#f_name")
            pg.wait_for_timeout(400)
            check("9 after a case is created the form starts empty", pg.input_value("#f_name") == "")
            check("10 no script errors", not errors, errors)
            b.close()
    except ImportError:
        print("  SKIP browser test: Playwright not installed")
    finally:
        srv.terminate()
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("FAILED:", FAIL)
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
