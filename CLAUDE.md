# CLAUDE.md — instructions for Claude sessions in this repository

Read this first. It is short on purpose; details live in the files listed under "Where things are".

## What this project is

WFD Coding Assistant: a web app that helps researchers code incidents for the **Warning Failure Database (WFD)**
(University of Colorado Denver / Colorado School of Public Health; PIs Hamilton Bean and Katie Dickinson).
A user enters an incident name, location and approximate date. The app searches the web in several rounds,
reads the sources, retrieves evidence for each codebook variable, asks Claude for **suggested** codes,
validates them on the server, and gives researchers a review workbench and Excel export.
A **Search only** mode (D-045, default on the form) stops after finding and reading sources, for source curation
(e.g. AlertHub Country Profiles); its sources can be exported, and analysis can be started later.

The user (project owner) is a student researcher, not a professional developer. Explain decisions plainly,
in Chinese and English when talking to them, and never imply that something untested is production-ready.

## Authority order (when sources disagree)

1. The current GitHub repository and deployed code
2. The current WFD codebook (`CODEBOOK v1.3.docx` in the claude.ai Project; plain-text variable excerpt in `reference/`)
3. The current WFD workbook (`reference/MASTER_WFD_Pilot_Workbook_v1.7.xlsx`)
4. This file, then `PROJECT_SPEC.md`, `ARCHITECTURE.md`, `DECISIONS.md`, `TEST_PLAN.md`, `CHANGELOG.md`,
   `KNOWN_ISSUES.md`, `DEPLOY.md`
5. Chat history and memory (least authoritative)

If a request conflicts with an established requirement here, point out the conflict and ask before changing it.

## Start of every task

1. Inspect the repository (`git log`, the files you will touch, these docs).
2. Summarize briefly: current state, the requested change, affected files, risks (research validity, data loss,
   security, deployment, API cost), and your test plan.
3. Say clearly if any repository, file or service access is unavailable.
4. Don't modify code until the request is clear; ask only questions that change the implementation.

## Non-negotiable coding rules (WFD research)

