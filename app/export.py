"""Result assembly (shared by the API and exports) and export writers."""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import re
import time

from . import db
from .coding import schema_for_case
from .display import (BULK_HEADERS, COMPARISON_CLASS, CONFIRM_METHOD, interpretation_display, mode_display,
                      provider_api)

VALUE_STATUSES = ("suggested", "derived", "admin_generated", "rule_unclear")
INSUFFICIENT = ("insufficient_evidence", "manual_needed", "not_coded_budget", "model_error", "validation_failed")


def _load(js, default):
    try:
        return json.loads(js) if js else default
    except Exception:
        return default


def validation_detail(s: dict) -> list[str]:
    """(proposed value, reason codes, error messages) from the stored validation record (D-049), so a reviewer can see
    in Excel WHY a suggestion failed or was only partially valid. Empty for rows without a validation record.
    D-052: a fourth item lists rejected and corrected citations with their quotes."""
    v = s.get("validation")
    if not isinstance(v, dict):
        return ["", "", "", ""]
    codes = v.get("reason_codes") or []
    errs = v.get("errors") or []
    return [str(v.get("proposed_value") or ""), ", ".join(map(str, codes)) if isinstance(codes, list) else str(codes),
            " | ".join(map(str, errs))[:2000] if isinstance(errs, list) else str(errs)[:2000], citation_detail(v)]


def citation_detail(v: dict) -> str:
    """D-052: each rejected citation (reason, the id and the quote the model wrote) and each corrected citation
    (wrong id → right id, quote), so a reviewer can judge them in Excel without the database."""
    out = []
    for r in v.get("rejected_citations") or []:
        if isinstance(r, dict):
            q = str(r.get("quote") or "")
            out.append(f"REJECTED {r.get('reason', '')} {r.get('id', '')}" + (f": \"{q}\"" if q else
                                                                              f" ({r.get('message', '')})"))
    for c in v.get("corrected_citations") or []:
        if isinstance(c, dict):
            out.append(f"CORRECTED {c.get('from', '')} → {c.get('to', '')}: \"{c.get('quote', '')}\"")
    return " || ".join(out)[:3000]


def review_category(f: dict, sugg: dict | None, review: dict | None) -> str:
    if review and review["action"] in ("accepted", "edited", "cleared"):
        return "confirmed"
    from .coding import MANUAL_ONLY
    if f.get("name") in MANUAL_ONLY:
        return "manual"  # D-083: researcher-entered, not a model result
    if sugg and sugg.get("display_kind") == "form_prefill" and sugg.get("value"):
        return "pending"  # D-084: a form-location prefill waits for a researcher's confirmation
    if f.get("rule_missing") or (sugg and sugg["status"] == "rule_missing"):
        return "rule_missing"
    if sugg and (sugg["status"] == "disputed" or (sugg["status"] in VALUE_STATUSES and sugg.get("counter"))):
        return "disputed"
    if sugg and sugg["status"] == "partially_valid":
        return "pending"  # supported selections kept, rejected ones listed; needs a human decision
    if sugg and sugg["status"] in VALUE_STATUSES and sugg["value"]:
        return "pending"
    if review and review["action"] == "deferred":
        return "pending"
    if sugg and sugg["status"] == "analyst_note":
        return "pending"
    return "insufficient"


def case_results(case_id: int) -> dict:
    """Rows for the review table and exports. Each row has the display suggestion (the one provider's result, or a
    neutral combined view when both providers have one — never a preferred provider, D-036), every
    provider's suggestion from the latest coding run ('providers'), the provider comparison, and the human review.
    The human-reviewed value is kept separately from all model suggestions."""
    from .coding import COMPARISON_LABELS, INTERPRETATION_LABELS, MANUAL_ONLY, PROVIDER_LABELS, interpretation_of, suggestion_sets
    case = db.q1("SELECT * FROM cases WHERE id=?", (case_id,))
    schema = schema_for_case(case)
    sets = suggestion_sets(case_id)
    reviews = {r["variable"]: r for r in db.q("SELECT * FROM reviews WHERE case_id=?", (case_id,))}
    srcs = {s["id"]: s for s in db.q("SELECT id,title,url,final_url,source_type,excluded,relevance_status FROM sources WHERE case_id=?", (case_id,))}
    from .agreement import assess
    from .missingness import FINAL_ACTIONS, consistency_flags
    # D-039: codebook-stated missing-value / consistency rules, checked on human-final values only (never changes them)
    rule_flags = consistency_flags({v: r["value"] for v, r in reviews.items() if r["action"] in FINAL_ACTIONS},
                                   {f["name"]: f for f in schema["fields"]})
    # D-045: a case with no analysis run at all is "not analyzed" — never "insufficient evidence", a validation failure,
    # a disagreement or completed coding
    analyzed = db.q1("SELECT COUNT(*) n FROM runs WHERE case_id=?", (case_id,))["n"] > 0
    rows = []
    for f in schema["fields"]:
        ss = sets.get(f["name"]) or {}
        s = ss.get("display")
        p = ss.get("previous")
        r = reviews.get(f["name"])
        changed = bool(s and p and (s["value"] != p["value"] or s["status"] != p["status"]))
        comp = ss.get("comparison")
        providers = sorted([{**m, "provider_label": PROVIDER_LABELS.get(m.get("provider"), m.get("provider")),
                             "interpretation": interpretation_of(m),
                             "interpretation_label": INTERPRETATION_LABELS.get(interpretation_of(m), "")}
                            for m in ss.get("members", []) if m.get("provider")],
                           key=lambda m: (m.get("interpretation") == "whole_incident", m["provider"]))  # D-095: second channel last
        cat = review_category(f, s, r)
        if cat == "insufficient" and s is None and not analyzed:
            cat = "not_analyzed"
        if comp and cat not in ("confirmed", "rule_missing") and comp["status"] not in (
                "model_agreement", "both_insufficient", "evidence_disagreement", "uncertain_codes"):
            cat = "disputed"  # providers disagree (or one output is invalid): route to human review
        if comp and comp["status"] in ("evidence_disagreement", "uncertain_codes") and cat not in ("confirmed", "rule_missing"):
            cat = "pending"  # same value, but different sources / some codes not SUPPORTED (D-047): human review
        comp_out = None
        if comp:
            st = "human_approved" if (r and r["action"] in ("accepted", "edited", "cleared")) else comp["status"]
            comp_out = {**comp, "status": st, "model_status": comp["status"], "label": COMPARISON_LABELS.get(st, st)}
        rows.append({
            "name": f["name"], "position": f["position"], "raw_header": f["raw_header"], "type": f["type"], "multi": f.get("multi"),
            "field_class": f.get("field_class"), "manual": f["name"] in MANUAL_ONLY, "section": f.get("section"), "definition": f.get("definition"),
            "codes": f.get("codes", []), "open_options": f.get("open_options", []), "missing_codes": f.get("missing_codes", []),
            "missing_labels": f.get("missing_labels", {}),
            "codebook_ref": f.get("codebook_ref"), "issues": f.get("issues", []), "rule_missing": f.get("rule_missing"),
            "suggestion": s, "previous": p if changed else None, "review": r, "providers": providers,
            "comparison": comp_out, "category": cat, "cells": _cells_out(ss.get("cells")),
            "agreement": assess(case_id, f, ss, r), "rule_flags": rule_flags.get(f["name"], []),
            "system": ss.get("system") if not providers else None,
        })
    return {"case": case, "schema_label": schema.get("label"), "schema_id": schema.get("id"), "rows": rows, "sources": srcs,
            "analyzed": analyzed}


