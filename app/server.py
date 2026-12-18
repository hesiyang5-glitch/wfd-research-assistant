"""HTTP server + JSON API. Standard library only (ThreadingHTTPServer), so it runs with a plain Python install.
Serves the single-page web app from /web. Binds to 127.0.0.1 by default (local, single researcher)."""
from __future__ import annotations

import base64
import json
import math
import mimetypes
import os
import re
import sys
import time
import traceback
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import auth, db, jobs
from .config import DATA_DIR, DEFAULT_SETTINGS, REFERENCE_DIR, ROOT, load_pricing, secret_status
from .schema_loader import build_from_files

WEB = ROOT / "web"
ROUTES = []


def route(method, pattern):
    rx = re.compile("^" + re.sub(r"\{(\w+)\}", r"(?P<\1>[^/]+)", pattern) + "$")

    def deco(fn):
        ROUTES.append((method, rx, fn))
        return fn
    return deco


class ApiError(Exception):
    def __init__(self, status, msg):
        super().__init__(msg)
        self.status, self.msg = status, msg


# ----------------------------------------------------------------------------- bootstrap
def bootstrap_schema():
    if db.q1("SELECT id FROM schema_versions LIMIT 1"):
        return
    cb = REFERENCE_DIR / "CODEBOOK_v1.3_variables.txt"
    wbs = sorted(REFERENCE_DIR.glob("*.xlsx"))
    docx = sorted(REFERENCE_DIR.glob("*.docx"))
    if (docx or cb.exists()) and wbs:
        s = build_from_files(docx[0] if docx else cb, wbs[-1])
        save_schema(s, f"{s['codebook_label']} + {s['workbook_label']}", activate=True, note="initial load from reference files")


def save_schema(s: dict, label: str, activate=False, parent_id=None, note="") -> int:
    sid = db.insert("schema_versions", {"label": label, "codebook_label": s.get("codebook_label"), "workbook_label": s.get("workbook_label"),
                                        "created_at": time.time(), "active": 0, "parent_id": parent_id, "change_note": note,
                                        "schema_json": json.dumps(s)})
    if activate:
        db.ex("UPDATE schema_versions SET active=CASE WHEN id=? THEN 1 ELSE 0 END", (sid,))
    return sid


def global_settings() -> dict:
    return {**DEFAULT_SETTINGS, **(db.get_setting("defaults", {}) or {})}


def ocr_ok() -> bool:
    try:
        import pytesseract
        pytesseract.get_tesseract_version()
        return True
    except Exception:
        return False


# ----------------------------------------------------------------------------- status & settings
@route("GET", "/api/status")
def api_status(h, **_):
    from .llm.clients import get_client
    from .search.providers import get_provider
    s = global_settings()
    prov = get_provider(s["search_provider"])
    cli = None if s["model_provider"] == "none" else get_client(s["model_provider"], s["model_name"])
    act = db.q1("SELECT id,label,created_at FROM schema_versions WHERE active=1")
    return {"secrets": secret_status(), "search_provider": prov.name if prov else None,
            "search_is_test": bool(prov and prov.is_test),
            "model": {"provider": cli.provider, "name": cli.model} if cli else None,
            "providers": provider_status(), "modes": available_modes(s),
            "ocr_available": ocr_ok(), "embeddings": bool(os.environ.get("EMBEDDING_MODEL")),
            "active_schema": act, "settings": s, "pricing": load_pricing(), "data_dir": str(DATA_DIR)}


def provider_status() -> dict:
    from .llm.clients import provider_status as ps
    return ps()


# user-facing names in reasons/messages only (label-only change 2026-10-06; provider ids and behaviour unchanged)
PROVIDER_PLAIN = {"anthropic": "Claude coding (Anthropic API)", "openai": "GPT coding (OpenAI API)"}


def available_modes(settings: dict) -> list[dict]:
    """The ONE list of coding-provider choices, shared by the first research form, Re-analyze and Settings (D-036):
    Claude only, GPT only, Claude + GPT — independent comparison (display names; ids anthropic_only / openai_only /
    dual_independent). Equal providers; no primary or reviewer.
    A mode is unavailable when a provider it needs has no key configured (the reason is plain text, never a key)."""
    from .coding import MODES, PUBLIC_MODES
    ps = provider_status()
    ok = {"anthropic": ps["anthropic"]["configured"], "openai": ps["openai"]["configured"]}
    out = []
    for m in PUBLIC_MODES:
        need = [p for p, _ in MODES[m]]
        missing = [p for p in need if not ok[p]]
        out.append({"mode": m, "available": not missing, "providers": need, "missing": missing,
                    "reason": "" if not missing else
                    "; ".join(f"{PROVIDER_PLAIN[p]} is not configured on the server "
                              f"({'ANTHROPIC_API_KEY' if p == 'anthropic' else 'OPENAI_API_KEY'} is not set)"
                              for p in missing)})
    return out


def check_mode(mode: str | None, settings: dict) -> str | None:
    from .coding import CROSS_MODEL_MODES
    if mode in (None, ""):
        return None
    if mode == "single":  # legacy default of existing cases: one provider chosen by model_provider
        return mode
    if mode in CROSS_MODEL_MODES:
        raise ApiError(400, "cross-model review (one model sees the other's answer) is outside the current scope; "
                            "choose Claude only, GPT only, or Claude + GPT — independent comparison")
    m = next((x for x in available_modes(settings) if x["mode"] == mode), None)
    if not m:
        raise ApiError(400, f"unknown coding mode '{mode}'")
    if not m["available"]:
        from .display import mode_display
        raise ApiError(400, f"coding mode '{mode_display(mode)}' cannot run: {m['reason']}")
    return mode


def provider_checks(mode: str, settings: dict) -> dict:
    """Free availability checks for the providers a mode needs (no paid request). Returns per-provider
    {ok, verified, reason}. A provider whose key is rejected or whose model is unknown is not ok; a provider that
    cannot be reached right now is ok but unverified (it is checked again before the first paid request)."""
    from .coding import MODES
    from .llm.clients import LLMError, make_client
    out = {}
    for prov, _ in MODES.get(mode) or []:
        c = make_client(prov, settings.get("model_name", "claude-sonnet-5-5"), settings)
        if c is None:
            out[prov] = {"ok": False, "verified": False, "reason": f"{PROVIDER_PLAIN[prov]} is not configured on the server"}
            continue
        check = getattr(c, "check_available", None) or getattr(c, "preflight", None)
        try:
            if check:
                check()
            out[prov] = {"ok": True, "verified": bool(check), "reason": ""}
        except LLMError as e:
            msg = str(e)[:300]
            out[prov] = {"ok": not e.config_error, "verified": False,
                         "reason": msg if e.config_error else f"{msg} It will be checked again before any paid request."}
    return out


def check_limit_value(k: str, v):
    from .config import RAISABLE_LIMITS
    if k not in RAISABLE_LIMITS:
        return v
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise ApiError(400, f"{k} must be a number")
    if not math.isfinite(x) or x < 0:
        raise ApiError(400, f"{k} must be a finite number ≥ 0 (limits can be raised, never removed)")
    if k.endswith("_usd") and x > 1000:
        raise ApiError(400, f"{k} must be at most $1,000 per case")
    if k == "max_fetch":
        from .config import MAX_FETCH_CEILING
        if not (1 <= x <= MAX_FETCH_CEILING):
            raise ApiError(400, f"max_fetch (pages read for this case, all runs) must be between 1 and {MAX_FETCH_CEILING}")
    if k.startswith("max_") and x > 10000:
        raise ApiError(400, f"{k} must be at most 10,000 per case")
    return round(x, 2) if k.endswith("_usd") else int(x)


@route("PUT", "/api/settings")
def api_put_settings(h, body, **_):
    from .llm.openai_responses import REASONING_EFFORTS
    cur = db.get_setting("defaults", {}) or {}
    for k, v in body.items():
        if k not in DEFAULT_SETTINGS:
            continue
        if k == "coding_mode":
            v = check_mode(v, {**DEFAULT_SETTINGS, **cur}) or "single"
        elif k in ("pause_before_coding", "claude_structured_output", "claude_fetch_fallback", "incident_check", "incident_check_in_search_only"):
            v = bool(v)
        elif k == "openai_reasoning_effort" and v not in REASONING_EFFORTS:
            raise ApiError(400, f"openai_reasoning_effort must be one of {', '.join(REASONING_EFFORTS)}")
        elif k == "max_embedding_usd_per_case":  # D-051: an explicit, finite cap; never removed
            try:
                v = float(v)
            except (TypeError, ValueError):
                raise ApiError(400, f"{k} must be a number")
            if not math.isfinite(v) or not (0 <= v <= 5):
                raise ApiError(400, f"{k} must be between $0 and $5 per case")
        elif k in ("openai_reasoning_reserve_tokens", "openai_max_output_tokens"):
            try:
                v = int(v)
            except (TypeError, ValueError):
                raise ApiError(400, f"{k} must be a whole number")
            if not (1000 <= v <= 128000):
                raise ApiError(400, f"{k} must be between 1,000 and 128,000 tokens")
        else:
            v = check_limit_value(k, v)
        cur[k] = v
    db.set_setting("defaults", cur)
    return global_settings()


@route("PUT", "/api/pricing")
def api_put_pricing(h, body, **_):
    (DATA_DIR / "pricing.json").write_text(json.dumps(body, indent=2), encoding="utf-8")
    return load_pricing()


# ----------------------------------------------------------------------------- schema
@route("GET", "/api/schemas")
def api_schemas(h, **_):
    return db.q("SELECT id,label,codebook_label,workbook_label,created_at,active,parent_id,change_note FROM schema_versions ORDER BY id DESC")


@route("GET", "/api/schemas/{sid}")
def api_schema(h, sid, **_):
    r = db.q1("SELECT * FROM schema_versions WHERE id=?", (int(sid),))
    if not r:
        raise ApiError(404, "schema not found")
    s = json.loads(r.pop("schema_json"))
    return {**r, **s}


@route("POST", "/api/schemas")
def api_upload_schema(h, body, **_):
    up = DATA_DIR / "schemas"
    stamp = int(time.time())
    paths = {}
    for key in ("codebook", "workbook"):
        f = body.get(key)
        if not f:
            raise ApiError(400, f"{key} file required")
        name = re.sub(r"[^\w.\- ]", "_", f["filename"])
        p = up / f"{stamp}_{name}"
        p.write_bytes(base64.b64decode(f["data"]))
        paths[key] = p
    try:
        s = build_from_files(paths["codebook"], paths["workbook"])
    except Exception as e:
        raise ApiError(400, f"could not build schema: {e}")
    s["codebook_label"] = body["codebook"]["filename"]
    s["workbook_label"] = body["workbook"]["filename"] + s["workbook_label"][s["workbook_label"].find(" ["):]
    sid = save_schema(s, body.get("label") or f"{s['codebook_label']} + {s['workbook_label']}", activate=bool(body.get("activate")),
                      note="uploaded")
    return {"id": sid, "stats": s["stats"]}


