# CHANGELOG.md

Completed changes, newest first. Commit hashes refer to `hesiyang5-glitch/wfd-research-assistant`.

## 2026-12-18 — Claude thinking reserve (cherry-picked from `claude/project-thread-7ducft`, merged to `main` 2026-12-18, owner approved on the decision card) — D-108
- `app/coding.py`: `CLAUDE_THINKING_RESERVE_TOKENS`, `CLAUDE_MAX_OUTPUT_TOKENS`, `provider_max_tokens` for Anthropic;
  estimates (`one_request_worst_cost`, case estimate) include the reserve.
- Tests: new `test_claude_thinking_reserve` (5); `test_whole_incident` 15b updated (26 pass). costs 32, thinking tokens 15,
  omitted follow-up 14, Claude follow-up required 19, parallel providers 20, providers 141, Claude structured 28,
  independent providers 69, resilience 38, pipeline 44, batches 57, embeddings 34 pass. `test_search_only` cannot run
  here (a fixture PDF is missing; fails the same way without this change).

## 2026-12-18 — Re-run a batch as a new batch (branch `claude/beautiful-sagan-0uc2tx`, merged to `main` 2026-12-18) — D-100
- `app/server.py`: `POST /api/batches/{bid}/rerun_new`. `app/batches.py`: `copy_manual_sources`.
- `web/app.js`: batch page button + dialog (name, providers, caps, copy hand-added sources, whole-batch hard cap);
  "re-run of batch #N" link on the new batch's page.
- Tests: new `test_batch_rerun` (16). Dialog clicked through in Chromium on a local server (Node Playwright): opens,
  defaults to Claude + GPT, total updates, a refused provider check shows the message and creates nothing. The success
  path in the browser was not clicked (it needs real API keys); it is covered by the API tests.

## 2026-12-18 — No coding from unchecked sources; label re-checks; incident check before gap checks (branch `claude/beautiful-sagan-0uc2tx`, merged to `main` 2026-12-18 (owner approved: "合并到main")) — D-099
- `app/incident_check.py`: `label_basis`, `switched_off`, `unchecked_for_coding`; `pending_sources` also returns
  out-of-date labels (never `kept_by_reviewer`); aliases in the identity (only when present) and in the prompt.
- `app/research.py`: `_incident_check` before each `stage_gaps` and before coding; `_unchecked_stop` before
  `stage_coding` (needs input, `awaiting = incident_check`, no coding request).
- `web/app.js`: Progress page box for the new stop, with Re-analyze and a link to Sources.
- Tests: new `test_label_recheck` (16).

## 2026-12-10 — Hazard warning words, incident-mention filter for long/general sources, prompt rule 9 (branch `claude/project-thread-7ducft`, not merged) — D-105, D-106, D-107
- `app/coding.py`: `WARNING_WORD_VARS`, `HAZARD_WARNING_WORDS`, `hazard_warning_words` (D-105); `LONG_SOURCE_PASSAGES`,
  `incident_mention_terms`, `passage_mentions_incident`, filter in `build_batches.consider` (D-106); both recorded in
  the evidence version and analysis version; prompt rule 9 and `PROMPT_VERSION = wfd-prompt-2026-12-10` (D-107).
- Tests: new `test_warning_words_mention` (22; fails 9 checks with the change switched off). Prompt pins updated in
  `test_providers`, `test_inferred_guidance`, `test_headlines_spacing`, `test_code_evidence_status`,
  `test_claude_structured`. Passed: pipeline 44, providers 141, fill incident, relevance aliases, near-duplicate family,
  source type pref, retrieval diagnostics, summary query, whole incident, costs, independent providers, cross version,
  evidence status, missingness, omitted follow-up, alert text search, incident check, manual fields, citation
  correction, validation fixes. Not run: browser suites (no interface change). No live/paid run.

## 2026-12-10 — Run number on the Cases list shown as plain gray text (D-098 follow-up)
- `web/app.js`: the "第 N 次 / run N" tag is small gray text instead of a blue badge (owner 2026-12-10 "次数改成灰色文字，不需要高亮，隐蔽一点"). Tests: `test_cases_order` 15/15, `test_visual` pass.

## 2026-12-09 — Cases by latest activity + run number; spending in Settings (branch `feature/cases-recent-order`, merged to `main` 2026-12-10) — D-098
- `app/server.py`: `api_cases` adds `n_runs` / `last_run_at` and orders by latest activity; new `GET /api/spending`.
- `web/app.js`: run tag and last-run time in the case list; spending columns removed (Cases page, batch page);
  Settings → Spending panel.
- Tests: new `test_cases_order` (15, incl. browser); batches, model rows, visual, UI flow, queue order, case navigation,
  timing, batch full export, delete cases, leave batch and auth tests pass.

## 2026-12-09 — Non-U.S. cases: source types, queries, local name, keyword discovery (branch `feature/intl-sources`, merged to `main` 2026-12-10) — D-097
- `app/ingest.py`: `_ACADEMIC_HOST`, `_INTL_LEGISLATIVE_HOST`, `_INTL_GOV_HOST`, `_INTL_NEWS_HOST` in `classify_source`.
- `app/research.py`: `initial_templates()` / `US_ONLY_TEMPLATES`. `app/search/expansion.py`: `local_place`,
  `LOCAL_VALLEY`, `_same_document` (title-only results count once per document).
- Tests: new `test_intl_sources` (41). Full suite: 60/61 pass (`test_providers`: no openai SDK here); `test_relevance_aliases` first failed (short headlines merged as one document) — fixed by counting only long titles (≥ 6 distinctive words) as copies; it and the query-expansion, identity-discovery and relevance tests pass again.

