"""Server-side validation of coding suggestions. A value can be legal and still unsupported — both are checked.
Nothing that fails validation is presented as a suggestion."""
from __future__ import annotations

import re
from datetime import date

QUOTE_MIN, QUOTE_MAX = 8, 500
SPACING_MIN_CHARS = 15  # D-053: the space-insensitive fallback needs at least this many non-space characters
# D-053 (owner decision 2026-11-29): a news article's HEADLINE may be cited only for these variables, and only from a
# source typed 'media'; it is recorded as location 'headline' and shown as HEADLINE in review and Excel.
HEADLINE_VARIABLES = {"MEDIA_FRAMING_AND_PUBLIC_RESPONSE"}
HEADLINE_SOURCE_TYPES = {"media"}


def _norm_q(s: str) -> str:
    s = s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    s = s.replace("–", "-").replace("—", "-").replace(" ", " ").replace("­", "")
    s = re.sub(r"-\s+", "-", s)
    s = s.replace("|", " ")  # D-049: table cells are joined with " | "; a quote across two cells may omit it
    return re.sub(r"\s+", " ", s).strip().lower()


def quote_in_passage(quote: str, text: str) -> bool:
    q = _norm_q(quote).strip(" .\"'")
    if not q:
        return False
    t = _norm_q(text)
    if q in t:
        return True
    # tolerate an ellipsis joining two exact fragments from the same passage
    parts = [p.strip(" .\"'") for p in re.split(r"\s*(?:\.\.\.|…)\s*", q) if p.strip(" .\"'")]
    if len(parts) > 1 and all(len(p) >= 6 and p in t for p in parts):
        return True
    # D-053: spacing only. PDF table cells can split a word over two lines with no hyphen ("Communicatio ns Center");
    # compare once more with all spaces removed. Every letter, digit and mark must still match in order.
    q2, t2 = re.sub(r"\s+", "", q), re.sub(r"\s+", "", t)
    return len(q2) >= SPACING_MIN_CHARS and q2 in t2


def split_values(value: str) -> list[str]:
    return [p.strip() for p in re.split(r"[;,]", value or "") if p.strip()]


def _num(s: str):
    s = s.replace(",", "").replace("%", "").strip()
    m = re.fullmatch(r"-?\d+(\.\d+)?", s)
    if m:
        return float(s)
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*[–-]\s*(\d+(?:\.\d+)?)", s)
    if m:
        return (float(m.group(1)), float(m.group(2)))
    return None


# Machine-readable validation reason codes (stored in suggestions.validation_json -> "reason_codes" / "selections").
REASONS = {
    "invalid_code": "the code is not defined for this variable in the active codebook",
    "evidence_id_not_supplied": "a cited passage id was not among the passages sent to the model",
    "quote_not_found": "a quotation is not found verbatim in the cited passage",
    "quote_invalid_length": "a quotation is too short or too long to be checked",
    "evidence_does_not_support_selection": "the selection's valid citations are not marked as supporting it",
    "no_supporting_evidence": "no valid supporting citation was given for the value or selection",
    "malformed_output": "the model's output does not have the expected structure",
    "single_select_multiple_codes": "several codes given for a single-select variable",
    "special_missing_mixed": "a special missing value is mixed with other values",
    "duplicate_codes": "the same code is given more than once",
    "not_a_number": "not a number or numeric range",
    "percentage_out_of_range": "percentage must be between 0 and 100",
    "not_iso_date": "not an ISO date (YYYY-MM-DD)",
    "rule_missing": "no codebook rule for this field",
    "missing_code_not_defined": "a special missing value (-9) is not defined for this variable in the codebook",
    "missing_reason_not_stated": "a -9 suggestion must say in its rationale whether it means Unknown or Not applicable",
}
# Special missing values seen in the WFD codebook (v1.3 defines only -9, for 7 variables). A value equal to one of these is
# accepted ONLY when the variable's own codebook entry defines it (D-003, D-039) — never as an ordinary number or text.
SPECIAL_MISSING = ("-9",)
BLANK_WORDS = ("null", "none", "n/a", "blank", "unknown", "-", "–", "—", "")