@route("POST", "/api/schemas/{sid}/activate")
def api_activate(h, sid, **_):
    db.ex("UPDATE schema_versions SET active=CASE WHEN id=? THEN 1 ELSE 0 END", (int(sid),))
    return {"ok": True}


@route("PUT", "/api/schemas/{sid}/fields/{name}")
def api_edit_field(h, sid, name, body, **_):
    """Editing a rule never changes an existing version: it creates a new version (with a note) and activates it."""
    r = db.q1("SELECT * FROM schema_versions WHERE id=?", (int(sid),))
    s = json.loads(r["schema_json"])
    name = name.replace("%20", " ")
    f = next((x for x in s["fields"] if x["name"] == name), None)
    if not f:
        raise ApiError(404, "field not found")
    note = body.pop("change_note", "") or "edited in app"
    for k in ("definition", "type", "multi", "open_list", "codes", "missing_codes", "notes", "field_class", "open_options"):
        if k in body:
            f[k] = body[k]
    if body.get("resolve_issues"):
        f["issues"] = [i for i in f["issues"] if i not in body["resolve_issues"]]
        f.setdefault("resolved_issues", []).extend(body["resolve_issues"])
    if f.get("rule_missing") and (f.get("definition") or f.get("codes")):
        f["rule_missing"] = False
        f["issues"] = [i for i in f["issues"] if "No codebook definition" not in i]
    new_id = save_schema(s, f"{r['label']} (edited {time.strftime('%Y-%m-%d %H:%M')})", activate=True, parent_id=r["id"],
                         note=f"{name}: {note}")
    return {"id": new_id}


# ----------------------------------------------------------------------------- cases
SEARCH_STAGES = ("queued", "identify", "search", "fetch")


def case_statuses(cid: int) -> dict:
    """D-045: search and analysis are reported separately (derived from existing jobs, sources and runs; nothing stored).
    search: not_started | running | waiting | complete | partial | no_usable_content | failed | stopped
    analysis: not_requested | waiting_for_search | running | waiting | complete | failed | stopped | not_run_no_content
    A completed search-only task is search=complete/partial with analysis=not_requested — a successful outcome."""
    jobs_ = db.q("SELECT id, kind, status, stage, params_json, state_json FROM jobs WHERE case_id=? ORDER BY id", (cid,))
    research_jobs = [j for j in jobs_ if j["kind"] == "research"]
    n_ok = db.q1("SELECT COUNT(*) n FROM sources WHERE case_id=? AND fetch_status='ok'", (cid,))["n"]
    n_fail = db.q1("SELECT COUNT(*) n FROM sources WHERE case_id=? AND fetch_status!='ok'", (cid,))["n"]
    search = "not_started"
    if research_jobs:
        r = research_jobs[-1]
        st = json.loads(r["state_json"] or "{}")
        in_search = r["stage"] in SEARCH_STAGES and "fetch" not in (st.get("done") or [])
        if r["status"] in ("queued", "running") and in_search:
            search = "running"
        elif r["status"] == "needs_input" and in_search and st.get("awaiting"):
            search = "waiting"
        elif r["status"] == "failed" and in_search:
            search = "failed"
        elif r["status"] == "cancelled" and in_search:
            search = "stopped"
        elif not n_ok:
            search = "no_usable_content"
        else:
            limits = (st.get("coverage") or {}).get("limits_hit") or st.get("limits_hit") or []
            search = "partial" if (n_fail or limits) else "complete"
    elif n_ok:
        search = "complete"  # manually added sources only
    analysis_jobs = [j for j in jobs_ if j["kind"] == "recode" or
                     (j["kind"] == "research" and not json.loads(j["params_json"] or "{}").get("search_only"))]
    analysis = "not_requested"
    if analysis_jobs:
        a = analysis_jobs[-1]
        st = json.loads(a["state_json"] or "{}")
        before_analysis = a["kind"] == "research" and a["stage"] in SEARCH_STAGES and "fetch" not in (st.get("done") or [])
        if a["status"] in ("queued", "running"):
            analysis = "waiting_for_search" if before_analysis else "running"
        elif a["status"] == "needs_input":
            analysis = "not_run_no_content" if a["stage"] == "fetch" and not st.get("awaiting") else (
                "waiting_for_search" if before_analysis else "waiting")
        elif a["status"] == "failed":
            analysis = "failed"
        elif a["status"] == "cancelled":
            analysis = "stopped"
        elif a["status"] == "done":
            ran = db.q1("SELECT COUNT(*) n FROM runs WHERE job_id=?", (a["id"],))["n"]
            analysis = "complete" if ran else "stopped"
    return {"search": search, "analysis": analysis, "saved": True}


@route("GET", "/api/cases")
def api_cases(h, query=None, **_):
    # D-096: deleted cases are listed only on request (the "Deleted cases" section), never with the others
    deleted = ((query or {}).get("deleted") or [""])[0] == "1"
    rows = db.q("SELECT * FROM cases WHERE deleted_at IS " + ("NOT NULL" if deleted else "NULL") + " ORDER BY id DESC")
    # D-098: runs per case (research = search and/or analysis; recode = re-analysis of chosen variables) and the time of
    # the latest one; the list is ordered by latest activity, so a case run again moves to the top
    runs = {r["case_id"]: r for r in db.q(
        "SELECT case_id, COUNT(*) n, SUM(kind='research') n_research, SUM(kind='recode') n_recode, MAX(created_at) last_at "
        "FROM jobs WHERE kind IN ('research','recode') GROUP BY case_id")}
    for c in rows:
        j = db.q1("SELECT id,status,stage,progress,message FROM jobs WHERE case_id=? ORDER BY id DESC LIMIT 1", (c["id"],))
        c["job"] = j
        r = runs.get(c["id"]) or {}
        c["n_runs"] = int(r.get("n") or 0)
        c["n_research_runs"] = int(r.get("n_research") or 0)
        c["n_recode_runs"] = int(r.get("n_recode") or 0)
        c["last_run_at"] = r.get("last_at")
        c["last_activity_at"] = max(x for x in (c.get("created_at"), r.get("last_at"), 0) if x is not None)
        c["n_sources"] = db.q1("SELECT COUNT(*) n FROM sources WHERE case_id=? AND fetch_status='ok'", (c["id"],))["n"]
        c["n_confirmed"] = db.q1("SELECT COUNT(*) n FROM reviews WHERE case_id=? AND action IN ('accepted','edited','cleared')", (c["id"],))["n"]
        c["statuses"] = case_statuses(c["id"])
    if not deleted:
        rows.sort(key=lambda c: (c["last_activity_at"] or 0, c["id"]), reverse=True)
    return rows


@route("GET", "/api/spending")
def api_spending(h, **_):
    """D-098: spending per case and per batch (recorded usage, all runs), shown on the Settings page."""
    spent = {r["case_id"]: float(r["s"] or 0) for r in db.q("SELECT case_id, SUM(cost_usd) s FROM usage GROUP BY case_id")}
    runs = {r["case_id"]: r for r in db.q("SELECT case_id, COUNT(*) n, MAX(created_at) last_at FROM jobs "
                                          "WHERE kind IN ('research','recode') GROUP BY case_id")}
    names = {b["id"]: b["name"] for b in db.q("SELECT id, name FROM batches")}
    cases, by_batch = [], {}
    for c in db.q("SELECT id, name, batch_id, deleted_at, settings_json FROM cases"):
        st = json.loads(c["settings_json"] or "{}")
        r = runs.get(c["id"]) or {}
        row = {"id": c["id"], "name": c["name"], "batch_id": c["batch_id"], "batch_name": names.get(c["batch_id"]),
               "deleted": bool(c["deleted_at"]), "spent_usd": round(spent.get(c["id"], 0.0), 4),
               "budget_usd": st.get("budget_usd", DEFAULT_SETTINGS["budget_usd"]), "n_runs": int(r.get("n") or 0),
               "last_run_at": r.get("last_at")}
        cases.append(row)
        if c["batch_id"] in names:
            b = by_batch.setdefault(c["batch_id"], {"id": c["batch_id"], "name": names[c["batch_id"]], "spent_usd": 0.0,
                                                    "n_cases": 0})
            b["spent_usd"] = round(b["spent_usd"] + row["spent_usd"], 4)
            b["n_cases"] += 1
    cases.sort(key=lambda x: (x["spent_usd"], x["id"]), reverse=True)
    return {"total_usd": round(sum(x["spent_usd"] for x in cases), 4), "cases": cases,
            "batches": sorted(by_batch.values(), key=lambda b: -b["spent_usd"])}


@route("POST", "/api/providers/check")
def api_providers_check(h, body, **_):
    """Free, non-billable availability check for the providers of one mode (used before a case starts)."""
    s = global_settings()
    mode = check_mode(body.get("mode"), s)
    return {"mode": mode, "providers": provider_checks(mode, s) if mode and mode != "single" else {}}


@route("POST", "/api/cases")
def api_new_case(h, body, **_):
    if not body.get("name", "").strip():
        raise ApiError(400, "incident name is required")
    overrides, mode, run_mode = case_options(body)
    return create_case(body, overrides, mode, run_mode, start=body.get("start", True))


def case_options(body: dict) -> tuple[dict, str | None, str]:
    """The shared choices of the New-research form (single case or batch, D-057): validated limits, run mode, coding
    providers. Checked BEFORE anything is created or searched."""
    overrides = {k: v for k, v in (body.get("settings") or {}).items() if k in DEFAULT_SETTINGS}
    for k in list(overrides):
        overrides[k] = check_limit_value(k, overrides[k])
    # Coding provider chosen on the first form (D-036). Validated BEFORE anything is created or searched: the mode must
    # exist, its keys must be configured, the free availability check must pass, and the hard limits must cover at
    # least one worst-case request per selected provider. Without "mode" (older clients) the global default applies.
    run_mode = check_run_mode(body.get("run_mode"))
    overrides["run_mode"] = run_mode
    # Search only (D-045): no model is used, so no coding-provider choice or provider check is needed.
    mode = None if run_mode == "search_only" else check_mode(body.get("mode"), {**global_settings(), **overrides})
    if mode and mode != "single":
        overrides["coding_mode"] = mode
        checks = provider_checks(mode, {**global_settings(), **overrides})
        bad = [v["reason"] for v in checks.values() if not v["ok"]]
        if bad:
            raise ApiError(400, "; ".join(bad) + ". Nothing was created or searched.")
        from .coding import minimum_request_check
        short = minimum_request_check(mode, {**global_settings(), **overrides}, spent=0.0, spent_openai=0.0)
        if short:
            raise ApiError(400, short + " Raise the limit or choose another mode. Nothing was created or searched.")
    if "pause_before_coding" in body and run_mode == "search_analyze":
        overrides["pause_before_coding"] = bool(body["pause_before_coding"])
    return overrides, mode, run_mode