CELL_LABELS = {"not_run": "Not run", "suggested": "Suggested", "disputed": "Disputed", "partially_valid": "Partially valid",
               "no_supported_value": "No supported value", "stopped": "Stopped", "failed": "Failed",
               "invalid_output": "Invalid output", "limit_reached": "Limit reached"}


def _cells_out(cells: dict | None) -> dict:
    """Per-provider cells for the Review table: Claude and OpenAI never share or overwrite a cell."""
    from .coding import interpretation_of as interp_of
    out = {}
    for col in ("anthropic", "openai"):
        c = (cells or {}).get(col) or {"state": "not_run", "row": None}
        row = c.get("row")
        out[col] = {"state": c["state"], "label": CELL_LABELS.get(c["state"], c["state"]),
                    "value": (row or {}).get("value") or "", "status": (row or {}).get("status"),
                    "evidence_status": (row or {}).get("evidence_status"),
                    "evidence_recorded": bool((row or {}).get("evidence_recorded")),
                    "missing_reason": (row or {}).get("missing_reason") or "",
                    "code_statuses": (row or {}).get("code_statuses") or [],
                    "validation_state": (row or {}).get("validation_state"),
                    "suggestion_id": (row or {}).get("id"), "model": (row or {}).get("model") or (row or {}).get("run_model"),
                    "interpretation": interp_of(row) if row else None, "cache_status": (row or {}).get("cache_status"),
                    "evidence_snapshot_id": (row or {}).get("evidence_snapshot_id"),
                    "analysis_spec_id": (row or {}).get("analysis_spec_id"),
                    "stopped_latest": bool(c.get("stopped_latest")),
                    "previous_value": (c.get("previous") or {}).get("value") if c.get("previous") else None,
                    "changed": bool(c.get("previous")),
                    # D-085: values this provider proposed but did not support (AMBIGUOUS / CONFLICTING / INSUFFICIENT
                    # alternatives), shown in the row so a reviewer can accept one; never a suggestion by themselves
                    "candidates": [] if (row or {}).get("value") else _candidates(row)}
    return out


def _candidates(row: dict | None) -> list[str]:
    out = []
    for a in (row or {}).get("alternatives") or []:
        v = str((a or {}).get("value") or "").strip()
        if v and v not in out:
            out.append(v)
    return out[:3]


def code_status_text(s: dict) -> str:
    """D-047: per-code evidence status of a multi-select suggestion, e.g. '1=INFERRED; 4=SUPPORTED'; '' when the row
    has none (not multi-select, or stored before per-code statuses)."""
    return "; ".join(f"{c.get('code')}={c.get('evidence_status') or 'not recorded'}" for c in (s.get("code_statuses") or []))


MISSING_REASON_TEXT = {"unknown": "Unknown (not mentioned in the sources read)",
                       "not_applicable": "Not applicable",
                       "not_stated": "not stated (saved before the -9 reason rule)",
                       "not_documented": "Not documented (nothing found in the sources read; absence code, PI-M4)"}


def missing_reason_text(s: dict | None) -> str:
    """D-039 PI-M2 / PI-M4: which meaning a model's -9 or absence code has. Blank otherwise."""
    return MISSING_REASON_TEXT.get((s or {}).get("missing_reason") or "", "")