# Owner decisions 2026-11-12 (D-039, PI-M1/PI-M2): -9 means "not mentioned in the sources read" (Unknown) or "not
# applicable". One code is kept; the rationale must begin with which one it is, and the server checks this.
MISSING_REASONS = {"unknown": "Unknown", "not_applicable": "Not applicable"}
_REASON_RE = re.compile(r"^\s*[\[(]?\s*(unknown|not[\s-]+applicable|inapplicable|n/a)\s*(?:[\])]|[:\-\u2013\u2014.]|$)", re.I)


# Owner decision 2026-11-13 (D-039, PI-M4 option c): for these variables only, the codebook's own "nothing documented"
# code may be suggested from SILENCE in the passages the model read — evidence status INSUFFICIENT, no citation, rationale
# beginning "Not documented:", review-only (never exported unreviewed, never bulk-confirmable). The expected label start
# guards against a codebook revision that renumbers the code (then the rule simply does not apply).
# Not listed on purpose: "facts about the case" (INTERAGENCY_COORDINATION 0, COMMUNICATION_ACCESS_MODE 6,
# POPULATION_RESPONSE_OBSERVED 6, MEDIA_FRAMING_AND_PUBLIC_RESPONSE 5) still need a cited passage; the definition still
# under owner discussion (REPORTED_OUTCOMES 7) stays blank unless cited. (FAILURE_SEVERITY (Material Impact) 0,
# EQUITY_IMPACT 0 and TRUST_AND_LEGITIMACY_IMPACT 0 were kept out on 2026-11-13 and added on 2026-12-06, D-082.)
# ACCESSIBILITY_ATTRIBUTES 0 added 2026-11-29 (owner, D-050): the models read the codebook entry as written (no added
# 0-vs-3 definition); this only stops the app from blocking its "0 = Not mentioned" from silence.
ABSENCE_FROM_SILENCE = {
    "PERCEIVED_TIMELINESS": ("3", "indeterminate"),
    "PERCEIVED_MESSAGE_CLARITY": ("3", "indeterminate"),
    "TRAINING_AND_PROCEDURAL_CONTEXT": ("0", "not discussed"),
    "MESSAGE_ARCHIVAL_STATUS": ("0", "not available"),
    "MESSAGE_RECEPTION_DOCUMENTATION": ("5", "no documentation"),
    "COMMUNITY_FEEDBACK_MECHANISM": ("0", "none documented"),
    "POLICY_OR_ADMINISTRATIVE_ACTIONS": ("7", "none documented"),
    "ACCESSIBILITY_ATTRIBUTES": ("0", "not mentioned"),
    # D-082 (owner decision 2026-12-06, after comparing 46 cases with workbook v1.9: researchers enter these codes when
    # sources say nothing — EQUITY_IMPACT 0 in 19 of 30 such cells). This reverses the 2026-11-13 choice to keep these
    # three blank unless cited; they stay review-only and never bulk-confirmable. RELATED_EVENT_FLAG 0 (0 in 40 of 41)
    # was in this list briefly; D-083 made it researcher-entered instead (coding.MANUAL_ONLY).
    "EQUITY_IMPACT": ("0", "no documented"),
    "FAILURE_SEVERITY (Material Impact)": ("0", "no material impact"),
    "TRUST_AND_LEGITIMACY_IMPACT": ("0", "no documented"),
}
_NOT_DOC_RE = re.compile(r"^\s*[\[(]?\s*not[\s-]+documented\s*(?:[\])]|[:\-\u2013\u2014.]|$)", re.I)


