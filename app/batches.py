"""Batch entry of cases (D-057): parse pasted or uploaded rows, summarise a batch, export it as one workbook.

A batch is only a label that groups cases entered together. Every case in it is an ordinary case with its own
settings, budget, sources, jobs, review and export; the shared choices made on the batch form (run mode, coding
providers, limits) are copied into each case when it is created. Nothing here sends a paid request.
"""
from __future__ import annotations

import base64
import csv
import datetime as dt
import io
import json
import re

from . import db

MAX_ROWS = 100
FIELDS = ["name", "location", "date_text", "aliases", "details", "known_links"]
# header words people use in their spreadsheets → our fields
SYNONYMS = {
    "name": {"name", "incident", "incident name", "event", "event name", "case", "case name", "title"},
    "location": {"location", "place", "where", "city", "county", "state", "country", "area", "region", "province",
                 "town", "municipality", "district"},
    "date_text": {"date", "approximate date", "approx date", "date text", "when", "event date", "incident date", "year"},
    "aliases": {"aliases", "alias", "other names", "also known as", "aka"},
    "details": {"details", "detail", "notes", "note", "description", "context"},
    "known_links": {"links", "link", "known links", "urls", "url", "sources"},
}


def _norm_header(x) -> str:
    return re.sub(r"[\s_]+", " ", str(x or "").strip().lower())


def _map_header(cells: list) -> dict | None:
    """Column index → field, if this row looks like a header (it names the incident column)."""
    m = {}
    for i, c in enumerate(cells):
        h = _norm_header(c)
        for f, words in SYNONYMS.items():
            # several place columns (e.g. State and County) are all kept and joined into one location (D-059)
            if h in words and (f not in m.values() or f == "location"):
                m[i] = f
                break
    return m if "name" in m.values() else None


# D-059: without a header row, columns are recognised by what they contain instead of only by their order, so a sheet
# laid out as Incident | State | County | Date is read correctly (the date is no longer taken from the County column).
_DATE_RX = re.compile(
    r"^\s*(\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}|\d{4}[/.-]\d{1,2}([/.-]\d{1,2})?|\d{4}"
    r"|(\d{1,2}\s+)?(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?(\s+\d{1,2})?,?\s+\d{4}"
    r"|(early|mid|late)[\s-]+\w+\s+\d{4}|(spring|summer|autumn|fall|winter)\s+\d{4})\s*$", re.I)
_URL_RX = re.compile(r"^\s*(https?://|www\.|doi:|10\.\d{4,}/)", re.I)


def looks_like_date(v: str) -> bool:
    return bool(v) and bool(_DATE_RX.match(v))


def _column_kind(values: list[str]) -> str:
    vals = [v for v in values if v.strip()]
    if not vals:
        return "empty"
    if sum(looks_like_date(v) for v in vals) >= max(1, 0.6 * len(vals)):
        return "date"
    if sum(bool(_URL_RX.match(v)) for v in vals) >= max(1, 0.6 * len(vals)):
        return "links"
    return "text"


def _infer_columns(table: list[list[str]]) -> dict:
    """Column index → field for a table without a header row. Column 1 is the incident; the first date-like column
    is the date; text columns between the incident and the date are place parts (joined into the location); link
    columns are links; any other text columns after the date are aliases, then details. With no date-like column the
    old order (name, location, date, aliases, details, links) is kept."""
    width = max((len(r) for r in table), default=0)
    cols = [[(r[i] if i < len(r) else "") or "" for r in table] for i in range(width)]
    kinds = [_column_kind(c) for c in cols]
    date_i = next((i for i in range(1, width) if kinds[i] == "date"), None)
    if date_i is None:
        return {i: f for i, f in enumerate(FIELDS) if i < max(width, 1)}
    m = {0: "name", date_i: "date_text"}
    after = iter(["aliases", "details"])
    for i in range(1, width):
        if i == date_i or kinds[i] == "empty":
            continue
        if kinds[i] == "links":
            m[i] = "known_links"
        elif i < date_i:
            m[i] = "location"
        else:
            f = next(after, None)
            if f:
                m[i] = f
    return m