def export_value(row: dict, include_unreviewed: bool) -> tuple[str, str]:
    r = row["review"]
    if r and r["action"] in ("accepted", "edited", "cleared"):
        return r["value"] or "", "reviewed"  # human final always wins (incl. bulk-confirmed agreement)
    s = row["suggestion"]
    comp = row.get("comparison")
    if comp and comp.get("model_status") != "model_agreement":
        return "", "blank"  # providers disagree or an output is invalid: never exported without a human decision
    if include_unreviewed and s and s["status"] in VALUE_STATUSES and s["value"] and not s.get("evidence_review_reason"):
        # D-038: only SUPPORTED (or results predating evidence statuses) are exported unreviewed; INFERRED is not
        return s["value"], "UNREVIEWED"
    return "", "blank"


def source_cell(row: dict, srcs: dict) -> str:
    s = row["suggestion"]
    if not s:
        return ""
    out = []
    for ev in s.get("evidence", []):
        if ev.get("stance") not in ("supports", None):
            continue
        src = srcs.get(ev.get("source_id"), {})
        loc = f"p.{ev['page']}" if ev.get("page") else (f"para {ev['para']}" if ev.get("para") else "")
        out.append(f"{ev['id']} {loc} {src.get('final_url') or src.get('url') or src.get('title') or ''}".strip())
    if not out and s.get("basis") in ("derived", "generated"):
        return f"({s['basis']})"
    return "; ".join(dict.fromkeys(out))


def explanation_cell(row: dict, origin: str) -> str:
    s, r = row["suggestion"], row["review"]
    parts = []
    if origin == "UNREVIEWED":
        parts.append("[UNREVIEWED SUGGESTION — not confirmed by a human coder]")
    if s and s.get("provider") and origin != "reviewed":
        parts.append(f"[model: {s.get('provider')} {s.get('model') or ''}]".replace(" ]", "]"))
    if s and s.get("display_kind") == "two_providers" and origin != "reviewed":
        vb = s.get("values_by_provider") or {}
        parts.append("[independent providers: " + "; ".join(
            f"{'Claude' if p == 'anthropic' else 'GPT' if p in ('openai', 'openai_compatible') else p}="
            f"{v or '(blank)'}" for p, v in sorted(vb.items())) + "]")
    if r and r.get("method") == "bulk_independent_agreement":
        parts.append(f"[human-confirmed independent model agreement (bulk confirmation) by {r.get('reviewer') or 'reviewer'}]")
    elif r and r.get("method") == "bulk_separate_run_agreement":  # D-035 (retained): cross-version agreement
        parts.append(f"[human-confirmed CROSS-VERSION model agreement (bulk confirmation, version warning acknowledged) "
                     f"by {r.get('reviewer') or 'reviewer'}]")
    elif r and r.get("source_provider"):
        parts.append(f"[accepted from {provider_api(r['source_provider'])} suggestion]")
    comp = row.get("comparison")
    if comp and comp.get("model_status") != "model_agreement":
        from .coding import COMPARISON_LABELS
        ms = comp.get("model_status")
        parts.append(f"[providers: {COMPARISON_LABELS.get(ms, ms)}; human decision needed]")
    if comp and comp.get("kind") == "cross_version":
        parts.append("[cross-version: " + ("same suggested value, different analysis versions"
                                           if comp.get("same_value")
                                           else "results differ, but the models also used different analysis inputs") + "]")
    if r and r["action"] in ("edited", "cleared") and r.get("reason"):
        parts.append(f"Reviewer: {r['reason']}")
    for fl in row.get("rule_flags") or []:
        parts.append(f"[rule check: {fl}]")
    if not s and row.get("category") == "not_analyzed":
        parts.append("[not analyzed: no coding analysis has been run for this case — not a finding of insufficient evidence]")
    if s:
        if s.get("rationale"):
            parts.append(s["rationale"])
        if s.get("unresolved"):
            parts.append(f"Unresolved: {s['unresolved']}")
        if origin == "blank" and s["status"] not in VALUE_STATUSES:
            parts.append(f"(status: {s['status']})")
        if origin == "blank" and s.get("evidence_review_reason"):
            parts.append(f"({s['evidence_review_reason']})")
    return " ".join(parts)


def evidence_status_text(s: dict | None) -> str:
    """Evidence status for exports; 'not recorded' for results stored before evidence statuses existed (D-038)."""
    if not s or s.get("basis") not in ("model", None) or s.get("status") in ("derived", "admin_generated"):
        return ""
    if s.get("display_kind") == "two_providers":
        return "; ".join(f"{provider_api(p)}: {es or 'not recorded'}" for p, es in sorted((s.get("evidence_statuses") or {}).items()))
    return s.get("evidence_status") or "not recorded"


def _alts_text(s: dict) -> str:
    return "; ".join(f"{a.get('value')} [" + ", ".join(e.get("id", "") for e in a.get("evidence") or []) + "]"
                     for a in s.get("alternatives") or [])


def tsv(case_id: int, include_unreviewed=False) -> str:
    res = case_results(case_id)
    buf = io.StringIO()
    w = csv.writer(buf, delimiter="\t", lineterminator="\n")
    w.writerow(["Variable", "Value", "Source", "Explanation"])
    for row in res["rows"]:
        v, origin = export_value(row, include_unreviewed)
        w.writerow([row["name"], v, source_cell(row, res["sources"]) if v else "", explanation_cell(row, origin)])
    return buf.getvalue()


def _cell_value(v: str, ftype: str):
    if v == "":
        return None
    if ftype == "date" and re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
        return dt.date.fromisoformat(v)
    if re.fullmatch(r"-?\d+", v) and ftype in ("numeric", "categorical"):
        return int(v)
    if re.fullmatch(r"-?\d+\.\d+", v) and ftype == "numeric":
        return float(v)
    return v  # multi-codes like "1, 3" stay text, so Excel cannot turn them into dates