- Never invent a code, category, variable or definition. Codes come only from the active codebook entry.
- `-9` (or any special missing value) is allowed **only** where that variable's codebook entry defines it.
- Insufficient evidence → blank value or explicit review flag. Blank is the default. (Owner
  decision 2026-11-12, D-039: where `-9` is defined, a model `-9` = Unknown with evidence status INSUFFICIENT is
  allowed as a review-only suggestion; every model `-9` must start its rationale with "Unknown:" or "Not applicable:".
  PI-M4 option c, 2026-11-13 (+ ACCESSIBILITY_ATTRIBUTES 0, D-050): only the 8 variables in `validator.ABSENCE_FROM_SILENCE` may get their "nothing
  documented" code from silence, the same way, with a rationale starting "Not documented:".)
- Every substantive suggestion must cite real passage IDs with verbatim quotes; the server validates this.
- Separate the observed failure from its cause. Several possible causes establish none of them; an uncertain
  cause must not erase a documented failure. Preserve conflicting evidence.
- Model suggestions stay separate from human-approved values. Reanalysis never overwrites reviewed values.
- Evidence status (SUPPORTED / INFERRED / AMBIGUOUS / INSUFFICIENT / CONFLICTING, D-038) is separate from
  validation status. Never turn INFERRED into a final value automatically, never force a value for the other three,
  and never let model agreement upgrade an evidence status.
- (D-047) Multi-select codes each carry their own evidence status; a variable is no stronger than its weakest kept
  code, and the same code set with a code not SUPPORTED by both providers is never treated as plain agreement.
- Claude and OpenAI are EQUAL independent providers (no primary/secondary/reviewer; D-036). They interpret the same
  shared evidence snapshot with the same analysis version and never see each other's answers. Agreement is not
  verification. Matched-version and cross-version comparisons are distinguished (D-035 retained): cross-version results
  may be compared and bulk-confirmed only with explicit disclosure and acknowledgement; disagreement goes to human
  review; the human researcher is the only final decision-maker. A second provider never starts unless chosen explicitly.

## Non-negotiable engineering rules

- **Pushing to `main` deploys to production.** Render auto-deploys every push to `main`
  (see `DEPLOY.md`). Owner decision D-020: ask and get explicit approval **before every push or merge to `main`**
  (approval for one push does not carry over). Use a branch otherwise.
- Never put secrets (API keys, passwords, tokens) in code, Git, frontend files, logs, docs or screenshots.
  Secrets live only in Render environment variables or a local untracked `.env`.
- Before any action that can create charges, delete data, change deployment resources or expose the app,
  explain the effect and get explicit approval.
- Cost safety must hold: per-case budget across all runs; approval raises the cap to an explicit amount and
  never removes it; no automatic retry of possibly-billed calls; never cache truncated/invalid model replies.
- Small, reviewable changes. Inspect existing code first. Preserve user data (SQLite on the Render disk).
- Never claim something was tested if it was not. Distinguish offline tests (fixtures/fakes) from live checks.

## Commands

```bash
python3 -m app.server                 # run locally on http://127.0.0.1:8765 (data in ./data)
python3 -m tests.test_pipeline        # schema, retrieval, dedupe, validation, review, export, persistence
python3 -m tests.test_costs           # budget, retry, caching, search-cost rules (fake model, no network)
python3 -m tests.test_auth            # login, lockout, sessions, CSRF guard (starts local servers)
python3 -m tests.test_ui_flow         # browser click-through (Playwright + Chromium)
python3 -m tests.test_providers       # OpenAI provider, modes, limits, stop/resume, cache keys, migration, UI (mocked SDK transport)
python3 -m tests.test_legacy_migration # opens a copy of a database made by deployed code c57214a; Claude results must stay visible
python3 -m tests.test_bulk_agreement  # bulk confirmation of independent model agreement (eligibility, audit, export, UI)
python3 -m tests.test_resilience      # thread limits, shared evidence index, crash-safe ledger, paused recovery, health under load
python3 -m tests.test_independent_providers  # equal providers, first-form provider choice, versions, cache identity (D-036)
python3 -m tests.test_cross_version   # matched vs cross-version comparison, warning + acknowledgement, version panel (D-035/D-036)
python3 -m tests.test_export_labels   # readable provider / mode / role names in Excel, TSV and run logs; stored ids unchanged
python3 -m tests.test_ui_labels       # interface terminology (provider / API / model labels); behaviour fingerprints unchanged
python3 -m tests.test_evidence_status # five evidence statuses x both providers, validation separate, no upgrade on agreement (D-038)
python3 -m tests.test_multiselect_validation  # per-selection multi-select validation, partially valid, reason codes (D-037)
python3 -m tests.test_missingness     # -9 only where defined (all types), placeholders, consistency flags, audit table (D-039)
python3 -m tools.missingness_audit    # regenerate docs/missingness/missingness_audit.{csv,json}
python3 -m tests.test_sources_sort   # Sources tab ordering is display only: type priority / length / order found (D-041)
python3 -m tests.test_visual         # no wrapped button/tab/tag text, hover feedback, theme switch sends nothing, readable status tags
python3 -m tests.test_query_expansion # country/language queries, keyword discovery, local-name relevance (D-043; TEST-FIXTURE search)
python3 -m tests.test_intl_sources    # non-U.S. cases: source types by address, no U.S.-only queries, local place name, keyword discovery (D-097)
python3 -m tests.test_fetch_limit     # per-case reading limit counts all runs; raise on an existing case (1–300, logged) (D-044)
python3 -m tests.test_search_only     # Search only vs Search & analyze: stop after retrieval, sources export, continue later (D-045)
python3 -m tests.test_code_evidence_status # per-code evidence status for multi-select; 'Same codes — some uncertain' (D-047)
python3 -m tests.test_thinking_tokens # Claude thinking tokens recorded in model_calls/usage; request, cost and cache key unchanged (D-046)
python3 -m tests.test_claude_structured # Claude structured output: one fixed reply schema, fallback, setting, failures never cached, versions unchanged (D-048)
python3 -m tests.test_validation_fixes # PDF tables row by row, single values on valid citations, validation reasons in Excel (D-049)
python3 -m tests.test_codebook_probe  # codebook-only forced-choice probe: request content, nothing stored but cost (experiment)
python3 -m tools.codebook_probe <case ids> # PAID experiment (asks first): how Claude/GPT read one codebook entry when forced to choose; stores nothing but cost
python3 -m tests.test_embeddings      # embeddings: cost recorded + capped, cache by text, no retry, no silent LSA fallback (D-051); Progress display by phase (D-054)
python3 -m tests.test_citation_correction # wrong passage ids re-attached only when the exact quote is in one batch passage (review-only); citation export (D-052)
python3 -m tests.test_headlines_spacing # spacing-only quote fallback; headlines for media framing only; source inventory for source-assessment variables (D-053)
python3 -m tests.test_omitted_followup # one follow-up request for variables a complete reply left out; limits, stop, caching (D-055)
python3 -m tests.test_form_draft      # New-research form keeps unsent entries across pages; Clear form; defaults not hidden (D-056)
python3 -m tests.test_batches         # batch entry: paste/CSV/XLSX parsing, creation, batch page, Analyze whole batch, batch export, browser (D-057)
python3 -m tests.test_model_rows      # model-rows export of selected batch cases: workbook columns, Claude/GPT rows, done cases only (D-062)
python3 -m tests.test_relevance_aliases # name/place words, distinctive-only aliases, paused research skipped, PDF limits, 3 passages per source (D-064)
python3 -m tests.test_batch_full_export # full-detail export of selected batch cases = single-case sheets, Case ID/Case columns (D-065)
python3 -m tests.test_case_nav        # previous / next case of the same batch on the case page, same tab (D-066)
python3 -m tests.test_queue_pause     # queue pause: nothing new starts while paused, running job cancelled, survives restart, resume order (D-067)
python3 -m tests.test_identity_discovery # query quoting and job-scoped recovery of identity leads (D-068)
python3 -m tests.test_timing          # timing records: working seconds per stage / provider, paused time excluded, sampled memory, export (D-069)
python3 -m tests.test_relevance_distinctive # "relevant" needs half the distinctive name words; state-only location weighs less (D-070)
python3 -m tests.test_queue_order     # choose which queued case runs next: worker order, run-next button (D-071)
python3 -m tests.test_parallel_providers # both providers at the same time; reservations keep budget/attempts strict (D-073)
python3 -m tests.test_claude_followup_required # Claude's follow-up for omitted variables requires each of them; schema fallback (D-074)
python3 -m tests.test_leave_batch      # take a case out of its batch; case kept intact; batch page/exports/navigation exclude it (D-076)
python3 -m tests.test_delete_cases    # Edit → × moves a case to Deleted cases (nothing erased), restore, run guards, browser (D-096)
python3 -m tests.test_label_recheck   # no coding from unchecked sources; labels re-checked when the incident description changes; check before each gap check (D-099)
python3 -m tests.test_batch_rerun    # re-run a batch as a new batch: original unchanged, hand-added sources copied, providers + caps (D-100)
python3 -m tests.test_cases_order     # Cases list by latest activity with run number; spending panel in Settings, no spending columns (D-098)
python3 -m tests.test_near_duplicate_family # near-duplicate copies share one 3-passage allowance; identical text not chosen twice (D-075)
python3 -m tests.test_claude_search   # Claude web search replaces Tavily; Claude web fetch after a failed download; costs, limits (D-080)
python3 -m tests.test_incident_check  # incident check before analysis: labels, verified exclusion, budget, cache, pipeline (D-078)
python3 -m tests.test_title_quote     # incident check: headline quote counts for this incident; earlier results repaired free (D-093)
python3 -m tests.test_manual_fields   # researcher-entered variables: not model-coded, folded in place, EVENT_DATE form prefill (D-083); END_DATE researcher-entered (D-092)
python3 -m tests.test_location_prefill # LAT/LONG + GEOCODE researcher-entered; county/city prefilled from the form location (D-084)
python3 -m tests.test_candidate_accept # model candidate values in the review row, one-click accept as a human value (D-085)
python3 -m tests.test_source_type_pref # preferred source types per variable in evidence selection (D-086)
python3 -m tests.test_alert_text_search # follow-up round asks for the alert text when message variables are gaps (D-087)
python3 -m tests.test_inferred_guidance # models give INFERRED suggestions from indirect, case-specific signals (D-088)
python3 -m tests.test_fill_incident   # evidence places filled past the limits; this-incident sources first (D-089)
python3 -m tests.test_summary_query   # SUMMARY's evidence search also uses the incident's name / what happened / aliases (D-094)
python3 -m tests.test_whole_incident  # second channel for SUMMARY: reads every confirmed this-incident source; shown beside, not compared (D-095)
python3 -m tests.test_source_quality  # read by incident check, routine-business skip, anti-bot pages, what happened, kinds-of-sources check, zip upload, types by address (D-090)
python3 -m tools.source_coverage refs.json sources.json # free: share of researchers' sources found / read / kept / cited (D-090)
python3 -m tests.test_relevance_v2   # relevance score v2: event date, place+alert words together, learned words, re-scoring (D-091)
python3 -m tools.relevance_fit       # free: re-fit / check the v2 weights on the sources the incident check labelled (reads the database only)
python3 -m tests.test_warning_words_mention # hazard warning words; long/general sources only where a passage mentions the incident; prompt rule 9 (D-105/106/107)
python3 -m tests.test_claude_thinking_reserve # Claude output limit includes a thinking reserve (D-108)
python3 -m tests.test_retrieval_diagnostics # read-only retrieval diagnostics: candidates / selected / cited with existing scores, export (D-072)
python3 -m tools.claude_schema_live_check # ONE small PAID live request (asks first): does Anthropic accept Claude's fixed reply schema? (K-70)
```

Tests need the Texas-flood sample PDFs: set `WFD_TEST_PDFS=/path/to/folder` (they are in the claude.ai
Project under `WFD project/sources/20250704-TX01/`). Tests run fully offline.

## Where things are

| Path | What |
|---|---|
| `app/schema_loader.py` | codebook + workbook → variable dictionary, field mapping, rule-issue flags |
| `app/research.py` | pipeline: identify → search → fetch → gap check → follow-up → coding; budgets; Search only stops after fetch (D-045) |
| `app/search/providers.py`, `app/search/claude_web.py` | Claude web search (automatic, D-080) / Tavily / Brave / SearXNG adapters; Claude web fetch fallback; `TEST-FIXTURE` provider for tests only |
| `app/search/expansion.py` | non-U.S. country/language queries and keyword discovery (search leads only, D-043) |
| `app/ingest.py` | fetching, HTML/PDF/DOCX extraction, OCR status, passages, dedupe, source typing |
| `app/relevance.py` | relevance score v2: features, fitted weights, learned words (D-091) |
| `app/retrieval.py` | BM25 + semantic (LSA or embeddings) evidence retrieval |
| `app/coding.py` | prompt rules, batching, worst-case budget checks, derived/admin fields |
| `app/validator.py` | server-side validation of codes, quotes, evidence IDs, missing-value rules |
| `app/llm/clients.py` | Anthropic and OpenAI-compatible adapters, provider resolution, retry policy, cost math |
| `app/llm/openai_responses.py`, `app/llm/structured.py` | OpenAI (official SDK, Responses API) and the strict per-batch schema (OpenAI); Claude's fixed reply schema (D-048) |
| `app/migrations.py` | additive DB migration; `rollback` / `restore` |
| `app/export.py` | TSV / XLSX / workbook-aligned case row / JSON |
| `app/batches.py` | batch entry (D-057): parse pasted / uploaded rows, batch overview, combined batch workbook |
| `app/server.py`, `app/auth.py`, `app/jobs.py`, `app/db.py` | HTTP API, login, background jobs, SQLite |
| `web/` | no-build HTML/JS interface (bilingual) |
| `config/pricing.json` | editable model and search prices (shipped defaults) |
| `render.yaml`, `Dockerfile` | Render Blueprint and container image |
| `tools/` | builds the static interface preview (not part of the app) |

## Before finishing a material task

Update the relevant docs (`DECISIONS.md` for decisions, `CHANGELOG.md` for changes, `KNOWN_ISSUES.md` for open
problems, `TEST_PLAN.md` if acceptance criteria change, `DEPLOY.md` if deployment changes), run the tests,
commit with a clear message, and end with a handoff: what changed, files, tests and results, deployment status,
remaining issues, next step, and whether any paid action is required.
