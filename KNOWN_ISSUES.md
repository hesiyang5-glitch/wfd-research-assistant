# KNOWN_ISSUES.md — open defects, limitations, risks, planned work

Last reviewed: 2026-10-01 (commit `33a0c5e`). Severity: **High** (blocks correct/safe use), **Medium**,
**Low**. Move items to `CHANGELOG.md` when fixed.

## Pending owner decisions

| ID | Issue | Severity |
|---|---|---|
| K-54 | **Awaiting owner approval (owner asked 2026-10-29 that every update lists these).** (1) `docs/handoff-2026-10-07` — docs-only handoff branch, not merged; must be updated to current `main` first. (2) Still to decide: ACCESSIBILITY_ATTRIBUTES 0 vs 3, REPORTED_OUTCOMES 7, PI-M5…M11 (`audit/missingness` with PI-M1…M3 and `audit/missingness-m4` with PI-M4 option c were merged 2026-11-13). (3) Old docs branches `docs/budget-deploy-record` and `docs/live-coding-result` (2026-10-02) — not merged; owner to decide whether to fold in and close them. (`ui/visual-polish` was approved and merged 2026-10-29.) (4) Evidence passages per variable 8 → 20 (setting, not code): owner decided 2026-11-24 to raise it for recall (about 1.9× model cost per case in the offline estimate), then on 2026-11-25 put it **on hold** — stays 8 for now; changing it later creates a new analysis version. | — |
| K-02 | **Per-case cap on search requests missing.** Model-attempt caps per case are implemented on `feature/openai-provider` (D-027, not deployed); search query count (40) is still per run. | Medium |

## Live verification gaps
- **K-84 · Missing values beyond the codebook (D-082).** Researchers wrote -9 102 times in variables whose codebook
  entry defines no -9 (message characteristics, POLICY_CHANGE_LEVEL, ALERT_INITIATION_AUTHORITY, ALERT_APPROVAL_PROCESS);
  the tool keeps these blank until the PIs decide. DATE_APPROX / EVENT_DATE from the researcher-entered date waits for
  the same decision. The four new absence codes may be over-used by the models: watch the first cases (review-only).
- **K-83 · Claude web search / fetch not yet checked live (D-080).** Tested offline with fake replies only. Unknown
  until the first live run: how many tokens a search returns (cost per query), whether Haiku 5.5 accepts both tools as
  sent, how often Claude's fetch reads pages our server cannot (local TV, Sage, Yahoo), and whether refined queries
  drift. Search results carry no snippet (Anthropic encrypts it), so the identity check and ranking use title, URL and
  page age only. Check the first case's search log and usage rows.

D-072 (merged 2026-12-01): no passage-relevance threshold yet; label real Retrieval_Diagnostics samples (a well-covered case and a sparse one) before choosing one.

D-068 (merged 2026-11-30): the effect on incident-specific source coverage is unmeasured. After a separately approved rerun, compare the Denver case’s Search_Log and Sources against the original export, check which newly fetched pages actually concern the incident, and record the run version.

| ID | Issue | Severity |
|---|---|---|
| K-03 | **Output headroom is modest.** Live re-analysis (2026-10-01, `c57214a`) coded all 16 batches, 0 failed. Heaviest batch used 4,811 of 7,500 output tokens for 5 variables (~960/variable vs 1,200 allowed). Watch the logged token counts; raise `OUT_TOKENS_PER_VAR` if a cut-off recurs. | Low |
| K-04 | Coding quality vs hand-coded benchmarks unmeasured (TEST_PLAN §4). | High |
| K-05 | Live export, live causal-uncertainty handling, live review/reanalysis not yet exercised. | Medium |
| K-06 | Recorded case spend vs Anthropic Console usage not yet reconciled. | Medium |

## OpenAI provider (merged and deployed 2026-10-01: `cd4e6b8`, then `66f53f8`)