def xlsx(case_id: int, include_unreviewed=False) -> bytes:
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill
    res = case_results(case_id)
    case = res["case"]
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "README"
    info = [["WFD Coding Assistant export"], ["Case", case["name"]], ["Location", case["location"]], ["Date", case["date_text"]],
            ["Schema version", res["schema_label"]], ["Exported at", dt.datetime.now().isoformat(timespec="seconds")],
            ["Values exported", "Reviewed values + UNREVIEWED model suggestions (marked)" if include_unreviewed else
             "Human-reviewed values only; everything else left blank"],
            ["Note", "Blank cells are genuine blanks (not established or not reviewed). The original workbook was not modified."]]
    for r in info:
        ws.append(r)
    ws["A1"].font = Font(bold=True, size=13)

    wr = wb.create_sheet("Results")
    wr.append(["Variable", "Value", "Source", "Explanation", "Review status", "Value origin", "Suggestion status",
               "Model comparison", "Accepted from provider", "Agreement status", "Confirmation method",
               "Evidence status", "Validation status", "Rule checks", "Missing / absence reason (model)"])
    yellow = PatternFill("solid", fgColor="FFF2CC")
    for row in res["rows"]:
        v, origin = export_value(row, include_unreviewed)
        wr.append([row["name"], v, source_cell(row, res["sources"]) if v else "", explanation_cell(row, origin), row["category"],
                   origin, (row["suggestion"] or {}).get("status", ""), (row.get("comparison") or {}).get("label", ""),
                   provider_api((row["review"] or {}).get("source_provider")), (row.get("agreement") or {}).get("label", ""),
                   ("human-approved model agreement (bulk)" if (row["review"] or {}).get("method") == "bulk_independent_agreement"
                    else "human-approved cross-version agreement (bulk, D-035)"
                    if (row["review"] or {}).get("method") == "bulk_separate_run_agreement"
                    else ((row["review"] or {}).get("action") or "")),
                   evidence_status_text(row["suggestion"]), (row["suggestion"] or {}).get("validation_state") or "",
                   "; ".join(row.get("rule_flags") or []), missing_reason_text(row["suggestion"])])
        if origin == "UNREVIEWED":
            for c in wr[wr.max_row]:
                c.fill = yellow

    wc = wb.create_sheet("Case_Row")
    wc.append([row["raw_header"] for row in res["rows"]])
    wc.append([_cell_value(export_value(row, include_unreviewed)[0], row["type"]) for row in res["rows"]])
    for c in wc[2]:
        if isinstance(c.value, dt.date):
            c.number_format = "yyyy-mm-dd"

    we = wb.create_sheet("Evidence")
    we.append(["Variable", "Stance", "Passage", "Source", "Page", "Paragraph", "Quote", "URL", "Source type", "Provider",
               "Interpretation"])
    for row in res["rows"]:
        members = row.get("providers") or ([row["suggestion"]] if row["suggestion"] else [])
        for s in members:
            for ev in s.get("evidence", []) + s.get("counter", []):
                src = res["sources"].get(ev.get("source_id"), {})
                we.append([row["name"], ev.get("stance"), ev.get("id"), f"S{ev.get('source_id')}", ev.get("page"), ev.get("para"),
                           ("HEADLINE: " if ev.get("location") == "headline" else "") + str(ev.get("quote") or ""),
                           src.get("final_url") or src.get("url"), src.get("source_type"),
                           provider_api(s.get("provider")), interpretation_display(s.get("interpretation"), s.get("role"))])

    wp = wb.create_sheet("Provider_Suggestions")
    wp.append(["Variable", "Provider", "Model", "Interpretation", "Suggested value", "Status", "Rationale", "Unresolved",
               "Cache status", "Evidence version", "Analysis version", "Run", "Original run", "Generated at",
               "Comparison", "Human-approved value", "Evidence status", "Validation status", "Alternative values",
               "Missing evidence", "Missing / absence reason", "Code evidence status",
               "Proposed value (before validation)", "Validation reason codes", "Validation errors",
               "Rejected / corrected citations"])
    for row in res["rows"]:
        rv = row["review"] if (row["review"] and row["review"]["action"] in ("accepted", "edited", "cleared")) else None
        for s in row.get("providers") or []:
            ga = s.get("generated_at") or s.get("created_at")
            wp.append([row["name"], provider_api(s.get("provider")), s.get("model"),
                       interpretation_display(s.get("interpretation"), s.get("role")), s.get("value"),
                       s.get("status"), s.get("rationale"), s.get("unresolved"), s.get("cache_status") or "",
                       s.get("evidence_snapshot_id") or "not recorded", s.get("analysis_spec_id") or "not recorded",
                       s.get("run_id"), s.get("cache_source_run_id") or s.get("run_id"),
                       dt.datetime.fromtimestamp(ga).isoformat(timespec="seconds") if ga else "",
                       (row.get("comparison") or {}).get("label", ""), (rv or {}).get("value", "") if rv else "",
                       s.get("evidence_status") or "not recorded", s.get("validation_state") or "",
                       _alts_text(s), s.get("missing_evidence") or "", missing_reason_text(s), code_status_text(s),
                       *validation_detail(s)])

    wbk = wb.create_sheet("Bulk_Confirmations")
    bcols = ["batch_id", "variable", "value", "claude_suggestion_id", "openai_suggestion_id", "claude_model", "openai_model",
             "group_id", "codebook_version", "prompt_version", "evidence_difference", "previous_value", "reviewer", "at", "method",
             "evidence_snapshot_id", "analysis_spec_id", "claude_run_id", "openai_run_id", "claude_cache_status",
             "openai_cache_status", "claude_generated_at", "openai_generated_at", "comparison_class", "differences_json",
             "warning_shown", "acknowledged", "claude_versions_json", "openai_versions_json", "selected_json"]
    wbk.append([BULK_HEADERS.get(k, k) for k in bcols])  # readable headers; the stored columns are unchanged
    for bc in db.q("SELECT * FROM bulk_confirmations WHERE case_id=? ORDER BY id", (case_id,)):
        for k in ("at", "claude_generated_at", "openai_generated_at"):
            bc[k] = dt.datetime.fromtimestamp(bc[k]).isoformat(timespec="seconds") if bc.get(k) else ""
        bc["method"] = CONFIRM_METHOD.get(bc.get("method"), bc.get("method"))
        bc["comparison_class"] = COMPARISON_CLASS.get(bc.get("comparison_class"), bc.get("comparison_class"))
        wbk.append([bc.get(k) for k in bcols])

    wsr = wb.create_sheet("Sources")
    cols = ["id", "title", "publisher", "published_date", "source_type", "origin", "found_via", "url", "final_url", "fetch_status",
            "fetch_error", "relevance_status", "relevance_reason", "incident_label", "incident_note", "incident_quote", "incident_model",
            "duplicate_of", "near_duplicate_of", "similarity", "excluded",
            "exclude_reason", "ocr_status", "n_pages", "n_passages", "text_chars", "content_hash", "retrieved_at"]
    wsr.append(cols)
    for s in db.q("SELECT * FROM sources WHERE case_id=? ORDER BY id", (case_id,)):
        s["retrieved_at"] = dt.datetime.fromtimestamp(s["retrieved_at"]).isoformat(timespec="seconds") if s.get("retrieved_at") else ""
        wsr.append([s.get(c) for c in cols])

    wq = wb.create_sheet("Search_Log")
    wq.append(["Round", "Purpose", "Query", "Page", "Search service", "Status", "Results", "Error", "Target variables", "Time"])
    for q in db.q("SELECT * FROM search_queries WHERE case_id=? ORDER BY id", (case_id,)):
        wq.append([q["round"], q["purpose"], q["query"], q["page"], provider_api(q["provider"]), q["status"], q["result_count"], q["error"],
                   q["target_vars"], dt.datetime.fromtimestamp(q["created_at"]).isoformat(timespec="seconds")])

    wu = wb.create_sheet("Runs_Usage")
    wu.append(["Kind", "Provider", "Model", "Input tokens", "Output tokens", "Units", "Cost USD", "Estimated?", "Note", "Time",
               "Reasoning tokens", "Request id"])
    for u in db.q("SELECT * FROM usage WHERE case_id=? ORDER BY id", (case_id,)):
        wu.append([u["kind"], provider_api(u["provider"]), u["model"], u["input_tokens"], u["output_tokens"], u["units"], u["cost_usd"],
                   "yes" if u["estimated"] else "no", u["note"], dt.datetime.fromtimestamp(u["at"]).isoformat(timespec="seconds"),
                   u.get("reasoning_tokens"), u.get("request_id")])
    wu.append([])
    wu.append(["Run id", "Mode", "Model", "Schema version", "Created", "Provider", "Interpretation", "Coding mode", "Group",
               "Evidence version", "Analysis version"])
    from .coding import interpretation_of
    for r in db.q("SELECT * FROM runs WHERE case_id=? ORDER BY id", (case_id,)):
        wu.append([r["id"], r["mode"], r["model"], r["schema_version_id"], dt.datetime.fromtimestamp(r["created_at"]).isoformat(timespec="seconds"),
                   provider_api(r.get("provider")),
                   interpretation_display(interpretation_of(r), r.get("role")) if r.get("provider") else "",
                   mode_display(r.get("coding_mode")),
                   r.get("group_id"), r.get("evidence_snapshot_id") or "", r.get("analysis_spec_id") or ""])

    # D-069: where the time went — one row per job and stage (working time only; time paused waiting for the
    # researcher is not counted), coding time per provider, and sampled server memory
    from .research import timing_summary
    wt = wb.create_sheet("Timing")
    wt.append(["Job id", "Job kind", "Job status", "Started", "Stage / part", "Working seconds", "Working minutes",
               "Server memory sampled (MB, max)", "Note"])
    for j in db.q("SELECT id, kind, status, created_at, state_json FROM jobs WHERE case_id=? ORDER BY id", (case_id,)):
        ts = timing_summary(json.loads(j["state_json"] or "{}"))
        started = dt.datetime.fromtimestamp(j["created_at"]).isoformat(timespec="seconds") if j["created_at"] else ""
        rows = [(k, v, ts["memory_mb"].get(k), "") for k, v in ts["stages"].items()]
        rows += [(f"coding: {provider_api(p)}", v, None, "this provider's share of the coding stage") for p, v in
                 ts["coding_by_provider"].items()]
        if ts["working_seconds"] is not None:
            rows.append(("TOTAL (working time)", ts["working_seconds"], ts["memory_peak_mb"], "paused time not counted"))
        for name, sec, mem, note in rows:
            wt.append([j["id"], j["kind"], j["status"], started, name, sec, round(sec / 60, 2) if sec is not None else None,
                       mem, note])

    retrieval_diagnostics_sheets(wb, case_id)  # D-072

    wm = wb.create_sheet("Field_Mapping")
    wm.append(["Position", "Workbook header", "Codebook variable", "Type", "Multi", "Class", "Codebook reference", "Issues"])
    for row in res["rows"]:
        wm.append([row["position"], row["raw_header"], row["name"] if not row["rule_missing"] else "(no rule)", row["type"],
                   "yes" if row["multi"] else "no", row["field_class"], row["codebook_ref"], " | ".join(row["issues"])])
    for sh in wb.worksheets:
        for c in sh[1]:
            c.font = Font(bold=True)
        for col in sh.columns:
            letter = col[0].column_letter
            sh.column_dimensions[letter].width = 18 if sh.title == "Case_Row" else min(70, max(10, max(len(str(c.value or ""))
                                                                                                      for c in col[:50]) + 2))
        if sh.title in ("Results", "Evidence"):
            for r_ in sh.iter_rows(min_row=2):
                for c in r_:
                    c.alignment = Alignment(wrap_text=True, vertical="top")
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def json_export(case_id: int, include_unreviewed=False) -> dict:
    res = case_results(case_id)
    cited = set()
    for row in res["rows"]:
        s = row["suggestion"]
        if s:
            for ev in s.get("evidence", []) + s.get("counter", []):
                cited.add(ev.get("id"))
    passages = [p for p in db.q("SELECT * FROM passages WHERE case_id=?", (case_id,)) if p["id"] in cited]
    out_rows = []
    for row in res["rows"]:
        v, origin = export_value(row, include_unreviewed)
        out_rows.append({**row, "export_value": v, "export_origin": origin})
    return {
        "export": {"at": dt.datetime.now().isoformat(timespec="seconds"), "include_unreviewed": include_unreviewed,
                   "schema_version": res["schema_label"], "tool": "WFD Coding Assistant"},
        "case": res["case"], "results": out_rows,
        "review_history": db.q("SELECT * FROM review_history WHERE case_id=? ORDER BY id", (case_id,)),
        "bulk_confirmations": db.q("SELECT * FROM bulk_confirmations WHERE case_id=? ORDER BY id", (case_id,)),
        "sources": db.q("SELECT * FROM sources WHERE case_id=? ORDER BY id", (case_id,)),
        "cited_passages": passages,
        "search_log": db.q("SELECT * FROM search_queries WHERE case_id=? ORDER BY id", (case_id,)),
        "usage": db.q("SELECT * FROM usage WHERE case_id=? ORDER BY id", (case_id,)),
        "runs": db.q("SELECT * FROM runs WHERE case_id=? ORDER BY id", (case_id,)),
    }


