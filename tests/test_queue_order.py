"""D-071: choose which queued case runs next. Run:  python -m tests.test_queue_order
Offline + browser: the worker takes the job moved to the front first; the others keep their order; only queued jobs
can be moved; the batch page shows queue positions and a "Run next" button."""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
import urllib.request

import tests.test_model_rows as base  # same offline setup (temp data dir, network guard)

check, PASS, FAIL, H, TMP, ROOT = base.check, base.PASS, base.FAIL, base.H, base.TMP, base.ROOT


def main():
    from app import db, jobs, research, server
    db.conn()
    server.bootstrap_schema()
    out = server.api_new_batch(H(), {"name": "Order", "rows": [{"name": n, "location": "CA", "date_text": "2018"}
                                                              for n in ("Camp Fire", "Carr Fire", "Eaton Fire", "Oroville Dam")],
                                     "run_mode": "search_only", "start": False})
    ids = out["case_ids"]
    now = time.time()
    jids = [db.insert("jobs", {"case_id": c, "kind": "research", "stage": "queued", "status": "queued", "progress": 0,
                               "params_json": "{}", "created_at": now, "updated_at": now}) for c in ids]
    check("1 by default the queue is in the order the jobs were made", [q["id"] for q in jobs.queue_list()] == jids)
    r = server.api_job_run_next(H(), jids[2])
    check("2 'Run next' puts the chosen job first", r["position"] == 1 and jobs.queue_list()[0]["id"] == jids[2], r)
    check("3 the others keep their order", [q["id"] for q in jobs.queue_list()][1:] == [jids[0], jids[1], jids[3]])
    time.sleep(0.01)
    server.api_job_run_next(H(), jids[3])
    check("4 the latest 'Run next' goes first", [q["id"] for q in jobs.queue_list()][:2] == [jids[3], jids[2]])
    db.update("jobs", jids[0], {"status": "done"})
    try:
        server.api_job_run_next(H(), jids[0])
        check("5 a job that is not queued cannot be moved", False)
    except server.ApiError:
        check("5 a job that is not queued cannot be moved", True)
    db.update("jobs", jids[0], {"status": "queued"})

    print("[2] The worker follows the order")
    ran = []
    research.run_research = lambda job: (ran.append(job["id"]), db.update("jobs", job["id"], {"status": "done"}))
    threading.Thread(target=jobs._loop, daemon=True).start()
    for _ in range(40):
        if len(ran) >= 4:
            break
        time.sleep(0.25)
    check("6 jobs run in the chosen order", ran == [jids[3], jids[2], jids[0], jids[1]], ran)

    print("[3] Browser")
    for c in ids[:3]:
        db.insert("jobs", {"case_id": c, "kind": "research", "stage": "queued", "status": "queued", "progress": 0,
                           "params_json": "{}", "created_at": time.time(), "updated_at": time.time()})
    db.set_setting("queue_paused", {"paused": True, "by": "test", "at": time.time()})  # keep them queued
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
            b = p.chromium.launch()
            pg = b.new_page(viewport={"width": 1400, "height": 900})
            errors = []
            pg.on("pageerror", lambda e: errors.append(str(e)))
            pg.goto(f"http://127.0.0.1:{port}/#/batch/{out['id']}")
            pg.wait_for_selector(".run-next")
            check("7 queued cases show their queue position; all but the first have 'Run next'",
                  pg.locator(".run-next").count() == 2, pg.locator(".run-next").count())
            last = pg.locator(".run-next").last
            job = int(last.get_attribute("data-job"))
            last.click()
            pg.wait_for_timeout(800)
            check("8 clicking 'Run next' moves that case to the front (and does not open the case)",
                  jobs.queue_list()[0]["id"] == job and "#/batch/" in pg.url, (jobs.queue_list(), pg.url))
            pg.screenshot(path=str(TMP / "queue_order.png"))
            cid = jobs.queue_list()[1]["case_id"]
            pg.goto(f"http://127.0.0.1:{port}/#/case/{cid}/progress")
            pg.wait_for_selector("#runNextBtn")
            pg.click("#runNextBtn")
            pg.wait_for_timeout(800)
            check("9 the case Progress page can also move it to the front", jobs.queue_list()[0]["case_id"] == cid)
            check("10 no JavaScript errors", not errors, errors)
            b.close()
    finally:
        db.set_setting("queue_paused", {"paused": False})
        srv.terminate()
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed  (screenshot: {TMP / 'queue_order.png'})")
    if FAIL:
        print("FAILED:", FAIL)
    os._exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