def _join_location(parts: list[str]) -> str:
    """Place parts in sheet order, with bare 2-letter state/country codes moved last: TX + Kerr County → 'Kerr County, TX'."""
    # a lone dash / n/a is a "nothing here" placeholder, not a place (D-060)
    parts = [p for p in parts if p and not re.fullmatch(r"[-–—?]+|n/?a|none", p.strip(), re.I)]
    short = [p for p in parts if re.fullmatch(r"[A-Z]{2}", p)]
    return ", ".join([p for p in parts if p not in short] + short)


def _table_from_text(text: str) -> list[list[str]]:
    lines = [l for l in (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n") if l.strip()]
    if not lines:
        return []
    if any("\t" in l for l in lines):  # pasted from Excel / Google Sheets
        return [l.split("\t") for l in lines]
    rows = [r for r in csv.reader(io.StringIO("\n".join(lines)))]
    if all(len(r) <= 1 for r in rows):
        # D-060: tabs turned into spaces on the way (e.g. copied through a chat or a document); columns separated by
        # two or more spaces are still recognised
        spaced = [re.split(r"\s{2,}", l.strip()) for l in lines]
        if any(len(r) > 1 for r in spaced):
            return spaced
    return rows


# D-060: a date at the end of a one-column line ("... 7/4/2025", "... July 4, 2025", "... 2021-12-30")
_TRAILING_DATE_RX = re.compile(
    r"\s+(\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}|\d{4}[/.-]\d{1,2}[/.-]\d{1,2}"
    r"|(\d{1,2}\s+)?(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?(\s+\d{1,2})?,?\s+\d{4})\s*$", re.I)


def _table_from_file(filename: str, data_b64: str) -> list[list[str]]:
    raw = base64.b64decode(data_b64 or "")
    name = (filename or "").lower()
    if name.endswith((".xlsx", ".xlsm")):
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
        ws = wb.worksheets[0]
        out = []
        for row in ws.iter_rows(values_only=True):
            cells = []
            for v in row:
                if isinstance(v, (dt.datetime, dt.date)):
                    v = v.strftime("%Y-%m-%d")
                cells.append("" if v is None else str(v))
            if any(c.strip() for c in cells):
                out.append(cells)
        return out
    if name.endswith((".csv", ".tsv", ".txt")):
        text = raw.decode("utf-8-sig", errors="replace")
        if name.endswith(".tsv"):
            return [l.split("\t") for l in text.splitlines() if l.strip()]
        return _table_from_text(text)
    raise ValueError("unsupported file type: use .xlsx, .csv, .tsv or .txt")


def parse_rows(text: str | None = None, filename: str | None = None, data_b64: str | None = None) -> dict:
    """Rows to create, plus problems found. A first row naming the columns (e.g. Incident, Location, Date) is used as
    the header; without one the columns are read in the order name, location, date, aliases, details, links."""
    table = _table_from_file(filename, data_b64) if data_b64 else _table_from_text(text or "")
    header = _map_header(table[0]) if table else None
    body = table[1:] if header else table
    colmap = header or _infer_columns(body)
    rows, issues, seen, notices = [], [], {}, []
    single = bool(body) and all(len([c for c in r if str(c or "").strip()]) <= 1 for r in body) and not header
    if single:
        # D-060: one column only — the separators were lost. Take a date at the end of each line as the date so the
        # search knows the year; the place cannot be told apart from the name, so say so before anything is created.
        moved = 0
        for r in body:
            m = _TRAILING_DATE_RX.search(r[0] if r else "")
            if m and m.start() > 0:
                r[:] = [r[0][:m.start()].strip(), "", m.group(1)]
                moved += 1
        colmap = {0: "name", 1: "location", 2: "date_text"}
        notices.append("Only one column was found: the tab characters between columns were probably lost when copying "
                       "(for example through a chat or a document). " + (f"The date at the end of {moved} line(s) was used "
                       "as the date. " if moved else "") + "Place could not be separated from the incident name. For "
                       "correct columns, copy the rows straight from Excel / Google Sheets, or upload the file.")
    for n, cells in enumerate(body, start=2 if header else 1):
        r = {f: "" for f in FIELDS}
        loc_parts = []
        for i, f in sorted(colmap.items()):
            if i < len(cells):
                v = re.sub(r"\s+", " ", str(cells[i] or "")).strip() if f != "details" else str(cells[i] or "").strip()
                if f == "location":
                    loc_parts.append(v)
                else:
                    r[f] = v
        r["location"] = _join_location(loc_parts)
        if not any(r.values()):
            continue
        r["line"] = n
        r["problems"] = []
        if not r["name"]:
            r["problems"].append("incident name is missing")
        if r["name"] and not re.search(r"\b(1[89]|20)\d{2}\b", r["date_text"]):
            # not blocking, but without a year the search may ask which incident is meant (D-059)
            r["warning"] = ("no year in the date column — the search may stop and ask which incident is meant"
                            if r["date_text"] else "no date — the search may stop and ask which incident is meant")
        key = (r["name"].lower(), r["date_text"].lower(), r["location"].lower())
        if r["name"] and key in seen:
            r["problems"].append(f"same incident, place and date as line {seen[key]}")
        seen.setdefault(key, n)
        if r["name"]:
            ex = db.q1("SELECT id FROM cases WHERE lower(name)=? AND lower(COALESCE(date_text,''))=? "
                       "AND lower(COALESCE(location,''))=?", key)
            if ex:
                r["warning"] = (r.get("warning", "") + "; " if r.get("warning") else "") + f"a case with this name, place and date already exists (case #{ex['id']})"
        rows.append(r)
    if len(rows) > MAX_ROWS:
        issues.append(f"{len(rows)} rows: at most {MAX_ROWS} cases per batch")
    return {"rows": rows, "header_detected": bool(header),
            "columns": [colmap[i] for i in sorted(colmap)], "column_map": {str(i): colmap[i] for i in sorted(colmap)},
            "issues": issues, "notices": notices,
            "n_ok": sum(1 for r in rows if not r["problems"]), "n_bad": sum(1 for r in rows if r["problems"])}


def case_summary(c: dict) -> dict:
    """What the batch page shows for one case (read-only)."""
    from .server import case_statuses
    j = db.q1("SELECT id,status,stage,progress,message,kind FROM jobs WHERE case_id=? ORDER BY id DESC LIMIT 1", (c["id"],))
    # D-069: working minutes over all of this case's jobs (paused time not counted)
    work = 0.0
    for r in db.q("SELECT state_json FROM jobs WHERE case_id=?", (c["id"],)):
        try:
            work += float(json.loads(r["state_json"] or "{}").get("active_seconds") or 0)
        except Exception:
            pass
    spent = db.q1("SELECT COALESCE(SUM(cost_usd),0) s FROM usage WHERE case_id=?", (c["id"],))["s"]
    settings = json.loads(c.get("settings_json") or "{}")
    return {"id": c["id"], "name": c["name"], "location": c["location"], "date_text": c["date_text"],
            "job": j, "statuses": case_statuses(c["id"]), "spent_usd": round(float(spent or 0), 4),
            "budget_usd": settings.get("budget_usd"), "working_minutes": round(work / 60, 2),
            "n_sources": db.q1("SELECT COUNT(*) n FROM sources WHERE case_id=? AND fetch_status='ok'", (c["id"],))["n"],
            "n_confirmed": db.q1("SELECT COUNT(*) n FROM reviews WHERE case_id=? AND action IN ('accepted','edited','cleared')",
                                 (c["id"],))["n"],
            "analyzed": bool(db.q1("SELECT 1 FROM runs WHERE case_id=? AND mode='model' LIMIT 1", (c["id"],)))}


def batch_overview(b: dict) -> dict:
    cases = db.q("SELECT * FROM cases WHERE batch_id=? ORDER BY id", (b["id"],))
    rows = [case_summary(c) for c in cases]
    counts = {}
    for r in rows:
        st = (r["job"] or {}).get("status") or "new"
        counts[st] = counts.get(st, 0) + 1
    return {**b, "settings": json.loads(b.get("settings_json") or "{}"), "cases": rows, "counts": counts,
            "spent_usd": round(sum(r["spent_usd"] for r in rows), 4), "n_cases": len(rows)}


def batch_xlsx(batch_id: int, include_unreviewed: bool = False) -> bytes:
    """One workbook for the whole batch: README, Batch_Summary, Case_Rows (one workbook-aligned row per case, same
    rule as each case's own Case_Row: human-reviewed values only unless unreviewed suggestions are asked for, marked),
    Results_Long (case × variable with value origin and review status, for traceability)."""
    import openpyxl
    from openpyxl.styles import Font, PatternFill
    from .export import _cell_value, case_results, export_value, source_cell
    b = db.q1("SELECT * FROM batches WHERE id=?", (batch_id,))
    ov = batch_overview(b)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "README"
    for r in [["WFD Coding Assistant — batch export"], ["Batch", b["name"]], ["Cases", ov["n_cases"]],
              ["Exported at", dt.datetime.now().isoformat(timespec="seconds")],
              ["Values exported", "Reviewed values + UNREVIEWED model suggestions (marked)" if include_unreviewed else
               "Human-reviewed values only; everything else left blank"],
              ["Note", "Each case is also exported on its own Export tab. Blank cells are genuine blanks (not established "
                       "or not reviewed)."]]:
        ws.append(r)
    ws["A1"].font = Font(bold=True, size=13)
    wsum = wb.create_sheet("Batch_Summary")
    wsum.append(["Case #", "Incident", "Location", "Date", "Job status", "Stage", "Analyzed", "Sources read",
                 "Values confirmed", "Spent (USD)", "Case budget (USD)", "Working minutes (all jobs)"])
    for r in ov["cases"]:
        j = r["job"] or {}
        wsum.append([r["id"], r["name"], r["location"], r["date_text"], j.get("status") or "new", j.get("stage") or "",
                     "yes" if r["analyzed"] else "no", r["n_sources"], r["n_confirmed"], r["spent_usd"], r["budget_usd"],
                     r.get("working_minutes")])
    wc = wb.create_sheet("Case_Rows")
    wl = wb.create_sheet("Results_Long")
    wl.append(["Case #", "Incident", "Variable", "Value", "Value origin", "Review status", "Source"])
    yellow = PatternFill("solid", fgColor="FFF2CC")
    header = None
    for r in ov["cases"]:
        res = case_results(r["id"])
        h = ["Case #", "Incident"] + [x["raw_header"] for x in res["rows"]]
        if header is None:
            header = h
            wc.append(header)
        elif h != header:
            wc.append([r["id"], r["name"], "(different codebook/workbook columns — see this case's own export)"])
            continue
        vals = [export_value(x, include_unreviewed) for x in res["rows"]]
        wc.append([r["id"], r["name"]] + [_cell_value(v, x["type"]) for (v, _), x in zip(vals, res["rows"])])
        for (v, origin), x in zip(vals, res["rows"]):
            wl.append([r["id"], r["name"], x["name"], v, origin, x["category"],
                       source_cell(x, res["sources"]) if v else ""])
            if origin == "UNREVIEWED":
                for c in wl[wl.max_row]:
                    c.fill = yellow
    if header is None:
        wc.append(["(no cases)"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------------------------------------------------------- D-062
# "Model rows" export: the workbook's own columns, one row per model per case (Claude, then GPT), a blank row between
# cases. Owner choices 2026-11-30: everything each model said (values that failed validation are written as
# "INVALID: <proposed value>"), an extra first column "Model", program-calculated variables filled in both rows, and
# only cases whose research has finished with an analysis (others are listed as skipped).
MODEL_ROW_PROVIDERS = (("anthropic", "Claude"), ("openai", "GPT"))
MODEL_ROW_STATE = {"suggested": "Suggested", "disputed": "Suggested (disputed)", "partially_valid": "Partially valid",
                   "no_supported_value": "No supported value", "invalid_output": "INVALID output",
                   "failed": "Failed (no reply)", "stopped": "Stopped", "limit_reached": "Not coded (limit)",
                   "not_run": "Not run"}


def case_done(case_id: int) -> tuple[bool, str]:
    """Done = the latest job finished ('done') and at least one model analysis exists. Reason text otherwise."""
    j = db.q1("SELECT status FROM jobs WHERE case_id=? ORDER BY id DESC LIMIT 1", (case_id,))
    if not db.q1("SELECT 1 FROM runs WHERE case_id=? AND mode='model' LIMIT 1", (case_id,)):
        return False, "not analysed yet"
    if not j or j["status"] != "done":
        return False, f"latest job is {(j or {}).get('status') or 'missing'}"
    return True, ""


def model_cell(cell: dict | None) -> tuple[str, str]:
    """(value, status note) for one provider's cell: what the model said, with failed validation marked."""
    cell = cell or {"state": "not_run", "row": None}
    st, row = cell.get("state"), cell.get("row") or {}
    note = MODEL_ROW_STATE.get(st, st or "")
    if row.get("evidence_status") and st in ("suggested", "disputed", "partially_valid", "no_supported_value"):
        note += f" · {row['evidence_status']}"
    if cell.get("stopped_latest"):
        note += " · latest run stopped (earlier value shown)"
    if st in ("suggested", "disputed", "partially_valid", "no_supported_value"):
        return str(row.get("value") or ""), note
    if st == "invalid_output":
        v = row.get("validation") if isinstance(row.get("validation"), dict) else {}
        prop = str((v or {}).get("proposed_value") or row.get("value") or "")
        return (f"INVALID: {prop}" if prop else ""), note
    return "", note


def model_rows_xlsx(batch_id: int, case_ids: list[int] | None = None) -> tuple[bytes, dict]:
    import openpyxl
    from openpyxl.styles import Font, PatternFill
    from .coding import schema_for_case, suggestion_sets
    from .export import _cell_value
    b = db.q1("SELECT * FROM batches WHERE id=?", (batch_id,))
    cases = db.q("SELECT * FROM cases WHERE batch_id=? ORDER BY id", (batch_id,))
    if case_ids:
        wanted = set(case_ids)
        cases = [c for c in cases if c["id"] in wanted]
    included, skipped = [], []
    for c in cases:
        ok, why = case_done(c["id"])
        (included if ok else skipped).append((c, why))
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Model_Rows"
    wst = wb.create_sheet("Cell_Status")
    header_fields = None
    written = []
    grey = PatternFill("solid", fgColor="EDEDED")
    for c, _ in included:
        fields = schema_for_case(c)["fields"]
        if header_fields is None:
            header_fields = [f["raw_header"] for f in fields]
            for sh in (ws, wst):
                sh.append(["Model"] + header_fields)
                for cell in sh[1]:
                    cell.font = Font(bold=True)
        elif [f["raw_header"] for f in fields] != header_fields:
            skipped.append((c, "uses a different workbook version from the first case"))
            continue
        if written:
            ws.append([])
            wst.append([])
        written.append(c["id"])
        sets = suggestion_sets(c["id"])
        for col, label in MODEL_ROW_PROVIDERS:
            vals, notes = [label], [f"{label} · case #{c['id']} {c['name']}"]
            for f in fields:
                ss = sets.get(f["name"]) or {}
                has_prov = any(m.get("provider") for m in ss.get("members", []))
                if not has_prov and ss.get("system") and (ss["system"].get("value") or "") != "":
                    v, note = str(ss["system"]["value"]), "Calculated by the program (same for both models)"
                elif not has_prov:
                    v, note = "", ("No codebook rule" if f.get("rule_missing") else "Not model-coded")
                else:
                    v, note = model_cell((ss.get("cells") or {}).get(col))
                vals.append(v if v.startswith("INVALID: ") else _cell_value(v, f["type"]))
                notes.append(note)
            ws.append(vals)
            wst.append(notes)
            for cell in ws[ws.max_row]:
                if isinstance(cell.value, dt.date):
                    cell.number_format = "yyyy-mm-dd"
            ws.cell(ws.max_row, 1).font = Font(bold=True)
    if header_fields is None:
        ws.append(["Model", "No finished, analysed case was selected."])
    for sh in (ws, wst):
        sh.freeze_panes = "B2"
        sh.column_dimensions["A"].width = 10
    rd = wb.create_sheet("README", 0)
    for r in [["WFD Coding Assistant — model rows export (D-062)"], ["Batch", b["name"] if b else ""],
              ["Exported at", dt.datetime.now().isoformat(timespec="seconds")],
              ["Layout", "Model_Rows: column A = model, then the workbook's own columns in order. For each case one "
                         "Claude row and one GPT row; a blank row between cases."],
              ["Values", "Everything each model suggested, NOT human-reviewed. Values that failed server validation are "
                         "written as 'INVALID: <proposed value>'. Blank = no value (no supported value without a code, "
                         "not run, failed, stopped). Program-calculated variables (source counts, URLs, dates, record "
                         "status) are the same in both rows. See Cell_Status for the state of every cell."],
              ["Warning", "Model suggestions are not verified data. Do not paste them into the master workbook as final "
                          "values without human review."],
              ["Cases included", len(written)],
              ["Cases skipped", len(skipped)]] + [[f"  #{c['id']} {c['name']}", w] for c, w in skipped]:
        rd.append(r)
    rd["A1"].font = Font(bold=True, size=13)
    rd.column_dimensions["A"].width = 40
    rd.column_dimensions["B"].width = 110
    for row in wst.iter_rows(min_row=2):
        for cell in row[1:]:
            if cell.value and str(cell.value).startswith(("INVALID", "Failed", "Not run", "Stopped")):
                cell.fill = grey
    import io as _io
    buf = _io.BytesIO()
    wb.save(buf)
    return buf.getvalue(), {"included": written, "skipped": [{"id": c["id"], "reason": w} for c, w in skipped]}


# ---------------------------------------------------------------------------------------------------------------- D-065
# Full-detail export of selected batch cases: exactly the sheets of the single-case Excel export (it is built by
# export.xlsx for each case, so nothing is left out or computed differently), combined into one workbook with
# "Case ID" and "Case" as the first two columns of every sheet. Field_Mapping is the same for every case on the same
# workbook version and is written once per version.
def full_details_xlsx(batch_id: int, case_ids: list[int] | None = None, include_unreviewed: bool = False) -> tuple[bytes, dict]:
    import io as _io
    import openpyxl
    from openpyxl.styles import Font
    from . import export
    b = db.q1("SELECT * FROM batches WHERE id=?", (batch_id,))
    cases = db.q("SELECT * FROM cases WHERE batch_id=? ORDER BY id", (batch_id,))
    if case_ids:
        wanted = set(case_ids)
        cases = [c for c in cases if c["id"] in wanted]
    out = openpyxl.Workbook()
    readme = out.active
    readme.title = "README"
    sheets: dict[str, object] = {}
    headers: dict[str, list] = {}
    mapping_written: set = set()
    done, skipped = [], []
    for c in cases:
        try:
            wb = openpyxl.load_workbook(_io.BytesIO(export.xlsx(c["id"], include_unreviewed)))
        except Exception as e:  # one broken case must not stop the others
            skipped.append({"id": c["id"], "reason": f"export failed: {type(e).__name__}: {e}"[:200]})
            continue
        done.append(c)
        for ws in wb.worksheets:
            if ws.title == "README":
                continue
            rows = [list(r) for r in ws.iter_rows(values_only=True)]
            if not rows:
                continue
            if ws.title == "Field_Mapping":
                schema = next((str(r[1]) for r in wb["README"].iter_rows(values_only=True) if r and r[0] == "Schema version"), "")
                if schema in mapping_written:
                    continue
                mapping_written.add(schema)
                prefix = ["Schema version"]
                vals = [schema]
            else:
                prefix, vals = ["Case ID", "Case"], [c["id"], c["name"]]
            sh = sheets.get(ws.title)
            if sh is None:
                sh = out.create_sheet(ws.title)
                sheets[ws.title] = sh
                headers[ws.title] = rows[0]
                sh.append(prefix + list(rows[0]))
                for cell in sh[1]:
                    cell.font = Font(bold=True)
                sh.freeze_panes = "C2" if prefix[0] == "Case ID" else "B2"
            body = rows[1:]
            # a sheet whose header differs between cases (different workbook version): repeat the header for clarity
            if list(rows[0]) != list(headers[ws.title]):
                sh.append([])
                sh.append(prefix + list(rows[0]))
                for cell in sh[sh.max_row]:
                    cell.font = Font(bold=True)
            for r in body:
                if not any(v not in (None, "") for v in r):
                    sh.append([])
                    continue
                sh.append(vals + r)
    info = [["WFD Coding Assistant — full-detail export of selected batch cases (D-065)"],
            ["Batch", b["name"] if b else ""],
            ["Exported at", dt.datetime.now().isoformat(timespec="seconds")],
            ["Values exported", "Reviewed values + UNREVIEWED model suggestions (marked)" if include_unreviewed else
             "Human-reviewed values only; everything else left blank"],
            ["Layout", "The same sheets as the single-case Excel export, with every case's rows one after another. "
                       "Columns A–B (Case ID, Case) say which case a row belongs to; filter on them to see one case."],
            ["Cases included", len(done)]] + [[f"  #{c['id']}", c["name"], c.get("location") or "", c.get("date_text") or ""]
                                             for c in done] + \
           ([["Cases skipped", len(skipped)]] + [[f"  #{s['id']}", s["reason"]] for s in skipped] if skipped else [])
    for r in info:
        readme.append(r)
    readme["A1"].font = Font(bold=True, size=13)
    readme.column_dimensions["A"].width = 22
    readme.column_dimensions["B"].width = 100
    buf = _io.BytesIO()
    out.save(buf)
    return buf.getvalue(), {"included": [c["id"] for c in done], "skipped": skipped}


# ----------------------------------------------------------------------------- re-run as a new batch (D-100)
SOURCE_COPY_SKIP = ("id", "case_id", "duplicate_of", "near_duplicate_of", "similarity", "job_id", "incident_label",
                    "incident_note", "incident_quote", "incident_model", "incident_checked_at", "incident_hash")


def copy_manual_sources(old_case_id: int, new_case_id: int) -> list[int]:
    """D-100: copy the sources a researcher added by hand (uploaded file, pasted text, link entered) from the original case
    to its new copy, with their passages (new passage ids). The original rows are only read, never changed. The copy
    gets no incident-check label (it is checked again in the new case — from the cache when the question is the same) and
    no duplicate links (worked out again in the new case). A researcher's exclusion and source type are kept."""
    from .incident_check import MANUAL_ORIGINS
    out = []
    marks = ",".join("?" * len(MANUAL_ORIGINS))
    for s in db.q(f"SELECT * FROM sources WHERE case_id=? AND fetch_status='ok' AND origin IN ({marks}) ORDER BY id",
                  (old_case_id, *MANUAL_ORIGINS)):
        row = {k: v for k, v in s.items() if k not in SOURCE_COPY_SKIP}
        row["case_id"] = new_case_id
        row["found_via"] = ((s.get("found_via") or "") + f" (copied from case #{old_case_id}, S{s['id']})")[:400]
        sid = db.insert("sources", row)
        for p in db.q("SELECT * FROM passages WHERE source_id=? ORDER BY seq", (s["id"],)):
            db.insert("passages", {"id": f"S{sid}-P{p['seq']}", "case_id": new_case_id, "source_id": sid, "seq": p["seq"],
                                   "page": p["page"], "para": p["para"], "text": p["text"]})
        out.append(sid)
    return out