# ----------------------------------------------------------------------------- sources only (D-045)
SOURCE_TYPE_LABEL = {"aar": "After-action report", "government": "Government / official", "regulatory": "Regulatory",
                     "legislative": "Legislative", "academic": "Academic", "ngo_technical": "Technical / NGO report",
                     "legal": "Court / legal", "media": "News media", "other": "Forum / social media / other",
                     "unknown": "Other / unknown"}
SOURCE_COLUMNS = ["Rank", "Source ID", "Title", "Source type", "Publisher", "Domain", "Published date", "Language",
                  "Original URL", "Final URL", "Retrieved at", "Retrieval status", "Retrieval problem", "Pages", "Passages",
                  "Relevance", "Relevance reason", "Duplicate of", "Near-duplicate of", "Selected for analysis",
                  "Deselection reason", "Usable for analysis", "Search run", "Found via"]


def source_counts(case_id: int) -> dict:
    from .research import usable_passage_count
    srcs = db.q("SELECT fetch_status, relevance_status, excluded, duplicate_of, n_passages FROM sources WHERE case_id=?", (case_id,))
    ok = [s for s in srcs if s["fetch_status"] == "ok"]
    usable = [s for s in ok if not s["excluded"] and not s["duplicate_of"] and s["relevance_status"] != "irrelevant"
              and (s["n_passages"] or 0) > 0]
    return {"discovered": db.q1("SELECT COUNT(DISTINCT url) n FROM search_results WHERE case_id=?", (case_id,))["n"],
            "stored": len(srcs), "retrieved": len(ok), "failed": len(srcs) - len(ok),
            "relevant": sum(1 for s in ok if s["relevance_status"] == "relevant"),
            "uncertain": sum(1 for s in ok if s["relevance_status"] == "uncertain"),
            "irrelevant": sum(1 for s in ok if s["relevance_status"] == "irrelevant"),
            "duplicates": sum(1 for s in ok if s["duplicate_of"]),
            "selected": sum(1 for s in srcs if not s["excluded"]), "usable_for_analysis": len(usable),
            "usable_passages": usable_passage_count(case_id)}