## 2026-12-07 — Delete cases (Edit → ×), restorable (merged to `main` 2026-12-07) — D-096
- `app/migrations.py` (migration 7), `app/server.py` (`/delete`, `/restore`, case list `?deleted=1`, run guards),
  `web/app.js` (Edit / Done, ×, Deleted cases with Restore, note on a deleted case's page), `web/styles.css`.
- Tests: new `test_delete_cases` (18, incl. browser); schema pins updated (additive columns). Full suite 59/60 (`test_providers`: no openai SDK here; `test_form_draft` timed out in the full run, passed 10/10 alone; legacy migration 18 pass).

## 2026-12-06 — Blank cell shows only the whole-incident reading (merged to `main` 2026-12-06) — D-095
- `web/app.js`: the reading replaces the usual channel's "no supported value / Insufficient" tags in that cell.
  Tests: test_whole_incident 26, test_visual pass.

## 2026-12-06 — Review table shows the whole-incident reading in a blank cell (merged to `main` 2026-12-06) — D-095
- `web/app.js`: `wholeCellHtml`. Display only. Tests: test_whole_incident 25 (browser check added), test_visual,
  test_ui_labels 38, test_candidate_accept 11, test_ui_flow pass.

## 2026-12-06 — Whole-incident request gets a larger output allowance (merged to `main` 2026-12-06) — D-095
- Claude's #78 whole-incident reply was cut off at 2,700 tokens. `WHOLE_INCIDENT_OUT_VARS` = 4 in `run_coding` and the
  estimate. Tests: test_whole_incident 20, test_costs 32, test_thinking_tokens 15, test_claude_structured 28,
  test_omitted_followup 14 pass.

## 2026-12-06 — Second channel for SUMMARY (merged to `main` 2026-12-06) — D-095
- `app/coding.py`: `WHOLE_INCIDENT_VARS`, `whole_incident_ids`, `batch_prompt`; `prepare` adds the whole-incident batch;
  `run_coding` stores it as interpretation `whole_incident` (no omitted-variable follow-up for it); `suggestion_sets`
  keeps it out of cells/comparison and lists it in members. `app/export.py`: second channel listed last.
  `app/config.py`: `whole_incident_channel`. `web/app.js`: label in the detail panel and the row.
- Tests: new `test_whole_incident` (19). Full suite 58/59 (`test_providers`: no openai SDK here; `test_form_draft` timed out once in the full run, passed 10/10 when re-run).

## 2026-12-06 — SUMMARY's evidence search uses the incident's own words (merged to `main` 2026-12-06) — D-094
- `app/coding.py`: `INCIDENT_QUERY_VARS`; `build_batches` adds case name / details / aliases to those variables' search.
- Tests: new `test_summary_query` (4). Full suite 57/58 (`test_providers`: no openai SDK here).

## 2026-12-06 — Incident check accepts headline quotes for "this incident" (merged to `main` 2026-12-06) — D-093
- `app/incident_check.py`: `parse_reply(..., titles)`, `title_repair`, `repair_title_quotes` (free, at the start of each
  check and on cache reuse). Tests: new `test_title_quote` (15); incident_check 31, source_quality 51, pipeline 44,
  relevance_v2 29 pass.

## 2026-12-06 — END_DATE researcher-entered and folded (merged to `main` 2026-12-06) — D-092
- `app/coding.py`: END_DATE in `MANUAL_ONLY`; `form_date(case, fields)`; END_DATE prefill from `date_end` only.
- Tests: `test_manual_fields` 33 (2 new); `test_bulk_agreement` checks date normalization directly (no model-coded date variable is left). Full suite 55/56 (`test_providers`: no openai SDK here).
## 2026-12-07 — Relevance score v2 (merged to `main` 2026-12-06) — D-091
- New `app/relevance.py` (features, fitted weights, learned words). `app/research.py`: `assess_relevance` uses v2
  (v1 kept in the reason; manual sources never irrelevant; reviewer settings kept), new `rescore_case`.
  `app/incident_check.py`: re-scores unlabelled sources after each check (free, logged).
- Tests: new `test_relevance_v2` (29). Full suite 55/56 pass; `test_providers` cannot run here (no openai SDK). New `tools/relevance_fit.py` (free re-fit; only run on an empty database here).

## 2026-12-07 — Source quality (branch `feature/source-quality`, contains D-089, on `main` (checked 2026-12-10)) — D-090
- `app/research.py`: no pre-download rejection; official first; routine-business skip; same-headline limit; anti-bot /
  empty pages → failed download; manual links get Claude web fetch (`_ManualCtx`); description query; source checklist +
  missing-kinds search. `app/ingest.py`: body-only links; types by address (`legal`, `other`). `app/incident_check.py`:
  v4 (WHAT HAPPENED), rescues low-scored sources. `app/server.py`: zip upload, `/source_checklist`. `web/`: visible
  "What happened" and links, checklist panel, zip hint. `tools/source_coverage.py`.
- Tests: new `test_source_quality` (51); updates in `test_form_draft`, `test_ui_flow`, `test_incident_check`,
  `test_source_type_pref`.

## 2026-12-07 — Fill empty evidence places; this-incident sources first (branch `feature/fill-and-incident-priority`, on `main` (checked 2026-12-10)) — D-089
- `app/coding.py` `build_batches`: FILL_SEARCH_DEPTH, INCIDENT_PRIORITY_SLOTS. Tests: new `test_fill_incident` (9);
  `test_incident_check` V6 updated. Full suite 52 pass (`test_form_draft` passed on rerun after a browser timeout);
  `test_providers` cannot run here (no openai SDK).

## 2026-12-07 — INFERRED suggestions from indirect signals (branch `feature/inferred-suggestions`, on `main` (checked 2026-12-10)) — D-088
- `app/coding.py`: prompt rule 3 INFERRED guidance; PROMPT_VERSION `wfd-prompt-2026-12-07`. Tests: new
  `test_inferred_guidance` (6); prompt/cache pins updated in `test_export_labels`, `test_ui_labels`, `test_providers`,
  and version lists in three tests. Full suite 52 pass; `test_providers` cannot run here (no openai SDK).

## 2026-12-06 — Researcher-entered rows grouped into one line with a left toggle (branch `feature/alert-text-search`)
- `web/app.js`, `web/styles.css`: neighbouring researcher-entered rows → one line (▸ / ▾). Tests: `test_manual_fields`,
  `test_visual`, `test_ui_flow`, `test_ui_labels`, `test_candidate_accept` pass; checked by screenshot on a local copy.

## 2026-12-06 — Alert-text queries in the follow-up round (branch `feature/alert-text-search`, on `main` (checked 2026-12-10)) — D-087
- `app/research.py`: ALERT_TEXT_QUERIES replace per-message-variable gap queries. Tests: new `test_alert_text_search` (7);
  full suite 51 pass, `test_providers` cannot run here (no openai SDK).

## 2026-12-06 — Preferred source types per variable (branch `feature/source-type-pref`, on `main` (checked 2026-12-10)) — D-086
- `app/coding.py`: SOURCE_TYPE_PREFERENCE (14 variables), up to 3 reserved places for preferred source types.
- Tests: new `test_source_type_pref` (8). Full suite: 50 pass (`test_form_draft` passed on rerun after a browser
  timeout); `test_providers` cannot run here (no openai SDK).

## 2026-12-06 — Candidate values in the review row (branch `feature/candidate-accept`, on `main` (checked 2026-12-10)) — D-085
- `app/export.py`: each provider cell lists up to 3 candidate values when it has no value. `app/server.py`: review action
  `accept_candidate`. `web/app.js`: "possible: …" buttons under the provider cell.
- Tests: new `test_candidate_accept` (11). Full suite: 49 pass; `test_providers` cannot run here (no openai SDK).

## 2026-12-06 — Coordinates researcher-entered; county/city form prefill (branch `feature/location-prefill`, on `main` (checked 2026-12-10)) — D-084
- `app/coding.py`: LAT/LONG and GEOCODE_SPECIFICITY added to MANUAL_ONLY; county/city prefill from the form location when
  no model gives a value. `app/export.py`, `app/server.py`, `web/app.js`: prefill is pending, accepted as a human value.
- Tests: new `test_location_prefill` (17); `test_manual_fields` (9 variables), `test_evidence_status` (fabricated-quote case
  moved to ALERTING_AUTHORITY_TYPE), `test_search_only` (a prefill may be pending before analysis).

## 2026-12-06 — Researcher-entered variables (branch `feature/manual-fields`, contains D-082, on `main` (checked 2026-12-10)) — D-083
- `app/coding.py`: MANUAL_ONLY (7 variables), `model_coded()`, `form_date()`; manual variables never the display of a
  model result; EVENT_DATE prefill from a full form date (status `manual_prefill`, not exported until confirmed).
- `app/research.py` gap check, `app/agreement.py` bulk agreement, cost estimate: same `model_coded()` rule.
- `app/export.py`: category `manual`, row flag `manual`. `app/validator.py`: RELATED_EVENT_FLAG removed from absence codes.
- `web/app.js`, `web/i18n.js`, `web/styles.css`: one-line folded rows in place, "earlier model output" toggle, filter.
- Tests: new `test_manual_fields` (27); `test_bulk_agreement` uses END_DATE for date agreement; `test_missingness`,
  `test_retrieval_diagnostics`, `test_search_only` expectations updated.

## 2026-12-06 — More "not documented" codes, -9 instruction, incident check v3, keyword fix (branch `feature/missing-codes-and-check-fixes`, on `main` (checked 2026-12-10)) — D-082
- `app/validator.py`: ABSENCE_FROM_SILENCE + RELATED_EVENT_FLAG, EQUITY_IMPACT, FAILURE_SEVERITY (Material Impact),
  TRUST_AND_LEGITIMACY_IMPACT. `app/coding.py`: -9 expected when no passage gives a -9 variable; prompt version
  `wfd-prompt-2026-12-06`; flags for `unrelated`.
- `app/incident_check.py`: v3 instructions (same event elsewhere in the affected area = this incident; `unrelated`
  label, excluded), MAX_OUT 4,000. `app/server.py`: restoring a check-excluded source sets `kept_by_reviewer`.
  `web/app.js`: labels "unrelated", "kept by reviewer".
- `app/search/expansion.py`: discovered keywords must be anchored or multi-word, and not made only of the case's words.
- Case #77 on the live site: S4105, S4164, S4166 restored by hand (owner approval 2026-12-06).
- Tests: `tests/test_incident_check.py` U1–U3; other tests updated where expectations changed.

## 2026-12-05 — Incident check v2 on Claude Haiku 5.5; background passages capped (branch `feature/incident-check-claude`, on `main` (checked 2026-12-10)) — D-081
- D-078 combined with D-080 (conflicts in `app/server.py`, `tests/test_providers.py`, docs resolved keeping both).
- `app/incident_check.py`: Haiku 5.5 default; instructions v2 (identity = event, place, date; keywords not enough;
  quote required and verified for this_incident and different_incident); excerpt adds passages naming the incident.
- `app/coding.py`: `incident_flags` shown with passages and in the source inventory; background cap per variable
  (`BACKGROUND_MAX_PER_VARIABLE` 2, context variables 4) with diagnostics reason; snapshot identity includes labels.
- `app/research.py`: optional incident check in Search only (`incident_check_in_search_only`, off).
- `app/config.py`, `app/server.py`: settings. `tests/test_incident_check.py`: 28 checks (V1–V7 new).

## 2026-12-04 — Claude web search and web fetch replace Tavily (merged to main 2026-12-04, owner approval) — D-080
- `app/search/claude_web.py` (new): `claude_search` (one `web_search` per request) and `claude_fetch` (one `web_fetch`),
  real cost from `usage` (+ $0.01 per search), retry only when not sent / 429 / 529, `ClaudeWebError(possibly_billed)`.
- `app/search/providers.py`: `ClaudeSearch` provider (`search_with_usage`); automatic choice = Claude; Tavily only when
  chosen; `WFD_CLAUDE_WEB=0` off switch; `SearchError` carries the cost of a failed request.
- `app/research.py`: `run_query` records Claude search cost exactly and logs refined queries; failed searches recorded
  (worst case when possibly billed), never cached; `claude_fetch_fallback` after a failed download (per-case count,
  budget reserve, off for TEST-FIXTURE runs); PDFs from Claude are extracted and not kept on disk.
- `app/config.py`: settings `claude_fetch_fallback` (on), `max_claude_fetches_per_case` (15). `config/pricing.json`:
  `claude-haiku-5-5` (with the 100K-token price step), `search.claude` ($0.03 reserve per query),
  `search.claude_web_fetch` ($0.15 reserve per fetch). `app/server.py`: usage totals `web_fetch_usd`, `web_fetches`.
- `web/app.js`, `app/display.py`: "Claude web search (Anthropic API)" labels.
- `app/config.py` `load_pricing`: shipped and edited price files are merged entry by entry (an edited entry wins), so
  the new Haiku 5.5 / Claude search prices are not hidden by an older edited `pricing.json` on the server. A reply
  whose cost cannot be priced is recorded at the worst-case reserve.
- `tests/test_claude_search.py` (32 checks); `tests/test_ui_labels.py` expects "Claude web search" as the search
  service; `tests/test_providers.py` sets `WFD_CLAUDE_WEB=0`.
## 2026-12-01 — Incident check before analysis (branch `feature/incident-check`, on `main` (checked 2026-12-10)) — D-078
- `app/incident_check.py` (new): labels, verified exclusion, manual sources never excluded, budget reservations,
  ledger, no retry, cache, cut-off handling. `app/research.py`: runs before analysis (not when resuming one provider,
  not before a pause-before-coding approval). `app/migrations.py`: additive `2026-12-01-incident-check` (6 columns on
  `sources`). `app/config.py`: `incident_check`, `incident_check_model`. `app/server.py`: setting accepted.
  `app/export.py`: Sources sheet columns. `web/app.js`: label under the relevance tag.
- `tests/test_incident_check.py` (21 checks); `PIN_SCHEMA` re-pinned in `test_ui_labels` / `test_export_labels`;
  `WFD_INCIDENT_CHECK=0` set in tests about other behaviour (`test_export_labels`, `test_independent_providers`,
  `test_parallel_providers`, `test_providers`).

## 2026-12-01 — Take a case out of its batch (merged to main 2026-12-01, owner approval) — D-076
- `app/server.py`: `POST /api/cases/{cid}/leave_batch` (case kept; former batch recorded in settings; 400 if not in a
  batch). `web/app.js`: "Remove from batch" button with an in-page confirmation on the case page.
- `tests/test_leave_batch.py` (12 checks, API + browser).
## 2026-12-01 — Near-duplicate copies count as one source (merged to main 2026-12-01, owner approval) — D-075
- `app/coding.py`: `source_families(case_id)` (copy → original, chains followed, loops safe); `build_batches` applies
  the 3-passage cap per family and skips passages with the same normalised text; `NEAR_DUPLICATE_FAMILY` recorded in
  the evidence snapshot and analysis spec. `app/retrieval.py`: passages carry `near_duplicate_of`.
- `tests/test_near_duplicate_family.py` (10 checks).

## 2026-12-01 — Claude's follow-up for omitted variables requires each of them (merged to main 2026-12-01, owner approval) — D-074
- `app/llm/structured.py`: `required_reply_schema(fields)` — `results` object with one required entry per omitted
  variable (exact name enum), same item fields as the fixed schema, no code lists / passage ids.
- `app/llm/clients.py`: `AnthropicClient.complete(..., schema=None)`; refused schema (HTTP 400, not billed) → fixed
  schema → no schema, noted in `structured_fallback`; each attempt builds its own request body.
- `app/coding.py`: a Claude follow-up batch (D-055) is sent with the required-variable schema and read by shape
  (object → `normalize_structured`; list after a fallback → as before).
- `tests/test_claude_followup_required.py` (19 checks).

## 2026-12-01 — Both providers code at the same time (merged to main 2026-12-01, owner approval) — D-073
- `app/coding.py`: `CaseLimits.reserve` / `release` — worst-case cost and attempts of requests in flight are reserved
  under one lock and counted by every budget / attempt check until the real charge is in the ledger. `run_coding`
  reserves before sending and releases after recording. `run_coding_plan` runs two independent providers in separate
  threads (the second at low CPU priority); job-state updates are serialised; an error in either thread is re-raised
  after both finish. `parallel_providers_enabled()` (`WFD_PROVIDER_PARALLEL=0` = one after another).
- `app/research.py`: job log says whether providers were processed at the same time or one after another.
- `tests/test_parallel_providers.py` (20 checks: reservations under 10 concurrent requests, attempt reservations,
  OpenAI budget, overlap in time, identical prompts, same evidence snapshot, stop one provider, one provider failing,
  thread error reported, tight budget never exceeded, switch off).





## 2026-11-30 — Pause the job queue (merged to main 2026-11-30, owner approval) — D-067
- `app/jobs.py`: `queue_paused` / `pause_queue` / `resume_queue`; while paused the worker starts no queued job. The
  pause is stored in the database (holds after a restart or deploy).
- `app/server.py`: `GET /api/queue`, `POST /api/queue/pause {cancel_running}`, `POST /api/queue/resume`.
- `web/app.js`: batch page and case Progress page show "Stop and pause queue" (asks first; cancels the running job
  before its next request and starts nothing else) and, when paused, a banner with "Resume queue".
- `tests/test_queue_pause.py` (11 checks, worker loop + browser).
## 2026-11-30 — "Relevant" needs distinctive name words; state-only location weighs less (merged to main 2026-11-30, owner approval) — D-070
- `app/research.py`: `case_terms` adds `distinctive` (name words that are not generic hazard / alert / direction words;
  all name words if none is) and `state_only` (the location names only a U.S. state). `identity_score`: a state-only
  location counts 0.75 when matched and 0.25 when not (instead of 1 / 0); a source whose text matches fewer than half
  of the distinctive words (and no alias at least half) scores at most 0.55, i.e. at most "uncertain".
- Refinement after the owner's "Anderson, CA Errant Earthquake Notification" export: a place word inside the incident
  name (Anderson) and 2-letter codes are not distinctive (when only generic event words remain, those words are used:
  errant / earthquake / notification); an automatic alias must add a word that is not a place, place-type or
  generic word (`expansion._adds_identity`), so "Anderson California", "Anderson City", "Anderson Springs" — and
  also "Oroville Dam Spillway" — are no longer aliases; old place-only aliases no longer lift a source to relevant.
- `tests/test_relevance_distinctive.py` (23 checks; reproduces the Northern California and Anderson exports);
  `tests/test_relevance_aliases.py` check 10 updated accordingly.
## 2026-11-30 — Choose which queued case runs next (merged to main 2026-11-30, owner approval) — D-071
- `app/jobs.py`: the worker takes queued jobs by `QUEUE_ORDER` — the latest "Run next" first, then the original order;
  `queue_list()`, `run_next()`. Stored as `run_next_at` in the job's params (no database change).
- `app/server.py`: `POST /api/jobs/{id}/run_next`; `/api/queue` returns the order.
- `web/app.js`: batch page shows each queued case's queue position with "Run next"; the case Progress page too.
- `tests/test_queue_order.py` (10 checks, worker order + browser).
## 2026-11-30 — Read-only retrieval diagnostics (merged to main 2026-12-01, owner approval) — D-072
- `app/coding.py`: `build_batches` can record, per variable, every candidate passage retrieval scored (rank, combined
  rank score, keyword score BM25, meaning similarity) with selected / why not (below the top k, 3-per-source limit);
  `prepare` stores it once per case and evidence version (`record_retrieval_diagnostics`). A variable with no
  candidate is recorded as "no candidate passage (retrieval evidence insufficient)". Selection, prompts, evidence /
  analysis versions and caches are unchanged.
- `app/migrations.py`: new table `retrieval_diagnostics` (additive, created if missing).
- `app/export.py`: sheets Retrieval_Diagnostics (one row per candidate; cited by Claude / GPT; citations of passages
  that reached the model with another variable of the same request; empty "Researcher label / note" columns) and
  Retrieval_Summary (per variable: candidates, selected, cited, best scores, selected from uncertain sources).
- Tests: `tests/test_retrieval_diagnostics.py` (13 checks); schema pin in test_ui_labels / test_export_labels moved
  to 4c10fcbbe285bff5 (only the new table and index differ; without them the old pin 2bc86d125840b9e6).

## 2026-11-30 — Timing records (merged to main 2026-11-30, owner approval) — D-069
- `app/research.py`: each job records working seconds per stage (paused time excluded, summed over resumes), each
  provider's coding seconds, and the server's resident memory sampled at every saved step (`timing_summary`).
- `app/server.py`: the job API returns `timing`; `web/app.js`: Progress page shows "Time (working)" and the sampled
  memory peak. `app/export.py`: new Timing sheet (one row per job and stage; also in the batch full-detail export).
  `app/batches.py`: working minutes per case on the batch overview and in Batch_Summary.
- Behaviour, costs, prompts, versions and caches are unchanged. `tests/test_timing.py` (10 checks).

## 2026-11-30 — Reuse identity-check results during discovery (merged to main 2026-11-30, owner approval) — D-068
- `app/research.py` recovers successful identity leads from the current job and case, and uses the full word count when deciding whether to quote a case label.
- `tests/test_identity_discovery.py`: two focused offline tests passed. No live case rerun or deployment.

## 2026-11-30 — Relevance and memory fixes from the first real batch (merged to main 2026-11-30, owner approval) — D-064
- F1 `app/research.py`: years are not name words; U.S. state / country names in the incident name are place words
  (when ≥ 2 other name words remain); a 2-letter state code in the location also matches the state's name.
- F2 `app/search/expansion.py`: automatic aliases only from distinctive name words (`GENERIC_NAME_WORDS`; not from
  location-only words, states, countries or years).
- F3 `app/server.py`: Analyze whole batch skips cases whose research job is paused / waiting, with the reason.
- F4 `app/ingest.py`: PDFs over 30 MB are not read; at most 300 pages; at most 30 pages OCR'd; pages are closed after
  reading; the source records any cut.
- F5 `app/coding.py`: at most 3 of a variable's passages from one source; recorded in the analysis version and the
  evidence version (new analysis version; earlier results keep theirs).
- F6 `app/research.py`: the per-job time limit counts working time only (`active_seconds`), not time paused waiting for
  the researcher (incident choice, cost approval, Resume after a restart).
- `tests/test_relevance_aliases.py` (23 checks, including the Chucky and Oroville reproductions).
## 2026-11-30 — Full-detail export of selected batch cases (merged to main 2026-11-30, owner approval) — D-065
- `app/batches.py`: `full_details_xlsx` builds each selected case's single-case Excel export (`export.xlsx`) and
  combines the sheets into one workbook, every row prefixed with Case ID and Case; Field_Mapping once per workbook
  version; README lists included / skipped cases and which values were exported.
- `app/server.py`: `GET /api/batches/{id}/export_full?cases=…&unreviewed=0|1`.
- `web/app.js`: batch page "Export full details (selected)" with "incl. unreviewed suggestions (marked)"; uses the
  same tick boxes as the model-rows export.
- `tests/test_batch_full_export.py` (15 checks, offline + browser).
## 2026-11-30 — Previous / next case within a batch (merged to main 2026-11-30, owner approval) — D-066
- `app/server.py`: `api_case` returns the case's position in its batch and the previous / next case id (batch order).
- `web/app.js`: case header shows "Case 2 / 50" with Previous / Next buttons; they keep the current tab (Review stays
  Review); disabled at the first / last case; not shown for cases outside a batch.
- `tests/test_case_nav.py` (7 checks, offline + browser).

## 2026-11-30 — Model-rows export of selected batch cases (merged to main 2026-11-30, owner approval) — D-062
- `app/batches.py`: `model_rows_xlsx` — README, Model_Rows (column A "Model", then the workbook's own columns; per
  case a Claude row and a GPT row; a blank row between cases), Cell_Status (same grid: state and evidence status of
  every cell). Everything each model said; failed validation written as "INVALID: <proposed value>"; program-
  calculated values in both rows; only finished (latest job done) and analysed cases, others listed as skipped.
- `app/server.py`: `GET /api/batches/{id}/export_models?cases=…`.
- `web/app.js`: batch page tick boxes (finished cases only, select all) and "Export model answers (selected)"; the
  selection survives the auto-refresh; the page no longer starts a second refresh timer on each redraw.
- `tests/test_model_rows.py` (24 checks, offline + browser).

## 2026-11-30 — Batch entry: pastes whose tabs were lost (merged to main 2026-11-30, owner approval) — D-060
- `app/batches.py`: pasted text with no tabs and no commas is split on runs of 2+ spaces; if each line is still one
  column, a date at the end of the line becomes the date and a (non-blocking) notice explains that the tabs were
  lost and the place could not be separated. Returns `notices`.
- `app/batches.py`: a place cell that is only a dash / n/a / none is not kept in the location ("-, -, TX" → "TX").
- `web/app.js`: notices shown above the preview table.
- `tests/test_batches.py`: 10g–10i.

## 2026-11-30 — Batch entry reads columns by content (merged to main 2026-11-30, owner approval) — D-059
- `app/batches.py`: without a header row, the date column is the first column whose cells look like dates; text
  columns between the incident and the date are place parts joined into one location (2-letter codes last, e.g.
  "Kerr County, TX"); link columns become links; other text after the date becomes aliases, then details. With no
  date-like column the old order is kept. Header rows may name several place columns (State, County, City…), all
  kept. Rows without a year get a warning (not blocking). The preview reports which column became which field.
- `web/app.js`: preview shows the column map, an Aliases / details column and the warnings.
- `tests/test_batches.py`: 10a–10f, including the owner's real paste.

## 2026-11-30 — Review table: system values shown as shared by both providers (merged to main 2026-11-30, owner approval) — D-058
- `web/app.js`, `web/styles.css`: derived / generated values (e.g. SOURCE_COUNT_PRIMARY, SOURCE_TYPE_SUMMARY,
  SOURCE_URLS_OR_DOIS, RECORD_STATUS) still span the Claude and GPT columns, now centred, with the note "same for both ·
  calculated by the program, not by Claude or GPT" and the value on its own line (up to 90 characters). Display only:
  no calculation, stored value, prompt, cache key or export changed.
- `tests/test_ui_flow.py`: checks the shared cell for SOURCE_COUNT_PRIMARY.

## 2026-11-30 — Batch entry of cases (merged to main 2026-11-30, owner approval) — D-057
- `app/batches.py` (new): parse pasted rows / CSV / XLSX, batch overview, combined batch workbook.
- `app/server.py`: `case_options` / `create_case` (shared by single and batch creation), `/api/batches/parse`,
  `/api/batches` (create, list), `/api/batches/{id}`, `/api/batches/{id}/analyze`, `/api/batches/{id}/export`;
  case API returns its batch.
- `app/migrations.py`: `batches` table, `cases.batch_id` (migration `2026-11-30-batches`, additive).
- `web/app.js`: Single case / Batch tabs, batch preview and confirmation, Cases page batch groups, batch page,
  Analyze whole batch dialog, link back from a case to its batch; batch entries kept in the form draft (D-056).
- Tests: new `tests/test_batches.py` (47 incl. browser). Schema fingerprint re-pinned in `test_ui_labels` and
  `test_export_labels` (only the new table and column differ).

## 2026-11-29 — New-research form keeps unsent entries — D-056 (merged to `main` 2026-11-30 with owner approval; Render auto-deploy)
- `web/app.js`: form entries saved in the browser while typing, restored on return, cleared on case creation or
  "Clear form"; limits stored only if changed from the default.
- Tests: new `tests/test_form_draft.py` (10, Playwright).

## 2026-11-29 — One follow-up request for omitted variables — D-055 (merged to `main` 2026-11-29 with owner approval; Render auto-deploy)
- `app/coding.py` (`run_coding`): per-provider copy of the batch list; omitted variables of a complete reply are coded
  by one appended follow-up batch; usage note and run-log line; report `omitted_followups`; a second omission is a
  model error.
- Tests: new `tests/test_omitted_followup.py` (14). `tests/test_providers.py` not run here (no `openai` package).

## 2026-11-29 — Progress page: retrieval method and embedding cost by phase — D-054 (merged to `main` 2026-11-29 with owner approval; Render auto-deploy)
- `app/llm/embeddings.py`: `set_context` / `current_context`; usage rows carry job id and phase/stage.
- `app/research.py`: `Ctx.stage` and job start set the context.
- `app/server.py`: `retrieval_summary()`; job API returns `retrieval`.
- `web/app.js`: `retrievalRows()` on the Progress page (bilingual).
- Tests: `tests/test_embeddings.py` +7 (34).

## 2026-11-29 — Spacing-only quote fallback; headlines for media framing; header not quotable — D-053 (merged to `main` 2026-11-29 with owner approval; Render auto-deploy; new analysis version)
- `app/validator.py`: `quote_in_passage` spacing fallback (≥ 15 characters); `HEADLINE_VARIABLES`, `headline_match`,
  `_check(..., headline_ok)` for media framing only (sources typed `media`), citations marked `location: headline`.
- `app/coding.py`: rule 2 (header not quotable unless a variable allows it), headline line in media framing's rules,
  titles to 200 characters in passage headers, batch passages carry source title/type for the check;
  `PROMPT_VERSION` `wfd-prompt-2026-11-29b`.
- `app/export.py`: Evidence sheet "HEADLINE: " prefix. `web/app.js`, `web/i18n.js`: HEADLINE badge.
- `app/coding.py`: `SOURCE_INVENTORY_VARIABLES`, `source_inventory()`; `make_prompt` adds the SOURCE INVENTORY section
  to batches with those variables; their rules explain it; evidence fingerprint includes source type, title and
  near-duplicate flag.
- Tests: new `tests/test_headlines_spacing.py` (31, incl. the source inventory). Re-pinned system-prompt hash and cache keys
  (`test_ui_labels`, `test_export_labels`, `test_providers` — the last not run here) and prompt-version checks.

## 2026-11-29 — Wrong passage ids re-attached (review-only); rejected/corrected citations in Excel — D-052 (merged to `main` 2026-11-29 with owner approval; Render auto-deploy)
- `app/validator.py`: `relocate_quote()`, `_check()` re-attaches a citation whose exact quote (≥ 30 characters) is in
  exactly one batch passage; `finish()` reports `corrected_citations` / `citation_id_corrected` and makes such values
  `partially_valid`; rejected-citation records carry the model's id and quote.
- `app/coding.py`: stores `corrected_citations` in the validation record.
- `app/export.py`: Provider_Suggestions column "Rejected / corrected citations" (`citation_detail()`).
- Tests: new `tests/test_citation_correction.py` (17). Three older checks that used a REAL quote under an unknown id
  now use a quote found nowhere, so they still test rejection (`test_validation_fixes` 16, `test_multiselect_validation`
  5, `test_claude_structured` 15); `test_validation_fixes` 29 expects the fourth export cell.

## 2026-11-29 — Embeddings groundwork — D-051 (merged to `main` 2026-11-29 with owner approval; NOT switched on)
- `app/llm/embeddings.py`: cost recorded under the case, per-case cap, price required, cache by text (passages and
  queries), no retry, possibly billed failures counted at estimate, unreadable replies never cached, `EmbeddingError`.
- `app/retrieval.py`: index knows its case; no silent fallback to LSA when embeddings are configured.
- `config/pricing.json`: `text-embedding-3-small` ($0.02 / 1M input tokens). `app/config.py`, `app/server.py`,
  `web/app.js`: setting `max_embedding_usd_per_case` (default $0.50, 0–5); Claude structured-output help text now
  says "one fixed reply schema".
- Tests: `tests/test_embeddings.py` (27, offline, local stand-in server). DEPLOY.md: `EMBEDDING_MODEL` row.

## 2026-11-29 — Live results recorded
- K-68 resolved (Claude thinking tokens reported live); K-71 verified live on the Marshall Fire AAR (quote failures 7 → 0).

## 2026-11-29 — ACCESSIBILITY_ATTRIBUTES 0 allowed from silence — D-050 (merged to `main` 2026-11-29 with owner approval; Render auto-deploy; also merged: `tools/codebook_probe.py`)
- `app/validator.py`: `ABSENCE_FROM_SILENCE` gains `ACCESSIBILITY_ATTRIBUTES: 0 = Not mentioned` (8 variables).
- `app/coding.py`: `PROMPT_VERSION` `wfd-prompt-2026-11-29` (new analysis version).
- Tests: `test_missingness` (8 variables; ACCESSIBILITY 3 still needs a citation), prompt-version pins in
  `test_claude_structured`, `test_code_evidence_status`, `test_providers` (not run here), cache-key pin in
  `test_export_labels` (re-pinned; differs only by the version).
- `docs/missingness/PI_DECISIONS_missingness.md`: decision and probe results; open questions for the PIs.

## 2026-11-28 — PDF tables row by row; single values kept on valid citations; validation reasons in Excel — D-049 (merged to `main` 2026-11-28 with owner approval; Render auto-deploy)
- `app/ingest.py`: `_page_text_with_tables()` reads ruled PDF tables row by row (`cell | cell | …`, one paragraph per
  row); pages without tables unchanged; falls back to plain extraction on any error.
- `app/validator.py`: `|` ignored in the verbatim quote check; single values keep their valid supporting citations and
  become `partially_valid` (reported, human review) instead of `invalid` when another citation fails the check.
- `app/agreement.py`: partially-valid message no longer says "multi-select" only.
- `app/export.py`: Provider_Suggestions gains "Proposed value (before validation)", "Validation reason codes",
  "Validation errors" (`validation_detail()`).
- `docs/missingness/PI_DECISIONS_missingness.md`: PI-M12 (GEOCODE_SPECIFICITY).
- Tests: `tests/test_validation_fixes.py` (31, offline) with fixture `tests/fixtures/aar_table.pdf` (Marshall-style
  improvement-plan table). `tests/test_providers.py` not run here (no `openai` package).

## 2026-11-28 — Claude structured output with one fixed reply schema — D-048 (merged to `main` 2026-11-28 with owner approval; Render auto-deploy)
- Revised after the owner's live check (2026-11-28): Anthropic refused per-batch schemas ("compiled grammar is too
  large", HTTP 400, not billed), both Claude's form and GPT's exact form; the earlier per-batch Claude schema was dropped.
- `app/llm/structured.py`: `generic_reply_schema()` (fixed, 25 properties: the shape of Claude's JSON reply, nothing
  batch-specific) and `schema_complexity()`; GPT's `build_batch_schema` unchanged.
- `app/llm/clients.py`: `AnthropicClient(structured=...)` adds the fixed schema in `output_config.format`; if Anthropic
  refuses the schema (HTTP 400 naming grammar/schema, not billed) the same request is sent once without it
  (`structured_fallback`); generation settings gain `"output": "json_schema"` (cache identity). `make_client` reads the
  setting.
- `app/coding.py`: single-mode Claude follows the setting; estimates count the schema; the run log reports a fallback.
  `app/validator.py`: stances compared case-insensitively. `app/config.py`, `app/server.py`, `web/app.js`: setting
  `claude_structured_output` (default on; Settings, bilingual help).
- Unchanged: Claude's prompt and parsing, `PROMPT_VERSION`, shared rules, analysis version, everything on the GPT side.
- Tests: `tests/test_claude_structured.py` rewritten (28, offline). `tests/test_providers.py`: multi-select stand-in
  answers carry per-code statuses (D-047) — **not run here** (no `openai` package).
- `tools/claude_schema_live_check.py`: 1 request with the fixed schema (asks first). Owner ran it 2026-11-28: PASS, $0.0236.

## 2026-11-24 — Per-code evidence status for multi-select variables (merged to `main` 2026-11-25 with owner approval) — D-047
- Owner finding (Palisade Fires, POPULATION_RESPONSE_OBSERVED): both models chose 1, 4, 5 but Claude's doubt about code
  1 was only in free text, and equal code sets counted as agreement.
- Prompt rule 3 + both reply formats ask for an evidence status per selected code (SUPPORTED / INFERRED / CONFLICTING)
  and "the variable is no stronger than its weakest code"; `PROMPT_VERSION` `wfd-prompt-2026-11-24`; OpenAI schema
  `wfd-batch-v3`.
- `app/validator.py`: each kept code's status stored in `validation_json.selections` (and options). `app/evidence_status.py`:
  `CODE_EVIDENCE_STATUSES`, `code_statuses`, `uncertain_codes`, consistency warnings (`code_evidence_status_missing`,
  `invalid_code_evidence_status`, `variable_status_stronger_than_code`), `review_required` names the uncertain codes.
- `app/coding.py`: comparison `uncertain_codes` ("Same codes — some codes not supported by both") with the codes and both
  statuses; rows carry `code_statuses`; the combined view keeps them per provider. `app/agreement.py`: rule 8, status
  `uncertain_codes` ("Same codes — some uncertain"), never eligible. `app/export.py`: Pending category; new
  Provider_Suggestions column "Code evidence status" (e.g. `1=INFERRED; 4=SUPPORTED; 5=SUPPORTED`).
- `web/app.js`, `web/styles.css`: uncertain code marked in the cell (`1?` INFERRED, `1!` CONFLICTING, tooltip); new
  comparison / agreement labels (bilingual); detail panel lists the status per code.
- Tests: new `tests/test_code_evidence_status.py` (33, incl. browser check). Deliberate re-pins for the new prompt /
  schema: `test_ui_labels`, `test_export_labels`, `test_providers` (prompt hash), `test_missingness` (version check),
  `test_evidence_status` (schema v3). Test stand-ins in `test_multiselect_validation` and `test_bulk_agreement` now
  answer with per-code statuses (they model new-version replies).
## 2026-11-24 — Claude thinking tokens recorded (merged to `main` 2026-11-24 with owner approval) — D-046
- `app/llm/clients.py`: new `anthropic_thinking_tokens()`; `AnthropicClient.complete` returns `reasoning_tokens` from
  `usage.output_tokens_details.thinking_tokens` (None when not reported). `app/coding.py` already stores
  `reasoning_tokens` in `model_calls` and `usage` and shows "(N reasoning)" in the run log, so Claude's figure now
  appears there too (and in the Usage export column that already existed).
- Unchanged: request body, prompts, generation settings, cache keys, analysis version, cost math, database schema.
- Tests: new `tests/test_thinking_tokens.py` (15, offline, real `AnthropicClient` with scripted HTTP replies).

## 2026-11-13 — "Search only" and "Search & analyze" (merged to `main` 2026-11-13 with owner approval, together with D-044) — D-045
- K-61 fixed before merge (owner request): the Re-run research dialog shows the coding-provider choice (Claude only /
  GPT only / Claude + GPT) whenever Search & analyze is selected; the server checks it exactly like the first form
  (option exists and is available, free availability check, caps cover one worst-case request given this case's spend)
  and refuses before anything starts; the choice is saved as the case's coding mode. Cards stacked in the narrow dialog.
  Browser-checked by hand with models shown as configured (no request sent to any model).
- Owner request after the AlertHub demonstration: use search and source curation on their own (news, official
  documents, after-action reports for Country Profiles), with analysis optional.
- Research form: two options near the start button, **Search only** (default) and **Search & analyze**, with the
  requested descriptions; the button reads "Search sources" / "Search & analyze". Model choice, the optional pause
  and the model cost estimate appear only for Search & analyze; Search only shows the search cost and "$0 coding".
- Search only reuses the existing pipeline and stops after retrieval: identity check, searches (incl. D-043
  expansion), fetch, extraction, de-duplication, relevance check, type ranking, passages. It does not run the codebook
  evidence-gap check, follow-up searches or coding. Case status "Sources ready (not analyzed)"; Progress shows
  "Continue to analysis" and "View sources".
- Sources tab: "Export sources" (Excel: About / Sources / Search_Log; or CSV), ranked by type priority, excluded
  sources left out unless "Include excluded sources" is ticked. No coding values in this export.
- Re-run research dialog shows and can switch the case's run mode.
- Search & analyze: the "pause after research" box is now **unticked by default** (it was ticked, D-036) so the
  requested workflow runs straight into analysis; budget and request caps still pause. Needs owner confirmation (K-60).
- Server: `run_mode` on case creation and re-run (`search_only` / `search_analyze`); missing → full pipeline (older
  clients and existing cases unchanged); `format=sources` / `sources_csv` on the export route.
- Second half of the specification (sections 5–12, received later the same day):
  - Separate **Search** and **Analysis** statuses (derived from existing jobs/sources/runs, nothing new stored):
    Search not started / running / waiting / complete / partial retrieval / no usable content / failed / stopped;
    Analysis not requested / waiting for search / running / waiting / complete / failed / stopped / not run (no usable
    content). Shown on Progress and the case list, with "Saved automatically".
  - Review: a case never analyzed shows every variable as **Not analyzed** (new category and filter, banner) — not
    "Insufficient evidence", validation failure, disagreement or completed coding. Coded exports say so per row.
  - Analysis needs usable selected text (read, selected, not a duplicate, not irrelevant): "Analyze selected sources"
    is refused before any job or request when there is none (explains missing saved text), and the pipeline makes no
    coding call without it. The existing evidence snapshot (D-036) records which sources each run used; later
    (de)selection never changes a finished or running run; a different selection gets a new run and snapshot.
  - Sources tab: counts (discovered / retrieved / relevant / failed or blocked / selected / usable for analysis),
    Refresh (no simulated live updates), original link + redirect, domain, language (only when the page declares it),
    search run, failed sources marked "not retrieved — not used as evidence" with any search snippet labelled as a
    snippet, Select / Deselect wording (deselecting never deletes the source or the search record).
  - Progress after Search only: View sources, Export source list, Analyze selected sources.
  - Sources export: labelled "SOURCE-SEARCH RESULTS — not a completed coded WFD case"; adds domain, language, original
    and final URL, selection status, usable-for-analysis, search run; About counts and search runs; Usage sheet separating
    search from coding with measured / estimated / unknown basis (unknown is never shown as $0).
  - Additive migration `2026-11-13-search-only`: `sources.language`, `sources.job_id`. Older cases keep working (their
    sources simply have no language / run id).
- New `tests/test_search_only.py` (68 checks). `test_ui_flow`, `test_ui_labels` and `test_independent_providers` now
  choose Search & analyze before using the model choice (+1 check: pause box unticked); schema fingerprints in
  `test_export_labels` / `test_ui_labels` updated for the two new columns; `test_visual` reads the first status badge.

## 2026-11-13 — Raise the reading (fetch) limit on an existing case (merged to `main` 2026-11-13 with owner approval, with D-045) — D-044
- The fetch limit (`max_fetch`, default 60) counts every page read for the case in all runs, so re-running research on
  a case that had reached it searched (using Tavily credits) but read nothing new. There was no way to change it on an
  existing case.
- **Re-run research** now opens a dialog first: pages already read for this case, the case's reading limit, a warning
  when it is reached, and a field to set a new limit (whole number 1–300). The first research run of a new case is
  unchanged.
- `max_fetch` added to the per-case limits API (`POST /api/cases/{id}/limits`); each change is recorded in
  `limit_changes` with who and why. Ceiling 300 protects the 512 MB server (K-17).
- `GET /api/cases/{id}` reports `fetched_count` and `max_fetch`. The limit message now says it counts all runs and
  where to raise it.
- New `tests/test_fetch_limit.py` (15 checks); browser check of the dialog done by hand (screenshot), not automated.

## 2026-11-13 — Find more sources from name + date + location (merged to `main` 2026-11-13 with owner approval) — D-043
- Owner request: entering only the incident name, approximate date and location should find comprehensive sources and
  recognise more related keywords. Prompted by case #11 (Ahr valley flood, Germany), where every query was
  U.S.-oriented (`site:.gov`, WEA/EAS), English-only, and quoted the whole descriptive name.
- New `app/search/expansion.py`: country/language from the location (22 countries, 10 languages); local-language
  hazard / warning / inquiry / final-report queries, official-domain (`site:.de` …) and national warning-system queries.
- Keyword discovery without a model: proper nouns and 2–3-word place names that recur on at least two websites among
  results matching the incident; two passes; up to 8; logged as "search leads only, not evidence"; searched
  automatically (owner choice). Incident-anchored keywords (Ahrtal ← Ahr) are saved as automatic aliases.
- Aliases typed by the user are now also searched (before: relevance only).
- Long names (more than 3 significant words) are no longer searched as one exact phrase; short names still are.
- Relevance for non-U.S. cases: compound words (Ahr → Ahrtal), the country's own name (Deutschland) and non-Latin
  scripts are recognised. U.S. cases keep exact word matching. Words with accents/non-Latin letters are no longer split.
- More Tavily credits per case (up to ~10–16 extra queries per run, within the 40-query limit). No model calls added.
- New `tests/test_query_expansion.py` (36 checks).

## 2026-11-13 — A source that takes the server down is skipped on Resume (merged to `main` 2026-11-13 with owner approval) — D-042
- Incident (owner report, case #11 "Ahr valley disaster flood"): the research job paused repeatedly in `fetch` with
  "Interrupted by a server restart", and paused again right after Resume. Cause in code: the URL being read was not
  recorded before reading, so after a restart Resume ranked the same URL first and read it again. If that URL is what
  stops the server (for example a large PDF exhausting the 512 MB instance), this repeats on every Resume. Which URL,
  and whether memory or a health-check timeout stopped the server, is **not confirmed** (Render Events not yet seen).
- `research.fetch_one` saves the URL being read to the job state before reading it and clears it afterwards.
- `jobs.recover_interrupted` records that URL as a failed source ("skipped: the server restarted while reading this
  source …") and logs it, so Resume skips it. Not retried automatically; the text can be added manually.
- `tests/test_resilience.py` [4b]: +7 checks (38 total).

## 2026-11-13 — Review table: no sideways scrollbar on computer screens (merged to `main` 2026-11-13 with owner approval) — D-041 follow-up
- Cause: the "-9 / not documented" reason tag ("Not documented (nothing found in the sources read)", added with
  PI-M1…M4) could not wrap, so a row carrying it made the table up to ~430 px wider than its box; the wider variable
  column from the previous entry (a hard minimum width) added to it. The fixture case used for that entry had no such
  rows, so the tests did not show it.
- Fix (display only): the reason tag wraps (`.badge.wrap`); the variable column width is now a preference (240 px, less
  on smaller screens) that gives way to the other columns; the human-final column keeps at least 92 px; between 1001 and
  1240 px the detail panel moves below the table (there is no room for both side by side). Phones (≤ 1000 px) unchanged:
  pinned variable column with sideways scrolling.
- Files: `web/app.js` (one class name), `web/styles.css`, `tests/test_visual.py` (new check 5f: every row filled with
  two-model results, long tags and long values, 9 widths × 2 languages → no sideways scroll, all 7 columns visible;
  fails on the previous version with 650 px of overflow).
- Tests (offline, 2026-11-13, this branch, cloud sandbox with the stand-in `httpx` described below): test_visual 24/24,
  test_sources_sort 13/13, test_ui_labels 38, test_missingness 84, test_bulk_agreement 67, test_evidence_status 59 —
  pass. Not run here: test_auth, test_providers, test_pipeline, test_ui_flow (same reasons as below). No live check.

## 2026-11-13 — Sources tab ordering; wider Review variable column (merged to `main` 2026-11-13 with owner approval) — D-041
- Sources tab: "Sort by" — Type priority (default, AAR first; longer first inside a type), Length (pages, then
  passages), Order found (S number, the previous order). Correcting a source's type re-sorts the list. Display only:
  the API, S numbers, stored rows, evidence, prompts, costs and exports are unchanged; the choice stays in the browser.
- Review page: the variable column is wider on desktop (up to 300 px, following the room available) and the table side
  of the workbench is 2.2 : 1 (was 1.75 : 1; the detail panel is correspondingly narrower, minimum 340 px). On the
  fixture case at 1640 px, variable names on more than one line went from 31 of 82 (up to 3 lines) to 2 of 82 (2 lines);
  at 1280 px from 57 to 36 (little room there). Phone layout unchanged.
- Files: `web/app.js`, `web/styles.css`, `tests/test_sources_sort.py` (new), `tests/test_visual.py` (2 new checks).
- Tests (offline, 2026-11-13, this branch, cloud sandbox; no network, no paid calls): test_sources_sort 13/13 (new),
  test_visual 23/23, test_ui_labels 38, test_legacy_migration 18, test_export_labels 23, test_missingness 84,
  test_evidence_status 59, test_multiselect_validation 24, test_bulk_agreement 67, test_cross_version 27,
  test_independent_providers 68, test_costs 32, test_resilience 31 — pass. The sandbox had no `httpx` package and
  installs were blocked, so these ran with a temporary stand-in `httpx` kept outside the repository (every network call
  fails as "not sent"). **Not run here:** test_auth (needs real `httpx`), test_providers (needs the `openai` package),
  test_pipeline and test_ui_flow (need the Texas sample PDFs). None of those touch the changed files' behaviour, but they
  were not run before the merge (owner approved the merge 2026-11-13); run them on a normal machine when convenient.

## 2026-11-13 — Missing values: owner decision PI-M4 option (c) (merged to `main` 2026-11-13 with owner approval)
- For 7 variables the codebook's own "nothing documented" code may be suggested from silence in the passages the model
  read: PERCEIVED_TIMELINESS 3, PERCEIVED_MESSAGE_CLARITY 3, TRAINING_AND_PROCEDURAL_CONTEXT 0, MESSAGE_ARCHIVAL_STATUS 0,
  MESSAGE_RECEPTION_DOCUMENTATION 5, COMMUNITY_FEEDBACK_MECHANISM 0, POLICY_OR_ADMINISTRATIVE_ACTIONS 7 (alone) —
  evidence status INSUFFICIENT, no citation, rationale beginning "Not documented:", review-only (never exported
  unreviewed, never bulk-confirmable). All other "none" codes keep the ordinary rule (a cited passage); the high-risk ones
  (FAILURE_SEVERITY material 0, EQUITY 0, TRUST 0) and the definitions under owner discussion (ACCESSIBILITY_ATTRIBUTES
  0/3, REPORTED_OUTCOMES 7) stay blank unless cited.
- `app/validator.py` (`ABSENCE_FROM_SILENCE`, `absence_code`, guarded by the codebook label), `app/evidence_status.py`,
  `app/coding.py` (prompt rule + per-variable "Absence code" line; prompt `wfd-prompt-2026-11-13`), `app/export.py`
  (reason columns renamed "Missing / absence reason"), `web/app.js` ("Not documented" badge).
- Tests (offline, 2026-11-13, this branch; no network, no paid calls): test_missingness 84/84 (9 new PI-M4 checks;
  a deliberate leak of EQUITY_IMPACT into the allowed list was caught by 3 checks), test_pipeline 44, test_costs 32,
  test_auth 24, test_ui_flow PASS, test_providers 141, test_legacy_migration 18, test_bulk_agreement 67,
  test_resilience 31, test_independent_providers 68, test_cross_version 27, test_export_labels 23, test_ui_labels 38,
  test_evidence_status 59, test_multiselect_validation 24, test_visual 21 — all 16 suites pass. Prompt / cache-key
  fingerprints re-pinned for `wfd-prompt-2026-11-13`.

## 2026-11-12 — Missing values: owner decisions PI-M1…M3 (merged to `main` 2026-11-13 with owner approval, together with the 2026-10-06 D-039 audit below)
- PI-M1: for the 7 variables whose codebook entry defines `-9`, a model may suggest `-9` = Unknown ("not mentioned in the
  passages read") marked INSUFFICIENT without a citation; it is kept as a review-only suggestion (never exported
  unreviewed, never bulk-confirmable). `-9` = Not applicable needs a cited passage. `-9` stays forbidden elsewhere.
- PI-M2: every model `-9` must begin its rationale with "Unknown:" or "Not applicable:" (new reason code
  `missing_reason_not_stated`); shown as a badge in the Review table / detail panel and in new Excel columns
  ("-9 reason (model)" on Results, "-9 reason" on Provider_Suggestions; Case_Row unchanged). Older rows: "not stated".
- PI-M3: historical `-9` / placeholders kept as recorded (wording of the Schema-page and rule-check flags updated).
- Prompt version `wfd-prompt-2026-11-12` (new analyses do not reuse earlier cached replies — paid when run; K-56).
  OpenAI schema unchanged (`wfd-batch-v2` already allowed `-9` only where defined). No database schema change.
- Files: `app/validator.py`, `app/evidence_status.py`, `app/coding.py`, `app/export.py`, `app/schema_loader.py`,
  `app/missingness.py`, `web/app.js`, `tests/test_missingness.py`, `docs/missingness/PI_DECISIONS_missingness.md`.
- Branch updated with `main` (863c085) first; docs conflicts resolved by keeping both sides.
- Tests (offline, 2026-11-12, this branch; no network, no paid calls): test_missingness 75/75 (17 new checks),
  test_pipeline 44, test_costs 32, test_auth 24, test_ui_flow PASS, test_providers 141, test_legacy_migration 18,
  test_bulk_agreement 67, test_resilience 31, test_independent_providers 68, test_cross_version 27,
  test_export_labels 23, test_ui_labels 38, test_evidence_status 59, test_multiselect_validation 24, test_visual 21 —
  all 16 suites pass. Updated to the new rule: simulated model replies that give `-9` now start the rationale with
  "Unknown:" (test_pipeline, test_providers; old-style replies are now rejected and therefore not cached), and the
  pinned prompt / cache-key fingerprints were re-pinned (test_ui_labels, test_export_labels, test_providers) because
  the prompt changed deliberately. OpenAI SDK v3.41.0 was loaded from its GitHub source (package registry unreachable).

## 2026-10-29 — Visual polish and "research instrument" theme (merged to `main` 2026-10-29 with owner approval)
- Presentation only (owner request 2026-10-29: items 1–22 visual polish + items 1–10 tech-style elements). Button,
  tab, chip and status-tag text never wraps; buttons react to hover / press / keyboard focus; disabled buttons don't.
  Signal-wave brand mark, faint dot-grid background, cyan accent line on panels, status "LEDs", glowing pipeline step
  (pulses while running; off under reduced motion), terminal-style run log, selected review row marked in cyan,
  opt-in dark theme (header ◐ button, stored in this browser only), language switch shows the active language.
  Layout: variable names break only after "_", Schema "Edit rule" column fixed, provider cards keep model ids whole and
  mark the chosen card with ✓, cost/coverage label column sized to content, review detail actions grouped, progress
  "weak evidence" list collapsible with a count, empty Progress sentence, Settings fields grouped (Web research /
  Coding / Limits / OpenAI request settings — same keys, values and options), Sources "Add" buttons aligned,
  phone: header/nav and tabs scroll sideways, review table scrolls with the variable column fixed.
  Status tags show readable names (`needs_input` → "Needs your input"); the raw id stays as a tooltip.
- Unchanged: features, API routes and payloads, settings keys/values, database, cache, costs, exports, prompts,
  coding rules, wording of buttons and labels (except the readable status names and the empty-progress sentence).
- Files: `web/styles.css` (rewritten with colour tokens), `web/index.html`, new `web/theme.js`, `web/app.js`
  (markup/classes only). List: `docs/visual_polish.md`.
- Tests (offline, 2026-10-29, this branch): test_visual 21/21 (new; fails on `main` as expected), test_ui_labels 38/38
  (payloads, settings keys/values, cost numbers, cache-key / schema / prompt fingerprints unchanged), test_pipeline 44,
  test_costs 32, test_auth 24, test_ui_flow PASS, test_legacy_migration 18, test_bulk_agreement 67, test_resilience 31,
  test_independent_providers 68, test_cross_version 27, test_export_labels 23, test_evidence_status 59,
  test_multiselect_validation 24 — all pass. test_providers 141/141 (run before merging with the official OpenAI SDK
  v3.41.0 loaded from its GitHub source because the package registry was unreachable; `main` gives the same 141/141). First test_ui_labels run found group titles turned uppercase by CSS (changes the
  text read by screen readers/copy) — fixed by keeping the original case.
 where the model is meant (merged to `main` 2026-10-07 with owner approval)
- Owner rule: name the model family that codes (Claude / GPT); keep "OpenAI" for the company, account, API and bill.
  "GPT only — OpenAI API", "Claude + GPT — independent comparison", "GPT suggestion", Stop/Resume GPT, agreement
  labels and reasons, version tables, Bulk_Confirmations headers, run-log mode names. Display only: ids, stored values,
  payloads, cache, costs and database unchanged (payloads and cost amounts compared before/after in the browser).
  List: `docs/ui_terminology_labels.md` (last section).
- Tests: `test_ui_labels` 38 (1 new check); wording expectations updated in `test_ui_labels`, `test_export_labels`,
  `test_independent_providers`, `test_providers`. All 14 suites pass offline.

## 2026-10-06 — Missing-value audit and codebook-stated missingness rules (merged to `main` 2026-11-13 with owner approval)
- D-039. Audit of all 82 workbook columns: `docs/missingness/missingness_audit.csv` / `.json` (generator
  `tools/missingness_audit.py`) and the proposed PI decision document `docs/missingness/PI_DECISIONS_missingness.md`
  (PI-M1 … PI-M11).
- `app/validator.py`: `-9` rejected wherever the codebook does not define it, for every variable type (previously
  accepted as a number in numeric fields and as text in text/open-list fields); `-9.0` = `-9`; dash placeholders blank.
- `app/schema_loader.py`: keeps the codebook's wording for `-9` ("unknown or inapplicable"); flags workbook `-9` and
  placeholders in non-categorical columns. `app/missingness.py`: codebook consistency flags on human-final values.
  `app/coding.py`: INCIDENT_DURATION blank for reversed dates. `app/export.py` / `web/app.js`: "Rule checks" column,
  explanation note, review-panel callout, `-9` wording in the definition panel.
- Tests: new `tests/test_missingness.py` (58).

## 2026-10-06 — Readable names in exports and run logs (merged to `main` 2026-10-06 with owner approval)
- Display only: internal provider ids, roles, mode names, database values, API routes, request payloads and cache keys
  are unchanged; new runs still store `anthropic` / `openai` with role `independent`; historical `primary` / `reviewer`
  are shown as recorded. New `app/display.py`; applied in `app/export.py` (Excel/TSV), run-log lines and messages in
  `app/research.py`, `app/coding.py`, `app/server.py`. JSON export unchanged. Full list: `docs/export_log_labels.md`.
- Tests: new `tests/test_export_labels.py` (23). Display-name assertions updated in `test_providers` (2),
  `test_bulk_agreement` (1), `test_evidence_status` (1). All 14 suites pass offline.

## 2026-10-06 — "GPT coding — OpenAI API" label (merged to `main` 2026-10-06 with owner approval)
- Owner choice: the coding lines name the model family on both sides — "Claude coding — Anthropic API" and
  "GPT coding — OpenAI API" (Services, cost estimates, Re-analyze, Stop dialog title, "Spent" line, server reason text).
  Mode names ("OpenAI only — OpenAI API"), "OpenAI suggestion" and the budget labels from the owner's label table
  ("OpenAI coding budget per case") are unchanged. Label only: payloads and cost numbers verified identical.
- Tests: `test_ui_labels` 37 (1 new check, 3 expectations updated).

## 2026-10-06 — Interface terminology standardized (merged to `main` 2026-10-06 with owner approval)
- **This change modifies interface labels and explanatory copy only. It does not change provider behavior, model
  requests, evidence handling, caching, pricing, database structure, or coding results.**
- Three levels are named consistently: provider (Anthropic / OpenAI), API (Anthropic API / OpenAI API) and model
  (the identifier the backend already supplies: the `model_name` setting for Claude, `OPENAI_MODEL` for OpenAI).
  "Claude (Anthropic)" vs "OpenAI" pairings removed; no "ChatGPT API"; no primary/secondary wording.
- `web/app.js`, `web/i18n.js`: Services grouped (External services / AI coding providers / Internal processing, with
  API, OCR, LSA and BM25 expanded); readable Settings labels (keys only as tooltips; option values unchanged);
  provider cards with model identifiers; cost estimate names (Shared web research, Expected cost, Maximum estimated
  cost, Cached requests, New paid requests, Not selected — $0.00); Re-analyze dialogs, Progress, Stop/Resume and
  Review use the same names. `app/server.py`, `app/coding.py`, `app/research.py`: display names in user-facing
  reasons, run logs and job messages only (`PROVIDER_LABELS`, used in stored prompts and exports, is unchanged).
- Tests: new `tests/test_ui_labels.py` (36) — labels in every affected view, plus unchanged request payloads, settings
  keys/values, cost numbers, cache keys, database schema, prompt, stored results and Human final values (fingerprints
  pinned from `main` 302a2f2). `tests/test_independent_providers.py`: three wording assertions updated to the new
  labels ("Not selected", "Shared web research", "Combined — maximum estimated cost"). Full label table:
  `docs/ui_terminology_labels.md`.

## 2026-10-06 — Provider-neutral evidence status (merged to `main` 2026-10-06 with owner approval)
- D-038. New `app/evidence_status.py` (five statuses, resolution rules, legacy read-time derivation). Shared prompt
  rules and reply format ask both providers for `evidence_status`, `rule_unclear`, `alternatives`, `missing_evidence`
  (`PROMPT_VERSION` `wfd-prompt-2026-10-06`); OpenAI strict schema `wfd-batch-v2`; `normalize_structured` still reads v1.
- Migration `2026-10-06-evidence-status` (additive, repeatable): four nullable columns on `suggestions`. Old rows untouched.
- `app/coding.py`: stores evidence status, validation status, validated alternatives, missing evidence; replies without
  an evidence status are not cached; the combined view keeps each provider's status; INFERRED/AMBIGUOUS/... never feed
  derived fields. Typical output estimate 260 → 320 tokens per variable.
- `app/agreement.py`: bulk-eligible only when both providers are SUPPORTED (legacy "not recorded" results keep earlier
  eligibility, disclosed). `app/export.py`: Results "Evidence status" / "Validation status"; Provider_Suggestions adds
  evidence status, validation status, alternative values, missing evidence; INFERRED never exported unreviewed;
  Case_Row unchanged. `web/app.js`: evidence-status badge in cells; detail panel shows the two statuses separately,
  alternatives and missing evidence (bilingual).
- Tests: new `tests/test_evidence_status.py` (59). Existing test stand-ins now answer with `evidence_status`; the pinned
  Claude system-prompt hash was updated deliberately (`test_providers`). All 12 suites pass offline.

## 2026-10-06 — Multi-select validation per selection (merged to `main` 2026-10-06 with owner approval)
- D-037. `app/validator.py`: per-selection validation, no redundant top-level evidence for multi-select, JSON-list
  values accepted, `partially_valid` outcome, machine-readable `reason_codes`/`selections`/`rejected_citations`,
  structural problems = `malformed_output`.
- `app/coding.py`: stores status `partially_valid` (not cached); comparison routes partial results to human review;
  neutral combined view keeps the partial status. `app/agreement.py`: partial results never bulk-eligible.
  `app/export.py`: "Partially valid" cell; not exported unreviewed. `web/app.js`: cell tag and rejected-selection note.
- Intended behaviour change: `test_pipeline` multi-select case (one option without its own evidence) is now
  `partially_valid` with the supported code kept, instead of `validation_failed`.
- Tests: new `tests/test_multiselect_validation.py` (24); all 11 suites pass offline.
## 2026-10-05 — Services list without a single "Language model"; interface files never served stale (merged to `main` 2026-10-06 with owner approval)
- The home page's Services list no longer shows one "Language model" line (a leftover of the legacy single-provider
  default that suggested Claude was the model); Claude and OpenAI are listed side by side as before (D-036). The line
  only appears when no model is configured.
- K-16: `Cache-Control: no-cache, must-revalidate` on interface files.
- Tests: `test_independent_providers` 68 (2 new checks); auth, providers, UI flow pass.

## 2026-10-05 — Equal independent providers, provider choice on the first form, matched vs cross-version comparison (merged to `main` 2026-10-05 with owner approval after a backup; live verification pending)
- D-036 (D-035 retained). Migration `2026-10-05-independent-providers` (additive): `evidence_snapshots` (with passage
  hashes), `analysis_specs`; new columns on runs, suggestions, model_calls, bulk_confirmations. Nothing old is rewritten.
- Neutral providers: new runs `independent`; cross-model review refused for new runs (history labelled
  `cross_model_review`); no Claude-preferred default; neutral wording; export "Interpretation" columns.
- Two comparison classes: matched version (ticked by default) and cross-version (eligible under D-035, not ticked,
  warning + acknowledgement required; codebook-version differences never bulk-confirmed); version-difference panel;
  full audit of class, differences, warning, acknowledgement, versions, selection.
- K-40 fixed: cache keyed by model-visible input, not role; earlier entries still found (read-only); not weakened by D-035.
- First form: Coding provider choice, estimate per mode, confirmation, free availability check, one-request minimum,
  optional pause after research. Re-analyze uses the same mode list.
- Tests: new `test_independent_providers.py` (66) and `test_cross_version.py` (27), both with browser checks and a
  network guard; `test_providers` 141, `test_bulk_agreement` 67. All 10 suites pass offline.

## 2026-10-02 — Session handoff (documentation only)
Completed and tested (offline suites; live where stated):
- D-033 incident fix: deployed `f664344`; on Render thread pools = 1 and no failed health checks after deploy (owner).
- D-035 separate-run bulk confirmation: offline 64/64 bulk tests + all suites pass; merged `2fbd11b`.
Completed but not fully tested:
- `2fbd11b` live: deploy pushed, owner did not yet confirm "Deploy live" or try the dialog; Excel sync test (accept/edit/bulk/export, edit kept after re-analysis) not yet done live.
- Full OpenAI-only run completed live ($0.465); per-batch reasoning tokens / cut-offs not yet inspected; Render Events during the run not seen.
Unresolved: K-40 (cache does not cross single/dual modes), K-41, K-06/K-26 cost reconciliation, K-04 coding accuracy.
Deferred/planned: K-40 fix; lower OpenAI reasoning reserve from measured data (K-27); "Re-analyze selected" (K-42); Anthropic key rotation before 2026-10-31 (K-22).

## 2026-10-02 — Bulk confirmation for agreement from separate runs (merged to `main` 2026-10-02 with owner approval; live check pending)
- `app/agreement.py`: new status `eligible_separate_runs` (D-035); core checks kept, prompt/evidence differences become
  warnings; confirmations use method `bulk_separate_run_agreement` with warnings in the reason and audit row.
- Dialog: separate-run items unticked by default with a warning; Confirm stays disabled until something is ticked.
- Export: Results "Confirmation method" and Explanation name separate-run confirmations.
- Tests: `tests/test_bulk_agreement.py` 64 checks (was 50) incl. browser; also checked by hand on a copy of the
  `c57214a` legacy fixture that old Claude results (no prompt version) plus a later OpenAI run become eligible with a
  warning. Not tested on the production data.

## 2026-10-02 — Default case budget $3 → $5 (branch `feature/budget-default-5`, on `main` (checked 2026-12-10))
- `app/config.py`: `budget_usd` default 5.00 (D-034, owner approved). OpenAI sub-budget ($3) and attempt caps unchanged.
- `app/coding.py`: the fallback in `limit_needs` now reads the default instead of a hard-coded 3.0.
- `tests/test_costs.py`: checks the new default; the per-case budget test now pre-spends "default − $0.05" instead of
  a fixed $2.95, so it keeps testing the pause/approval path at any default.
- Tests (offline, 2026-10-02): test_costs 32/32, test_pipeline 44/44, test_auth 24/24, test_legacy_migration 18/18,
  test_bulk_agreement 50/50, test_resilience 31/31, test_ui_flow PASS. **Not run:** test_providers (the OpenAI SDK's
  dependencies `httpx2` and `jiter` could not be installed in this environment; PyPI unreachable).
- Not changed: existing cases keep their stored budget; team defaults saved on the Settings page override the shipped
  default (see D-034).

## 2026-10-02 — Stay responsive under load; pause interrupted jobs (merged `f664344`, deployed 10:50 am with owner approval; thread limit verified on Render)
- Numerical libraries limited to 1 thread (`app/__init__.py`, Dockerfile); `WFD_NATIVE_THREADS` overrides (D-033).
- Evidence index built once per case/evidence set and shared by gap check, estimates, coding and evidence search;
  rebuilt automatically when sources are added, excluded or restored (`retrieval.get_index`).
- Background worker runs at lower CPU priority than web requests.
- After a restart, a running job is paused ("Interrupted by a server restart") with Resume / Cancel on the Progress
  page; it is no longer restarted automatically.
- Model requests are recorded as `sending` (worst-case cost) before they are sent; at startup unfinished ones become
  `interrupted_possibly_billed` and are counted at worst case.
- Tests: new `tests/test_resilience.py` (31 checks); all 8 suites pass offline. Not tested: on Render (the 0.5-CPU
  quota cannot be reproduced locally; the load test pins to one core and did not reproduce the original failure on the
  old code either, so it shows no regression, not proof of the fix); the interrupted-job notice in a browser.

Status at handoff (2026-10-02):
- Completed and tested offline: thread limit, shared index, worker priority, paused recovery, pre-send ledger.
- Completed, not fully tested: behavior on Render; interrupted-job notice in a browser.
- Root cause confirmed on Render 2026-10-02 (32 threads per pool under a 0.5-CPU quota; 1,682 throttled periods).
- Render event reason: "HTTP health check failed (timed out after 5 seconds)", not out of memory.
- Unresolved: memory peak not checked; K-39.
- Deferred: larger instance / separate worker (paid; only if the problem recurs).

## 2026-10-01 — Production: bulk agreement merged (`66f53f8`), OpenAI key added, first live dual test
- Owner approved; `66f53f8` auto-deployed. Owner added `OPENAI_API_KEY` in Render.
- Single-variable dual re-analysis (SYSTEM_LEVEL, Marshall Fire) completed; both providers' results shown; app-recorded
  cost about $0.02. During it Render health checks failed and the service restarted (502); the old code re-queued the
  job, which then finished. Fix on branch `fix/health-under-load` (above).

## 2026-10-01 — Bulk confirmation of independent model agreement (branch `feature/bulk-agreement`, on `main` (checked 2026-12-10))
- New `app/agreement.py`: eligibility rules (D-032) and `bulk_confirm()`; endpoints `GET /api/cases/{id}/bulk_agreements`
  (read-only) and `POST /api/cases/{id}/bulk_confirm` (requires `confirmed: true`; re-checks eligibility in one
  transaction; never touches a variable that has any review).
- Review tab: "Confirm N model agreements…" button and a dialog listing each eligible variable (checkbox, agreed value
  and label, Claude/OpenAI model and result ids, evidence-difference flag), excluded count with reasons, and the warning
  that agreement does not prove correctness. Comparison column shows the agreement status.
- Two blank answers are now "Both insufficient", no longer "Model agreement" (also changes that label for existing
  dual runs; exports unchanged because both values were blank).
- Runs record `prompt_version`; reviews/history record `method`; new audit table `bulk_confirmations`
  (additive migration). Export: Results gains "Agreement status" and "Confirmation method"; new `Bulk_Confirmations`
  sheet; Case_Row carries confirmed values only.
- Tests: new `tests/test_bulk_agreement.py` (50 checks incl. browser); `tests/test_providers.py` updated for
  "Both insufficient".

## 2026-10-01 — Per-provider Stop/Resume, provider review table, legacy-data migration test (branch `feature/openai-provider`, NOT deployed)
- Progress page: separate **Stop Claude / Stop OpenAI / Resume Claude / Resume OpenAI** buttons (D-030). Stop is checked
  before every batch: batches not yet sent are recorded as "stopped" (never sent, never billed); a request already sent
  finishes and is kept and billed; completed and cached results are kept; the other provider keeps going. The stop
  dialog warns that a sent request may still finish and be billed. Resume withdraws a stop that has not taken effect,
  or queues a follow-up job that codes only the stopped variables in the same comparison group.
- Review table columns are now `# | Variable | Claude suggestion | OpenAI suggestion | Human final | Comparison |
  Review status` (D-031). Each provider column shows that provider's latest result across runs, so one provider can
  never hide or replace the other; a stopped run never hides an earlier completed result. Distinct states: Not run,
  No supported value, Stopped, Failed, Invalid output, Limit reached, Disputed. Fields no model codes (IDs, derived,
  admin, analyst notes) span both columns as "not model-coded".
- Review detail panel: "Re-analyze this variable" (same dialog: mode choice + worst-case estimate) for the smallest
  possible live test.
- Case limits can be set to explicit values from the re-analysis dialog (raise or lower, never remove); every change,
  including approvals, is recorded in the new `limit_changes` table.
- Migration adds `provider_controls` and `limit_changes` (additive, repeatable).
- `docs/live-coding-result` merged into this branch, so one later merge to `main` carries everything.
- Tests: `tests/test_providers.py` 138 checks (stop/resume, cells, browser columns and buttons);
  new `tests/test_legacy_migration.py` (18 checks) on a database produced by the deployed code `c57214a`
  (`tests/fixtures/legacy_c57214a_marshall.sqlite3`, built by `tools/make_legacy_fixture.py`).

## 2026-10-01 — OpenAI as a second model provider (branch `feature/openai-provider`, on `main` (checked 2026-12-10))
- New `app/llm/openai_responses.py`: official `openai` SDK (≥3.23), Responses API, Structured Outputs with a strict
  JSON Schema per batch (`app/llm/structured.py`): codebook codes as enums, `-9` only where defined, passage ids limited
  to the batch, every variable required. SDK auto-retry off; only "never sent" errors and plain 429 are retried;
  timeouts/5xx never retried (possibly billed, counted at worst case); bad key, no permission, unknown model and
  exhausted quota are configuration errors (no retry, run stops). Free model-availability check before estimating.
  API key read only from `OPENAI_API_KEY` and redacted from all error text.
- Provider-neutral coding (`app/coding.py`): one shared evidence preparation and identical prompts for every provider;
  one normalizer → the same server validator; results stored per provider/role/run group. Modes: `single` (default,
  unchanged), `anthropic_only`, `openai_only`, `dual_independent`, `anthropic_primary_openai_review`,
  `openai_primary_anthropic_review`. Search is never repeated per provider. Comparison statuses: model agreement,
  value/evidence disagreement, one provider blank, invalid provider output, needs human review, human approved.
- Limits checked on the server before every request: combined case budget, OpenAI case budget, OpenAI attempts and
  total model attempts per case (new append-only `model_calls` ledger counts every request, incl. retries).
  Approval raises each limit to an explicit value.
- Cache key v2 (provider, model, prompt version, codebook version, variables, evidence hash, response schema,
  generation settings, role). Existing Claude cache entries remain reusable read-only. Replies with invalid,
  incomplete, refused, non-JSON or schema-noncompliant content are never cached — **this now also applies to Claude:
  a reply with any invalid item is no longer cached** (D-025).
- Claude: 401/403/404 responses are now configuration errors (run stops at the first one instead of the second).
  Claude's prompt text is byte-identical to before.
- Additive, repeatable DB migration (`app/migrations.py`) with `rollback`/`restore` commands.
- UI: provider status; mode choice with per-provider and combined worst-case cost, spend by provider and attempt counts
  in the re-analysis dialog; side-by-side provider suggestions with their own evidence and "accept this" buttons;
  comparison badges; human-approved value shown separately; OpenAI settings only when its key is configured.
- Export: new `Provider_Suggestions` sheet; extra columns in Results/Evidence/Runs_Usage; `Case_Row` unchanged;
  provider disagreements are never exported as values without a human decision.
- `render.yaml`: `OPENAI_API_KEY` (`sync: false`, no value). `config/pricing.json`: `gpt-6.1-sol` $2 / $10 per 1M
  (cached $0.10; >272K input tokens 2×/1.5×), verified 2026-10-01.
- Tests: new `tests/test_providers.py` (115 checks, real SDK through a mocked transport, browser checks);
  `tests/test_pipeline.py` cache check updated for D-025. No live OpenAI call has been made.

## 2026-10-01 — First complete live coding run (docs only)
- Marshall Fire re-analysis on `c57214a`: 16 calls, 0 failed, 7 reused from cache; output use up to ~960 tokens
  per variable. Case total $1.49 (including ~$0.68 for the earlier partly cut-off run).

## 2026-10-01 — `c57214a` Output limit fix (deployed)
- First partly successful live coding run (Marshall Fire): 7 of 16 batches coded; 9 replies cut off at the old
  output limit (600 + 450 tokens per variable) and discarded.
- Output allowance raised to 1,500 + 1,200 tokens per variable (ceiling 16,000); at most 12 variables per call so
  the ceiling never clips a batch. Pre-run estimate uses the same numbers.
- Run log now shows output tokens used per batch, to calibrate the limit.
- `tests/test_costs.py`: +4 checks (29 total).

## 2026-10-01 — documentation (branch `docs/project-memory`, not yet on `main`)
- Added `CLAUDE.md`, `PROJECT_SPEC.md`, `ARCHITECTURE.md`, `DECISIONS.md`, `TEST_PLAN.md`, `CHANGELOG.md`, `KNOWN_ISSUES.md`.
- Corrected stale statements in `README.md` (temperature, test counts, verification status) and `DEPLOY.md`
  (repository name, auto-deploy behavior, pre-filled Tavily price, recovery steps, current deployment).
- Recorded owner decision D-020: keep auto-deploy, approval before every push to `main` (closes former K-01).
- No application behavior changed.

## 2026-10-01 — `33a0c5e` In-page confirmations (deployed)
- Re-analyze, Re-run and source exclusion now use in-page dialogs instead of `window.confirm()`/`prompt()`,
  which the owner's browser blocked silently.
- Buttons show "Estimating cost…" while busy; failures appear as on-screen messages.
- `/api/cases/{id}/estimate` returns an HTTP error instead of a 200 with an error body.

## 2026-10-01 — `de5aece` Claude request fix (deployed)
- Stopped sending `temperature` to Anthropic (`claude-sonnet-5-5` rejects it; the first live run's 16 calls all
  failed with HTTP 400, no charge).
- If two consecutive batches fail with the same 4xx error, remaining batches are not sent and are marked with the reason.
- `tests/test_costs.py`: +3 checks (25 total).

## 2026-10-01 — `a83ab50` Cost safety (deployed; first deploy on Render)
- Budget is per case, summed across all runs (model + search); approval raises the case budget to spent +
  worst-case estimate instead of removing the cap; budget changes logged with reviewer name.
- Worst-case budget check before every model call; possibly-billed failures counted at worst case.
- Retry only 429/529/connection errors; timeouts and 5xx not retried; read timeout raised to 600 s.
- Tavily priced at $0.016/request in `config/pricing.json`; budget checked before every query; warning when a
  search provider has no price.
- Unknown model price pauses the run.
- Truncated or unreadable model replies no longer cached.
- `render.yaml`: plan `0.5c-512mb`; removed `BRAVE_API_KEY` prompt.
- Login lockout uses Cloudflare client-address headers and a site-wide failure limit.
- `DEPLOY.md`: removed example password, corrected disk-billing note, added spending-limits section.
- New `tests/test_costs.py` (22 checks); `tests/test_auth.py` updated (24 checks).

## 2026-09-30 / 2026-10-01 — `a1c98ab` First version
- Research pipeline: identity check, 10 source-type query templates, paging, fetching (HTML/PDF/DOCX, OCR
  status), dedupe and syndication detection, relevance check, link following, gap-driven follow-up rounds,
  limits and coverage report, persistent background jobs with resume.
- Codebook/workbook schema loader with versioning, field mapping and 33 rule-issue flags for v1.3 + v1.7.
- Hybrid evidence retrieval (BM25 + LSA/embeddings); batched model coding with prompt rules; server-side validator.
- Review workbench with evidence panel, citation navigation, accept/edit/clear/defer/undo, history, Δ marks.
- Exports: TSV, XLSX review workbook, workbook-aligned case row, JSON.
- Bilingual interface; login (shared password + reviewer name); security headers; Dockerfile and Render Blueprint.
- Tests: `test_pipeline.py` (44), `test_auth.py` (21), `test_ui_flow.py`.
- Also published a static interface preview (claude.ai artifact) built by `tools/build_preview.py`; it cannot search, call models or export.