def create_case(row: dict, overrides: dict, mode, run_mode: str, start=True, batch_id: int | None = None) -> dict:
    act = db.q1("SELECT id FROM schema_versions WHERE active=1")
    cid = db.insert("cases", {"name": row["name"].strip(), "location": row.get("location", "").strip(),
                              "date_text": row.get("date_text", "").strip(), "date_start": row.get("date_start", ""),
                              "date_end": row.get("date_end", ""), "details": row.get("details", ""),
                              "known_links": row.get("known_links", ""), "aliases": row.get("aliases", ""),
                              "schema_version_id": act["id"] if act else None, "status": "new", "identity_json": "{}",
                              "settings_json": json.dumps({**global_settings(), **overrides}), "created_at": time.time(),
                              "updated_at": time.time(), "batch_id": batch_id})
    params = {**({"mode": mode} if mode else {}), **({"search_only": True} if run_mode == "search_only" else {})}
    jid = jobs.enqueue(cid, "research", params or None) if start else None
    return {"id": cid, "job_id": jid, "mode": mode, "run_mode": run_mode}


# ----------------------------------------------------------------------------- batches (D-057)
@route("POST", "/api/batches/parse")
def api_batch_parse(h, body, **_):
    """Preview only: read pasted text or an uploaded CSV/XLSX into rows. Creates nothing."""
    from .batches import parse_rows
    try:
        return parse_rows(body.get("text"), body.get("filename"), body.get("data"))
    except ValueError as e:
        raise ApiError(400, str(e))
    except Exception as e:  # noqa: BLE001 — a malformed file must give a message, not a server error
        raise ApiError(400, f"could not read the file ({type(e).__name__})")


@route("POST", "/api/batches")
def api_new_batch(h, body, **_):
    """Create one case per row with the form's shared choices and queue them (the worker runs one job at a time)."""
    from .batches import MAX_ROWS
    rows = [r for r in (body.get("rows") or []) if isinstance(r, dict) and str(r.get("name") or "").strip()]
    if not rows:
        raise ApiError(400, "no rows with an incident name; nothing was created")
    if len(rows) > MAX_ROWS:
        raise ApiError(400, f"{len(rows)} rows: at most {MAX_ROWS} cases per batch; nothing was created")
    overrides, mode, run_mode = case_options(body)
    name = (body.get("name") or "").strip() or f"Batch {time.strftime('%Y-%m-%d %H:%M')}"
    bid = db.insert("batches", {"name": name[:120], "created_at": time.time(), "created_by": getattr(h, "user", None),
                                "run_mode": run_mode, "mode": mode,
                                "settings_json": json.dumps({**global_settings(), **overrides}), "n_cases": len(rows)})
    made = [create_case({k: str(r.get(k) or "") for k in ("name", "location", "date_text", "aliases", "details",
                                                           "known_links")}, overrides, mode, run_mode,
                        start=body.get("start", True), batch_id=bid) for r in rows]
    return {"id": bid, "case_ids": [m["id"] for m in made], "n_cases": len(made), "run_mode": run_mode, "mode": mode}


@route("POST", "/api/batches/{bid}/rerun_new")
def api_batch_rerun_new(h, bid, body, **_):
    """D-100: re-run a batch as a NEW batch ("new folder"). The original batch, its cases, sources, model suggestions,
    reviews and costs are only read, never changed. One new case per case still in the original batch (not deleted),
    with the same incident inputs; Search & analyze with the chosen coding providers, checked before anything is
    created. Each new case has its own budget (the hard cap per case); sources the researcher added by hand are copied
    when asked. Human-reviewed values are not copied: the new cases start unreviewed."""
    from .batches import copy_manual_sources
    old = db.q1("SELECT * FROM batches WHERE id=?", (int(bid),))
    if not old:
        raise ApiError(404, "batch not found")
    cases = db.q("SELECT * FROM cases WHERE batch_id=? AND deleted_at IS NULL ORDER BY id", (int(bid),))
    if not cases:
        raise ApiError(400, "this batch has no cases to re-run; nothing was created")
    overrides, mode, run_mode = case_options({**body, "run_mode": "search_analyze"})
    name = (body.get("name") or "").strip() or f"{old['name']} — re-run {time.strftime('%Y-%m-%d')}"
    new_bid = db.insert("batches", {"name": name[:120], "created_at": time.time(), "created_by": getattr(h, "user", None),
                                    "run_mode": run_mode, "mode": mode, "n_cases": len(cases),
                                    "settings_json": json.dumps({**global_settings(), **overrides,
                                                                 "rerun_of_batch": int(bid)})})
    made, copied = [], 0
    for c in cases:
        row = {k: c.get(k) or "" for k in ("name", "location", "date_text", "date_start", "date_end", "details",
                                          "known_links", "aliases")}
        m = create_case(row, {**overrides, "copied_from_case": c["id"]}, mode, run_mode, start=False, batch_id=new_bid)
        if body.get("copy_manual_sources", True):
            copied += len(copy_manual_sources(c["id"], m["id"]))
        made.append({"id": m["id"], "from": c["id"]})
    for m in made:  # queued only after every case exists, in the original order
        m["job_id"] = jobs.enqueue(m["id"], "research", {"mode": mode} if mode else None)
    return {"id": new_bid, "from_batch": int(bid), "cases": made, "n_cases": len(made), "manual_sources_copied": copied,
            "mode": mode, "run_mode": run_mode}


@route("GET", "/api/batches")
def api_batches(h, **_):
    from .batches import batch_overview
    out = []
    for b in db.q("SELECT * FROM batches ORDER BY id DESC"):
        ov = batch_overview(b)
        ov.pop("cases", None)
        out.append(ov)
    return out


@route("GET", "/api/batches/{bid}")
def api_batch(h, bid, **_):
    from .batches import batch_overview
    b = db.q1("SELECT * FROM batches WHERE id=?", (int(bid),))
    if not b:
        raise ApiError(404, "batch not found")
    return batch_overview(b)


@route("POST", "/api/batches/{bid}/analyze")
def api_batch_analyze(h, bid, body, **_):
    """Start analysis for every case of the batch that has usable source text and no active job, with ONE provider
    choice for all (checked once, free). Each case keeps its own budget and limits; nothing is sent here."""
    from .research import usable_passage_count
    b = db.q1("SELECT * FROM batches WHERE id=?", (int(bid),))
    if not b:
        raise ApiError(404, "batch not found")
    cases = db.q("SELECT * FROM cases WHERE batch_id=? ORDER BY id", (int(bid),))
    gs = global_settings()
    mode = check_mode(body.get("mode"), gs)
    if mode and mode != "single":
        checks = provider_checks(mode, gs)
        bad = [v["reason"] for v in checks.values() if not v["ok"]]
        if bad:
            raise ApiError(400, "; ".join(bad) + ". Nothing was started.")
    only = set(int(x) for x in (body.get("case_ids") or []))
    started, skipped = [], []
    for c in cases:
        if only and c["id"] not in only:
            continue
        if db.q1("SELECT id FROM jobs WHERE case_id=? AND status IN ('queued','running')", (c["id"],)):
            skipped.append({"id": c["id"], "name": c["name"], "why": "a job is already queued or running"})
            continue
        last = db.q1("SELECT kind, status, message FROM jobs WHERE case_id=? ORDER BY id DESC LIMIT 1", (c["id"],))
        if last and last["kind"] == "research" and last["status"] in ("needs_input", "paused"):
            # D-064: research interrupted or waiting for the researcher (year choice, cost approval, restart):
            # analysing now would code from an incomplete, possibly wrong set of sources
            skipped.append({"id": c["id"], "name": c["name"], "why": "research is paused / waiting for you — finish it "
                            "first (" + (last["message"] or "needs your input")[:80] + ")"})
            continue
        if usable_passage_count(c["id"]) == 0:
            skipped.append({"id": c["id"], "name": c["name"], "why": "no usable source text yet"})
            continue
        if body.get("skip_analyzed", True) and db.q1("SELECT 1 FROM runs WHERE case_id=? AND mode='model' LIMIT 1", (c["id"],)):
            skipped.append({"id": c["id"], "name": c["name"], "why": "already analyzed (use Re-analyze on the case)"})
            continue
        jid = jobs.enqueue(c["id"], "recode", {"variables": None, "approve_over_budget": False, "mode": mode})
        started.append({"id": c["id"], "name": c["name"], "job_id": jid})
    return {"started": started, "skipped": skipped, "mode": mode}


def check_run_mode(v) -> str:
    if v in (None, ""):
        return "search_analyze"  # older clients: unchanged full pipeline
    if v not in ("search_only", "search_analyze"):
        raise ApiError(400, "run_mode must be 'search_only' or 'search_analyze'")
    return v


@route("POST", "/api/cases/{cid}/delete")
def api_delete_case(h, cid, body=None, **_):
    """D-096: move a case to "Deleted cases". Nothing is erased — sources, results, reviews, runs and costs stay in the
    database and the case can be restored. Refused while the case has a running or queued job. A case in a batch
    leaves the batch (remembered, so a restore puts it back)."""
    c = db.q1("SELECT id, batch_id, deleted_at FROM cases WHERE id=?", (int(cid),))
    if not c:
        raise ApiError(404, "case not found")
    if c["deleted_at"]:
        return {"ok": True, "case_id": int(cid), "already": True}
    if db.q1("SELECT id FROM jobs WHERE case_id=? AND status IN ('running','queued')", (int(cid),)):
        raise ApiError(409, "this case has a running or queued job; stop it first, then delete")
    db.update("cases", int(cid), {"deleted_at": time.time(), "deleted_by": getattr(h, "user", None),
                                  "deleted_batch_id": c["batch_id"], "batch_id": None, "updated_at": time.time()})
    return {"ok": True, "case_id": int(cid)}