def ranked_sources(case_id: int, include_all: bool = False) -> list[dict]:
    """Sources in the same priority order as the Sources tab's default view (D-041): source type (AAR, government /
    regulatory, legislative, academic / technical, news, other), then length, then order found.
    Default: the researcher's selection = everything not excluded. include_all adds excluded sources."""
    from .research import TYPE_PRIORITY
    rows = db.q("SELECT * FROM sources WHERE case_id=?", (case_id,))
    if not include_all:
        rows = [s for s in rows if not s["excluded"]]
    rows.sort(key=lambda s: (TYPE_PRIORITY.get(s["source_type"], 5), -(s.get("n_pages") or 0), -(s.get("n_passages") or 0), s["id"]))
    return rows


def _source_row(rank: int, s: dict) -> list:
    from urllib.parse import urlparse
    when = dt.datetime.fromtimestamp(s["retrieved_at"]).isoformat(timespec="seconds") if s.get("retrieved_at") else ""
    ok = s.get("fetch_status") == "ok"
    usable = ok and not s.get("excluded") and not s.get("duplicate_of") and s.get("relevance_status") != "irrelevant" \
        and (s.get("n_passages") or 0) > 0
    return [rank, f"S{s['id']}", s.get("title") or "", SOURCE_TYPE_LABEL.get(s.get("source_type"), s.get("source_type") or ""),
            s.get("publisher") or "", urlparse(s.get("url") or s.get("final_url") or "").netloc.removeprefix("www."),
            s.get("published_date") or "", s.get("language") or "",
            s.get("url") or "", s.get("final_url") if s.get("final_url") and s.get("final_url") != s.get("url") else "", when,
            "retrieved" if ok else f"not retrieved ({s.get('fetch_status') or 'unknown'})", s.get("fetch_error") or "",
            s.get("n_pages") or "", s.get("n_passages") or 0, s.get("relevance_status") or "", s.get("relevance_reason") or "",
            f"S{s['duplicate_of']}" if s.get("duplicate_of") else "", f"S{s['near_duplicate_of']}" if s.get("near_duplicate_of") else "",
            "no" if s.get("excluded") else "yes", s.get("exclude_reason") or "", "yes" if usable else "no",
            f"run {s['job_id']}" if s.get("job_id") else ("added by user" if s.get("origin") in ("manual_url", "upload", "text") else ""),
            s.get("found_via") or s.get("origin") or ""]


