"""D-062: "model rows" export of selected batch cases. Run:  python -m tests.test_model_rows
Offline: workbook columns with a leading Model column, one Claude row and one GPT row per case, a blank row between
cases, everything each model said (failed validation written as INVALID), program-calculated values in both rows,
only finished + analysed cases, selection by case id; then a browser check of the batch page selection."""
from __future__ import annotations

import io
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="wfdmr_"))
os.environ["WFD_DATA_DIR"] = str(TMP / "data")
for k in ("ANTHROPIC_API_KEY", "TAVILY_API_KEY", "BRAVE_API_KEY", "OPENAI_API_KEY", "OPENAI_BASE_URL", "WFD_TEST_FIXTURE",
          "EMBEDDING_MODEL"):
    os.environ.pop(k, None)
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
PASS, FAIL = [], []
_real = socket.socket.connect


def _guard(self, addr):
    host = addr[0] if isinstance(addr, tuple) else str(addr)
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise OSError("network blocked in tests")
    return _real(self, addr)


socket.socket.connect = _guard


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("  PASS " if cond else "  FAIL ") + name + ("" if cond else f"  -- {detail}"))


class H:
    user = "researcher1"


def finish(case_id: int, run: bool = True, job_status: str = "done"):
    from app import db
    db.insert("jobs", {"case_id": case_id, "kind": "research", "stage": "done", "status": job_status, "progress": 100,
                       "created_at": time.time(), "updated_at": time.time()})
    if run:
        return db.insert("runs", {"case_id": case_id, "mode": "model", "model": "claude-sonnet-5-5", "created_at": time.time()})
    return None


