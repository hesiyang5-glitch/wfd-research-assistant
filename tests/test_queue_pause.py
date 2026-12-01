"""D-067: pause the job queue so stopping a case never moves on to the next one. Run:  python -m tests.test_queue_pause
Offline + browser: while paused the worker starts no queued job; "Stop and pause" also cancels the running job; the
pause survives a restart (stored in the database); Resume starts the queue again in the same order."""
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
    out = server.api_new_batch(H(), {"name": "Q", "rows": [{"name": n, "location": "CA", "date_text": "2018"}
                                                          for n in ("Camp Fire", "Carr Fire", "Eaton Fire")],
                                     "run_mode": "search_only", "start": False})
    c1, c2, c3 = out["case_ids"]
    now = time.time()
    j_run = db.insert("jobs", {"case_id": c1, "kind": "research", "stage": "search", "status": "running", "progress": 0.3,
                               "created_at": now, "updated_at": now})
    j2 = db.insert("jobs", {"case_id": c2, "kind": "research", "stage": "queued", "status": "queued", "progress": 0,
                            "created_at": now, "updated_at": now})
    j3 = db.insert("jobs", {"case_id": c3, "kind": "research", "stage": "queued", "status": "queued", "progress": 0,
                            "created_at": now, "updated_at": now})

    print("[1] Pause")
    r = server.api_queue_pause(H(), {"cancel_running": True})
    check("1 'Stop and pause' cancels the running job (before its next request)",
          r["cancelled"] == [j_run] and db.q1("SELECT cancel_requested FROM jobs WHERE id=?", (j_run,))["cancel_requested"] == 1, r)
    q = server.api_queue(H())
    check("2 the queue reports paused, with the waiting jobs counted", q["paused"] and q["queued"] == 2, q)
    check("3 queued jobs stay queued (not cancelled, order kept)",
          [x["status"] for x in db.q("SELECT status FROM jobs WHERE id IN (?,?) ORDER BY id", (j2, j3))] == ["queued", "queued"])
    check("4 the pause is stored in the database (holds after a restart / deploy)", bool(jobs.queue_paused()))

    print("[2] The worker starts nothing while paused")
    ran = []
    research.run_research = lambda job: (ran.append(job["id"]), db.update("jobs", job["id"], {"status": "done"}))
    db.update("jobs", j_run, {"status": "cancelled"})
    t = threading.Thread(target=jobs._loop, daemon=True)
    t.start()
    time.sleep(3.0)
    check("5 no queued job was started while the queue is paused", ran == [], ran)

    print("[3] Resume")
    server.api_queue_resume(H())
    for _ in range(40):
        if len(ran) >= 2:
            break
        time.sleep(0.25)
    check("6 after Resume the queued jobs run, in their original order", ran[:2] == [j2, j3], ran)
    check("7 the queue reports not paused", not server.api_queue(H())["paused"])

    print("[4] Browser: batch page")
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
        # the server process has its own worker; pause first so nothing runs, then show the controls
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            b = p.chromium.launch()
            pg = b.new_page(viewport={"width": 1400, "height": 900})
            errors = []
            pg.on("pageerror", lambda e: errors.append(str(e)))
            db.set_setting("queue_paused", {"paused": True, "by": "test", "at": time.time()})
            pg.goto(f"http://127.0.0.1:{port}/#/batch/{out['id']}")
            pg.wait_for_selector("#queueResumeBtn")
            check("8 when paused, the batch page says so and offers Resume", "Queue paused" in pg.inner_text("#queueBox")
                  or "队列已暂停" in pg.inner_text("#queueBox"))
            pg.screenshot(path=str(TMP / "queue_paused.png"))
            pg.click("#queueResumeBtn")
            pg.wait_for_timeout(800)
            check("9 Resume clears the pause", not jobs.queue_paused())
            # a "running" row (nothing actually runs it; added after the server's start-up recovery) shows the Stop button
            j_fake = db.insert("jobs", {"case_id": c3, "kind": "analyze", "stage": "coding", "status": "running",
                                        "progress": 0.5, "created_at": time.time(), "updated_at": time.time()})
            pg.reload()
            try:
                pg.wait_for_selector("#queueStopBtn", timeout=8000)
            except Exception:
                pass
            if pg.locator("#queueStopBtn").count():
                pg.click("#queueStopBtn")
                pg.wait_for_selector("#dlgOk")
                pg.click("#dlgOk")
                pg.wait_for_selector("#queueResumeBtn")
                check("10 'Stop and pause queue' asks first, then pauses and cancels the running job",
                      bool(jobs.queue_paused()) and db.q1("SELECT cancel_requested FROM jobs WHERE id=?", (j_fake,))["cancel_requested"] == 1)
            else:
                check("10 'Stop and pause queue' asks first, then pauses", False, "no stop button (queue empty?)")
            check("11 no JavaScript errors", not errors, errors)
            b.close()
    finally:
        db.set_setting("queue_paused", {"paused": False})
        srv.terminate()
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed  (screenshot: {TMP / 'queue_paused.png'})")
    if FAIL:
        print("FAILED:", FAIL)
    os._exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