def usage_summary(case_id: int) -> list[list]:
    """Rows: kind, requests, cost, cost basis. Unknown prices stay 'unknown', never $0 (D-045)."""
    out = []
    for kind, label in (("search", "Web search (source discovery)"), ("model", "Coding analysis (model requests)")):
        rows = db.q("SELECT cost_usd, estimated FROM usage WHERE case_id=? AND kind=?", (case_id, kind))
        if not rows:
            out.append([label, 0, 0.0, "none used"])
            continue
        unknown = sum(1 for r in rows if r["cost_usd"] is None)
        cost = round(sum(r["cost_usd"] or 0 for r in rows), 4)
        basis = ("unknown (no price configured)" if unknown == len(rows) else
                 f"partly unknown: {unknown} request(s) without a price; known part shown" if unknown else
                 "estimated (worst-case or list price)" if any(r["estimated"] for r in rows) else "measured (provider-reported usage)")
        out.append([label, len(rows), None if unknown == len(rows) else cost, basis])
    out.append(["Page retrieval, de-duplication, relevance check", "", 0.0,
                "no paid service (runs on this server; no AI)"])
    return out


def sources_csv(case_id: int, include_all: bool = False) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(SOURCE_COLUMNS)
    for i, s in enumerate(ranked_sources(case_id, include_all), 1):
        w.writerow(_source_row(i, s))
    return buf.getvalue()