def absence_code(field: dict) -> str | None:
    """The 'nothing documented' code this variable may receive from silence (PI-M4), or None."""
    rule = ABSENCE_FROM_SILENCE.get(field.get("name", ""))
    if not rule or field.get("type") != "categorical":
        return None
    code, label_start = rule
    c = next((c for c in field.get("codes") or [] if str(c["code"]) == code), None)
    return code if c and str(c.get("label", "")).strip().lower().startswith(label_start) else None


def missing_reason(text) -> str | None:
    """'Unknown: ...' -> 'unknown'; 'Not applicable — ...' -> 'not_applicable'; anything else -> None."""
    m = _REASON_RE.match(str(text or ""))
    if not m:
        return None
    return "unknown" if m.group(1).lower() == "unknown" else "not_applicable"


def special_missing_form(v: str) -> str | None:
    """'-9', '-9.0', ' -9 ' -> '-9'; anything else -> None."""
    s = str(v).strip()
    m = re.fullmatch(r"(-\d+)(?:\.0+)?", s)
    return m.group(1) if m and m.group(1) in SPECIAL_MISSING else None


# D-052: a quote this long that appears verbatim in exactly ONE passage of the batch can be re-attached to that
# passage when the model gave the wrong passage id (owner check 2026-11-29: Claude wrote S752-P22 for S762-P22).
RELOCATE_MIN_CHARS = 30


class _Bad(tuple):
    """(reason_code, message) of a rejected citation; also carries .id and .quote for the record (D-052)."""
    id = ""
    quote = ""


def _bad(code: str, msg: str, pid: str, quote: str) -> "_Bad":
    b = _Bad((code, msg))
    b.id, b.quote = pid, quote[:600]
    return b


def _rec(b) -> dict:
    """Stored record of a rejected citation: reason, message, and the id and quote the model wrote (D-052)."""
    return {"reason": b[0], "message": b[1], "id": getattr(b, "id", ""), "quote": getattr(b, "quote", "")}


def relocate_quote(quote: str, passages: dict) -> str | None:
    """The one batch passage that contains `quote` verbatim, if the quote is long enough to be unambiguous and is found
    in exactly one passage; otherwise None (not found, or found in several — e.g. syndicated copies)."""
    q = _norm_q(quote).strip(" .\"'")
    if len(q) < RELOCATE_MIN_CHARS:
        return None
    hits = [pid for pid, p in passages.items() if quote_in_passage(quote, p["text"])]
    return hits[0] if len(hits) == 1 else None


def headline_match(quote: str, p: dict) -> bool:
    """True when `quote` is (part of) the stored title of a news source the passage belongs to (D-053)."""
    title = str(p.get("source_title") or "")
    return (str(p.get("source_type") or "") in HEADLINE_SOURCE_TYPES and len(title) >= QUOTE_MIN
            and quote_in_passage(quote, title))


def _check(items, passages: dict, who: str, headline_ok: bool = False) -> tuple[list[dict], list[tuple[str, str]]]:
    """Check citations one by one. Returns (valid citations, [(reason_code, message)] for rejected ones).

    D-052: when the passage id is wrong (not supplied, or the quote is not in that passage) but the exact quote is
    found in exactly one passage of this batch, the citation is re-attached to that passage and marked
    `corrected_from` (the value then goes to human review; validate() reports it). Nothing else is ever repaired."""
    good, bad = [], []
    for ev in items or []:
        pid = str(ev.get("id", "")).strip()
        quote = str(ev.get("quote", "")).strip()
        if pid not in passages:
            reason = ("evidence_id_not_supplied", f"{who}: evidence id '{pid}' was not among the passages provided")
        elif not (QUOTE_MIN <= len(quote) <= QUOTE_MAX):
            bad.append(_bad("quote_invalid_length", f"{who}: quote for {pid} has invalid length ({len(quote)} chars)",
                            pid, quote))
            continue
        elif headline_ok and not quote_in_passage(quote, passages[pid]["text"]) and headline_match(quote, passages[pid]):
            p = passages[pid]  # D-053: the article's headline, allowed for this variable only
            good.append({"id": pid, "quote": quote, "stance": ev.get("stance", "supports"),
                         "source_id": p["source_id"], "page": p.get("page"), "para": p.get("para"),
                         "location": "headline"})
            continue
        elif not quote_in_passage(quote, passages[pid]["text"]):
            reason = ("quote_not_found", f"{who}: quote not found verbatim in {pid}")
        else:
            p = passages[pid]
            good.append({"id": pid, "quote": quote, "stance": ev.get("stance", "supports"),
                         "source_id": p["source_id"], "page": p.get("page"), "para": p.get("para")})
            continue
        new = relocate_quote(quote, passages) if QUOTE_MIN <= len(quote) <= QUOTE_MAX else None
        if new and new != pid:
            p = passages[new]
            good.append({"id": new, "quote": quote, "stance": ev.get("stance", "supports"),
                         "source_id": p["source_id"], "page": p.get("page"), "para": p.get("para"),
                         "corrected_from": pid, "correction_reason": reason[0]})
            continue
        bad.append(_bad(reason[0], reason[1], pid, quote))
    return good, bad