@route("POST", "/api/cases/{cid}/restore")
def api_restore_case(h, cid, body=None, **_):
    """D-096: bring a deleted case back, into its former batch if that batch still exists."""
    c = db.q1("SELECT id, deleted_at, deleted_batch_id FROM cases WHERE id=?", (int(cid),))
    if not c:
        raise ApiError(404, "case not found")
    if not c["deleted_at"]:
        return {"ok": True, "case_id": int(cid), "already": True}
    bid = c["deleted_batch_id"] if c["deleted_batch_id"] and db.q1("SELECT id FROM batches WHERE id=?",
                                                                    (c["deleted_batch_id"],)) else None
    db.update("cases", int(cid), {"deleted_at": None, "deleted_by": None, "deleted_batch_id": None, "batch_id": bid,
                                  "updated_at": time.time()})
    return {"ok": True, "case_id": int(cid), "batch_id": bid}


@route("POST", "/api/cases/{cid}/leave_batch")
def api_leave_batch(h, cid, body=None, **_):
    """D-076: take a case out of its batch. The case and everything in it (sources, results, reviews, jobs, costs) stay
    exactly as they are; it becomes a single case. The former batch is recorded in the case's settings."""
    c = db.q1("SELECT id, batch_id, settings_json FROM cases WHERE id=?", (int(cid),))
    if not c:
        raise ApiError(404, "case not found")
    if not c["batch_id"]:
        raise ApiError(400, "this case is not in a batch")
    st = json.loads(c["settings_json"] or "{}")
    st.setdefault("_left_batches", []).append({"batch_id": c["batch_id"], "at": time.time(),
                                               "by": getattr(h, "user", None)})
    db.update("cases", int(cid), {"batch_id": None, "settings_json": json.dumps(st), "updated_at": time.time()})
    return {"ok": True, "case_id": int(cid), "former_batch_id": c["batch_id"]}


@route("GET", "/api/cases/{cid}")
def api_case(h, cid, **_):
    c = db.q1("SELECT * FROM cases WHERE id=?", (int(cid),))
    if not c:
        raise ApiError(404, "case not found")
    c["batch"] = db.q1("SELECT id, name FROM batches WHERE id=?", (c["batch_id"],)) if c.get("batch_id") else None  # D-057
    if c["batch"]:  # D-066: previous / next case of the same batch, in the batch page's order (by case id)
        ids = [r["id"] for r in db.q("SELECT id FROM cases WHERE batch_id=? ORDER BY id", (c["batch_id"],))]
        i = ids.index(c["id"]) if c["id"] in ids else -1
        c["batch"] = {**c["batch"], "pos": i + 1, "n": len(ids),
                      "prev": ids[i - 1] if i > 0 else None, "next": ids[i + 1] if 0 <= i < len(ids) - 1 else None}
    c["identity"] = json.loads(c.pop("identity_json") or "{}")
    c["settings"] = json.loads(c.pop("settings_json") or "{}")
    # pages already read for this case (all runs); the fetch limit counts these (same rule as research.fetch_candidates)
    c["fetched_count"] = db.q1("SELECT COUNT(*) n FROM sources WHERE case_id=? AND origin IN ('search','followed_link')",
                               (int(cid),))["n"]
    c["max_fetch"] = c["settings"].get("max_fetch", DEFAULT_SETTINGS["max_fetch"])
    c["statuses"] = case_statuses(int(cid))
    return c


@route("PUT", "/api/cases/{cid}")
def api_edit_case(h, cid, body, **_):
    c = db.q1("SELECT * FROM cases WHERE id=?", (int(cid),))
    upd = {k: body[k] for k in ("name", "location", "date_text", "date_start", "date_end", "details", "known_links", "aliases") if k in body}
    if "settings" in body:
        st = json.loads(c["settings_json"] or "{}")
        st.update({k: v for k, v in body["settings"].items() if k in DEFAULT_SETTINGS})
        upd["settings_json"] = json.dumps(st)
    upd["updated_at"] = time.time()
    db.update("cases", int(cid), upd)
    return {"ok": True}


@route("POST", "/api/cases/{cid}/research")
def api_research(h, cid, body, **_):
    c = db.q1("SELECT * FROM cases WHERE id=?", (int(cid),))
    if not c:
        raise ApiError(404, "case not found")
    if c.get("deleted_at"):  # D-096
        raise ApiError(409, "this case is in Deleted cases; restore it before running it")
    st = json.loads(c["settings_json"] or "{}")
    # D-045: a re-run uses the case's own mode unless the request names one; cases from before D-045 analyze as before
    run_mode = check_run_mode(body.get("run_mode") or st.get("run_mode"))
    # K-61 fix: Search & analyze from the re-run dialog may name the coding provider, checked exactly like the first
    # form (exists, keys configured, free availability check, caps cover one worst-case request) before anything runs
    mode = None
    if run_mode == "search_analyze" and body.get("mode"):
        merged = {**global_settings(), **st}
        mode = check_mode(body.get("mode"), merged)
        if mode and mode != "single":
            bad = [v["reason"] for v in provider_checks(mode, merged).values() if not v["ok"]]
            if bad:
                raise ApiError(400, "; ".join(bad) + ". Nothing was started.")
            from .coding import case_spent, minimum_request_check
            spent_oa = db.q1("SELECT COALESCE(SUM(cost_usd),0) c FROM usage WHERE case_id=? AND kind='model' AND provider "
                             "IN ('openai','openai_compatible')", (int(cid),))["c"] or 0.0
            short = minimum_request_check(mode, merged, spent=case_spent(int(cid)), spent_openai=float(spent_oa))
            if short:
                raise ApiError(400, short + " Raise the limit or choose another option. Nothing was started.")
    changed = False
    if body.get("run_mode") and st.get("run_mode") != run_mode:
        st["run_mode"] = run_mode
        changed = True
    if mode and mode != "single" and st.get("coding_mode") != mode:
        st["coding_mode"] = mode
        changed = True
    if changed:
        db.update("cases", int(cid), {"settings_json": json.dumps(st), "updated_at": time.time()})
    params = {"identity_confirmed": bool(body.get("identity_confirmed"))}
    if run_mode == "search_only":
        params["search_only"] = True
    elif mode:
        params["mode"] = mode
    return {"job_id": jobs.enqueue(int(cid), "research", params), "run_mode": run_mode}


@route("POST", "/api/cases/{cid}/recode")
def api_recode(h, cid, body, **_):
    c = db.q1("SELECT * FROM cases WHERE id=?", (int(cid),))
    if not c:
        raise ApiError(404, "case not found")
    if c.get("deleted_at"):  # D-096
        raise ApiError(409, "this case is in Deleted cases; restore it before running it")
    from .research import usable_passage_count
    active = db.q1("SELECT id FROM jobs WHERE case_id=? AND status IN ('queued','running')", (int(cid),))
    if not active and usable_passage_count(int(cid)) == 0:  # D-045: refuse before any job or paid request exists
        read_no_text = db.q1("SELECT COUNT(*) n FROM sources WHERE case_id=? AND fetch_status='ok' AND COALESCE(n_passages,0)=0",
                             (int(cid),))["n"]
        raise ApiError(400, "No usable selected source text, so analysis was not started and nothing was billed. "
                       "Select at least one read, relevant source on the Sources tab" +
                       (f"; {read_no_text} read source(s) have no saved text — re-run the search or add their text to "
                        "retrieve it" if read_no_text else "; or run a search / add sources first") + ".")
    st = {**DEFAULT_SETTINGS, **json.loads(c["settings_json"] or "{}")}
    params = {"variables": body.get("variables") or None, "approve_over_budget": bool(body.get("approve_over_budget")),
              "mode": check_mode(body.get("mode"), st)}
    return {"job_id": jobs.enqueue(int(cid), "recode", params)}


@route("GET", "/api/cases/{cid}/job")
def api_job(h, cid, **_):
    # The running job comes first, so its Stop buttons stay visible while a Resume job waits behind it.
    j = db.q1("SELECT * FROM jobs WHERE case_id=? ORDER BY (status='running') DESC, id DESC LIMIT 1", (int(cid),))
    if not j:
        return None
    j["state"] = json.loads(j.pop("state_json") or "{}")
    j["params"] = json.loads(j.pop("params_json") or "{}")
    j["provider_controls"] = {r["provider"]: r for r in db.q("SELECT * FROM provider_controls WHERE job_id=?", (j["id"],))}
    j["queued_after"] = db.q("SELECT id, kind, params_json FROM jobs WHERE case_id=? AND status='queued' AND id<>? ORDER BY id",
                             (int(cid), j["id"]))
    j["log"] = db.q("SELECT * FROM job_log WHERE job_id=? ORDER BY id DESC LIMIT 200", (j["id"],))[::-1]
    j["retrieval"] = retrieval_summary(int(cid), j["id"])
    from .research import timing_summary
    j["timing"] = timing_summary(j["state"])  # D-069
    return j


def retrieval_summary(case_id: int, job_id: int) -> dict:
    """D-054: which retrieval method the case's evidence index uses, and what embeddings cost — this run, split into
    the search phase (evidence-gap check, follow-up) and the coding phase, plus the whole case (all runs)."""
    from .llm.embeddings import model_name
    snap = db.q1("SELECT retrieval_json FROM evidence_snapshots WHERE case_id=? ORDER BY id DESC LIMIT 1", (case_id,))
    used = None
    if snap and snap.get("retrieval_json"):
        try:
            used = json.loads(snap["retrieval_json"]).get("semantic_method")
        except ValueError:
            used = None
    rows = db.q("SELECT job_id, note, cost_usd FROM usage WHERE case_id=? AND kind='embedding'", (case_id,))
    run = {"search": {"requests": 0, "usd": 0.0}, "coding": {"requests": 0, "usd": 0.0}, "other": {"requests": 0, "usd": 0.0}}
    for r in rows:
        if r["job_id"] != job_id:
            continue
        note = r["note"] or ""
        ph = "search" if "phase search" in note else "coding" if "phase coding" in note else "other"
        run[ph]["requests"] += 1
        run[ph]["usd"] += float(r["cost_usd"] or 0)
    return {"configured_model": model_name() or None,
            "method_last_index": used,
            "this_run": {k: {"requests": v["requests"], "usd": round(v["usd"], 6)} for k, v in run.items()},
            "case_total": {"requests": len(rows), "usd": round(sum(float(r["cost_usd"] or 0) for r in rows), 6)}}


@route("GET", "/api/queue")
def api_queue(h, **_):
    """D-067: queue state for the banner: paused?, how many jobs wait, which one runs."""
    p = jobs.queue_paused()
    run = db.q1("SELECT j.id, j.case_id, c.name FROM jobs j JOIN cases c ON c.id=j.case_id WHERE j.status='running' LIMIT 1")
    return {"paused": bool(p), "paused_by": (p or {}).get("by"), "paused_at": (p or {}).get("at"),
            "queued": db.q1("SELECT COUNT(*) n FROM jobs WHERE status='queued'")["n"], "running": run,
            "order": jobs.queue_list()}