| ID | Issue | Severity |
|---|---|---|
| K-26 | OpenAI live use so far (2026-10-02): two single-variable dual runs and one full OpenAI-only run of the Marshall Fire case (16 requests, $0.465), all completed; strict schema accepted live. Not yet verified: per-batch reasoning tokens, whether any batch was cut off, OpenAI dashboard vs app ledger line by line. | Medium |
| K-27 | OpenAI output allowance and reasoning effort are first guesses (D-028). Live data point: full run cost about 1/9 of the worst case, so the 16,000-token reasoning reserve is mostly unused; read `reasoning_tokens` per batch from `model_calls` before lowering it (lowering risks cut-off, paid-but-unusable replies). | Medium |
| K-28 | Worst-case reserves are large: a full OpenAI run is about $2.5 worst case and dual ≈ $3.5, so at the old default $3 budget most OpenAI/dual runs paused for approval first. Default raised to $5 on branch `feature/budget-default-5` (D-034, not merged); a full OpenAI run can still hit the $3 OpenAI sub-budget. Typical actual cost is unmeasured. | Medium |
| K-29 | The reviewer-mode estimate approximates the extra input (primary suggestions) at ~250 tokens per variable. | Low |
| K-30 | Existing cases keep the settings saved when they were created; new limits apply from code defaults (not from edited global defaults) until changed for that case. | Low |
| K-69 | D-047 (merged to `main` 2026-11-25) is tested offline only (scripted stand-ins): whether Claude and GPT give sensible per-code statuses on real cases, and how often the 'weakest code' rule is broken, is not yet observed. Merging creates a new analysis version: existing cases keep their results (cross-version), and per-code statuses appear only after a paid re-analysis. | Medium |
| K-70 | D-048 (merged 2026-11-28): Claude structured output with ONE fixed reply schema. **Live check 2026-11-28 (owner, Render Shell): PASS** — 1 request, 12 variables, HTTP 200 in 10.2 s, stop end_turn, 4,152 in / 1,533 out tokens, $0.0236, valid JSON with all 12 variables. `tests/test_providers.py` run 2026-11-28 in the Render Shell on the branch: 140 passed; the 1 failure is check 26 (browser part), which reports FAIL when Playwright is not installed (Render image) — not run there; the interface itself is covered by `test_ui_flow` / `test_visual` / `test_claude_structured`, which pass. | Low |
| K-71 | D-049 (merged 2026-11-28). **Verified live 2026-11-29** on a new Marshall Fire case (15, runs 35/36): the Boulder County AAR (S688, 160 passages) was read with tables row by row (`BCSO | Steve Silbermann | June 2022 | TBD`); quote-not-found failures went from 7 to 0, invalid outputs from 9 to 2 (both correct rejections: ACCESSIBILITY_ATTRIBUTES 0 without citation — addressed by D-050 — and HARM_LOSS_INDICATORS `>1000`, PI-M11). New case had a fresh search, so the source set differed. The single-value partially-valid rule was not triggered in that run. Still open: sources stored before D-049 are not re-read; tables without ruling lines are not detected. | Low |
| K-72 | Codebook-only probe (`tools/codebook_probe.py`, merged 2026-11-29). Owner run 2026-11-29 ($0.063, cases 15/6/10/5): Claude and GPT agreed 4/4 — 0 for Texas, Hawaii, Camp Fire; 1 for Marshall; never 3. Led to D-050. Model agreement is not verification; the PI questions on 'outcome' and code 3 stay open. | Low |
| K-73 | D-052 (merged 2026-11-29). Headline quotes and words split inside PDF table cells are addressed by D-053 (merged 2026-11-29; offline tests only, not yet seen in a live run). Source typing decides headline eligibility: a news article mistyped (e.g. the CBS report typed `aar`) will not count until its type is corrected on the Sources page. | Low |
| K-74 | D-055 (merged 2026-11-29): the follow-up for omitted variables is tested offline only (stand-in model); `tests/test_providers.py` (stop/resume per provider) not run on this change here. Why Claude sometimes ends a reply early after long thinking is not known; the follow-up handles the effect, not the cause. | Low |
| K-75 | D-057 (merged 2026-11-30): batch entry tested offline only (no real search or model run of a batch). The worker runs one job at a time (owner confirmed 2026-11-30; parallel runs deferred until a first small batch is measured), so 50 cases take many hours; a case that pauses for approval waits while later cases continue. Row-check messages in the preview are in English only. Case name / place / date cannot be edited after creation (a misread row has to be entered again). Deleting a batch is not provided (cases can be handled one by one as before). | Low |
| K-76 | D-062 model-rows export uses the workbook columns the app currently loads (v1.7). The owner works in MASTER_WFD_Pilot_Workbook_v1.9 (Google Sheets, not readable from the session); **Checked 2026-12-01 against the owner's v1.9 .xlsx:** WFD_Cases has the same 82 columns in the same order; the only header difference is column Y (25), blank in v1.9 (was TRIGGER_OR_HAZARD_CONTEXT, data still there) — the app keeps v1.7 as reference. v1.9 adds a 'Comparative Analysis' sheet (one variable per row, 5 benchmark cases, empty Claude/OpenAI Results/Evidence/Status columns) that no export fills yet. 8 multi-code cells in v1.9 were turned into dates by Google Sheets (20250704-TX01, 20170413-FL01) — owner to correct. | Low |
| K-81 | D-078/D-081 (branch): incident check tested offline only with a scripted stand-in; Claude Haiku 5.5's real accuracy is unknown — measure it on the 10 low-coverage cases against the researchers' Drive files and the owner's manual exclusions before relying on it (small paid use). The excerpt is at most 3,500 characters (opening + passages naming the incident); a section about the incident that does not use its name words can be missed. No Settings-page switch yet (setting via API / `WFD_INCIDENT_CHECK=0`). | Medium |
| K-79 | D-075 (merged 2026-12-01): near-duplicate families tested offline only (synthetic case). Copies are detected only above 60% shared text; a reprint with heavy edits stays a separate source. Existing results are not changed until a case is re-analysed. | Low |
| K-78 | D-074 (merged 2026-12-01): tested offline only with scripted Anthropic replies. Whether Anthropic accepts the required-variable schema live is not yet checked (if refused, the follow-up falls back to the fixed schema at no cost, as before D-074). Thinking can still use the output allowance: a cut-off follow-up is discarded and the variables are recorded as model errors. | Low |
| K-77 | D-073 (merged 2026-12-01): parallel providers tested offline only with stand-in models (`tests/test_parallel_providers.py`, 20 checks); `tests/test_providers.py` (needs the OpenAI SDK) not run here. Not yet measured live: time saved, memory with two requests at once, provider rate limits. Two requests in flight hold their worst-case cost, so near the cap one provider's batch can be skipped as `not_coded_budget` that would have fitted one after another (raise the budget and re-analyze). | Low |
| K-68 | **Resolved 2026-11-29 (live).** D-046: the owner's Marshall Fire run (case 15, runs 35/36, 2026-11-29) recorded Claude's thinking tokens in Runs_Usage (e.g. 440, 2,049, 3,611 per batch; 0 on some batches) — the API does report `output_tokens_details.thinking_tokens` for `claude-sonnet-5-5`. | — |
| K-31 | `render.yaml` lists `OPENAI_API_KEY` with `sync: false`; whether Render prompts for it on an existing Blueprint is unverified — add it in the dashboard by hand. | Low |
| K-32 | Resolved 2026-10-01: Render built the image with `openai` 3.23.0 (verified in the Shell after deploying `cd4e6b8`). | — |
| K-33 | Resolved on the branch: `docs/live-coding-result` was merged into `feature/openai-provider` (2026-10-01), so one later merge to `main` carries both. | — |
| K-35 | D-073 (merged 2026-12-01): two independent providers now code at the same time (`WFD_PROVIDER_PARALLEL=0` = one after another). Before D-073: providers in one job ran one after another (order carries no meaning, D-036). Stop takes effect before the next batch; a request already sent cannot be cancelled (up to the 600 s timeout) and may be billed. | Low |
| K-36 | Existing-data migration is proven on a database produced by the deployed code `c57214a` (synthetic Marshall Fire case), not on a copy of the production database (not accessible from the development environment, and must not be used). Back up before merging. | Medium |
| K-37 | Bulk confirmation (same-run, deployed `66f53f8`; separate-run with warning, D-035, pushed `2fbd11b`): the confirm dialog and the Excel result of a bulk confirmation have **not yet been used live**. Undo is per variable (Reset). | Low |
| K-39 | Mostly explained 2026-10-02: "Pending human review" is shown when one provider found no supported value (e.g. MESSAGE_DISSEMINATION_TIME: Claude -9, OpenAI none), a provider marked the variable disputed/rule unclear, or a check failed (e.g. REMEDIAL_ACTION_COMPLETION_STATUS: both 2 but marked disputed). Exact reason for SYSTEM_LEVEL not read from the tooltip yet. Working as designed. | Low |
| K-34 | D-025 changes Claude behavior: batches whose reply had an invalid item are re-sent (and re-paid) on re-analysis. | Low |
| K-40 | Fixed (D-036, merged to `main` 2026-10-05 as `177a1b8`): cache identity is the model-visible input, not the role; a single-provider result is reused when that provider joins a dual run. Verified offline only. | — |
| K-41 | Claude LESSONS_IDENTIFIED (Marshall Fire) shows "invalid output" (validation failed). Most likely a quote not found verbatim, as earlier with SUMMARY / INCLUSION_CRITERIA_INDICATORS; exact validator message not yet read. OpenAI's suggestion for that field is usable for review. | Low |
| K-42 | Re-analyze can run one variable or all; there is no multi-select. Starting a second variable while one is running does not queue it (duplicate-submission guard returns the running job). Possible feature: "Re-analyze selected" (not started). | Low |
| K-43 | Resolved by the cross-version class (D-036): existing results without recorded versions stay comparable as "cross-version (version not recorded)" and can be bulk-confirmed with the warning and acknowledgement. Re-analysis on unchanged evidence is expected to come from cache at ~$0 — not yet verified on production data. | Low |
| K-44 | The free availability check confirms the key and model but cannot detect an account without credit; that only shows on the first paid request (configuration error, not retried). The Anthropic check (`GET /v1/models/{model}`) has never been called live. | Low |
| K-45 | First-form worst case is very conservative (e.g. dual ≈ $9 against a $5 cap); the run then pauses before coding for an explicit raise. One measured full OpenAI run cost ≈1/9 of its worst case (K-27). | Low |
| K-47 | D-038 (merged 2026-10-06): after deployment, every earlier result (incl. pre-October cached Claude replies) is an earlier analysis version with evidence status "not recorded"; re-analysing for evidence statuses sends new paid requests (no reusable cache). Evidence statuses are the model's judgement — the server checks consistency and citations, not the soundness of an inference. Not yet run against a live model. | Medium |
| K-48 | Pre-existing test hygiene (found 2026-10-06, also on `main`): the browser part of `test_independent_providers` starts a server subprocess (with a fake key and no network guard) that makes the free availability check (`GET /v1/models/...`) toward OpenAI. It was blocked by the sandbox; it is unbilled and the key is fake, but the subprocess should get a guard or a stubbed check. | Low |
| K-49 | D-039 (merged 2026-11-13): PI-M1…M3 decided by the owner 2026-11-12 (`-9` = Unknown / Not applicable, reason in the rationale, history kept). PI-M4 option (c) decided and merged 2026-11-13. Still open in `docs/missingness/PI_DECISIONS_missingness.md`: ACCESSIBILITY_ATTRIBUTES 0 vs 3 and REPORTED_OUTCOMES 7 (owner discussing; both stay blank unless cited), and PI-M5 … PI-M11 — END_DATE / INCIDENT_DURATION, nonuse-case message variables, DELIVERY_COVERAGE, POPULATION_AFFECTED_ESTIMATE and HARM_LOSS_INDICATORS scope. | Medium |
| K-56 | D-039 owner decisions (merged 2026-11-13): the prompt version is now `wfd-prompt-2026-11-13`, so every new analysis sends new paid requests (earlier cached replies are not reused). An AI `-9` = Unknown only means the passages the model read did not mention the information — not that no source does; the researcher must check before accepting. The tag is read from the start of the rationale; a model that writes it differently is rejected and shown as invalid output (the researcher can still enter `-9` by hand). Human-entered `-9` values are not required to carry the tag. PI-M4: an AI absence code (e.g. TRAINING_AND_PROCEDURAL_CONTEXT 0) likewise only means the passages read did not discuss it. | Medium |
| K-50 | D-039: the new `-9` wording and the workbook flags come from the schema loader, so they appear only for schemas loaded after the change. The production database keeps its stored schema (prompt still says "-9 = unknown" for TRANSMISSION_LATENCY; codebook: "unknown or inapplicable") until the schema is reloaded on the Schema page — a new schema version, owner's choice. The `-9` validation and consistency flags apply to all schemas. | Low |
| K-51 | HARM_LOSS_INDICATORS is typed numeric, so text such as "3 fatalities" (the codebook's own example) fails validation; the definition allows qualitative evidence. Part of PI-M11. | Medium |
| K-52 | Label-only terminology change (merged 2026-10-06): left unchanged on purpose because changing them would alter stored data, prompts or exports — the stored rationale "No language model configured: …" on manual-coding rows, `PROVIDER_LABELS` ("Claude (Anthropic)") in historical cross-model prompts and in the Excel Provider_Suggestions sheet, internal ids/roles (`anthropic`, `openai`, `primary`, `reviewer`) and the legacy mode names (owner decision 2026-10-06: keep internal ids; exports and run logs show readable names since `ui/export-log-labels`; the JSON export and status codes stay raw). "Expected cost" is the low end of the existing estimate (typical output size), explained in a tooltip. | Low |
| K-46 | D-037 (merged 2026-10-06): results stored as `validation_failed` before the fix are not re-validated automatically; their replies were never cached (D-025), so re-analyzing those variables sends new (paid) requests. Whether a passage substantively supports a code is not machine-checked (human review). | Low |

| K-55 | Visual polish (2026-10-29): the interface asks for the JetBrains Mono font but does not download it (no external font, CSP `default-src 'self'`); computers without it use their built-in monospace font. The dark theme is opt-in and stored only in the browser (`localStorage`); a new browser starts in the light theme. | Low |

## Research quality

| ID | Issue | Severity |
|---|---|---|
| K-86 | D-100 (merged 2026-12-18): re-run as a new batch tested offline (API) and in a local browser up to the provider check; not run live. A re-run creates new cases, so the per-case cap starts again at $0 for each new case (the original's spend stays on the original). | Low |
| K-85 | D-099 (merged 2026-12-18, `385a790`): stop before coding on unchecked sources, label re-checks and check-before-gap-check are tested offline only (scripted models). After the merge, the first run of each existing case re-checks its labels: free from the cache for cases without aliases, about a cent per 40 sources for cases with aliases or a changed "what happened". Excluded sources are not re-checked when the description changes. "Unsure" sources are still used (with a warning) — second check not built. | Medium |
| K-07 | **Many official sites return HTTP 403** to the app's fetcher (NOAA, colorado.gov, AMS journals, ULI in the Marshall Fire run: 27 of 60 attempts failed). Likely bot/User-Agent filtering. Failed attempts also consume the 60-fetch limit. Options: count only successful fetches against the limit, separate failure cap, manual upload workflow; any User-Agent change needs an owner decision (must not bypass access controls). | High |
| K-87 | **D-106 incident-mention filter is a word rule** (event year + place/name word in the same passage). It can drop a useful passage of a long report that never repeats the year (e.g. a lessons list), and the state words count as place words ("west" for West Virginia), so it is loose for some states. Not validated against researchers' labels yet; #38 estimate only (D-106). | Medium |
| K-88 | **D-107 rule 9 is an interpretation of "the failure"** in the codebook (owner choice 2026-12-10), pending PI confirmation; values it produces are INFERRED and review-only. | Medium |
| K-08 | **Gap check may be too lenient.** With 790 passages it reported no weak variables, so no follow-up search ran. The keyword-based strength score likely overrates large corpora. | Medium |
| K-09 | Source type is a URL/title heuristic; uploads without a URL get `unknown`. Primary/secondary counts depend on it. | Medium |
| K-10 | Identity disambiguation is simple (year clustering of result titles). Same-name incidents in the same year/place are not separated. | Medium |
| K-11 | Semantic retrieval uses LSA (not neural embeddings) unless `EMBEDDING_MODEL` is configured. D-051 (merged 2026-11-29): embedding cost recorded in the case budget with a per-case cap, vectors cached by text, no retry, no silent LSA fallback — tested offline only (local stand-in server); owner approved switching it on 2026-11-29 (`EMBEDDING_MODEL=text-embedding-3-small` set by the owner in Render); not yet checked live. | Low |
| K-12 | Token counts are estimated (≈3.6 characters/token); estimates can differ from billed tokens. Worst-case factor +25% on input mitigates. | Low |
| K-13 | Free-text fields: quotes are validated, the model's prose is not. | Medium |
| K-14 | Prompt-injection resistance (source text treated as data) is a prompt rule only; no adversarial test. | Medium |
| K-15 | `WFD_ID` sequence uses IDs in the active workbook, not the master database. | Low |
| K-57 | Source type is assigned by a keyword rule (`ingest.classify_source`): any title, URL or opening text containing "after-action", "AAR" or "improvement plan" is typed `aar`, so a news article *about* an after-action report is typed `aar` (seen 2026-11-13: an NBC Los Angeles article in the Palisades Fire case). With the Sources tab sorted by type (D-041) such articles appear first until a researcher corrects the Type box. The same type also feeds fetch priority. Not changed yet — changing the rule affects research behaviour and needs an owner decision. | Medium |
| K-58 | Repeated "Interrupted by a server restart" during `fetch` (case #11, 2026-11-13). Resume loop fixed (D-042, merged 2026-11-13; not yet observed live). Root cause of the restarts (out of memory vs health-check timeout vs deploys) not confirmed: needs Render Events/Logs for those times. If memory: consider extracting PDFs in a memory-limited subprocess or a larger instance (paid). | High |
| K-59 | D-043 search expansion (merged 2026-11-13): tested offline only; never run against Tavily. Word lists cover 22 countries / 10 languages and were written by hand; a location in another country gets no local queries. Keyword discovery can pick a neighbouring topic's name if it recurs on several matching sites. Each run may use ~10–16 more Tavily queries (2 credits each). | Medium |
| K-60 | D-045 changes D-036: the "pause after research" box now defaults to unticked so Search & analyze runs straight into analysis (spec: no confirmation after retrieval). Owner to confirm or restore the ticked default. Caps still pause. | Medium (decision) |
| K-63 | D-045 (merged 2026-11-13) not run live: search-only stop, sources export and the new form tested offline (TEST-FIXTURE, local web server, coding replaced by a counter). | Medium |
| K-64 | A failed model call (status model_error) or validation failure still falls in the "Insufficient evidence" review filter (pre-existing grouping, D-038 era). Only never-analyzed cases get the new "Not analyzed" category. | Low |
| K-65 | There are no per-user case owners or permissions (one shared team password, K-19); the new endpoints use the same login. | Medium (pre-existing) |
| K-66 | Source language is recorded only when a web page declares it (`<html lang>`, Content-Language, og:locale); PDFs and uploads have none; sources saved before 2026-11-13 have no language or search-run id. | Low |
| K-67 | The static interface preview (`tools/build_preview.py`) was not updated for D-045 (it is not part of the app). | Low |

## Codebook / workbook issues (need PI decisions; app flags them, never guesses)

33 flagged on the Schema page. Highlights:
- `FAILURE_TYPE` "single-select, though multiple secondary codes may be noted" vs workbook entries like `2, 5`.
- `ALERTING_AUTHORITY_TYPE` says both single-select and multiple values permitted.
- `MESSAGE_RECEPTION_DOCUMENTATION` codes start at 2; 13 workbook rows use `1`.
- `DELIVERY_COVERAGE`: percentage bands vs "add the specific number".
- `-9` defined for 7 variables but used in 21 others in the workbook (full list and PI decisions: D-039,
  `docs/missingness/`).
- Excel auto-converted multi-codes into dates (e.g. `2026-01-03` for "1, 3").
- Workbook column 77 has a blank header; column 76 header has extra text (`Albert | Elise`); `LAT/LONG` vs codebook `LATITUDE / LONGITUDE`.
- Some hand codes appear inconsistent with the codebook (e.g. B2 Hawaii `ALERTING_AUTHORITY_TYPE` 1 = federal for a state agency). Benchmarks therefore need human judgment.
- The bundled default schema comes from a plain-text excerpt of the codebook's variable section; parsing the original `.docx` gave identical results in a local test.

## Platform, deployment and security

| ID | Issue | Severity |
|---|---|---|
| K-16 | Fixed 2026-10-06: interface files are served with `Cache-Control: no-cache, must-revalidate`, so browsers re-check them after a deploy. A browser that still holds a copy from before this fix needs one last hard refresh (Ctrl/Cmd+Shift+R). | — |
| K-17 | 512 MB / 0.5 CPU instance: large or scanned PDFs (OCR) may run out of memory; heavy work shares the half CPU with the web server (see K-38). Measured locally: peak ~210 MB for an 825-passage case. Upgrade path: larger plan or separate worker (paid; owner approval). | Medium |
| K-18 | Single worker thread: one job at a time across all cases. | Low |
| K-19 | Shared password; no per-user accounts or roles; any signed-in user can change settings and raise budgets. | Medium |
| K-20 | Lockout relies on `CF-Connecting-IP` behavior reported by a third party, not Render docs; site-wide limit is the backstop and can be used to pause sign-in for everyone (existing sessions unaffected). | Low |
| K-21 | Render billing for failed first deploys and for disks of suspended services is not documented; assume charges while resources exist. | Low |
| K-22 | Anthropic API key in production was created with a 30-day expiry (owner's setting, expires 2026-10-31). Rotate before then (DEPLOY.md, "Rotate keys"). | Medium |
| K-23 | No CI; Docker build verified only by Render deploys. Tests need sample PDFs supplied via `WFD_TEST_PDFS`. | Low |
| K-24 | Tavily cost counted at pay-as-you-go price even within free credits (overstates spend; may trigger budget pauses earlier than necessary). | Low |
| K-25 | Start scripts' first-time `pip install` (local use) never tested end-to-end. | Low |
| K-38 | Incident 2026-10-01 ~11:45 pm: health checks timed out during a single-variable dual re-analysis; Render restarted the service (502) and the old code auto-restarted the job; the job later finished; no unrecorded spend found. Fix (D-033) deployed 2026-10-02 (`f664344`); thread pools verified at 1 on Render. Still to watch: no "Instance failed" during the next real (paid) re-analysis. Root cause **confirmed on Render 2026-10-02** (read-only Shell on instance k8gv2, running `66f53f8`): host has 32 CPUs, quota `50000 100000` (0.5 CPU), OpenMP 32 threads and two OpenBLAS pools with 32 threads each; `nr_throttled` 1682 of 25689 periods. Render events: "Instance failed" 11:43, 11:46, 11:47 pm. Event reason (11:46:56 pm): "HTTP health check failed (timed out after 5 seconds) while running your code" — not out of memory. Memory peak not checked. Local test pins the server to one core; the real CPU quota cannot be reproduced locally. | High |

## Planned improvements (not started)

- Per-case search-request cap (K-02).
- Fetch-limit accounting and 403 handling (K-07); stricter gap scoring (K-08).
- Cache-busting for `web/` assets (K-16).
- Benchmark scoring on B1–B3 and a results table in TEST_PLAN.
- Optional: per-user accounts; CI running the offline suites.