def sources_xlsx(case_id: int, include_all: bool = False) -> bytes:
    """Sources workbook for source curation without coding (D-045): About, Sources, Search_Log. No coding results."""
    import openpyxl
    case = db.q1("SELECT * FROM cases WHERE id=?", (case_id,))
    rows = ranked_sources(case_id, include_all)
    wb = openpyxl.Workbook()
    wa = wb.active
    wa.title = "About"
    runs = sorted({s["job_id"] for s in db.q("SELECT job_id FROM sources WHERE case_id=? AND job_id IS NOT NULL", (case_id,))})
    counts = source_counts(case_id)
    for k, v in [("What this is", "SOURCE-SEARCH RESULTS — not a completed coded WFD case"),
                 ("Incident", case["name"]), ("Location", case.get("location") or ""), ("Date", case.get("date_text") or ""),
                 ("Exported", dt.datetime.now().isoformat(timespec="seconds")),
                 ("Case ID", case_id), ("Search runs", ", ".join(f"run {r}" for r in runs) or "none (manual sources only)"),
                 ("Sources in this file", f"{len(rows)} ({'all, including deselected' if include_all else 'deselected sources left out'})"),
                 ("Counts", f"discovered {counts['discovered']} · retrieved {counts['retrieved']} · relevant {counts['relevant']} · "
                            f"failed/blocked {counts['failed']} · selected {counts['selected']} · usable for analysis "
                            f"{counts['usable_for_analysis']}"),
                 ("Order", "Source type priority: after-action reports; government / regulatory; legislative; academic / "
                           "technical; news media; other. Then length, then order found."),
                 ("Note", "Source type is assigned automatically from the address and title and can be corrected on the "
                          "Sources tab. Type priority is a way to sort, not proof that a source is accurate."),
                 ("Note", "Relevance is an automatic word-match check against the incident name, place and year (no AI)."),
                 ("Note", "Language is filled only when the web page declares it."),
                 ("Note", "This file lists sources only. It contains no coding suggestions or reviewed values.")]:
        wa.append([k, v])
    ws = wb.create_sheet("Sources")
    ws.append(SOURCE_COLUMNS)
    for i, s in enumerate(rows, 1):
        ws.append(_source_row(i, s))
    wu = wb.create_sheet("Usage")
    wu.append(["Activity", "Requests", "Cost (USD)", "Cost basis"])
    for r in usage_summary(case_id):
        wu.append([r[0], r[1], "unknown" if r[2] is None else r[2], r[3]])
    wq = wb.create_sheet("Search_Log")
    wq.append(["Search run", "Round", "Purpose", "Query", "Page", "Search service", "Status", "Results", "Error", "Time"])
    for q in db.q("SELECT * FROM search_queries WHERE case_id=? ORDER BY id", (case_id,)):
        wq.append([f"run {q['job_id']}" if q.get("job_id") else "", q.get("round"), q.get("purpose"), q.get("query"), q.get("page"), q.get("provider"), q.get("status"),
                   q.get("result_count"), q.get("error") or "",
                   dt.datetime.fromtimestamp(q["created_at"]).isoformat(timespec="seconds") if q.get("created_at") else ""])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def retrieval_diagnostics_sheets(wb, case_id: int) -> None:
    """D-072: read-only retrieval diagnostics for the case's latest evidence version that has them — for every variable,
    every candidate passage retrieval scored (rank, combined rank score, keyword score, meaning similarity), whether it
    was selected and why not, which providers cited it, plus a per-variable summary. Two empty columns are left for
    the researcher's own relevance labels. Nothing is decided from these numbers yet (no hard threshold)."""
    snap = db.q1("SELECT MAX(snapshot_id) s FROM retrieval_diagnostics WHERE case_id=?", (case_id,))
    sid = snap and snap["s"]
    wd = wb.create_sheet("Retrieval_Diagnostics")
    wd.append(["Evidence version", "Variable", "Rank", "Passage", "Source", "Source title", "Source relevance",
               "Source type", "Combined rank score", "Keyword score (BM25)", "Meaning similarity", "Selected for variable",
               "Why not selected", "Cited by Claude", "Cited by GPT", "Passage text (start)", "Researcher label",
               "Researcher note"])
    ws_ = wb.create_sheet("Retrieval_Summary")
    ws_.append(["Evidence version", "Variable", "Candidates", "Selected", "Cited by Claude", "Cited by GPT",
                "Best meaning similarity", "Best keyword score", "Selected from 'uncertain' sources", "Note"])
    if not sid:
        wd.append(["", "(no diagnostics yet — they are recorded when the case is analysed after D-072)"])
        return
    rows = db.q("SELECT * FROM retrieval_diagnostics WHERE case_id=? AND snapshot_id=? ORDER BY variable, rank",
                (case_id, sid))
    src = {s["id"]: s for s in db.q("SELECT id, title, relevance_status, source_type FROM sources WHERE case_id=?", (case_id,))}
    ptext = {p["id"]: p["text"] for p in db.q("SELECT id, text FROM passages WHERE case_id=?", (case_id,))}
    cited: dict[tuple, set] = {}
    for sg in db.q("SELECT s.variable, s.provider, s.evidence_json FROM suggestions s JOIN runs r ON r.id=s.run_id "
                   "WHERE s.case_id=? AND r.evidence_snapshot_id=?", (case_id, sid)):
        try:
            for e in json.loads(sg["evidence_json"] or "[]"):
                pid = e.get("id") if isinstance(e, dict) else e
                if pid:
                    cited.setdefault((sg["variable"], pid), set()).add(sg["provider"] or "anthropic")
        except (ValueError, TypeError):
            pass
    summ: dict[str, dict] = {}
    seen = set()
    for r in rows:
        s = src.get(r["source_id"]) or {}
        who = cited.get((r["variable"], r["passage_id"]), set())
        seen.add((r["variable"], r["passage_id"]))
        wd.append([sid, r["variable"], r["rank"], r["passage_id"], r["source_id"], (s.get("title") or "")[:120],
                   s.get("relevance_status"), s.get("source_type"), r["fused"], r["bm25"], r["semantic"],
                   "yes" if r["selected"] else "no",
                   "" if r["selected"] else r["why"] + ("; cited anyway: it reached the model with another variable of the "
                                                        "same request" if who else ""),
                   "yes" if "anthropic" in who else "",
                   "yes" if "openai" in who else "", (ptext.get(r["passage_id"]) or "")[:200], "", ""])
        m = summ.setdefault(r["variable"], {"cand": 0, "sel": 0, "c": 0, "g": 0, "sem": None, "bm": None, "unc": 0,
                                            "note": ""})
        if r["passage_id"] is None:
            m["note"] = r["why"]
            continue
        m["cand"] += 1
        m["sel"] += r["selected"]
        m["c"] += int("anthropic" in who)
        m["g"] += int("openai" in who)
        m["sem"] = max(m["sem"] or 0, r["semantic"] or 0)
        m["bm"] = max(m["bm"] or 0, r["bm25"] or 0)
        m["unc"] += int(bool(r["selected"]) and s.get("relevance_status") == "uncertain")
    # citations of passages that were not retrieved for that variable (they came from another variable in the batch)
    for (var, pid), who in sorted(cited.items()):
        if (var, pid) in seen or var not in summ:
            continue
        s = src.get(int(pid.split("-")[0][1:])) if pid.startswith("S") and "-" in pid else {}
        wd.append([sid, var, None, pid, (s or {}).get("id"), ((s or {}).get("title") or "")[:120],
                   (s or {}).get("relevance_status"), (s or {}).get("source_type"), None, None, None, "no",
                   "cited, but retrieved for another variable in the same request", "yes" if "anthropic" in who else "",
                   "yes" if "openai" in who else "", (ptext.get(pid) or "")[:200], "", ""])
    for var, m in summ.items():
        ws_.append([sid, var, m["cand"], m["sel"], m["c"], m["g"], m["sem"], m["bm"], m["unc"],
                    m["note"] or ("no selected passage was cited by either model" if m["sel"] and not (m["c"] or m["g"])
                                  else "")])