@route("POST", "/api/queue/pause")
def api_queue_pause(h, body, **_):
    """D-067: stop starting new jobs; with cancel_running also cancel the job that is running now (before its next
    request; a request already sent may still finish and be billed). Queued jobs stay queued and are not lost."""
    who = getattr(h, "user", None) or "user"
    out = jobs.pause_queue(who, bool((body or {}).get("cancel_running")))
    for jid in out["cancelled"]:
        db.insert("job_log", {"job_id": jid, "at": time.time(), "stage": "", "level": "warn",
                              "message": f"Queue paused and this job cancelled by {who}. Completed work is kept."})
    return out


@route("POST", "/api/jobs/{jid}/run_next")
def api_job_run_next(h, jid, **_):
    """D-071: move a queued job to the front of the queue (it starts when the current job ends)."""
    try:
        out = jobs.run_next(int(jid))
    except ValueError as e:
        raise ApiError(400, str(e))
    db.insert("job_log", {"job_id": int(jid), "at": time.time(), "stage": "", "level": "info",
                          "message": f"Moved to the front of the queue by {getattr(h, 'user', None) or 'user'}."})
    return out


@route("POST", "/api/queue/resume")
def api_queue_resume(h, **_):
    return jobs.resume_queue()


@route("POST", "/api/jobs/{jid}/cancel")
def api_cancel(h, jid, **_):
    jobs.cancel(int(jid))
    return {"ok": True}


PROVIDER_NAMES = {"anthropic": "Claude", "openai": "GPT", "openai_compatible": "OpenAI-compatible"}  # display only
STOP_WARNING = ("A request already sent to the provider cannot be recalled: it may still finish and may still be billed; "
                "its result will be kept. Batches not yet sent will not be sent. The other provider is not affected.")


@route("POST", "/api/jobs/{jid}/providers/{prov}/stop")
def api_stop_provider(h, jid, prov, **_):
    """Stop ONE provider in a job: future batches of that provider are not sent; completed results are kept; the other
    provider keeps running. Checked by the job before every batch."""
    j = db.q1("SELECT * FROM jobs WHERE id=?", (int(jid),))
    if not j:
        raise ApiError(404, "no such job")
    if prov not in PROVIDER_NAMES:
        raise ApiError(400, "unknown provider")
    who = getattr(h, "user", None) or "user"
    db.ex("INSERT OR REPLACE INTO provider_controls (job_id, provider, stop_requested, requested_by, requested_at) "
          "VALUES (?,?,?,?,?)", (int(jid), prov, 1, who, time.time()))
    db.insert("job_log", {"job_id": int(jid), "at": time.time(), "stage": "coding", "level": "warn",
                          "message": f"Stop {PROVIDER_NAMES[prov]} requested by {who}. {STOP_WARNING}"})
    return {"ok": True, "warning": STOP_WARNING}


@route("POST", "/api/jobs/{jid}/providers/{prov}/resume")
def api_resume_provider(h, jid, prov, **_):
    """Resume ONE provider. If the job has not finished that provider yet, the stop flag is simply cleared. If the
    provider already stopped, a follow-up job codes only its stopped variables, in the same comparison group."""
    j = db.q1("SELECT * FROM jobs WHERE id=?", (int(jid),))
    if not j:
        raise ApiError(404, "no such job")
    if prov not in PROVIDER_NAMES:
        raise ApiError(400, "unknown provider")
    who = getattr(h, "user", None) or "user"
    db.ex("UPDATE provider_controls SET stop_requested=0, requested_by=?, requested_at=? WHERE job_id=? AND provider=?",
          (who, time.time(), int(jid), prov))
    st = json.loads(j["state_json"] or "{}")
    pr = (st.get("provider_runs") or {}).get(prov) or {}
    if j["status"] in ("queued", "running") and pr.get("status") in (None, "pending", "running"):
        db.insert("job_log", {"job_id": int(jid), "at": time.time(), "stage": "coding", "level": "info",
                              "message": f"Resume {PROVIDER_NAMES[prov]} by {who}: stop request withdrawn before it took effect"})
        return {"ok": True, "resumed_in_place": True}
    gid = st.get("group_id") or ((st.get("coding_report") or {}).get("group_id"))
    if not gid:
        raise ApiError(400, "this job has no coding run to resume")
    latest = {}
    for r in db.q("SELECT variable, status FROM suggestions WHERE case_id=? AND group_id=? AND provider=? ORDER BY id",
                  (j["case_id"], gid, prov)):
        latest[r["variable"]] = r["status"]
    todo = sorted(v for v, stt in latest.items() if stt == "stopped")
    if not todo:
        raise ApiError(400, f"{PROVIDER_NAMES[prov]} has no stopped variables in this run")
    params = {"resume": {"provider": prov, "role": "reviewer" if pr.get("role") == "reviewer" else "independent",
                         "group_id": gid, "variables": todo,
                         "mode": st.get("coding_mode") or "single", "from_job": int(jid)}}
    new_id = jobs.enqueue(j["case_id"], "recode", params, behind_active=True)
    db.insert("job_log", {"job_id": int(jid), "at": time.time(), "stage": "coding", "level": "info",
                          "message": f"Resume {PROVIDER_NAMES[prov]} by {who}: job {new_id} will code {len(todo)} stopped "
                                     f"variable(s); completed results are not re-sent"})
    return {"ok": True, "job_id": new_id, "variables": todo}


@route("POST", "/api/cases/{cid}/limits")
def api_case_limits(h, cid, body, **_):
    """Set this case's limits to explicit values (raise or lower); every change is recorded in limit_changes."""
    from .config import RAISABLE_LIMITS
    c = db.q1("SELECT * FROM cases WHERE id=?", (int(cid),))
    if not c:
        raise ApiError(404, "no such case")
    st = json.loads(c["settings_json"] or "{}")
    who = getattr(h, "user", None) or "user"
    changed = {}
    for k, v in (body.get("limits") or {}).items():
        if k not in RAISABLE_LIMITS:
            raise ApiError(400, f"{k} is not a case limit")
        nv = check_limit_value(k, v)
        old = st.get(k, DEFAULT_SETTINGS[k])
        if nv != old:
            st[k] = nv
            changed[k] = nv
            db.insert("limit_changes", {"case_id": int(cid), "job_id": None, "key": k, "old_value": str(old),
                                        "new_value": str(nv), "changed_by": who, "reason": body.get("reason") or "set on case",
                                        "at": time.time()})
    db.update("cases", int(cid), {"settings_json": json.dumps(st)})
    return {"ok": True, "changed": changed, "limits": {k: st.get(k, DEFAULT_SETTINGS[k]) for k in RAISABLE_LIMITS}}


@route("POST", "/api/jobs/{jid}/resume")
def api_resume(h, jid, body, **_):
    j = db.q1("SELECT * FROM jobs WHERE id=?", (int(jid),))
    upd = {}
    if body.get("identity_year"):
        c = db.q1("SELECT * FROM cases WHERE id=?", (j["case_id"],))
        if body["identity_year"] not in (c["date_text"] or ""):
            db.update("cases", c["id"], {"date_text": f"{c['date_text']} {body['identity_year']}".strip()})
        upd["identity_confirmed"] = True
    if body.get("identity_confirmed"):
        upd["identity_confirmed"] = True
    if body.get("coding_approved") or body.get("approve_over_budget"):
        upd["coding_approved"] = True  # the owner saw the post-research estimate and chose to start paid coding
    def set_case_limit(key: str, new_value, why: str):
        c = db.q1("SELECT * FROM cases WHERE id=?", (j["case_id"],))
        st = json.loads(c["settings_json"])
        new_value = check_limit_value(key, new_value)
        old = st.get(key, DEFAULT_SETTINGS[key])
        st[key] = new_value
        db.update("cases", c["id"], {"settings_json": json.dumps(st)})
        who = getattr(h, "user", None) or "user"
        msg = (f"case budget changed from ${float(old):.2f} to ${float(new_value):.2f} by {who} ({why})" if key == "budget_usd"
               else f"case limit {key} changed from {old} to {new_value} by {who} ({why})")
        db.insert("job_log", {"job_id": j["id"], "at": time.time(), "stage": "coding", "level": "warn", "message": msg})
        db.insert("limit_changes", {"case_id": c["id"], "job_id": j["id"], "key": key, "old_value": str(old),
                                    "new_value": str(new_value), "changed_by": who, "reason": why, "at": time.time()})

    def set_case_budget(new_budget: float, why: str):
        set_case_limit("budget_usd", new_budget, why)

    if body.get("approve_over_budget"):
        # Approval raises the case budget to exactly what is needed (spent so far + worst-case estimate).
        # It never removes the limit.
        from .coding import case_spent
        est = (json.loads(j["state_json"] or "{}").get("estimate") or {})
        if est.get("cost_high") is None:
            raise ApiError(400, "no cost estimate is available to approve; resume the job to re-estimate")
        st_job = json.loads(j["state_json"] or "{}")
        needs = st_job.get("limit_needs") or {}
        if "budget_usd" in needs or not needs:
            needed = math.ceil((case_spent(j["case_id"]) + float(est["cost_high"])) * 100) / 100
            set_case_budget(needed, "approved the worst-case estimate")
        for key, nd in needs.items():
            if key != "budget_usd":
                set_case_limit(key, nd["needed"], "approved the estimate for this run")
    if body.get("budget_usd") is not None and body.get("budget_usd") != "":
        try:
            b = float(body["budget_usd"])
        except (TypeError, ValueError):
            raise ApiError(400, "budget must be a number")
        if not (0 <= b <= 1000):
            raise ApiError(400, "budget must be between $0 and $1,000 per case")
        set_case_budget(b, "set manually")
    for key, val in (body.get("limits") or {}).items():
        from .config import RAISABLE_LIMITS
        if key in RAISABLE_LIMITS and key != "budget_usd":
            set_case_limit(key, val, "set manually")
    if body.get("manual_only"):
        c = db.q1("SELECT * FROM cases WHERE id=?", (j["case_id"],))
        st = json.loads(c["settings_json"])
        st["model_provider"] = "none"
        db.update("cases", c["id"], {"settings_json": json.dumps(st)})
    jobs.resume(int(jid), upd)
    return {"ok": True}