def main():
    import openpyxl
    from app import batches, db, server
    from app.coding import _store, schema_for_case

    db.conn()
    server.bootstrap_schema()
    rows = [{"name": n, "location": "CA", "date_text": d} for n, d in
            (("Camp Fire", "2018-11-08"), ("Carr Fire", "2018-07-26"), ("Eaton Fire", "2025-01-07"), ("Oroville Dam", "2017-02-12"))]
    out = server.api_new_batch(H(), {"name": "Fires", "rows": rows, "run_mode": "search_only", "start": False})
    c1, c2, c3, c4 = out["case_ids"]
    fields = schema_for_case(db.q1("SELECT * FROM cases WHERE id=?", (c1,)))["fields"]
    names = [f["name"] for f in fields]
    headers = [f["raw_header"] for f in fields]
    cat = next(f for f in fields if f["type"] == "categorical" and not f.get("multi") and f.get("field_class") in ("sourced", "judgment"))
    txt = next(f for f in fields if f["type"] == "text" and f.get("field_class") in ("sourced", "judgment") and f["name"] != cat["name"])
    third = next(f for f in fields if f.get("field_class") in ("sourced", "judgment") and f["name"] not in (cat["name"], txt["name"]))
    code = str(cat["codes"][0]["code"])
    for cid in (c1, c2):
        rid = finish(cid)
        _store(cid, rid, cat["name"], code, "suggested", "ok", meta={"provider": "anthropic", "evidence_status": "SUPPORTED"})
        _store(cid, rid, cat["name"], "", "validation_failed", "bad",
               validation={"proposed_value": "99", "reason_codes": ["code_not_in_codebook"]}, meta={"provider": "openai"})
        _store(cid, rid, txt["name"], "Claude text", "suggested", "ok", meta={"provider": "anthropic"})
        _store(cid, rid, txt["name"], "GPT text", "partially_valid", "ok", meta={"provider": "openai"})
        _store(cid, rid, third["name"], "", "model_error", "x", meta={"provider": "anthropic"})
        if "SOURCE_COUNT_PRIMARY" in names:
            _store(cid, rid, "SOURCE_COUNT_PRIMARY", "16", "derived", "counted", basis="derived", meta={"role": "system"})
    finish(c3, run=False)                      # research done, never analysed
    rid4 = finish(c4, job_status="running")    # analysed earlier, but a job is running now
    _store(c4, rid4, cat["name"], code, "suggested", "ok", meta={"provider": "anthropic"})

    print("[1] Layout")
    data, info = batches.model_rows_xlsx(out["id"], [c1, c2, c3, c4])
    wb = openpyxl.load_workbook(io.BytesIO(data))
    check("1 sheets: README, Model_Rows, Cell_Status", wb.sheetnames == ["README", "Model_Rows", "Cell_Status"], wb.sheetnames)
    ws = wb["Model_Rows"]
    grid = [[c.value for c in r] for r in ws.iter_rows()]
    check("2 header = 'Model' + the workbook's own columns, in order", [x or "" for x in grid[0]] == ["Model"] + [h or "" for h in headers],
          (grid[0][:4], len(grid[0]), len(headers)))
    check("3 case 1: Claude row then GPT row", grid[1][0] == "Claude" and grid[2][0] == "GPT", [g[0] for g in grid[:6]])
    check("4 a blank row between cases, then case 2's Claude and GPT rows",
          all(v is None for v in grid[3]) and grid[4][0] == "Claude" and grid[5][0] == "GPT" and len(grid) == 6, len(grid))
    ic, it, i3 = names.index(cat["name"]) + 1, names.index(txt["name"]) + 1, names.index(third["name"]) + 1

    print("[2] Values")
    check("5 a valid code is written as the value (number stays a number)", grid[1][ic] == int(code) if code.lstrip("-").isdigit()
          else grid[1][ic] == code, grid[1][ic])
    check("6 a value that failed validation is written as 'INVALID: <proposed value>'", grid[2][ic] == "INVALID: 99", grid[2][ic])
    check("7 each model's own text, never the other's", grid[1][it] == "Claude text" and grid[2][it] == "GPT text",
          (grid[1][it], grid[2][it]))
    check("8 a failed call / not-run model cell is blank", grid[1][i3] is None and grid[2][i3] is None, (grid[1][i3], grid[2][i3]))
    if "SOURCE_COUNT_PRIMARY" in names:
        isc = names.index("SOURCE_COUNT_PRIMARY") + 1
        check("9 a program-calculated value is filled in both rows", grid[1][isc] == 16 and grid[2][isc] == 16,
              (grid[1][isc], grid[2][isc]))
    st = [[c.value for c in r] for r in wb["Cell_Status"].iter_rows()]
    check("10 Cell_Status mirrors the layout and says why",
          st[2][ic] == "INVALID output" and st[1][ic].startswith("Suggested · SUPPORTED") and "Failed" in st[1][i3]
          and st[2][it].startswith("Partially valid"), (st[2][ic], st[1][ic], st[1][i3], st[2][it]))

    print("[3] Which cases")
    check("11 only finished + analysed cases are exported", info["included"] == [c1, c2], info)
    reasons = {s["id"]: s["reason"] for s in info["skipped"]}
    check("12 unfinished cases are skipped with the reason", "not analysed" in reasons.get(c3, "")
          and "running" in reasons.get(c4, ""), reasons)
    rd = [[c.value for c in r] for r in wb["README"].iter_rows()]
    check("13 README warns these are unreviewed model suggestions and lists skipped cases",
          any("not verified" in str(r[1] or "") for r in rd) and any(str(r[0] or "").strip().startswith(f"#{c3}") for r in rd))
    _, info2 = batches.model_rows_xlsx(out["id"], [c2])
    check("14 only the selected cases", info2["included"] == [c2], info2)
    _, info3 = batches.model_rows_xlsx(out["id"], None)
    check("15 no selection = every finished case of the batch", info3["included"] == [c1, c2], info3)
    _, info4 = batches.model_rows_xlsx(out["id"], [c3])
    wb4 = openpyxl.load_workbook(io.BytesIO(_))
    check("16 nothing finished selected: a clear note, no crash", info4["included"] == [] and
          "No finished" in str(wb4["Model_Rows"]["B1"].value), wb4["Model_Rows"]["B1"].value)
    rev_before = db.q1("SELECT COUNT(*) n FROM reviews")["n"]
    check("17 exporting changes nothing (no reviews written)", rev_before == 0)

    print("[4] Browser: batch page selection and download")
    port = 8793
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
            pg = b.new_page(viewport={"width": 1400, "height": 950}, accept_downloads=True)
            errors = []
            pg.on("pageerror", lambda e: errors.append(str(e)))
            pg.goto(f"http://127.0.0.1:{port}/#/batch/{out['id']}")
            pg.wait_for_selector("#mrExportBtn")
            check("18 finished cases can be ticked, unfinished cannot",
                  pg.locator(".mr-pick").count() == 2 and pg.locator("td.mr-td input:disabled").count() == 2,
                  (pg.locator(".mr-pick").count(), pg.locator("td.mr-td input:disabled").count()))
            check("19 export button disabled until something is ticked", pg.is_disabled("#mrExportBtn"))
            pg.check(f"[data-pick='{c2}']")
            check("20 ticking does not open the case", "#/batch/" in pg.url and not pg.is_disabled("#mrExportBtn"), pg.url)
            with pg.expect_download() as dl:
                pg.click("#mrExportBtn")
            path = dl.value.path()
            got = openpyxl.load_workbook(io.BytesIO(Path(path).read_bytes()))["Model_Rows"]
            check("21a the file name says model rows", dl.value.suggested_filename.endswith("_model_rows.xlsx"),
                  dl.value.suggested_filename)
            check("21 the download holds only the ticked case (Claude + GPT rows)",
                  got.max_row == 3 and got["A2"].value == "Claude" and got["A3"].value == "GPT", got.max_row)
            pg.check("#mrAll")
            pg.wait_for_timeout(600)
            check("22 'select all' ticks every finished case", pg.locator(".mr-pick:checked").count() == 2)
            pg.screenshot(path=str(TMP / "batch_model_rows.png"))
            check("23 no JavaScript errors", not errors, errors)
            b.close()
    finally:
        srv.terminate()
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed  (screenshot: {TMP / 'batch_model_rows.png'})")
    if FAIL:
        print("FAILED:", FAIL)
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