def check_evidence_list(items, passages: dict, errors: list, who: str, need_support=True) -> list[dict]:
    """Backward-compatible wrapper: appends human-readable messages to `errors`."""
    good, bad = _check(items, passages, who)
    errors.extend(m for _, m in bad)
    if need_support and not any(g["stance"] == "supports" for g in good):
        errors.append(f"{who}: no valid supporting evidence")
    return good


def _support_reason(good: list[dict]) -> tuple[str, str] | None:
    """Why a selection is unsupported although its citations may be valid."""
    if any(g["stance"] == "supports" for g in good):
        return None
    if good:
        return "evidence_does_not_support_selection", "valid citations are not marked as supporting this selection"
    return "no_supporting_evidence", "no valid supporting citation"


def _malformed(msg: str) -> dict:
    return {"ok": False, "outcome": "invalid", "value": "", "errors": [f"malformed output: {msg}"], "warnings": [],
            "evidence": [], "counter": [], "options": [], "selections": [], "reason_codes": ["malformed_output"],
            "rejected_citations": []}


def _dedupe(evs: list[dict]) -> list[dict]:
    seen, out = set(), []
    for e in evs:
        k = (e["id"], e["quote"])
        if k not in seen:
            seen.add(k)
            out.append(e)
    return out


def _lower_stance(e: dict) -> dict:
    st = e.get("stance")
    return {**e, "stance": st.strip().lower()} if isinstance(st, str) else e