@route("GET", "/api/cases/{cid}/estimate")
def api_estimate(h, cid, query=None, **_):
    from .coding import case_ledger, estimate, limit_needs, resolve_plan
    query = query or {}
    c = db.q1("SELECT * FROM cases WHERE id=?", (int(cid),))
    st = {**DEFAULT_SETTINGS, **json.loads(c["settings_json"] or "{}")}
    mode = check_mode((query.get("mode") or [None])[0], st)
    variables = [v for v in (query.get("variables") or [""])[0].split(",") if v] or None
    try:
        plan, mode, err = resolve_plan(st, mode)
        if err:
            raise ApiError(400, err)
        est = estimate(c, st, variables, plan=plan or None)
        led = case_ledger(int(cid))
        est.update({"mode": mode, "limit_needs": limit_needs(int(cid), st, est) if plan else {},
                    "ledger": {"spent_total": round(led["spent_total"], 4),
                               "spent_by": {k: round(v, 4) for k, v in led["spent_by"].items()},
                               "attempts_by": led["attempts_by"], "attempts_total": led["attempts_total"]},
                    "limits": {k: st.get(k) for k in ("budget_usd", "openai_budget_usd", "max_openai_attempts_per_case",
                                                      "max_model_attempts_per_case")},
                    "manual": not plan})
        return est
    except ApiError:
        raise
    except Exception as e:
        traceback.print_exc()
        raise ApiError(500, f"cost estimate failed: {type(e).__name__}: {e}")


@route("GET", "/api/estimate_preview")
def api_estimate_preview(h, query, **_):
    """Stage-1 (before research) estimate for the first form, per coding mode (D-036). It cannot know the sources yet,
    so the provider lines are a PRELIMINARY RANGE whose high end is the WORST-CASE RESERVE used by the budget check.
    One shared search line, counted once whatever the mode. Optional query overrides: budget_usd, openai_budget_usd,
    max_queries (the values typed in the form; they are validated, never trusted as cost totals)."""
    from .coding import preliminary_estimate
    s = global_settings()
    query = query or {}
    for k in ("budget_usd", "openai_budget_usd", "max_queries"):
        v = (query.get(k) or [None])[0]
        if v not in (None, ""):
            try:
                s[k] = check_limit_value(k, float(v)) if k != "max_queries" else max(1, int(float(v)))
            except (TypeError, ValueError):
                raise ApiError(400, f"{k} must be a number")
    mode = check_mode((query.get("mode") or [None])[0], s) or s.get("coding_mode") or "single"
    return preliminary_estimate(s, mode)


# ----------------------------------------------------------------------------- sources
@route("GET", "/api/cases/{cid}/source_counts")
def api_source_counts(h, cid, **_):
    """D-045: discovered (distinct result addresses from searches), retrieved, relevant / uncertain / irrelevant,
    failed or blocked, selected (not deselected) and usable for analysis. Read-only: never starts search or analysis."""
    from .export import source_counts
    return source_counts(int(cid))


@route("GET", "/api/cases/{cid}/sources")
def api_sources(h, cid, **_):
    return db.q("SELECT * FROM sources WHERE case_id=? ORDER BY id", (int(cid),))


@route("GET", "/api/cases/{cid}/source_checklist")
def api_source_checklist(h, cid, **_):
    """D-090 (item 4): which kinds of sources this case has and which are still missing (live, free)."""
    from .research import source_checklist
    return source_checklist(int(cid))


@route("POST", "/api/cases/{cid}/sources")
def api_add_source(h, cid, body, **_):
    from .research import ingest_manual
    kind = body.get("kind")
    payload = dict(body)
    if kind == "file" and str(body.get("filename", "")).lower().endswith(".zip"):
        return _add_zip(h, int(cid), base64.b64decode(body["data"]), body["filename"])
    if kind == "file":
        name = re.sub(r"[^\w.\- ]", "_", body["filename"])
        p = DATA_DIR / "files" / f"upload_{int(time.time()*1000)}_{name}"
        p.write_bytes(base64.b64decode(body["data"]))
        payload = {"filename": body["filename"], "path": str(p), "title": body.get("title"), "url": body.get("url", "")}
    sid = ingest_manual(int(cid), kind, payload)
    db.update("sources", sid, {"added_by": getattr(h, "user", None)})
    return db.q1("SELECT * FROM sources WHERE id=?", (sid,))


ZIP_TYPES = (".pdf", ".html", ".htm", ".docx", ".txt", ".md")
ZIP_MAX_FILES = 100
ZIP_MAX_BYTES = 300 * 1024 * 1024


def _add_zip(h, cid: int, data: bytes, zipname: str) -> dict:
    """D-090 (item 5): a zipped folder of the researchers' files (e.g. a case folder downloaded from Google Drive) becomes
    one source per readable file. Only PDF, HTML, DOCX, TXT and MD; at most 100 files and 300 MB unpacked; file names
    are flattened (no paths from the archive are used on disk); other files are listed as skipped."""
    import io
    import zipfile
    from .research import ingest_manual
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ApiError(400, "not a readable .zip file")
    members = [m for m in z.infolist() if not m.is_dir() and not os.path.basename(m.filename).startswith((".", "~$"))
               and "__MACOSX" not in m.filename]
    ok = [m for m in members if m.filename.lower().endswith(ZIP_TYPES)]
    skipped = [m.filename for m in members if m not in ok]
    if len(ok) > ZIP_MAX_FILES:
        raise ApiError(400, f"the archive has {len(ok)} readable files; the limit is {ZIP_MAX_FILES} per upload")
    if sum(m.file_size for m in ok) > ZIP_MAX_BYTES:
        raise ApiError(400, "the archive is larger than 300 MB unpacked")
    added = []
    for m in ok:
        name = re.sub(r"[^\w.\- ]", "_", os.path.basename(m.filename))[:120]
        p = DATA_DIR / "files" / f"upload_{int(time.time()*1000)}_{name}"
        p.write_bytes(z.read(m))
        sid = ingest_manual(cid, "file", {"filename": name, "path": str(p), "title": os.path.splitext(name)[0],
                                          "url": ""})
        db.update("sources", sid, {"added_by": getattr(h, "user", None),
                                   "found_via": f"uploaded folder: {zipname} / {m.filename}"[:300]})
        added.append(db.q1("SELECT id, title, fetch_status, fetch_error FROM sources WHERE id=?", (sid,)))
    return {"zip": True, "added": added, "skipped": skipped}


@route("PATCH", "/api/sources/{sid}")
def api_patch_source(h, sid, body, **_):
    s = db.q1("SELECT * FROM sources WHERE id=?", (int(sid),))
    upd = {}
    if "excluded" in body:
        upd["excluded"] = 1 if body["excluded"] else 0
        upd["exclude_reason"] = body.get("reason", "")
        if not body["excluded"] and s.get("incident_label") in ("different_incident", "unrelated"):
            # D-082: a researcher restored a source the incident check had excluded. Record that, so the models are not
            # told it is about a different incident and the check does not exclude it again.
            upd["incident_label"] = "kept_by_reviewer"
            upd["incident_note"] = (f"Restored by reviewer ({body.get('reason') or 'no reason given'}). "
                                    f"Incident check had said: {s.get('incident_note') or ''}")[:600]
    if body.get("relevance_status") in ("relevant", "uncertain", "irrelevant"):
        upd["relevance_status"] = body["relevance_status"]
        upd["relevance_reason"] = f"set by reviewer: {body.get('reason','')}".strip()
    if body.get("source_type"):
        upd["source_type"] = body["source_type"]
    db.update("sources", int(sid), upd)
    affected = []
    if upd.get("excluded") == 1 or upd.get("relevance_status") == "irrelevant":
        for sg in db.q("SELECT id, variable, evidence_json FROM suggestions WHERE case_id=? AND stale=0", (s["case_id"],)):
            ev = json.loads(sg["evidence_json"] or "[]")
            if any(e.get("source_id") == int(sid) for e in ev):
                db.update("suggestions", sg["id"], {"stale": 1, "stale_reason": f"cites excluded source S{sid}"})
                affected.append(sg["variable"])
    return {"ok": True, "affected_variables": sorted(set(affected))}


@route("GET", "/api/sources/{sid}/passages")
def api_passages(h, sid, **_):
    src = db.q1("SELECT * FROM sources WHERE id=?", (int(sid),))
    return {"source": src, "passages": db.q("SELECT id,seq,page,para,text FROM passages WHERE source_id=? ORDER BY seq", (int(sid),))}


@route("GET", "/api/cases/{cid}/searches")
def api_searches(h, cid, **_):
    qs = db.q("SELECT * FROM search_queries WHERE case_id=? ORDER BY id", (int(cid),))
    fetched = {r["url"] for r in db.q("SELECT url FROM sources WHERE case_id=?", (int(cid),))}
    for q in qs:
        q["results"] = db.q("SELECT url,title,snippet,rank,published,identity_score FROM search_results WHERE query_id=? ORDER BY rank", (q["id"],))
        for r in q["results"]:
            r["fetched"] = r["url"] in fetched
    return qs


@route("GET", "/api/cases/{cid}/evidence_search")
def api_evidence_search(h, cid, query, **_):
    from .retrieval import CorpusIndex, load_case_passages
    qtext = (query.get("q") or [""])[0]
    from .retrieval import get_index
    idx = get_index(int(cid))
    return {"method": f"BM25 + {idx.semantic_method}", "hits": idx.search(qtext, k=int((query.get("k") or ["15"])[0]))}


# ----------------------------------------------------------------------------- results & review
@route("GET", "/api/cases/{cid}/results")
def api_results(h, cid, **_):
    from .export import case_results
    r = case_results(int(cid))
    r["sources"] = list(r["sources"].values())
    return r


