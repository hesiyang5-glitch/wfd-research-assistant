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


_PLACEHOLDER_RX = re.compile(r"[-–—?]+|n/?a|none|unknown", re.I)
# D-061: words that describe the extent of an incident rather than name a place
_SCOPE_RX = re.compile(r"(multi|multiple|several|various)[\s-]*(county|counties|city|cities|state|states|town|towns|area|areas)"
                       r"|statewide|state-wide|nationwide|countywide|county-wide|citywide|regional", re.I)
MAX_PLACES_PER_CELL = 2


def _place_cell(v: str) -> tuple[str, str]:
    """One place cell of the owner's State | County | City layout → (place to keep, background note). Placeholders are
    dropped, extent words ("Multi-County", "Statewide") and lists of 3+ places go to the note, because words that sources
    rarely contain lower the location part of the relevance score and lengthen every search query (D-061)."""
    v = (v or "").strip()
    if not v or _PLACEHOLDER_RX.fullmatch(v):
        return "", ""
    if _SCOPE_RX.fullmatch(v):
        return "", f"Extent: {v}"
    places = [p.strip() for p in re.split(r"[;/&]|,(?!\s*(?:[A-Z]{2}|USA|U\.S\.)\s*$)", v) if p.strip(" ,&")]
    if len(places) > MAX_PLACES_PER_CELL:
        return "", f"Places: {v}"
    return v, ""


def _join_location(parts: list[str]) -> tuple[str, list[str]]:
    """Place cells → (location, background notes). One place column (e.g. "Kerr County, Texas") is kept as written.
    Several place columns (State | County | City, D-061) are cleaned cell by cell and joined most specific first, with
    repeats removed and bare 2-letter codes last: TX | Kerr County | Kerrville → 'Kerrville, Kerr County, TX'."""
    parts = [p for p in parts if p is not None]
    if len([p for p in parts if p.strip()]) <= 1:
        p = next((p.strip() for p in parts if p.strip()), "")
        return ("" if _PLACEHOLDER_RX.fullmatch(p) else p), []
    keep, notes = [], []
    for v in reversed(parts):
        place, note = _place_cell(v)
        if note:
            notes.append(note)
        if place and place.lower() not in [k.lower() for k in keep]:
            keep.append(place)
    short = [p for p in keep if re.fullmatch(r"[A-Z]{2}", p)]
    return ", ".join([p for p in keep if p not in short] + short), list(reversed(notes))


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
        r["location"], notes = _join_location(loc_parts)
        if notes:  # kept as background for the coding model; not used in search (D-061)
            r["details"] = "; ".join([x for x in [r["details"]] + notes if x])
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
    spent = db.q1("SELECT COALESCE(SUM(cost_usd),0) s FROM usage WHERE case_id=?", (c["id"],))["s"]
    settings = json.loads(c.get("settings_json") or "{}")
    return {"id": c["id"], "name": c["name"], "location": c["location"], "date_text": c["date_text"],
            "job": j, "statuses": case_statuses(c["id"]), "spent_usd": round(float(spent or 0), 4),
            "budget_usd": settings.get("budget_usd"),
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
                 "Values confirmed", "Spent (USD)", "Case budget (USD)"])
    for r in ov["cases"]:
        j = r["job"] or {}
        wsum.append([r["id"], r["name"], r["location"], r["date_text"], j.get("status") or "new", j.get("stage") or "",
                     "yes" if r["analyzed"] else "no", r["n_sources"], r["n_confirmed"], r["spent_usd"], r["budget_usd"]])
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
