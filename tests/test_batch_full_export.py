"""D-065: full-detail export of selected batch cases. Run:  python -m tests.test_batch_full_export
Offline: the combined workbook has every sheet of the single-case Excel export, each row prefixed by Case ID and Case,
the same rows as the single-case exports (nothing dropped), only the selected cases, reviewed-only vs unreviewed,
and the batch-page button downloads it."""
from __future__ import annotations

import io
import os
import sys
import time
import urllib.request
import subprocess
from pathlib import Path

import tests.test_model_rows as base  # same offline setup (temp data dir, network guard)

check, PASS, FAIL, H, finish, TMP, ROOT = base.check, base.PASS, base.FAIL, base.H, base.finish, base.TMP, base.ROOT


def main():
    import openpyxl
    from app import batches, db, export, server
    from app.coding import _store, schema_for_case
    db.conn()
    server.bootstrap_schema()
    rows = [{"name": n, "location": "CA", "date_text": d} for n, d in
            (("Camp Fire", "2018-11-08"), ("Carr Fire", "2018-07-26"), ("Eaton Fire", "2025-01-07"))]
    out = server.api_new_batch(H(), {"name": "Fires", "rows": rows, "run_mode": "search_only", "start": False})
    c1, c2, c3 = out["case_ids"]
    fields = schema_for_case(db.q1("SELECT * FROM cases WHERE id=?", (c1,)))["fields"]
    cat = next(f for f in fields if f["type"] == "categorical" and not f.get("multi") and f.get("field_class") in ("sourced", "judgment"))
    code = str(cat["codes"][0]["code"])
    for cid in (c1, c2, c3):
        rid = finish(cid)
        _store(cid, rid, cat["name"], code, "suggested", f"rationale {cid}", meta={"provider": "anthropic", "evidence_status": "SUPPORTED"})
        sid = db.insert("sources", {"case_id": cid, "url": f"https://x.org/{cid}", "final_url": f"https://x.org/{cid}",
                                    "title": f"Source of case {cid}", "fetch_status": "ok", "relevance_status": "relevant",
                                    "excluded": 0, "origin": "search", "retrieved_at": time.time()})

    print("[1] Same content as the single-case export")
    data, info = batches.full_details_xlsx(out["id"], [c1, c2], include_unreviewed=True)
    wb = openpyxl.load_workbook(io.BytesIO(data))
    single = openpyxl.load_workbook(io.BytesIO(export.xlsx(c1, True)))
    want = [s for s in single.sheetnames]
    check("1 every sheet of the single-case export is present", all(s in wb.sheetnames for s in want), (wb.sheetnames, want))
    ok_hdr = all([c.value for c in wb[s][1]][2:] == [c.value for c in single[s][1]]
                 for s in want if s not in ("README", "Field_Mapping") and single[s].max_row >= 1)
    check("2 each sheet's columns = 'Case ID', 'Case' + the single-case columns", ok_hdr)
    for s in ("Results", "Provider_Suggestions", "Sources", "Case_Row"):
        n_single = sum(openpyxl.load_workbook(io.BytesIO(export.xlsx(cid, True)))[s].max_row - 1 for cid in (c1, c2))
        n_comb = sum(1 for r in wb[s].iter_rows(min_row=2, values_only=True) if r[0] is not None)
        check(f"3 {s}: the same number of rows as the two single-case exports together", n_comb == n_single, (n_comb, n_single))
    ids = {r[0] for r in wb["Results"].iter_rows(min_row=2, values_only=True) if r[0] is not None}
    check("4 only the selected cases", ids == {c1, c2}, ids)
    one = [r[2:] for r in wb["Provider_Suggestions"].iter_rows(min_row=2, values_only=True) if r[0] == c1]
    sing = [list(r) for r in single["Provider_Suggestions"].iter_rows(min_row=2, values_only=True)]
    check("5 a case's rows are identical to its own single-case export", [list(x) for x in one] == sing)
    check("6 Field_Mapping written once (same workbook version)",
          wb["Field_Mapping"].max_row == single["Field_Mapping"].max_row, (wb["Field_Mapping"].max_row, single["Field_Mapping"].max_row))
    rd = [[c for c in r if c is not None] for r in wb["README"].iter_rows(values_only=True)]
    check("7 README lists the cases and says which values were exported",
          any("UNREVIEWED" in str(r) for r in rd) and any(str(r[0]).strip() == f"#{c2}" for r in rd if r), rd[:8])
    d2, _ = batches.full_details_xlsx(out["id"], [c1], include_unreviewed=False)
    w2 = openpyxl.load_workbook(io.BytesIO(d2))
    s2 = openpyxl.load_workbook(io.BytesIO(export.xlsx(c1, False)))
    check("8 reviewed-only matches the single-case reviewed-only export",
          [list(r[2:]) for r in w2["Results"].iter_rows(min_row=2, values_only=True)] ==
          [list(r) for r in s2["Results"].iter_rows(min_row=2, values_only=True)])
    check("9 exporting writes nothing (no reviews)", db.q1("SELECT COUNT(*) n FROM reviews")["n"] == 0)

    print("[2] Browser: button downloads the selected cases")
    port = 8794
    env = {**os.environ, "WFD_PORT": str(port)}
    env.pop("WFD_PASSWORD", None)
    srv = subprocess.Popen([sys.executable, "-m", "app.server"], cwd=str(ROOT), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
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
            pg.wait_for_selector("#fdExportBtn")
            check("10 full-detail button disabled until a case is ticked", pg.is_disabled("#fdExportBtn"))
            pg.check(f"[data-pick='{c3}']")
            pg.check("#fdUnrev")
            with pg.expect_download() as dl:
                pg.click("#fdExportBtn")
            got = openpyxl.load_workbook(io.BytesIO(Path(dl.value.path()).read_bytes()))
            gids = {r[0] for r in got["Results"].iter_rows(min_row=2, values_only=True) if r[0] is not None}
            check("11 the download holds only the ticked case, unreviewed included",
                  gids == {c3} and dl.value.suggested_filename.endswith("_details_UNREVIEWED.xlsx"),
                  (gids, dl.value.suggested_filename))
            pg.screenshot(path=str(TMP / "batch_full_export.png"))
            check("12 no JavaScript errors", not errors, errors)
            b.close()
    finally:
        srv.terminate()
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed  (screenshot: {TMP / 'batch_full_export.png'})")
    if FAIL:
        print("FAILED:", FAIL)
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