@route("POST", "/api/cases/{cid}/review")
def api_review(h, cid, body, **_):
    from .coding import schema_for_case
    from .validator import split_values
    cid = int(cid)
    var, action = body["variable"], body["action"]
    case = db.q1("SELECT * FROM cases WHERE id=?", (cid,))
    f = next((x for x in schema_for_case(case)["fields"] if x["name"] == var), None)
    if not f:
        raise ApiError(404, "unknown variable")
    from .coding import provider_of, suggestion_sets
    sets = suggestion_sets(cid).get(var)
    sugg = sets["display"] if sets else None
    old = db.q1("SELECT * FROM reviews WHERE case_id=? AND variable=?", (cid, var))
    reason = (body.get("reason") or "").strip()
    if body.get("suggestion_id"):
        pick = db.q1("SELECT s.*, r.model AS run_model FROM suggestions s LEFT JOIN runs r ON r.id=s.run_id "
                     "WHERE s.id=? AND s.case_id=? AND s.variable=?", (int(body["suggestion_id"]), cid, var))
        if not pick:
            raise ApiError(400, "that suggestion does not belong to this case and variable")
        sugg = pick
    if action == "accept":
        if not sugg:
            raise ApiError(400, "nothing to accept")
        comp = sets.get("comparison") if sets else None
        if comp and comp["status"] != "model_agreement" and not body.get("suggestion_id") \
                and sugg.get("display_kind") != "form_prefill":  # D-084: the form prefill is accepted as a human value
            raise ApiError(400, "the providers' suggestions differ — choose which suggestion to accept, or edit the value")
        if sugg["status"] in ("model_error", "validation_failed"):
            raise ApiError(400, "an invalid provider output cannot be accepted — edit the value instead")
        value = sugg["value"] or ""
        action_name = "accepted"
    elif action == "accept_candidate":
        # D-085: a reviewer accepts one of a provider's own uncertain candidate values (an 'alternative' it proposed
        # without enough support). Human decision, recorded with the provider and its evidence status.
        from . import evidence_status as es_mod
        if not body.get("suggestion_id"):
            raise ApiError(400, "choose which provider's candidate to accept")
        value = str(body.get("value", "")).strip()
        alts = [str((a or {}).get("value") or "").strip() for a in es_mod.alternatives_of(dict(sugg))]
        if not value or value not in alts:
            raise ApiError(400, "that value is not one of this provider's candidate values")
        if f["type"] == "categorical":
            allowed = {c["code"].upper(): c["code"] for c in f["codes"]} | {m.upper(): m for m in f.get("missing_codes", [])}
            parts = split_values(value)
            if any(p.upper() not in allowed for p in parts) or (not f.get("multi") and len(parts) > 1):
                raise ApiError(400, f"not a valid codebook value for {var}: {value}")
            value = ", ".join(allowed[p.upper()] for p in parts)
        prov = provider_of(dict(sugg)) or "model"
        reason = reason or (f"Accepted {prov} candidate value (evidence status {sugg.get('evidence_status') or 'not recorded'}; "
                            f"the model did not support it enough to suggest it)")
        action_name = "accepted"
    elif action == "edit":
        value = str(body.get("value", "")).strip()
        if not reason:
            raise ApiError(400, "a reason is required when editing a value")
        if f["type"] == "categorical" and value:
            allowed = {c["code"].upper(): c["code"] for c in f["codes"]} | {m.upper(): m for m in f.get("missing_codes", [])}
            parts = split_values(value)
            bad = [p for p in parts if p.upper() not in allowed]
            if bad:
                raise ApiError(400, f"not a codebook code for {var}: {', '.join(bad)}")
            if not f.get("multi") and len(parts) > 1:
                raise ApiError(400, f"{var} is single-select in the active codebook")
            value = ", ".join(allowed[p.upper()] for p in parts)
        action_name = "edited"
    elif action == "clear":
        value, action_name = "", "cleared"
        if not reason:
            raise ApiError(400, "a reason is required when clearing")
    elif action == "defer":
        value, action_name = (old["value"] if old else ""), "deferred"
    elif action == "reset":
        db.ex("DELETE FROM reviews WHERE case_id=? AND variable=?", (cid, var))
        db.insert("review_history", {"case_id": cid, "variable": var, "old_value": old["value"] if old else None, "new_value": None,
                                     "action": "reset", "reason": reason, "suggestion_id": sugg["id"] if sugg else None, "at": time.time(),
                                     "reviewer": getattr(h, "user", None)})
        return {"ok": True}
    else:
        raise ApiError(400, "unknown action")
    who = getattr(h, "user", None)
    if sugg and action_name == "accepted" and sugg.get("display_kind") == "two_providers":
        sp = "anthropic+openai"  # both providers independently gave this value; the human accepted it
    else:
        sp = provider_of(dict(sugg)) if (sugg and action_name == "accepted") else None
    db.ex("INSERT OR REPLACE INTO reviews (case_id,variable,value,action,reason,suggestion_id,updated_at,reviewer,source_provider) "
          "VALUES (?,?,?,?,?,?,?,?,?)",
          (cid, var, value, action_name, reason, sugg["id"] if sugg else None, time.time(), who, sp))
    db.insert("review_history", {"case_id": cid, "variable": var, "old_value": old["value"] if old else None, "new_value": value,
                                 "action": action_name, "reason": reason, "suggestion_id": sugg["id"] if sugg else None, "at": time.time(),
                                 "reviewer": who, "source_provider": sp})
    return {"ok": True}


@route("GET", "/api/cases/{cid}/bulk_agreements")
def api_bulk_agreements(h, cid, **_):
    """Variables eligible for bulk confirmation of independent model agreement. Read-only."""
    from .agreement import eligible_summary
    return eligible_summary(int(cid))


@route("POST", "/api/cases/{cid}/bulk_confirm")
def api_bulk_confirm(h, cid, body, **_):
    """Write Human final for the variables the reviewer left checked — only those still eligible at this moment."""
    from .agreement import AcknowledgementRequired, bulk_confirm
    variables = body.get("variables")
    if not isinstance(variables, list) or not variables:
        raise ApiError(400, "choose at least one variable to confirm")
    if not body.get("confirmed"):
        raise ApiError(400, "explicit confirmation is required")
    try:
        return bulk_confirm(int(cid), [str(v) for v in variables], getattr(h, "user", None),
                            acknowledged_cross_version=bool(body.get("acknowledged_cross_version")))
    except AcknowledgementRequired as e:
        raise ApiError(400, str(e))


@route("GET", "/api/cases/{cid}/version_diff")
def api_version_diff(h, cid, query, **_):
    """Version-difference panel (D-035 retained, D-036): for one variable, the Claude and OpenAI results' evidence,
    codebook, prompt/analysis and model versions, run dates, cache status, which dimensions differ, and the sources
    and passages added / removed / changed between the two evidence versions. Read-only."""
    from .coding import suggestion_sets, version_differences
    var = (query.get("variable") or [None])[0]
    cells = ((suggestion_sets(int(cid)).get(var) or {}).get("cells") or {})
    rows = {k: (cells.get(k) or {}).get("row") for k in ("anthropic", "openai")}
    if not all(rows.values()):
        raise ApiError(400, "both providers need a result for this variable")

    def run(r):
        return db.q1("SELECT * FROM runs WHERE id=?", (r.get("run_id"),)) or {}

    def snap(sid):
        return db.q1("SELECT * FROM evidence_snapshots WHERE id=?", (sid,)) if sid else None

    def spec(pid):
        return db.q1("SELECT * FROM analysis_specs WHERE id=?", (pid,)) if pid else None
    side = {}
    for k, r in rows.items():
        ru = run(r)
        side[k] = {"provider": k, "model": r.get("model") or ru.get("model"), "run_id": ru.get("id"),
                   "original_run_id": r.get("cache_source_run_id") or ru.get("id"),
                   "generated_at": r.get("generated_at") or r.get("created_at"), "cache_status": r.get("cache_status") or "new",
                   "evidence_snapshot_id": r.get("evidence_snapshot_id"), "analysis_spec_id": r.get("analysis_spec_id"),
                   "codebook_version": ru.get("schema_version_id"), "prompt_version": ru.get("prompt_version"),
                   "value": r.get("value"), "status": r.get("status")}
    a, b = rows["anthropic"], rows["openai"]
    out = {"variable": var, "claude": side["anthropic"], "openai": side["openai"],
           "differences": version_differences(a, b, run(a), run(b))}
    sa, sb = snap(a.get("evidence_snapshot_id")), snap(b.get("evidence_snapshot_id"))
    if sa and sb and sa["id"] != sb["id"]:
        s1, s2 = set(json.loads(sa["sources_json"] or "[]")), set(json.loads(sb["sources_json"] or "[]"))
        out["sources"] = {"only_in_claude_version": sorted(s1 - s2), "only_in_openai_version": sorted(s2 - s1)}
        if sa.get("passages_json") and sb.get("passages_json"):
            p1, p2 = json.loads(sa["passages_json"]), json.loads(sb["passages_json"])
            out["passages"] = {"only_in_claude_version": sorted(set(p1) - set(p2)),
                               "only_in_openai_version": sorted(set(p2) - set(p1)),
                               "changed_text": sorted(x for x in set(p1) & set(p2) if p1[x] != p2[x])}
        else:
            out["passages"] = None  # one snapshot predates the passage list
    elif not (sa and sb):
        out["sources"] = None  # at least one result predates evidence versioning ("version not recorded")
    qa, qb = spec(a.get("analysis_spec_id")), spec(b.get("analysis_spec_id"))
    if qa and qb and qa["id"] != qb["id"]:
        out["analysis"] = {k: [qa.get(k), qb.get(k)] for k in ("prompt_version", "rules_sha", "response_schema_version",
                                                               "batching_json", "codebook_version") if qa.get(k) != qb.get(k)}
    return out


@route("GET", "/api/cases/{cid}/history")
def api_history(h, cid, query, **_):
    var = (query.get("variable") or [None])[0]
    sugg = db.q("SELECT id,run_id,variable,value,status,created_at,stale,stale_reason FROM suggestions WHERE case_id=? AND variable=? ORDER BY id",
                (int(cid), var))
    rev = db.q("SELECT * FROM review_history WHERE case_id=? AND variable=? ORDER BY id", (int(cid), var))
    return {"suggestions": sugg, "reviews": rev}


@route("GET", "/api/cases/{cid}/usage")
def api_usage(h, cid, **_):
    rows = db.q("SELECT * FROM usage WHERE case_id=? ORDER BY id", (int(cid),))
    tot = {"model_usd": sum(r["cost_usd"] or 0 for r in rows if r["kind"] == "model"),
           "anthropic_usd": sum(r["cost_usd"] or 0 for r in rows if r["kind"] == "model" and r["provider"] == "anthropic"),
           "openai_usd": sum(r["cost_usd"] or 0 for r in rows if r["kind"] == "model" and r["provider"] == "openai"),
           "combined_usd": sum(r["cost_usd"] or 0 for r in rows),
           "reasoning_tokens": sum(r.get("reasoning_tokens") or 0 for r in rows),
           "search_usd": sum(r["cost_usd"] or 0 for r in rows if r["kind"] == "search"),
           "search_queries_billed": sum(1 for r in rows if r["kind"] == "search"),
           "search_price_unknown": any(r["kind"] == "search" and r["cost_usd"] is None for r in rows),
           "web_fetch_usd": sum(r["cost_usd"] or 0 for r in rows if r["kind"] == "fetch"),  # D-080 Claude web fetch
           "web_fetches": sum(1 for r in rows if r["kind"] == "fetch"),
           "input_tokens": sum(r["input_tokens"] or 0 for r in rows), "output_tokens": sum(r["output_tokens"] or 0 for r in rows)}
    calls = db.q("SELECT id, run_id, group_id, provider, model, role, batch_no, n_batches, status, incomplete_reason, error, "
                 "http_attempts, request_id, input_tokens, cached_input_tokens, output_tokens, reasoning_tokens, "
                 "max_output_tokens, cost_usd, cost_estimated, cache_status, duration_s, at FROM model_calls "
                 "WHERE case_id=? ORDER BY id", (int(cid),))
    from .coding import case_ledger
    led = case_ledger(int(cid))
    return {"rows": rows, "totals": tot, "runs": db.q("SELECT * FROM runs WHERE case_id=? ORDER BY id", (int(cid),)),
            "model_calls": calls, "attempts": {"by_provider": led["attempts_by"], "total": led["attempts_total"]}}