def validate(field: dict, item: dict, passages: dict) -> dict:
    """Validate one provider item. Returns dict(ok, outcome, value, errors, warnings, evidence, counter, options,
    selections, reason_codes, rejected_citations).

    outcome: 'valid' | 'partially_valid' | 'invalid'. For MULTI-SELECT values (categorical multi, or several open-list
    values) every selected code is validated on its own: a code is kept when it is a codebook code (categorical) and
    has at least one valid citation marked 'supports' — evidence id actually supplied, quotation found verbatim. No
    redundant top-level evidence is required when each kept code has its own; a code that fails is REJECTED and
    reported while the supported codes are kept ('partially_valid', which always goes to human review). Whether a
    passage substantively supports a code cannot be judged mechanically; that stays with the human reviewer.
    Structural problems are 'invalid' with reason 'malformed_output' — never 'insufficient evidence'."""
    errors, warnings = [], []
    raw_value = item.get("value")
    if isinstance(raw_value, list):  # the Claude prompt allows a JSON list of codes for multi-select variables
        if not all(isinstance(x, (str, int, float)) for x in raw_value):
            return _malformed("value list contains non-text entries")
        value = ", ".join(str(x).strip() for x in raw_value if str(x).strip())
    elif raw_value is None:
        value = ""
    elif isinstance(raw_value, (str, int, float)):
        value = str(raw_value).strip()
    else:
        return _malformed("value is not text or a list of codes")
    ev_raw, opts_raw = item.get("evidence"), item.get("options")
    ev_raw = [] if ev_raw is None else ev_raw
    opts_raw = [] if opts_raw is None else opts_raw
    if not isinstance(ev_raw, list) or not all(isinstance(e, dict) for e in ev_raw):
        return _malformed("evidence is not a list of citations")
    if not isinstance(opts_raw, list) or not all(isinstance(o, dict) for o in opts_raw):
        return _malformed("options is not a list of {code, evidence} entries")
    for o in opts_raw:
        oe = o.get("evidence")
        if oe is not None and (not isinstance(oe, list) or not all(isinstance(e, dict) for e in oe)):
            return _malformed(f"evidence for option {o.get('code')} is not a list of citations")
    # Stances compared case-insensitively ("Supports" == "supports"): Anthropic structured outputs do not guarantee the
    # capitalization of enum values (D-048). A missing stance still means "supports", as before.
    ev_raw = [_lower_stance(e) for e in ev_raw]
    opts_raw = [{**o, "evidence": [_lower_stance(e) for e in o["evidence"]]} if isinstance(o.get("evidence"), list) else o
                for o in opts_raw]
    if value.lower() in BLANK_WORDS:
        if value and value.lower() in ("n/a", "unknown", "-", "–", "—"):
            # the codebook says "leave blank" where information is unavailable (e.g. LAT/LONG, CITY_OR_TOWN); a dash or
            # "N/A" placeholder is not a codebook value (D-039)
            warnings.append(f"model wrote '{value}' — treated as blank (not a codebook code)")
        value = ""
    sup_raw = [e for e in ev_raw if e.get("stance", "supports") == "supports"]
    hl = str(field.get("name") or "") in HEADLINE_VARIABLES  # D-053
    top_good, top_bad = _check(sup_raw, passages, "value", hl)
    counter, ctr_bad = _check([e for e in ev_raw if e.get("stance") in ("contradicts", "alternative")], passages,
                              "counter-evidence", hl)
    warnings.extend(m for _, m in ctr_bad)
    base = {"warnings": warnings, "counter": counter, "selections": [], "rejected_citations": [], "missing_reason": ""}

    def finish(ok, outcome, val, errs, reasons, evidence, options=None, selections=None, rejected_citations=None):
        # D-052: citations re-attached to the right passage are listed, and a value that relies on any of them is
        # never plain 'valid' — it becomes 'partially_valid' (human review, not exported unreviewed, not bulk-confirmed)
        cites = list(evidence or []) + list(counter or [])
        for o in options or []:
            cites += o.get("evidence") or []
        for sl in selections or []:
            cites += sl.get("evidence") or []
        corrected, seen = [], set()
        for c in cites:
            k = (c.get("corrected_from"), c.get("id"), c.get("quote"))
            if c.get("corrected_from") and k not in seen:
                seen.add(k)
                corrected.append({"from": c["corrected_from"], "to": c["id"], "quote": c.get("quote", "")[:600],
                                  "reason": c.get("correction_reason", "")})
        errs, reasons = list(errs), list(reasons)
        if corrected:
            reasons.append("citation_id_corrected")
            errs += [f"citation id corrected: {c['from']} → {c['to']} (quote found only in {c['to']})" for c in corrected]
            if ok and outcome == "valid":
                outcome = "partially_valid"
        rc = list(rejected_citations or [])
        return {**base, "ok": ok, "outcome": outcome, "value": val, "errors": errs, "evidence": evidence,
                "options": options or [], "selections": selections or [], "reason_codes": sorted(set(reasons)),
                "rejected_citations": rc, "corrected_citations": corrected}

    if field.get("rule_missing"):
        if value:
            return finish(False, "invalid", "", ["no codebook rule for this field — values cannot be suggested"],
                          ["rule_missing"], top_good)
        return finish(True, "valid", "", [], [], top_good)
    t = field["type"]
    if not value:
        listed = [o.get("code") for o in opts_raw if str(o.get("code") or "").strip()]
        if listed and t in ("categorical", "open_list"):
            # codes in "options" but none in "value": a structural mismatch, never "insufficient evidence"
            return finish(False, "invalid", "", [f"malformed output: value is blank but options list {', '.join(map(str, listed))}"],
                          ["malformed_output"], top_good)
        return finish(True, "valid", "", [], [], top_good)

    missing = set(field.get("missing_codes", []))
    parts = split_values(value) if t in ("categorical", "open_list") else [value]
    parts = [special_missing_form(p) or p for p in parts]  # '-9.0' (Excel style) is the same special value as '-9'
    undefined = [p for p in parts if special_missing_form(p) and p not in missing]
    if undefined and not (t == "categorical" and field.get("multi") and len(parts) > 1):
        # D-039: -9 is never accepted as an ordinary number, text or open-list entry when this variable's codebook entry
        # does not define it (previously a numeric field accepted -9 as the number minus nine)
        return finish(False, "invalid", "", [f"{undefined[0]} is a special missing value that the codebook does not define "
                                             f"for this variable — leave blank when the value is not established"],
                      ["missing_code_not_defined"], top_good)
    if len(parts) == 1:
        value = parts[0]
    multi_select = (t == "categorical" and field.get("multi")) or (t == "open_list" and len(parts) > 1)

    if any(p in missing for p in parts):
        if len(parts) > 1:
            return finish(False, "invalid", "", ["special missing value mixed with other values"],
                          ["special_missing_mixed"], top_good)
        # Owner decisions 2026-11-12 (D-039 PI-M1/PI-M2): the rationale must say Unknown or Not applicable.
        # - Not applicable is a finding about the case (e.g. no alert was sent): it needs a supporting citation.
        # - Unknown means "not mentioned in the sources read": with no citation it is allowed only when the reply marks
        #   the evidence INSUFFICIENT; it is then a suggestion for human review, never a final value.
        why = missing_reason(item.get("rationale"))
        base["missing_reason"] = why or ""
        errs = [m for _, m in top_bad]
        reasons = [c for c, _ in top_bad]
        if why is None:
            return finish(False, "invalid", "", errs + [f"{value} given without saying in the rationale whether it means "
                                                        f"Unknown or Not applicable (start the rationale with 'Unknown:' "
                                                        f"or 'Not applicable:')"],
                          reasons + ["missing_reason_not_stated"], top_good)
        sr = _support_reason(top_good)
        es = str(item.get("evidence_status") or "").strip().upper()
        if why == "unknown" and sr and es == "INSUFFICIENT":
            warnings.append(f"{value} = Unknown: the information was not found in the passages the model read — "
                            f"confirm against the sources before accepting")
        else:
            if sr:
                errs.append(f"value: {sr[1]}" + ("" if why == "not_applicable" else
                                                  " (an uncited -9 Unknown must be marked INSUFFICIENT)"))
                reasons.append(sr[0])
            warnings.append(f"{value} = {MISSING_REASONS[why]}" + (" — confirm that the variable does not apply to this case"
                                                                   if why == "not_applicable" else
                                                                   " — the cited sources say the information is unknown; confirm"))
        return finish(not errs, "valid" if not errs else "invalid", value if not errs else "", errs, reasons, top_good)

    ab = absence_code(field)
    if ab and len(parts) == 1 and parts[0].upper() == ab.upper() and _support_reason(top_good) and not any(
            str(o.get("code", "")).strip().upper() == ab.upper() and (o.get("evidence") or []) for o in opts_raw):
        # PI-M4 (owner decision 2026-11-13): the absence code from silence — only uncited, INSUFFICIENT, "Not documented:"
        es = str(item.get("evidence_status") or "").strip().upper()
        if es == "INSUFFICIENT" and _NOT_DOC_RE.match(str(item.get("rationale") or "")) and not top_bad:
            base["missing_reason"] = "not_documented"
            warnings.append(f"{ab} = not documented: nothing about this was found in the passages the model read — "
                            f"confirm against the sources before accepting")
            sel = [{"code": ab, "outcome": "valid", "reasons": [], "evidence": []}] if field.get("multi") else []
            return finish(True, "valid", ab, [], [], [], [{"code": ab, "evidence": []}], sel)
        # otherwise the ordinary rules below apply (a code needs a cited supporting passage)

    if t == "categorical" and not field.get("multi") and len(parts) > 1:
        return finish(False, "invalid", "", ["several codes given for a single-select variable"],
                      ["single_select_multiple_codes"], top_good)
    if t in ("categorical", "open_list") and len({p.upper() for p in parts}) != len(parts):
        return finish(False, "invalid", "", ["duplicate codes"], ["duplicate_codes"], top_good)

    if multi_select:
        allowed = {c["code"].upper(): c["code"] for c in field.get("codes", [])}
        listed = set(allowed) | {o.split("(")[0].strip().upper() for o in field.get("open_options", [])}
        opt_map = {}
        for o in opts_raw:
            opt_map.setdefault(str(o.get("code", "")).strip().upper(), o)
        top_supports = any(g["stance"] == "supports" for g in top_good)
        selections, kept, errs, reasons, options_out, all_ev = [], [], [], [], [], list(top_good)
        for p in parts:
            code = allowed.get(p.upper(), p) if t == "categorical" else p
            sel = {"code": code, "outcome": "valid", "reasons": [], "evidence": []}
            if t == "categorical" and p.upper() not in allowed:
                sel.update(outcome="rejected", reasons=["invalid_code"] + (["missing_code_not_defined"]
                                                                          if special_missing_form(p) else []))
                errs.append(f"code '{p}' is not defined for this variable in the codebook")
            else:
                if t == "open_list" and p.split("(")[0].strip().upper() not in listed:
                    warnings.append(f"'{p}' is not one of the codebook's listed examples (list is open) — confirm wording")
                o = opt_map.get(p.upper())
                if o is not None:
                    # D-047: the model's own evidence status for this code (checked for consistency in
                    # evidence_status.resolve; an unknown value is reported there, never a validation failure)
                    from .evidence_status import read_code_evidence_status
                    sel["evidence_status"], raw_bad = read_code_evidence_status(o)
                    if raw_bad is not None:
                        sel["evidence_status_raw"] = raw_bad
                    good, bad = _check(o.get("evidence") or [], passages, f"option {code}", hl)
                    sr = _support_reason(good)
                    sel["evidence"] = [g for g in good if g["stance"] == "supports"]
                    if bad:
                        sel["reasons"] += [c for c, _ in bad]
                        sel["dropped_citations"] = [m for _, m in bad]
                    if sr:
                        sel.update(outcome="rejected")
                        sel["reasons"].append(sr[0])
                        errs += [m for _, m in bad] + [f"option {code}: {sr[1]}"]
                    elif bad:  # kept on its valid citations; the failed citations are reported
                        errs += [m for _, m in bad]
                elif len(parts) == 1 and top_supports:
                    sel["evidence"] = [g for g in top_good if g["stance"] == "supports"]
                elif t == "open_list" and top_supports:
                    sel["evidence"] = [g for g in top_good if g["stance"] == "supports"]
                    warnings.append(f"option '{p}': no option-specific evidence; supported by the value's evidence")
                else:
                    sel.update(outcome="rejected", reasons=["no_supporting_evidence"])
                    errs.append(f"option {code}: no option-specific evidence given")
            if sel["outcome"] == "valid":
                kept.append(code)
                all_ev += sel["evidence"]
                options_out.append({"code": code, "evidence": sel["evidence"],
                                    **({"evidence_status": sel["evidence_status"]} if "evidence_status" in sel else {})})
            reasons += sel["reasons"]
            selections.append(sel)
        rejected_citations = [_rec(b) for b in top_bad]
        errs += [m for _, m in top_bad]
        reasons += [c for c, _ in top_bad]
        if not kept:
            return finish(False, "invalid", "", errs or ["no selection is supported"], reasons or ["no_supporting_evidence"],
                          _dedupe(all_ev), [], selections, rejected_citations)
        partial = len(kept) < len(parts) or bool(errs)
        return finish(True, "partially_valid" if partial else "valid", ", ".join(kept), errs, reasons,
                      _dedupe(all_ev), options_out, selections, rejected_citations)

    # single value (single-select categorical, single open-list value, numeric, date, text).
    # D-049 (owner decision 2026-11-28): a citation that fails the check (id not supplied, quote not verbatim, length)
    # no longer voids the whole value when at least one OTHER valid citation supports it — the failed citations are
    # dropped and reported, and the value is kept as 'partially_valid' (always human review, never exported unreviewed,
    # never bulk-confirmed), as multi-select already did. Everything else still makes the value invalid: no valid
    # supporting citation at all, an invalid code, a non-number, a bad date, an option without support.
    cite_errs = [m for _, m in top_bad]
    cite_reasons = [c for c, _ in top_bad]
    cite_bad = list(top_bad)
    errs, reasons = [], []
    sr = _support_reason(top_good)
    if sr:
        errs.append(f"value: {sr[1]}")
        reasons.append(sr[0])
    options_out = []
    if t == "categorical":
        allowed = {c["code"].upper(): c["code"] for c in field["codes"]}
        p = parts[0]
        if p.upper() not in allowed:
            errs.append(f"code '{p}' is not defined for this variable in the codebook")
            reasons.append("invalid_code")
        o = next((o for o in opts_raw if str(o.get("code", "")).strip().upper() == p.upper()), None)
        if o is not None:
            good, bad = _check(o.get("evidence") or [], passages, f"option {p}", hl)
            cite_errs += [m for _, m in bad]
            cite_reasons += [c for c, _ in bad]
            cite_bad += bad
            osr = _support_reason(good)
            if osr:
                errs.append(f"option {p}: {osr[1]}")
                reasons.append(osr[0])
            options_out.append({"code": allowed.get(p.upper(), p), "evidence": good})
        else:
            options_out.append({"code": allowed.get(p.upper(), p), "evidence": top_good})
        value = allowed.get(p.upper(), p)
    elif t == "open_list":
        listed = {c["code"].upper() for c in field.get("codes", [])} | {o.split("(")[0].strip().upper() for o in field.get("open_options", [])}
        if value.split("(")[0].strip().upper() not in listed:
            warnings.append(f"'{value}' is not one of the codebook's listed examples (list is open) — confirm wording")
    elif t == "numeric":
        n = _num(value)
        if n is None:
            errs.append(f"'{value}' is not a number or numeric range")
            reasons.append("not_a_number")
        elif field.get("bands") and isinstance(n, float) and not (0 <= n <= 100):
            errs.append("percentage must be between 0 and 100")
            reasons.append("percentage_out_of_range")
    elif t == "date":
        try:
            date.fromisoformat(value)
        except ValueError:
            errs.append(f"'{value}' is not an ISO date (YYYY-MM-DD)")
            reasons.append("not_iso_date")
    elif t == "text":
        if len(value) > 4000:
            warnings.append("long text value")
    rejected = [_rec(b) for b in cite_bad]
    if errs:
        return finish(False, "invalid", "", errs + cite_errs, reasons + cite_reasons, top_good, options_out,
                      rejected_citations=rejected)
    if cite_errs:  # kept on its valid supporting citations; the failed ones are reported (human review)
        return finish(True, "partially_valid", value, cite_errs, cite_reasons + ["citation_rejected"], top_good,
                      options_out, rejected_citations=rejected)
    return finish(True, "valid", value, [], [], top_good, options_out)