# ----------------------------------------------------------------------------- export (binary)
def export_response(h, cid, query):
    from . import export
    fmt = (query.get("format") or ["xlsx"])[0]
    unrev = (query.get("unreviewed") or ["0"])[0] == "1"
    c = db.q1("SELECT * FROM cases WHERE id=?", (int(cid),))
    if fmt in ("sources", "sources_csv"):  # D-045: sources only, no coding results; works before any analysis
        include_all = (query.get("all") or ["0"])[0] == "1"
        sbase = re.sub(r"[^\w\-]+", "_", c["name"])[:40] + ("_sources_all" if include_all else "_sources")
        if fmt == "sources_csv":
            return h.send_bytes(export.sources_csv(int(cid), include_all).encode("utf-8-sig"), "text/csv; charset=utf-8", f"{sbase}.csv")
        return h.send_bytes(export.sources_xlsx(int(cid), include_all),
                            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", f"{sbase}.xlsx")
    base = re.sub(r"[^\w\-]+", "_", c["name"])[:40] + ("_UNREVIEWED" if unrev else "_reviewed")
    if fmt == "tsv":
        return h.send_bytes(export.tsv(int(cid), unrev).encode("utf-8"), "text/tab-separated-values; charset=utf-8", f"{base}.tsv")
    if fmt == "json":
        return h.send_bytes(json.dumps(export.json_export(int(cid), unrev), indent=2, default=str).encode(), "application/json",
                            f"{base}.json")
    if fmt == "caserow":
        import io
        import openpyxl
        from .export import _cell_value, case_results, export_value
        res = case_results(int(cid))
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "WFD_Cases"
        ws.append([r["raw_header"] for r in res["rows"]])
        ws.append([_cell_value(export_value(r, unrev)[0], r["type"]) for r in res["rows"]])
        buf = io.BytesIO()
        wb.save(buf)
        return h.send_bytes(buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", f"{base}_case_row.xlsx")
    return h.send_bytes(export.xlsx(int(cid), unrev), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", f"{base}.xlsx")


# ----------------------------------------------------------------------------- handler
class Handler(BaseHTTPRequestHandler):
    server_version = "WFDCodingAssistant/0.1"

    def log_message(self, fmt, *args):
        if os.environ.get("WFD_VERBOSE"):
            sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
                                                    "script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        for h in getattr(self, "_extra_headers", []):
            self.send_header(*h)
        super().end_headers()

    def client_ip(self) -> str:
        # Render sits behind Cloudflare, which sets CF-Connecting-IP / True-Client-IP and overwrites any value a client
        # sends. The first X-Forwarded-For entry is client-controlled, so it is never trusted.
        if os.environ.get("WFD_TRUST_PROXY"):
            for hdr in ("CF-Connecting-IP", "True-Client-IP"):
                v = (self.headers.get(hdr) or "").strip()
                if v:
                    return v[:64]
        return self.client_address[0]

    def is_https(self) -> bool:
        return self.headers.get("X-Forwarded-Proto", "").lower() == "https" or bool(os.environ.get("WFD_SECURE_COOKIE"))

    def send_json(self, obj, status=200):
        data = json.dumps(obj, default=str).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def send_bytes(self, data: bytes, ctype: str, filename: str | None = None, cache: str | None = None):
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        if cache:
            self.send_header("Cache-Control", cache)
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(data)

    def _dispatch(self, method):
        u = urlparse(self.path)
        path, query = u.path, parse_qs(u.query)
        self._extra_headers = []
        try:
            if path == "/healthz":
                return self.send_json({"ok": True})
            if path.startswith("/api/") and method in ("POST", "PUT", "PATCH") and \
                    not (self.headers.get("Content-Type") or "").startswith("application/json"):
                raise ApiError(415, "requests must be sent as JSON")
            if path == "/api/login" and method == "POST":
                n = int(self.headers.get("Content-Length") or 0)
                b = json.loads(self.rfile.read(min(n, 10000)) or b"{}") if n else {}
                if not auth.enabled():
                    return self.send_json({"ok": True, "user": "local"})
                ok, msg = auth.check_login(self.client_ip(), str(b.get("name", ""))[:80], str(b.get("password", "")))
                if not ok:
                    raise ApiError(401, msg)
                name = str(b["name"]).strip()[:80]
                self._extra_headers.append(("Set-Cookie", auth.set_cookie_header(auth.make_token(name), self.is_https())))
                return self.send_json({"ok": True, "user": name})
            if path == "/api/logout" and method == "POST":
                self._extra_headers.append(("Set-Cookie", auth.set_cookie_header("", self.is_https(), clear=True)))
                return self.send_json({"ok": True})
            self.user = auth.current_user(self.headers)
            if path == "/api/me":
                return self.send_json({"user": self.user, "login_required": auth.enabled()})
            if path.startswith("/api/") and not self.user:
                raise ApiError(401, "login required")
            if path.startswith("/api/"):
                m = re.match(r"^/api/cases/(\d+)/export$", path)
                if m and method == "GET":
                    return export_response(self, m.group(1), query)
                m = re.match(r"^/api/batches/(\d+)/export_full$", path)
                if m and method == "GET":  # D-065: single-case Excel detail for the selected cases, in one workbook
                    from .batches import full_details_xlsx
                    b = db.q1("SELECT name FROM batches WHERE id=?", (int(m.group(1)),))
                    if not b:
                        raise ApiError(404, "batch not found")
                    ids = [int(x) for x in re.findall(r"\d+", (query.get("cases") or [""])[0])]
                    unrev = (query.get("unreviewed") or ["0"])[0] == "1"
                    data, _info = full_details_xlsx(int(m.group(1)), ids or None, unrev)
                    fn = re.sub(r"[^\w\-]+", "_", b["name"])[:40] + ("_details_UNREVIEWED" if unrev else "_details_reviewed") + ".xlsx"
                    return self.send_bytes(data, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", fn)
                m = re.match(r"^/api/batches/(\d+)/export_models$", path)
                if m and method == "GET":  # D-062: workbook columns, one row per model per case
                    from .batches import model_rows_xlsx
                    b = db.q1("SELECT name FROM batches WHERE id=?", (int(m.group(1)),))
                    if not b:
                        raise ApiError(404, "batch not found")
                    ids = [int(x) for x in re.findall(r"\d+", (query.get("cases") or [""])[0])]
                    data, _info = model_rows_xlsx(int(m.group(1)), ids or None)
                    fn = re.sub(r"[^\w\-]+", "_", b["name"])[:40] + "_model_rows.xlsx"
                    return self.send_bytes(data, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", fn)
                m = re.match(r"^/api/batches/(\d+)/export$", path)
                if m and method == "GET":  # D-057: one workbook for the whole batch
                    from .batches import batch_xlsx
                    b = db.q1("SELECT name FROM batches WHERE id=?", (int(m.group(1)),))
                    if not b:
                        raise ApiError(404, "batch not found")
                    unrev = (query.get("unreviewed") or ["0"])[0] == "1"
                    fn = re.sub(r"[^\w\-]+", "_", b["name"])[:40] + ("_UNREVIEWED" if unrev else "_reviewed") + ".xlsx"
                    return self.send_bytes(batch_xlsx(int(m.group(1)), unrev),
                                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", fn)
                body = {}
                if method in ("POST", "PUT", "PATCH"):
                    n = int(self.headers.get("Content-Length") or 0)
                    if n > 120 * 1024 * 1024:
                        raise ApiError(413, "upload too large (max ~80 MB file)")
                    raw = self.rfile.read(n) if n else b"{}"
                    body = json.loads(raw or b"{}")
                for mth, rx, fn in ROUTES:
                    if mth == method:
                        mm = rx.match(path)
                        if mm:
                            return self.send_json(fn(self, body=body, query=query, **mm.groupdict()))
                raise ApiError(404, f"no route {method} {path}")
            if method != "GET":
                raise ApiError(405, "method not allowed")
            fp = (WEB / (path.lstrip("/") or "index.html")).resolve()
            if not str(fp).startswith(str(WEB.resolve())) or not fp.is_file():
                fp = WEB / "index.html"
            ctype = mimetypes.guess_type(str(fp))[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype in ("application/javascript",):
                ctype += "; charset=utf-8"
            # K-16: the interface files must never be served from a stale browser copy after a deploy — the browser
            # re-checks them on every load (they are small; no build step, so no hashed file names)
            return self.send_bytes(fp.read_bytes(), ctype, cache="no-cache, must-revalidate")
        except ApiError as e:
            return self.send_json({"error": e.msg}, e.status)
        except Exception as e:
            traceback.print_exc()
            return self.send_json({"error": f"{type(e).__name__}: {e}"}, 500)

    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    def do_PUT(self):
        self._dispatch("PUT")

    def do_PATCH(self):
        self._dispatch("PATCH")


def main():
    host = os.environ.get("WFD_HOST", "127.0.0.1")
    port = int(os.environ.get("WFD_PORT") or os.environ.get("PORT") or "8765")
    if host not in ("127.0.0.1", "localhost", "::1") and not auth.enabled():
        print("Refusing to start: WFD_HOST makes the app reachable from other computers, but no WFD_PASSWORD is set.\n"
              "Set WFD_PASSWORD (a long team password) in the environment or .env, or use WFD_HOST=127.0.0.1.")
        sys.exit(2)
    db.conn()
    bootstrap_schema()
    jobs.start_worker()
    srv = ThreadingHTTPServer((host, port), Handler)
    print(f"WFD Coding Assistant running at http://{host}:{port}  (data: {DATA_DIR}; login {'ON' if auth.enabled() else 'off — local only'})")
    print("Press Ctrl+C to stop.")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
