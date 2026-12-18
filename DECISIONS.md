# DECISIONS.md — decision log

Dated decisions with rationale. Newest last. Status: **Active**, **Superseded**, or **Pending** (needs the owner's decision).

---

## D-108 · 2026-12-18 · Claude gets a thinking reserve in its output limit — Accepted for build (owner 2026-12-18 "修复变量"); merged to `main` 2026-12-18 (owner approved on the decision card)

Claude's thinking counts against `max_tokens`, but its allowance was only 1,500 + 1,200 per variable (OpenAI has had a
16,000-token reasoning reserve since D-028). 6 of 1,558 Claude requests across all cases were cut off (#85, #81, #80,
#31, #78, #19; about $0.48 billed and discarded). On #85, batch 12 (REPORTED_OUTCOMES … POLICY_CHANGE_LEVEL) used 4,274
of 7,500 tokens thinking. Claude's allowance is now `batch_max_tokens(n) + CLAUDE_THINKING_RESERVE_TOKENS` (5,000), capped
at `CLAUDE_MAX_OUTPUT_TOKENS` (24,000). Only tokens produced are billed; the worst-case reserve used by budget checks
and estimates rises (one 5-variable Claude request: 7,500 → 12,500 output tokens). Prompt, analysis version and
cached replies are unchanged.

---

## D-100 · 2026-12-18 · Re-run a batch as a new batch ("new folder"); the original is kept unchanged — Accepted for build (owner 2026-12-18 "开始 注意保留原记录 重新分析要建立新文件夹", after choosing search again + analyze with Claude + GPT for a 50-case batch); branch `claude/beautiful-sagan-0uc2tx`, merged to `main` 2026-12-18 (owner approved: "合并")

- Batch page → **Re-run as new batch / 重新分析（新批次）**. It creates a NEW batch with one new case per case still in
  the original batch (deleted cases and cases that left the batch are not included), with the same incident inputs
  (name, place, date, start/end date, aliases, what happened, known links), and queues **Search & analyze** for each,
  in the original order, with one coding-provider choice for all (default Claude + GPT; checked once, free, before
  anything is created — a refused choice creates nothing).
- **Nothing of the original is changed**: the batch, its cases, sources, passages, model suggestions, human reviews,
  runs, jobs and cost records are only read (tested: every row of the original hashes the same before and after).
- **Copied**: sources a researcher added by hand (uploaded files, pasted text, links entered), with their passages under
  new ids, keeping the researcher's source type and exclusion, without incident-check labels or duplicate links (both
  worked out again in the new case; the label usually comes free from the cache). Can be switched off in the dialog.
  **Not copied**: searched sources (the new run searches again), model suggestions, human reviews, costs.
- **Costs**: each new case is a new case with its own cap, chosen in the dialog (prefilled from the original batch);
  the dialog shows the hard cap for the whole batch (cases × cap). Other limits use the site's current defaults. The
  new batch records `rerun_of_batch` (shown on its page as a link) and each case `copied_from_case`.
- Researcher-entered variables (EVENT_DATE, coordinates…, D-083/D-084) are human values and are not copied; the
  form-based prefills apply again.

---

## D-099 · 2026-12-18 · No coding from unchecked sources; labels re-checked when the incident description changes; incident check before each gap check — Accepted for build (owner 2026-12-18 "先修复问题", before re-running a 50-case batch with search again + Claude and GPT); branch `claude/beautiful-sagan-0uc2tx`, merged to `main` 2026-12-18 (owner approved: "合并到main")

Handoff (Dec 2026) problems 2, 3 and 4. All three let wrong-incident material into coding or into the decision to search
again, and a whole-batch re-run with new searches would multiply them.
1. **Stop before coding (problem 2).** Before any coding request, the run lists the sources the analysis would use
   (read, not a duplicate, selected, not marked irrelevant) that have no up-to-date incident-check label. If there are
   any, the run stops with "needs input" and a message naming the sources, the reason (budget/limit reached, request
   failed, cut-off reply, cancelled) and what to do (fix the reason and Re-analyze — only those sources are checked —
   or exclude them on the Sources tab). No coding request is made. Not counted: sources a researcher added by hand
   (upload, pasted text, URL entered — the researcher chose them; they are still labelled). Not stopped: the check is
   switched off for the case or site (a researcher's choice; the run log warns), no Anthropic key is configured (the
   check cannot run at all; warned), resuming an earlier coding group (it continues on its fixed evidence, D-036), and
   "pause before coding" (it pauses before coding anyway; the check and this stop run after approval).
   "Unsure" sources are still used with the existing warning; a second check for them is a later step.
2. **Re-check out-of-date labels (problem 3).** Each label stores its basis: check version + the incident's name, place,
   date, "what happened" and aliases + the source's text (`sources.incident_hash`, now `b1:` + hash). A label whose basis
   differs from the current one is checked again. The cache is keyed by the same question, so a label whose basis only
   changed in form (labels saved before D-099) is re-checked from the cache at no cost; a real change of the description
   sends new requests for the affected sources only. A reviewer's own decision (`kept_by_reviewer`) is never re-checked.
   Excluded sources are not re-checked (a researcher can restore them). A label from a cut-off or unreadable reply gets
   no basis, so it stays unchecked (and is never cached, as before).
3. **Aliases.** The aliases are shown to the checking model ("ALSO KNOWN AS") and are part of the incident identity
   only when there are aliases, so cases without aliases keep their cache entries. `CHECK_VERSION` stays
   `incident-check-v4` (as D-093): for cases without aliases the request is unchanged; cases with aliases get new
   cache keys through the identity and are checked once more (about a cent per 40 sources).
4. **Order (problem 4).** In Search & analyze, the incident check runs before every evidence-gap check (each follow-up
   round and the last one), so the gap check no longer counts wrong-incident sources as evidence found. Only sources
   not checked before cost anything; the totals of all checks in one run are added up in the job state.

## D-105 · 2026-12-10 · Warning-system variables also search with the hazard's warning words — Accepted for build (owner 2026-12-10, option 1 after the case #38 West Virginia review)

Found on case #38 (West Virginia floods, 2016): 39 of 59 variables were INSUFFICIENT for both providers. Each variable's
evidence search used only its codebook words ("alerting authority", "platform", "IPAWS", "WEA"); they matched a 2019
Senate FEMA hearing and hazard mitigation plans, while the NWS Summary Report passage "RLX issued a flash flood watch
…" was never a candidate for SYSTEM_INVOLVED or ALERTING_AUTHORITY_NAME. Now 16 warning-system variables
(`coding.WARNING_WORD_VARS`) add the warning vocabulary of the case's hazard, found in its name / "what happened" /
aliases (`HAZARD_WARNING_WORDS`: flood, tornado, hurricane, winter, wildfire, tsunami, earthquake, police alerts, dam,
missile, power shutoff), plus general "warning issued / alert sent" words. Search leads only; no code is implied.
Recorded in the analysis version and evidence version (`warning_words`).

---

## D-106 · 2026-12-10 · Passages from general or very long sources count only when they mention the incident — Accepted for build (owner 2026-12-10, same choice)

On #38, 392 of 472 selected evidence places came from general or very long documents (Senate hearing 236 passages,
Region 3 hazard mitigation plan 969, flood resiliency plan 277, CDBG plans and grant agreements), most of them about
other things. A passage from a source the incident check labelled "background", or from any source with at least
`LONG_SOURCE_PASSAGES` (80) passages, may now fill a place only if the passage itself mentions this incident: one of
its aliases, or the event year together with a place word or a distinctive name word (`passage_mentions_incident`).
REGULATORY_OR_POLICY_FRAMEWORK and TRAINING_AND_PROCEDURAL_CONTEXT may still use background sources (laws,
procedures). Cases with no year in their date are not filtered. The D-089 fill finds the next passages, so places stay
filled from this-incident sources. Retrieval diagnostics give the reason. Estimated on #38's live data (read only, an
approximation of the rule): about 370 of those 392 places would go to other passages; the Senate hearing keeps 4 of 236
passages, the mitigation plan 14 of 969. Fits the owner's goal (2026-12-10): only relevant passages reach the model,
even if few. Overlaps in spirit with the passage-level jurisdiction check prototype (branch `claude/project-thread-v259iz`, unmerged); the two touch different lines
of `build_batches`.

---

## D-107 · 2026-12-10 · Code the issued warning when no failure is documented (prompt rule 9) — Accepted for build (owner 2026-12-10, decision card option "Yes, code the issued warning"); **needs PI review before merge**

On #38 both models refused SYSTEM_INVOLVED, ALERTING_AUTHORITY_*, HARM_LOSS_INDICATORS and similar because no passage
linked them to a warning failure ("24 deaths … none links it to a warning failure"), while the human coders coded the
warning that was issued (NWS RLX/RNK watches, 23 deaths) and noted that the failure mechanism is not documented. New
rule 9: where a definition says "the failure" and no specific malfunction is documented, read it as this incident's
public warning (what was issued or not issued, by whom, through which systems, and the incident's harm). Such values
are INFERRED unless a passage ties them to a warning problem, and the rationale begins "Issued warning:". It never
creates a failure: FAILURE_TYPE / FAILURE_SUBTYPE / causal variables still need a documented failure. **Conflict to
note:** the codebook text says "implicated in the failure" / "linked to the failure"; this rule is an interpretation
of it chosen by the owner and should be confirmed by the PIs. New prompt version `wfd-prompt-2026-12-10` (all cached
replies under the old version are not reused; re-running a case costs again).

---

## D-098 · 2026-12-09 · Cases list by latest activity with the run number; spending moved to Settings — Accepted for build (owner 2026-12-09 "一个过往案例重新被分析，应该重新出现在第一个吧，案例号可以有标注，第几次分析" and "去掉花费列吧，在设置里面单独设置花费列查看"); branch `feature/cases-recent-order`, merged to `main` 2026-12-10 (owner approved on the merge card)

- The single-case list on the Cases page is ordered by **latest activity** (the newest research or re-coding job, or the
  creation time when never run), so a case run again moves to the top. A case run more than once shows "第 N 次 / run
  N" under its number (tooltip: research runs and re-coding runs) and "last run …" under the created date. "Runs" =
  jobs of kind research (search and/or analysis) or recode (re-analysis of chosen variables). Batch pages keep their
  own order. Deleted cases are listed as before. (2026-12-10, owner: the run number is plain small gray text, not a highlighted badge.)
- The **spending columns** are removed from the Cases page (batches table) and the batch page (cases table). Settings
  has a new **Spending** panel: total of all cases, each batch's total, and each case's spend (all runs, from the usage
  ledger), its cap, number of runs and last run, highest spend first (`GET /api/spending`). The case's own Progress page
  and the batch page summary still show what that case or batch has spent.

---

## D-097 · 2026-12-09 · Non-U.S. cases: source types by address, no U.S.-only queries, local place name, no junk keyword queries — Accepted for build (owner 2026-12-09 "2", after the case #79 Ahr valley review); branch `feature/intl-sources`, merged to `main` 2026-12-10 (owner approved on the merge card)

Found on case #79 (Ahr valley flood, Germany, Search only):
1. **Source types.** German government sites (kreis-ahrweiler.de, landkreistag.de, emergency.copernicus.eu) were typed
   "media", the state parliament (landtag.rlp.de) "media", and journal copies on .gov hosts (PubMed Central, NSF PAR)
   "government" — so "prefer official sources" (D-086) worked backwards. Now, in this order: scholarly hosts (also on
   .gov) → national/state legislatures → governments (gov./gouv./gob./go. country domains, gc.ca, admin.ch, europa.eu,
   bund.de, German state domains, Kreis/Landkreis/Stadt sites, DWD …) → known national news outlets. U.S. rules are
   unchanged. Sources already read keep their stored type (changeable on the Sources page).
2. **U.S.-only queries.** For a recognised non-U.S. location the ".gov" and "Wireless Emergency Alert / EAS" initial
   templates are skipped (they returned only U.S./English hits); the local-language and official-domain queries
   (D-043) are used as before.
3. **Local place name.** German and Dutch join "<name> valley" into one word (Ahrtal, Geuldal); local-language queries
   now use it ("Hochwasser Ahrtal 2021 Warnung", not "Hochwasser Ahr valley …"). Other languages unchanged.
4. **Keyword discovery.** Claude web search returns titles only; copies of one paper on several websites (journal,
   ResearchGate, preprint) made its title words look "recurring" and produced junk queries ("Staying The Case 2021
   Warnung", "Adaptation 2021 Warnung"). Title-only results now count once per document (≥ 70 % shared title words =
   same document; short headlines never merged). Results with snippets still count per website.

Not done here: re-typing sources already read; raising #79's reading limit; finding the missing German official
reports (Landtag inquiry final report, Koblenz prosecutor) — those need a new search run (paid) or uploads.

---

## D-096 · 2026-12-07 · Delete cases from the Cases page (Edit → ×), restorable — Accepted for build (owner 2026-12-07 "设计一个编辑按钮，点击后可以删除案例历史的，在每个案例右侧出现小叉"); merged to `main` 2026-12-07 (owner "合并")

An **Edit** button on the Cases page shows a small × at the right of each single case; **Done** hides them. The × asks
for confirmation in the app's own dialog, then moves the case to **Deleted cases** (listed below while editing, with
**Restore**). Chosen as a soft delete because the project rule is to preserve user data: nothing is erased — sources,
passages, results, reviews, runs, jobs and costs stay in the database (new columns `cases.deleted_at`, `deleted_by`,
`deleted_batch_id`; additive migration `2026-12-07-deleted-cases`). A deleted case is left out of the case list, cannot
be run (research / recode answer 409) and shows a "Restore" note on its own page. A case in a batch leaves the batch
when deleted and returns to it on restore (if the batch still exists). A case with a running or queued job cannot be
deleted (stop it first). Cases inside batches are deleted from the Cases list only after leaving their batch; the batch
page has no × yet. Permanent erasure is not offered (would need its own decision).

---

## D-095 · 2026-12-06 · Second channel for SUMMARY: read every confirmed this-incident source — Accepted for build (owner 2026-12-06 "像summery的text能不能直接交给模型来搜索理解之后生成答案，走两个通道" → "仅做summery"); merged to `main` 2026-12-06 (owner "合并部署 重跑")

**Why.** The usual channel gives each variable ~8 passages chosen by a word search. For SUMMARY this missed the source
describing the named event when its wording differs from the definition and case name (#78: "mistaken message" vs
"Erroneous All-Clear"; D-094 could not bridge it).

**Rule.** For SUMMARY only, each provider also gets one extra request: the opening ~1,500 characters of every source the
incident check confirmed as this incident (≤ 40 sources; only when ≥ 2 are confirmed), with a note asking it to read all
of it before answering. Same rules and validation: exact quotes with passage ids, evidence status, nothing invented.
Stored as interpretation `whole_incident`; shown beside the usual suggestion in the detail panel ("+ whole-incident
reading" in the row), listed last in exports, acceptable as a human value with "Accept this". It is never the provider
cell, never compared with the other channel or the other provider, never merged; Claude and GPT still never see each
other's answers (D-036). No web search by the model: only the case's stored sources, so every quote stays traceable.
Counted in the estimate and the per-case budget like any request; a validated reply is cached by its own prompt.
Setting `whole_incident_channel` (default on). About 10–15k input tokens per provider per run (~$0.05 each).
**Live result 2026-12-06 (#78, job 131):** GPT's whole-incident SUMMARY covered the erroneous all-clear (SUPPORTED,
valid). Claude's reply was cut off at one variable's output allowance (2,700 tokens, 1,458 of them thinking), discarded
and not cached. Fix (merged to `main` 2026-12-06, owner "合并重跑"): the whole-incident request gets the allowance of
`WHOLE_INCIDENT_OUT_VARS` = 4 variables (6,300 for Claude); estimate and worst-case budget check use the same figure.
**Display (owner 2026-12-06 "只改显示"; merged to `main` 2026-12-06, owner "合并"):** when a provider's usual
answer has no value but its whole-incident reading does, the review-table cell also shows that reading, labelled
"whole-incident" / "通读版", with its evidence status. Display only — the cell state, comparison, review category and
exports are unchanged; accepting still goes through the panel. Then (owner "去掉78summeryinsufficient那个符号"; merged to `main` 2026-12-06,
owner "合并"): in that case the cell shows the whole-incident reading INSTEAD of the usual channel's "no supported value /
Insufficient" tags; those stay in the panel.

---

## D-094 · 2026-12-06 · SUMMARY's evidence search uses the incident's own words — Accepted (found while re-analysing #78 after D-093; owner "合并，重跑"); merged to `main` 2026-12-06 (owner "合并，重跑")

**Problem.** After D-093, #78's S4288 (the article on the mistaken all-clear) became "this incident" and was cited for
30 variables, but SUMMARY's evidence did not change (Claude's answer reused from cache, still blank). A variable's
evidence search uses its codebook definition; SUMMARY's ("a concise, factual narrative … circumstances, nature, and
consequences of the warning failure") has no word of THIS incident, so with ~30 this-incident sources the passages
that read most like a narrative (the town-hall forum) win, not the one that describes the named event.

**Rule.** For variables that narrate the incident as a whole (`INCIDENT_QUERY_VARS`, now only SUMMARY) the search also
uses the case's own name, the researcher's "what happened" text and aliases. Every other variable is unchanged. The
usual limits (3 per source, background 2, this-incident first) still apply. SUMMARY's evidence changes, so its next
analysis is a new paid request (not reused).

---

## D-093 · 2026-12-06 · Incident check: a headline quote counts for "this incident"; earlier results repaired free — Accepted for build (owner 2026-12-06 "在分支做修复"); merged to `main` 2026-12-06 (owner "合并到 main；重新分析78")

**Problem.** The incident check shows the model each source's TITLE and opening text and asks for an exact quote as
proof. The proof was looked for in the body text only. When the model quoted the headline, the quote was "not found"
and a source it had judged "this incident" was stored as "unsure" — so the D-089 rule (this-incident sources first)
did not apply and its passages were not chosen as evidence. Example: #78, S4288 (SF Chronicle "Mistaken message on
tsunami danger…"), the source that documents the erroneous all-clear; Claude then left SUMMARY blank. Live count
2026-12-06: 5 sources in 3 cases (#78 ×2, #76, #39 ×2), all plainly about their incident.

**Rule.** For "this incident", a quote found in the document's title counts. An exclusion ("different incident") still
needs a quote from the body — a headline alone never removes a source. Invented or very short quotes still become
"unsure". Results saved before the fix are repaired without any new request: at the start of each incident check
(and when a cached result is reused), a source stored as "unsure" only for this reason, whose quote is in its title,
becomes "this incident"; the note says "(quote is the document's title)" and the change is logged. Reviewer labels are
never changed. The request and CHECK_VERSION are unchanged, so nothing is re-checked or billed. Coding results change
only after the case is analysed again (paid; asked per case).

---

## D-092 · 2026-12-06 · END_DATE researcher-entered, folded with EVENT_DATE and DATE_APPROX — Accepted for build (owner 2026-12-06 "把enddate和2一起折叠"); merged to `main` 2026-12-06 (owner "合并12")

END_DATE joins the researcher-entered variables (D-083): the models no longer code it, and the review table folds
EVENT_DATE, END_DATE and DATE_APPROX (positions 2–4) into one line. Reading of the request: only researcher-entered rows
fold, and folding a model-coded row would hide disagreements, so END_DATE is made researcher-entered rather than only
hidden. It is prefilled only from a full end date stored for the case (`date_end`, e.g. from a batch row) for the
researcher to confirm — never copied from EVENT_DATE (the endpoint rule is still the open PI question, memo A /
PI-M5). INCIDENT_DURATION is still derived from two confirmed dates only, so it stays blank until a researcher enters
END_DATE. Earlier model END_DATE output stays stored and openable. Not built on `feature/relevance-v2` (independent).
## D-091 · 2026-12-07 · Relevance score v2 (event date, place + alert words together, words of confirmed sources) — Accepted for build (owner 2026-12-07 "可否从新设计相关度打分使其更有效？" → "分支做"); merged to `main` 2026-12-06 (owner "合并12")

**Why.** The old score (v1: name words 50 % + place 30 % + year 20 %) did not separate sources about this incident from
the rest. Measured on 313 sources from 9 cases that the incident check (D-090) had labelled (this incident = 109;
background, different incident, unrelated = 204; "unsure" left out): AUC 0.48 — no better than chance; at "relevant"
(≥ 0.6) only 36 % were about this incident.

**What v2 looks at** (free, no model; `app/relevance.py`): the event's own date (day + month, or numeric); place and
alert/hazard words in the SAME paragraph (with or without the date); words typical of the sources the incident check
already confirmed in this case ("learned", e.g. Ferndale, Humboldt, sheriff; used once ≥ 2 are confirmed, never the
source's own label); minus routine government business and archive/list pages spanning ≥ 6 years. Title, "only other
years" and the "what happened" words are computed and shown but weigh 0 (fitted weight ≈ 0, or not measurable yet:
no case had a "what happened" text). Weights are a logistic regression fitted with one whole case left out at a time.

**Measured (leave-one-case-out, same 313 sources):**

| | AUC | "relevant" share about this incident | this-incident sources set irrelevant |
|---|---|---|---|
| v1 | 0.48 | 36 % (≥ 0.6) | — |
| v2 before any confirmed source | 0.69 | 78 % (≥ 0.5) | 0 (see rule below) |
| v2 with learned words | 0.92 | 89 % (≥ 0.5) | 0 of 109 (< 0.08) |

Targets set before building: "relevant" ≥ 70 % about this incident — met; this-incident sources missed ≤ 5 % — met at
the "irrelevant" line (0 %), but 24 % of this-incident sources score below "relevant" with learned words and are only
"uncertain" (still used and still checked).

**Rules.** relevant ≥ 0.5; uncertain ≥ 0.08; else irrelevant. Before any source is confirmed, v2 alone sets
"irrelevant" only when there is no event date, no place + alert words together AND the old v1 score is < 0.4 (0 of 109
this-incident sources). A source the researcher added is never set irrelevant by the score; a reviewer's own setting is
never overwritten; v1 stays in the reason for comparison. After each incident check, the sources it has not labelled are
re-scored with the learned words (free; logged). The incident check still reads low-scored sources with real text
(D-090), so the score never drops a source on its own when the check runs.

**Limits.** 9 cases, mostly U.S. alert/notification failures; the weights may not suit other hazards or languages.
The fit used the first 2,800 characters of each source; the app takes the higher of the opening and the whole text.
Not used for the reading order before download (search results have no text). Re-fit when more labelled cases exist.

---

## D-090 · 2026-12-07 · Source quality: read everything, let the incident check decide; read pages properly; "what happened"; kinds-of-sources check; zip upload; types by address; coverage tool — Accepted for build (owner 2026-12-06, items 1–7 + "watch for irrelevant government documents" + "review the relevance score"); branch `feature/source-quality` (contains D-089), on `main` (checked 2026-12-10)

1. **No rejection on the pre-download score.** Claude search returns no excerpts, so on case #78 official pages scored
   0.07–0.225 on title alone and were never read (county releases, grand jury reports, the NOAA review, the SF Chronicle
   "Mistaken message" article). Now every result is read up to the fetch limit (60), official sites first, and the
   incident check decides on the full text. Safeguard: results whose title/address shows routine government business
   (repairs, road work, bids/RFPs, agendas, jobs, permits, budgets, housing, zoning, FOIA …) and does not name the
   incident or its hazard are not read (logged). Official address only sets the reading order, never relevance.
2. **Reading pages properly.** Anti-bot pages ("One moment, please", "Just a moment" …) and pages with under 60
   characters of text are failed downloads (Claude web fetch may read them; never compared as duplicates). Links added
   on the Sources page also get Claude web fetch (same per-case count and budget). At most 2 results with the same
   headline (wire copies) are read. Links are followed only from the page body, never menus/headers/footers/social/
   login/about pages.
3. **"What happened"** (the existing optional `details` field, now visible on the form with an example) becomes one
   extra search query and is given to the incident check as WHAT HAPPENED (check version v4; part of its cache identity).
4. **Kinds of sources.** A free, rule-based checklist (official statement; review/AAR/investigation; the alert's
   wording; ≥ 2 local news reports; follow-up such as town hall/hearing/reform) over sources about this incident; one
   targeted search per missing kind (≤ 5 queries, in both modes; setting `missing_type_search`); shown on the Sources page.
   (Planned as a cheap model check; built without a model because the rules were enough — free.)
5. **Researchers' files.** A .zip of a folder (e.g. downloaded from Google Drive) uploads as one source per PDF/HTML/
   DOCX/TXT/MD file (≤ 100 files, ≤ 300 MB unpacked, names flattened, other files listed as skipped). A direct Google
   Drive connection would need an OAuth app and secrets on Render: not built, owner decision.
6. **Source type by address.** Local-government sites that are not .gov (smcgov.org, countyof…, cityof…), courts
   (new type `legal`, counted as official/primary), news outlets (new: "… Journal" is media, not academic), forums and
   social media (new type `other`).
7. **Coverage.** `tools/source_coverage.py` compares the researchers' references (URLs, titles or Drive file names)
   with what the tool found / read / kept / cited. Baseline not yet run: the workbook's SOURCE_URLS_OR_DOIS column
   holds Drive folder links, so the reference lists must be read from the 46 Drive folders first.
**Relevance score review (owner request).** On 222 sources the incident check had labelled (6 cases), the
word-matching score was not a useful relevance gate: of sources it called "relevant", 29 % were about this incident;
score ≥ 0.9 → 22 %, 0.5–0.7 → 38 %. It now only orders reading and marks near-empty junk: the incident check also
reads "irrelevant"-scored sources with ≥ 500 characters of text and restores those about this incident. Caveat: these
6 cases are hard cases (many wrong sources), and the incident check is a model, not ground truth.
**Cost.** Reading more pages is free; the incident check costs about $0.001 per source; ≤ 5 extra searches per case
(~$0.01 each). Tests: `tests/test_source_quality.py` (51).

## D-089 · 2026-12-07 · Fill places left empty by the limits; this-incident sources first — Accepted for build (owner 2026-12-06); branch `feature/fill-and-incident-priority`, on `main` (checked 2026-12-10)

**Decision (owner).** (1) When the per-source limit (3) or the background limit (2) rejects candidates, evidence
selection keeps going down a wider ranking (k × 25) until all k places are filled. (2) Up to 4 places go first to the
best passages from sources the incident check labelled "this incident" (or a reviewer kept), spread over different
sources (each source's best passage first), so long general documents cannot crowd them out. D-086 preferred-type
places come before them; all limits still apply. Diagnostics: "selected (about this incident)", "selected (filled a
place left by the limits)". **Why.** Case #78: the state planning guide (599 passages) and the warning centre manual
filled the 32 candidates; the limits rejected most; only 6 of 8 places were filled, none from the San Mateo reports, so
GPT (rightly) found no San Mateo evidence for FAILURE_TYPE and others. **Effect.** Selected evidence changes → new
evidence version for re-analyses (paid). Test: `tests/test_fill_incident.py`; `test_incident_check` V6 now accepts any
recorded reason.

## D-088 · 2026-12-07 · Models may give INFERRED suggestions from indirect, case-specific signals — Accepted for build (owner 2026-12-06, step 6 of the blank-cell plan); branch `feature/inferred-suggestions`, on `main` (checked 2026-12-10)

**Decision (owner).** The shared prompt now tells both providers: when a passage about THIS incident gives an indirect
but specific signal for a judgment variable (officials publicly acknowledging the error, residents reporting confusion,
an automatically triggered alert, a joint statement), give the value it best supports as INFERRED, quote the signal and
name the inference in the rationale ("Inferred: …"), rather than INSUFFICIENT. Not from silence, other incidents or
general policy, and never for dates, counts, names or identifiers. Nothing else changes: INFERRED values are review-only
(D-038), never final automatically, never bulk-confirmed as plain agreement, never used by derived fields; citations
are still validated. **Why.** Blank-cell study: 172 cells where researchers coded from indirect signals and the models
answered INSUFFICIENT. **Effect.** New analysis version `wfd-prompt-2026-12-07`; earlier cached replies are not reused,
so any re-analysis is a paid new version. **PI rules** for what counts (e.g. is a media statement a correction?) are
still open and would sharpen these inferences. Test: `tests/test_inferred_guidance.py`.

## D-083 display update · 2026-12-06 · Neighbouring researcher-entered variables shrink to one line

Owner request: folded variables shrink to one line with a marker on the left that opens them. Neighbouring
researcher-entered rows (in codebook order, after filters) now show as ONE line in their place: ▸ on the left, the
positions, "researcher-entered", the variable names and how many are filled ("0/5 filled"). A click opens the group
(▾) and shows each variable's own line (earlier model output still behind its own toggle); another click folds it.
Display only. Tests: `test_manual_fields` 17, `test_visual` (the name-wrapping check now uses FAILURE_TYPE because
GEOCODE_SPECIFICITY folds into a group line).

## D-087 · 2026-12-06 · Search for the alert text when message variables are gaps — Accepted for build (owner 2026-12-06, step 5 of the blank-cell plan); branch `feature/alert-text-search` (contains D-084–D-086), on `main` (checked 2026-12-10)

**Decision.** When any MESSAGE_CHARACTERISTICS variable is an evidence gap, the follow-up round sends two queries for the
alert's own wording (`{core} "emergency alert" message text read`, `{core} alert said screenshot wording`) instead of one
query per message variable. The number of paid searches per round does not grow (it usually shrinks); the round limit
still applies. **Why.** Blank-cell study: 62 cells blank because no passage reproduced the alert. **Code.**
`research.ALERT_TEXT_QUERIES`, `gap_queries`. Test: `tests/test_alert_text_search.py`. Pasting the alert text as a source
already works (Sources → add text).

## D-086 · 2026-12-06 · Preferred source types per variable in evidence selection — Accepted for build (owner 2026-12-06, step 4 of the blank-cell plan; the mapping is the assistant's proposal); branch `feature/source-type-pref` (contains D-084, D-085), on `main` (checked 2026-12-10)

**Decision.** For 14 variables, up to 3 of the k passages are reserved for the best-matching passages from preferred
source types, when the case has matching passages of those types (a wider search, k×15, finds ones that rank lower).
Media for MEDIA_FRAMING_AND_PUBLIC_RESPONSE, POPULATION_RESPONSE_OBSERVED, TRUST_AND_LEGITIMACY_IMPACT and FAILURE_SEVERITY
(Public Perception); AARs and government / regulatory / legislative documents for approval, initiation, coordination,
training, remedial action and policy change (+ NGO technical and academic for LESSONS_IDENTIFIED; + NGO technical for
originator platform, transmission pathway, redundancy). Everything else is unchanged: per-source cap, near-duplicate
families, background cap, other variables' selection. A passage with no match to the variable is never forced in.

**Why.** Blank-cell study: media framing blank in 11 cases, 10 of which had media sources the models never saw.
**Effect on versions.** Selected evidence changes for these variables, so the evidence snapshot (and cache key) changes
for affected batches: a re-analysis after merge is a new evidence version, not a cache hit.
**Code.** `coding.SOURCE_TYPE_PREFERENCE`, `PREFERRED_SOURCE_SLOTS`, `build_batches`; diagnostics "selected (preferred
source type)". Test: `tests/test_source_type_pref.py`.

## D-085 · 2026-12-06 · Model candidate values in the review row, one-click accept — Accepted for build (owner 2026-12-06, step 3 of the blank-cell plan); branch `feature/candidate-accept` (contains D-084), on `main` (checked 2026-12-10)

**Decision (owner).** When a provider gives no value but proposed candidate values (its "alternatives", e.g. with
evidence status AMBIGUOUS or CONFLICTING), the review row shows them under that provider's cell ("possible: 2 1"). A click
accepts one as the human value (`accept_candidate`): only a value from that provider's own alternatives, only a valid
codebook code, recorded with the provider as source and the evidence status in the reason, and in the review history.
Candidates never become suggestions, are never exported or used for derived fields until accepted, and never count as
model agreement.

**Why.** Blank-cell study: in 30 cells a model had a candidate it marked uncertain; in 13 the candidate equals the
researcher's value. Showing it saves the reviewer opening the detail panel.

**Code.** `export._cells_out` / `_candidates`; `server.api_review` action `accept_candidate`; `web/app.js` `cellHtml`.
Test: `tests/test_candidate_accept.py`.

## D-084 · 2026-12-06 · Coordinates researcher-entered; county and city prefilled from the form — Accepted for build (owner 2026-12-06, step 2 of the blank-cell plan); branch `feature/location-prefill`, on `main` (checked 2026-12-10)

**Decision (owner).** LAT/LONG and GEOCODE_SPECIFICITY join the researcher-entered variables (D-083: not model-coded,
folded in place). COUNTY_OR_PARISH and CITY_OR_TOWN stay model-coded; when no model gives a value, the location typed on
the New research form is offered as a prefill (county/parish/borough parts → county; state names, two-letter codes,
the country and "statewide" dropped; remaining parts → cities, joined with "; "). A model value is never replaced. The
prefill is review-pending, never exported or used by derived fields until a researcher accepts or edits it; accepting it
is allowed even when both models were insufficient (it is a human value, from no provider).

**Why.** Blank-cell study (46 cases, 2026-12-06): 63 location cells blank for both models while researchers had a value
(LAT/LONG 32, GEOCODE_SPECIFICITY 11, city/county/vicinity 20). Researchers take coordinates from a map; the models
may not use outside knowledge, and GEOCODE_SPECIFICITY depends on the LAT/LONG entry.

**Code.** `coding.MANUAL_ONLY` (+2), `coding.FORM_LOCATION_PREFILL`, `coding.form_location()`, `_form_prefill_row()`;
`export.review_category` (prefill → pending); `server.api_review` (accepting a form prefill); `web/app.js` (form value
under the variable name, Accept enabled). Test: `tests/test_location_prefill.py`.
## D-083 hotfix · 2026-12-06 · Crash after coding when a researcher-entered variable had old model rows and no prefill

Found live on case #39 (job 116): coding finished and all results were stored, then `derive_fields` → `current_value`
read a missing display row and the job failed. Fix: `current_value` returns nothing when there is no display value; the
form date also accepts US month/day/year ("4/13/2017"), the format used on most cases. Test: `test_manual_fields` 15c.

## D-083 · 2026-12-06 · Researcher-entered variables, folded in place; EVENT_DATE prefilled from the form — Accepted for build (owner 2026-12-06); branch `feature/manual-fields` (contains D-082), on `main` (checked 2026-12-10)

**Decision (owner).** EVENT_DATE, DATE_APPROX, UNCERTAINTY_FLAG, UNCERTAINTY_TYPE, RELATED_EVENT_FLAG, RELATED_ID and
SERIES_ID are entered by researchers. The models no longer code them (no prompt, retrieval, gap check, cost estimate or
bulk confirmation). On the review page each is folded to one line in its codebook position ("Display: collapsed in
place"); earlier model output stays stored and can be opened ("earlier model output"), but it is never the display value,
never compared and never exported. EVENT_DATE is prefilled from a full date typed on the New research form ("July 4,
2025", "2025-07-04"); a partial date ("July 2025", "2025") gives no prefill. The prefill is exported, and feeds WFD_ID /
INCIDENT_DURATION, only after a researcher accepts or edits it. DATE_APPROX is left to the researcher.

**Why.** In 46 cases both models were blank for RELATED_ID / SERIES_ID in every case and for RELATED_EVENT_FLAG in 41;
these refer to other WFD records only researchers know. EVENT_DATE was blank in 17 cases where researchers had a date,
because the researcher-entered date was not a citable passage (K-84 / PI item). Making these researcher fields removes
that PI question for EVENT_DATE and DATE_APPROX. UNCERTAINTY_FLAG/TYPE: owner choice, although GPT often suggested values.

**Supersedes.** RELATED_EVENT_FLAG's absence code from D-082 (ABSENCE_FROM_SILENCE is now 11 variables).
**Code.** `coding.MANUAL_ONLY`, `coding.model_coded()`, `coding.form_date()`; `suggestion_sets` (manual display),
`export.review_category` ("manual"), `agreement.assess`; `web/app.js` folded rows; `web/i18n.js` "Researcher entry" filter.
Test: `tests/test_manual_fields.py`.

## D-082 · 2026-12-06 · Four more "not documented" codes; -9 expected where defined; incident check v3; keyword-query fix — Accepted for build (owner 2026-12-06: "执行/批准123"); branch `feature/missing-codes-and-check-fixes`, on `main` (checked 2026-12-10)
- **Evidence:** 46 coded cases compared with workbook v1.9 (doc "Missing values and the San Mateo case check",
  2026-12-06): of 950 cells where both models were blank, researchers entered a real value in 72%, -9 in 9%, a codebook
  "none documented" code in 4%. Where -9 is defined, a model also wrote -9 for 95% of the researchers' -9 cells.
- **Decision 1 (missing values, within the codebook):** `validator.ABSENCE_FROM_SILENCE` gains RELATED_EVENT_FLAG 0
  (No known related event), EQUITY_IMPACT 0, FAILURE_SEVERITY (Material Impact) 0 and TRUST_AND_LEGITIMACY_IMPACT 0
  (researchers entered these when sources were silent; RELATED_EVENT_FLAG 0 in 40 of 41 cells). This reverses the
  2026-11-13 choice to keep the last three blank unless cited. Same rules as PI-M4: INSUFFICIENT, no citation,
  rationale "Not documented:", review-only, never bulk-confirmable. The prompt now says -9 is the expected answer when no
  passage gives a variable whose codebook entry defines -9 (HARM_LOSS_INDICATORS was blank in 4 cases where researchers
  wrote -9). Prompt version `wfd-prompt-2026-12-06`.
- **Not done:** -9 where the codebook defines none (message characteristics, POLICY_CHANGE_LEVEL, ALERT_INITIATION_AUTHORITY,
  ALERT_APPROVAL_PROCESS): conflicts with the codebook and the PI rule; for the PIs. DATE_APPROX 0 from the researcher's
  date: the researcher-entered date is not a citable passage, so it waits for the same PI decision as EVENT_DATE.
- **Decision 2 (incident check v3, after the first live run, case #77):** a document about the same event that focuses on
  another town / county / agency of the affected area is this_incident (Berkeley's AAR and two AP copies had been
  excluded); new label `unrelated` (nothing to do with warnings or the hazard: finance, jobs, software) is excluded
  with the model's reason (never for researcher-added sources); reply limit 1,500 → 4,000 tokens (5 sources were
  "unsure" only because the reply was cut off); a researcher's restore of a check-excluded source sets the label
  `kept_by_reviewer`, so the models are not told it is about another incident and the check does not exclude it again.
- **Decision 3 (keyword discovery, D-043):** no unanchored single-word keywords and no keywords made only of the case's own
  name / place words ("cleared 2024 warning", "Bay 2024 warning", "Mateo County 2024 warning" in case #77).
- **Tested:** offline only. Live effect to check on the next cases.
## D-081 · 2026-12-05 · Incident check v2 on Claude Haiku 5.5; background capped in retrieval — Proposed (owner 2026-12-05: "先将Claude接入"; branch `feature/incident-check-claude`, on `main` (checked 2026-12-10))
- **Why:** the owner asked how downloaded files are kept to the right incident. The word-matching relevance score
  (D-070) cannot do it (Denver crime / weather pages, other Johnson Counties, Ridgecrest 2019 vs 2020). Literature
  review 2026-12-05: event databases (GTD, ACLED, AI Incident Database) automate narrowing but keep people for "is
  this the same event"; event identity = action + time + place + participants; LLM relevance judges agree with humans
  in aggregate but over-rate documents that contain the query words, so their "not relevant" labels are more reliable
  than their "relevant" ones; LLM screening must be validated on the domain's own data first.
- **Decision:** D-078 merged with D-080 and changed: (1) default model `claude-haiku-5-5` (about $0.01–0.02 per case
  instead of $0.09–0.15); (2) instructions v2 (`incident-check-v2`): this_incident must describe THIS event (which
  alert, what went wrong, place and date) or its direct aftermath; shared place or alert words are explicitly not
  enough; an exact quote is required for this_incident and different_incident, and an unverifiable this_incident
  becomes "unsure"; (3) excerpt = opening 2,000 characters + later passages that mention the incident's name words (a
  long report with one relevant section); (4) labels are used to EXCLUDE (verified different incident, as in D-078)
  and to RANK: at most 2 of a variable's passages from "background" sources (4 for REGULATORY_OR_POLICY_FRAMEWORK
  and TRAINING_AND_PROCEDURAL_CONTEXT), and both providers see a GENERAL BACKGROUND / UNSURE flag with the passage and
  in the source inventory. A "this incident" label never confirms a source; researchers remain the final check.
- **Search only:** the check still does not run in Search only by default (the Search-only screen says no AI is
  used). New setting `incident_check_in_search_only` (off) lets the owner turn it on; owner to decide.
- **Evidence identity:** the snapshot fingerprint includes a source's background / unsure / different label and the
  background cap only when a background source exists, so evidence without labels keeps its identity.
- **Tested:** offline only (`tests/test_incident_check.py`, 28 checks with a scripted stand-in). Real accuracy unknown:
  measure on the 10 low-coverage cases against the researchers' Drive files (K-81).
## D-080 · 2026-12-04 · Claude web search and web fetch replace Tavily — Accepted (owner decision 2026-12-04: "ok用Claude，写完合并，不用tavily"; merged to main 2026-12-04)
- **Evidence:** review of the 10 lowest-coverage cases of batch "Batch 2026-11-30 20:27": of 54 files in the
  researchers' Drive folders the tool read 19, failed to download 8 and never found 27; several searches drifted to
  the wrong year or to background material. Cost analysis 2026-12-04: a case run once costs about $1.69, search $0.32.
- **Decision:** automatic search uses Claude web search (Anthropic `web_search_20250305`, ONE search per request, model
  `claude-haiku-5-5`). Claude receives the incident (name, place, date, details) and the planned query and may make the
  query more specific; the query it sent is logged. Only the result list (URL, title, page age) is used: the app
  still downloads, extracts and stores every page itself. When our download fails, Claude web fetch
  (`web_fetch_20250910`, one fetch, text capped at 30,000 tokens) reads the page once; the text or PDF it returns is
  stored as an ordinary source marked "read via Claude web fetch". Tavily is no longer chosen automatically (still
  selectable in Settings; its key can stay).
- **Independence (D-036):** search and fetch happen before coding, once per case, and the stored sources are shared by
  both coders; neither coder sees the other's answers. Which tool found or read each source is recorded (search log
  provider, usage rows, the source's `found_via` / content type).
- **Cost rules:** search = $0.01 per search + tokens, fetch = tokens only; real costs come from Anthropic's reply. The
  budget check reserves the worst case first ($0.03 per query, $0.15 per fetch; `config/pricing.json`); a request that
  may already have been billed is never retried and is recorded at the worst case; failed replies are never cached.
  At most 15 Claude fetches per case (all runs; setting `max_claude_fetches_per_case`), and the fetch fallback can be
  switched off (`claude_fetch_fallback`). `WFD_CLAUDE_WEB=0` switches both off; `WFD_CLAUDE_SEARCH_MODEL` changes the model.
- **Not chosen:** OpenAI web search (it does not return page text, so blocked pages stay blocked; its cheapest model's
  search support could not be confirmed); letting Claude search during coding (would break the shared evidence).
- **Tested:** offline only (`tests/test_claude_search.py`, fake Anthropic replies). The first live research run is the
  first real check (K-83).
## D-001 · 2026-09-30 · Stack: Python standard library server + SQLite + no-build HTML/JS — Active
**Decision.** Use `http.server.ThreadingHTTPServer`, SQLite (WAL) and a plain JavaScript single-page interface instead of FastAPI/React.
**Why.** The build environment could not install FastAPI or npm packages; this stack installs with one `pip install` and runs on any machine or container. Easy for a non-developer owner to start (`start.command` / `start.bat`).
**Trade-off.** Single process, one worker thread, no ORM; fine for a small team, not for many concurrent users.

## D-002 · 2026-09-30 · Codebook and workbook authority — Active
**Decision.** The active codebook defines variables, definitions, permitted codes and missing-value rules; the active workbook defines field names and order. The field count is never hard-coded. Schemas are versioned; editing a rule creates a new version.
**Why.** Project requirement; the codebook and workbook will change (v1.3 / v1.7 today).
**Consequence.** Problems are flagged (33 for v1.3 + v1.7), never guessed. Fields without a rule are kept and marked "rule missing".

## D-003 · 2026-09-30 · Blank by default; `-9` only where defined — Active
**Decision.** Unsupported values stay blank (`insufficient_evidence`). A special missing value such as `-9` is accepted only if that variable's codebook entry defines it (7 variables in v1.3).
**Why.** The workbook uses `-9` in many fields where the codebook does not define it; copying that habit would invent codes.

## D-004 · 2026-09-30 · Evidence-first coding with server-side validation — Active
**Decision.** The model receives only retrieved passages and the codebook text for each variable. Every non-blank value must cite passage IDs with verbatim quotes; each multi-select option needs its own evidence. The server rejects invalid codes, unknown IDs, non-verbatim quotes and undefined missing values.
**Why.** "Legal value" is not "supported value"; validation must not depend on trusting the model.

## D-005 · 2026-09-30 · Separate observed failure from cause — Active
**Decision.** The prompt requires coding documented failures regardless of cause uncertainty; causal variables are marked `CAUSAL`; competing explanations produce `disputed` with alternatives kept; generic "technical issue" language establishes no specific cause. No incident-specific rules.
**Why.** Core WFD research-method requirement (e.g. a broadcast demonstrably did not air while software vs operator explanations remain disputed).

## D-006 · 2026-09-30 · Human review is the source of truth — Active
**Decision.** Model suggestions and human values are stored separately with full history, reasons and reviewer names. Reanalysis never overwrites reviewed values. Exports default to reviewed values; unreviewed exports are labeled.

## D-007 · 2026-09-30 · Search is a separate, real service; test fixtures are labeled — Active
**Decision.** Search uses a real API (Tavily now; Brave and SearXNG adapters exist). There is no "model memory" fallback. An offline `TEST-FIXTURE` provider exists only for tests and is labeled in the UI, logs and coverage report.

## D-008 · 2026-09-30 · Derived and administrative fields — Active
**Decision.** `VERSION_ENTRY_DATE`, `WFD_ID`, `INCIDENT_DURATION`, source counts/URLs/type summary, `DATA_EXTRACTION_METHOD`, `RECORD_STATUS`, `REVISION_HISTORY` are generated or calculated with a stated basis and never presented as sourced incident facts. Analyst-comment fields are left to humans.

## D-009 · 2026-09-30 · Hosting on Render with a persistent disk — Active
**Decision.** Render Blueprint: one Docker web service plus a 5 GB disk at `/var/data`. The free plan was rejected (sleeps, no disk → data loss).
**Cost.** $7/month (`0.5c-512mb`) + $1.25/month disk, plus usage-based Tavily and Anthropic.

## D-010 · 2026-09-30 · Login model — Active
**Decision.** One shared team password (`WFD_PASSWORD`) plus a reviewer name recorded in history; signed HttpOnly cookie; the server refuses to listen publicly without a password.
**Why.** Small team, minimal setup. **Limitation:** no per-user permissions.

## D-011 · 2026-10-01 · Per-case dollar budget; approval raises to an explicit amount — Active
**Decision.** The budget (default $3) covers model + search spending summed across **all runs of a case**. If a run's worst-case estimate exceeds the remaining budget, the run pauses; approving sets the case budget to spent + worst-case estimate, logged with the reviewer's name. The cap is never removed.
**Why.** Audit found the earlier per-run budget and "approve = unlimited" behavior. Project rule.

## D-012 · 2026-10-01 · Retry policy for paid APIs — Active
**Decision.** Retry only when the request surely was not processed (HTTP 429, 529, connection failures). Read timeouts and 5xx are not retried and are counted against the budget at worst case. Two consecutive identical 4xx errors stop the run.
**Why.** Retrying a request that the provider may already have processed can charge twice.

## D-013 · 2026-10-01 · Tavily counted in the dollar budget — Active
**Decision.** Count each Tavily request at $0.016 (advanced search = 2 credits × $0.008 pay-as-you-go), checked before every query.
**Why.** Search spending was previously not counted. Deliberately conservative: requests within free monthly credits actually cost $0.

## D-014 · 2026-10-01 · Never cache incomplete model replies — Active
**Decision.** Only complete, parseable replies are cached. Replies cut off at the output limit or unreadable replies are reported and re-attempted on the next analysis.

## D-015 · 2026-10-01 · Blueprint uses Tavily only; plan id `0.5c-512mb` — Active
**Decision.** Removed the `BRAVE_API_KEY` prompt from `render.yaml`; renamed plan `starter` → `0.5c-512mb` (same size and price; Render's current id).

## D-016 · 2026-10-01 · Lockout keyed on Cloudflare client address + site-wide limit — Active
**Decision.** Use `CF-Connecting-IP` / `True-Client-IP` (Render sits behind Cloudflare); never trust the first `X-Forwarded-For` entry; add a site-wide limit (40 failures / 15 min) as backstop.
**Caveat.** The header behavior comes from a third-party report, not Render documentation.

## D-017 · 2026-10-01 · No `temperature` parameter for Claude — Active
**Decision.** Do not send `temperature`; `claude-sonnet-5-5` rejects it ("temperature is deprecated for this model"). Found in the first live run (all 16 calls rejected, no charge).

## D-018 · 2026-10-01 · In-page confirmations instead of browser popups — Active
**Decision.** Replace `window.confirm()`/`prompt()` with in-page dialogs and show all errors.
**Why.** The owner's browser blocks popups, which made Re-analyze silently do nothing.

## D-019 · 2026-10-01 · Repository is the project memory — Active
**Decision.** Keep durable project knowledge in `CLAUDE.md`, `PROJECT_SPEC.md`, `ARCHITECTURE.md`, `DECISIONS.md`, `TEST_PLAN.md`, `CHANGELOG.md`, `KNOWN_ISSUES.md`, `DEPLOY.md` so future sessions don't depend on chat history.
**Note.** This documentation was committed to branch `docs/project-memory`, not `main`, because pushing to `main` triggers a production deploy and the owner asked not to deploy in this task.

## D-020 · 2026-10-01 · Keep auto-deploy; approval required before every push to `main` — Active
**Decision (owner chose option 2).** Render keeps auto-deploying every push to `main`. Because a push to `main` is a production deploy, Claude must ask the owner and get explicit approval **before every push or merge to `main`**, stating what will go live and the expected 1–2 minutes of downtime. All other work goes on branches.
**Why.** Keeps deploys simple (no manual Render step) while satisfying the rule "do not deploy unless the user explicitly requests deployment".
**Rejected.** Option 1, turning off auto-deploy (`autoDeployTrigger: off`) and deploying manually from Render.
**Note.** Approval for one push does not carry over to later pushes.

## D-021 · Partly decided (2026-10-01, see D-027) · Per-case caps on model attempts and search requests
**Question.** Project rule asks for server-side per-case limits on model attempts and search requests. Today only the dollar budget is per case; query count (`max_queries` = 40) is per run, and model attempts are bounded by batching and the dollar budget.
**Proposal.** Add `max_model_attempts_per_case` and `max_search_requests_per_case`, counted from the `usage` table across all runs, including retries and possibly-billed failures.

## D-022 · 2026-10-01 · Larger output allowance per variable — Active (deployed `c57214a`)
**Decision.** Output allowance per call = 1,500 + 1,200 tokens per variable (ceiling 16,000), at most 12 variables per call.
**Why.** At 600 + 450 per variable, 9 of 16 live batches were cut off. A cut-off reply is billed in full and thrown away, while a generous limit costs nothing extra on a complete reply (only tokens produced are billed); it only raises the worst-case reserve checked against the case budget.
**Not chosen.** Shortening the required evidence (fewer quotes, no counter-evidence) — that would weaken traceability and conflicting-evidence handling.

## D-023 · 2026-10-01 · OpenAI as a second provider via the official SDK and Responses API — Active (branch, not deployed)
**Decision.** Add OpenAI through the official `openai` Python SDK (≥3.23) and the Responses API with Structured Outputs
(strict JSON Schema). Model from `OPENAI_MODEL` (default `gpt-6.1-sol`, confirmed in OpenAI's model docs 2026-10-01;
whether the owner's API project can use it is checked live, for free, before the first paid call). Key only from
`OPENAI_API_KEY`. `store=false`; no `temperature`.
**Why.** Requested by the owner; Structured Outputs lets the codebook's codes be enforced as enums, while the same
server validator still checks every value, quote and passage id for both providers.
**Not chosen.** Chat Completions; reusing the old OpenAI-compatible adapter for OpenAI itself. That adapter is kept,
unchanged, as provider `openai_compatible` when `OPENAI_BASE_URL` is set (local models).

## D-024 · 2026-10-01 · Operating modes; default unchanged — Active (branch)
**Decision.** Modes `single` (default: original behavior — one provider via `model_provider`, Claude first),
`anthropic_only`, `openai_only`, `dual_independent`, `anthropic_primary_openai_review`, `openai_primary_anthropic_review`.
A second provider never starts because a key exists; a mode must be chosen. Search/fetch run once per case; providers
receive identical prompts built from one evidence preparation. Independent coders never see each other's output; a
reviewer does and is labelled "not independent". Agreement is not verification: disagreement (or an invalid output)
routes the variable to human review, blocks a plain "accept" (a specific provider's suggestion must be chosen) and
blocks unreviewed export of that value.

## D-025 · 2026-10-01 · Never cache a reply that contains invalid items (all providers) — Active (branch)
**Decision.** A model reply is cached only if it is complete, readable, schema-valid (OpenAI) and every item passes
server validation. Previously a complete Claude reply was cached even when some items failed validation.
**Why.** Owner requirement: invalid codebook values / schema-noncompliant replies must not be cached.
**Trade-off.** Re-analysis re-sends (and re-pays for) batches whose reply had an invalid item, instead of reproducing
the same invalid result for free. Valid batches are still reused.

## D-026 · 2026-10-01 · Cache key v2; old Claude cache entries reused read-only — Active (branch)
**Decision.** Key = hash of provider, model, prompt version + exact prompt text, codebook version, variable set,
evidence hash (ids + text), response-schema version + hash, generation settings (e.g. reasoning effort) and role. The
output-token limit is not part of the key: only complete replies are cached, and a complete reply does not depend on
the limit. Old `llm:` keys (model + Claude system prompt + prompt) are still read for Claude only, so existing cached
replies are reused without re-billing.

## D-027 · 2026-10-01 · Per-case model-attempt caps and an OpenAI budget — Active (branch)
**Decision.** New append-only `model_calls` ledger records every request sent (incl. 429/connection retries) with
tokens, reasoning tokens, request id and status. Server-side checks before every request: combined budget
(`budget_usd`), `openai_budget_usd` ($3), `max_openai_attempts_per_case` (50), `max_model_attempts_per_case` (100).
Usage rows from before the ledger count as one attempt each. Approval raises each limit to the explicit value needed.
**Still pending (rest of D-021).** A per-case cap on search requests (today `max_queries` is per run).

## D-028 · 2026-10-01 · OpenAI output allowance includes a reasoning reserve — Active (branch, needs live calibration)
**Decision.** `max_output_tokens` = min(`openai_max_output_tokens` 32,000, `openai_reasoning_reserve_tokens` 16,000 +
1,500 + 1,200 per variable). Reasoning effort `medium` (OpenAI's default for `gpt-6.1-sol`), configurable.
**Why.** OpenAI bills reasoning tokens as output and counts them against `max_output_tokens`; a reply cut off there is
billed and discarded. The reserve only raises the worst-case figure checked against budgets.
**To revisit** after the first live runs, using the logged reasoning/output tokens per batch.

## D-029 · 2026-10-01 · Configuration errors stop immediately — Active (branch)
**Decision.** Unknown/unavailable model, rejected key, missing permission and exhausted quota are configuration errors:
never retried; a job pauses with a plain message before estimating or spending. Claude 401/403/404 follow the same rule.

## D-030 · 2026-10-01 · Stop and resume each provider independently — Active (branch)
**Decision.** Per job and provider, a stop flag (`provider_controls`) is checked before every batch. Providers in one job
run one after another (Claude first in dual mode), on one shared evidence preparation. Stopping a provider: its batches
not yet sent are recorded as `stopped` (no request, no cost; `model_calls` status `stopped`); a request already sent
cannot be recalled — it finishes, is billed and is kept; completed and cached results stay; the other provider is not
affected (if it has not started yet, it still runs). Resume: if the stop has not taken effect, the flag is withdrawn;
otherwise a follow-up job codes only that provider's stopped variables in the same comparison group (other results are
not re-sent). The job-level Cancel still stops everything.
**Not chosen.** Running both providers in parallel threads: faster, but needs budget reservations to keep the combined
budget strict under concurrency, and SQLite writes from two threads; not worth the risk for this release.

## D-031 · 2026-10-01 · Review table shows one column per provider — Active (branch)
**Decision.** Columns `# | Variable | Claude suggestion | OpenAI suggestion | Human final | Comparison | Review status`.
Each provider column = that provider's latest result across all runs (rows before OpenAI support are Claude's). A run
of one provider never replaces the other's column. A `stopped` row never hides that provider's earlier completed
value (shown with a "latest run stopped" note). Comparison is labelled independent, reviewer (not independent) or
separate runs (evidence may differ). Human final is `reviews` only; no model run writes to it.

## D-032 · 2026-10-01 · Bulk confirmation of independent model agreement — Active (deployed `66f53f8`); separate-runs rule amended by D-035 (merged 2026-10-02)
**Decision.** Model agreement never becomes a final value by itself. Variables meeting all eligibility rules are
offered in a confirmation dialog; only the variables the reviewer leaves checked, and that are still eligible at write
time, receive a Human final (`reviews.action = accepted`, `method = bulk_independent_agreement`) with a full audit row
in `bulk_confirmations`. Eligibility: same dual-independent run (same `group_id`, both role `independent`); same
recorded prompt version, codebook version and batch evidence fingerprint; both `suggested`, validated, non-blank, no
counter-evidence, not stale; normalized values equal (code sets, numbers, ISO dates); field type categorical, numeric,
date, or open list with only codebook-listed options (free text, admin, generated, derived never); no review of any
kind (accepted, edited, cleared or deferred). Two blanks = "Both insufficient". Undo/correction = the normal Reset /
Edit actions; re-analysis never writes to Human final.
**Owner choices (2026-10-01):** only the same dual-independent run qualifies (separate runs never); open lists only
with listed options; a deferred review excludes the variable.

## D-033 · 2026-10-02 · Stay responsive under load; never auto-restart an interrupted job — Proposed (branch `fix/health-under-load`, on `main` (checked 2026-12-10))
**Context.** 2026-10-01 ~11:45 pm (dual-mode test): while the server prepared one re-analysis, Render's health check
(`/healthz`, 5 s timeout) failed repeatedly, Render restarted the service (502 for visitors), and on startup the code
re-queued the running job, which repeated the heavy work. Logs show a 45 s gap between two steps that take ~0.3 s
locally. Cause (confirmed on Render 2026-10-02: 32 host CPUs, 0.5-CPU quota, OpenMP/OpenBLAS pools of 32 threads, 1,682 throttled periods): numerical libraries (OpenBLAS/OpenMP via numpy/scikit-learn)
start one thread per CPU of the whole host machine; on a 0.5-CPU plan these threads use up the CPU allowance and the
kernel pauses the whole process, including the thread that answers the health check. The evidence index (BM25 + LSA)
was also rebuilt for every cost estimate, the gap check and the run itself.
**Decision.** (1) Limit native thread pools to 1 (`app/__init__.py` before numpy loads, and Dockerfile `ENV`;
override with `WFD_NATIVE_THREADS`). (2) Build the evidence index once per case and evidence set, share it, rebuild
automatically when passages change (`retrieval.get_index`). (3) Run the background worker at lower CPU priority
(nice 10) than web requests. (4) After a restart, a job that was running is **paused** (`needs_input`,
`awaiting = interrupted`) and only continues when the owner clicks Resume; a job being cancelled ends cancelled.
(5) Every model request is written to `model_calls` with status `sending` and its worst-case cost **before** it is
sent; at startup any `sending` row becomes `interrupted_possibly_billed` and a worst-case `usage` row is added, so a
request cut off by a crash still counts toward the case budget and attempt limits.
**Not chosen (yet).** A larger instance or a separate worker service would also isolate the web server from heavy
work, but costs money; revisit only if the problem recurs after this fix (needs owner approval).

## D-034 · 2026-10-02 · Default case budget raised from $3 to $5 — Active (branch `feature/budget-default-5`, on `main` (checked 2026-12-10))
**Decision (owner approved 2026-10-02).** `budget_usd` default = $5.00 per case (model + search, all runs). The OpenAI
sub-budget stays $3 and the attempt caps are unchanged. The cap remains a finite number; approval still raises it only
to an explicit amount (D-011).
**Why.** At $3, most OpenAI and dual runs paused for approval before starting (worst case ≈ $2.5 / $3.5, K-28). The
team uses Tavily, which is counted at $0.016 per request, so search spend is already inside this cap. $5 matches the
per-case cap in the owner's budget plan (estimated typical cost $1.5–3 per case, unmeasured).
**Scope.** Only the shipped default changes. Settings are layered: shipped default → team defaults saved on the
Settings page (database) → each case's own settings. Existing cases keep the budget stored with them, and if team
defaults were saved with $3, new cases keep using $3 until that value is changed on the Settings page.
**Not chosen.** Raising the OpenAI sub-budget or attempt caps (not requested; dual worst case fits under $5).

## D-035 · 2026-10-02 · Agreement from separate runs can be bulk-confirmed, with a warning — Active, RETAINED (owner 2026-10-05); refined by D-036 into matched-version vs cross-version classes
**Context.** Owner (2026-10-02): the Marshall Fire case has Claude results from an earlier run and OpenAI results from a
later OpenAI-only run; equal values were shown as "Agreement from separate runs — not eligible". Owner asked that
separate runs not block bulk confirmation. This **changes the owner choice recorded in D-032** ("only the same
dual-independent run qualifies").
**Decision (owner chose the recommended options).** Equal values from separate runs get status
`eligible_separate_runs` ("Agreement from separate runs — eligible (check evidence)"). In the confirmation dialog they
are **unticked by default** and show a warning; the reviewer must tick each one. Core checks still block: same codebook
version; both `suggested` and validated with evidence; no counter-evidence; not stale; eligible field type (open list only
with codebook-listed options; never free text); no review of any kind; reviewer mode (one model saw the other) still
never qualifies. Prompt-version and evidence-fingerprint differences (old Claude runs recorded neither) become
warnings, not blocks. Confirmations are written with `method = bulk_separate_run_agreement`; the reason, audit row
(`group_id = "separate runs <claude run> + <openai run>"`, both prompt versions) and Excel export
("human-approved model agreement, separate runs (bulk)") say so. Same-run rules are unchanged.
**Risk.** Two models may have seen different evidence or prompts; agreement is weaker evidence than in a
dual-independent run. Mitigated by the unticked default, the warning and the distinct audit method.

## D-036 · 2026-10-05 · Equal independent providers; provider choice on the first form; matched vs cross-version comparison; cache by model-visible input — Active (merged to `main` 2026-10-05 with owner approval)
**D-035 is retained. Cross-version results may be compared and may remain eligible for human bulk confirmation with explicit disclosure. Matched-version and cross-version comparisons must be visually and methodologically distinguished.** (owner, verbatim)
**Owner requirements (2026-10-05).** No primary/secondary/reviewer hierarchy: Claude and OpenAI are equal, independent
providers; the human researcher is the only final decision-maker. Research belongs to the case (searched, fetched,
deduplicated, indexed once); providers only interpret it. First form offers Claude only / OpenAI only / Claude + OpenAI —
independent comparison. Cache identity must not depend on role labels (K-40).
**Decision.**
1. *Versions.* `evidence_snapshots` = fingerprint of every eligible passage (id + text), eligible sources (content hash,
   excluded state), codebook, retrieval settings; it also stores each passage's text hash so differences can be listed.
   `analysis_specs` = prompt version, hash of the shared coding rules, response-schema version, batching, codebook
   (provider wire formatting excluded). New runs/suggestions/model calls record both, plus `interpretation`,
   `generated_at` and, for cache reuse, `cache_source_run_id`.
2. *Roles.* All new runs are `independent`; cross-model review (one model sees the other's answer) is refused for new
   runs; historical rows read as `cross_model_review` (derived at read time, never rewritten) and never count as
   independent agreement.
3. *No preferred provider.* Two results → neutral combined view (agreed value or blank), never one provider's row.
4. *Two comparison classes.*
   - **Matched version** — both independent, same evidence snapshot (includes codebook) and same analysis version.
     Owner choice: separate runs or validated-cache reuse with identical versions are matched (run dates and cache status
     are shown, never called "same run"). Label "Independent agreement — matched analysis version"; eligible and ticked
     by default; still one explicit human confirmation.
   - **Cross-version** — both independent and valid, but evidence, codebook, prompt or analysis version differ or were not
     recorded. Labels "Cross-version agreement — review version differences" / "Cross-version disagreement — model and
     input differences may both contribute"; wording "Same suggested value, different analysis versions" / "Results
     differ, but the models also used different analysis inputs". Agreement is eligible (D-035) but NOT ticked; ticking
     shows the owner's warning text and Confirm stays disabled until "I have reviewed the version differences and
     supporting evidence" is ticked; the server refuses without that acknowledgement. Owner choice: a codebook-version
     difference is shown and compared but never bulk-confirmed (the same code may mean different things) — confirm
     individually. Cross-version confirmations keep method `bulk_separate_run_agreement`.
   - Disagreements, invalid, insufficient, stopped, failed or blank results are never eligible.
   - Version-difference panel: both providers' evidence/codebook/prompt/analysis versions, model, original run, generation
     time, cache status, which dimensions differ, sources and passages added/removed/changed.
   - Audit (`bulk_confirmations`): class, differences, warning shown, acknowledgement, both result ids, original runs,
     models, versions (JSON per provider), cache status, the selected variables, user, time.
5. *Cache identity (K-40)* — independent of comparison eligibility and NOT weakened by D-035: key `llm3:` = provider,
   model, exact system+user text (all evidence and variable specs), variable list, evidence fingerprint, codebook, prompt
   version, response-schema version, generation settings; no role. Read-only fallback to `llm2:` keys stored under role
   primary/independent (they hashed the identical prompt text) and to pre-2026-10-01 Claude keys. Different evidence or
   prompt input is never answered from cache; both results are kept and compared under the cross-version rules.
6. *First form.* Radio cards (keyboard accessible), default Claude only when available, disabled options with a plain
   reason, preliminary estimate per mode (one shared search line; unselected provider $0; combined; caps; worst case
   labelled; note when it exceeds a cap), confirmation dialog, free availability check (not billed; cannot detect missing
   credit), refusal when caps cannot cover one worst-case request per provider, mode saved in case settings and job params,
   optional (default ticked) pause after research with the exact estimate before any paid request.
**Deferred:** incremental research (owner, 2026-10-05). When built it must keep old results with their versions, add
results only for affected variables and providers, and classify old-vs-new comparisons by these two classes.

## D-037 · 2026-10-06 · Multi-select values are validated per selection — Active (merged to `main` 2026-10-06 with owner approval)
**Context.** The four-case benchmark found multi-select results with valid per-option evidence rejected as a whole
(`validation_failed`). Causes (reproduced): (1) the validator required a redundant top-level supporting citation for
every non-blank value; (2) any error on one option failed the whole result; (3) a multi-select value given as a JSON
list — which the Claude prompt explicitly allows — was turned into the text "['WEA', 'LOCAL']" and rejected as invalid
codes.
**Decision.** For multi-select values (categorical multi; open lists with several values) each selected code is
validated on its own: kept when it is a codebook code (categorical) and has at least one valid citation marked
"supports" (evidence id actually supplied, quotation found verbatim). No top-level evidence is required when each kept
code has its own; one code with top-level evidence and no option entry is accepted as before. Codes that fail are
rejected and reported; supported codes are kept with the new status `partially_valid` (value = kept codes). A partially
valid result is shown with its own state, always goes to human review, is never bulk-confirmed, never exported as an
unreviewed value, and its reply is not cached (D-025). Validation records `outcome` (valid / partially_valid / invalid),
`reason_codes` and per-selection results in `validation_json`; the raw reply is kept. Structural problems (blank value
with codes in options, non-list evidence/options, non-text values) are `malformed_output` → `validation_failed`, never
"insufficient evidence". Single-select and other field types keep their rules. No schema migration (status is text).
**Limit.** Whether a passage substantively supports a code cannot be checked mechanically; the machine check only
catches citations not marked "supports". Human review remains the safeguard.

## D-038 · 2026-10-06 · Provider-neutral evidence status, separate from validation status — Active (merged to `main` 2026-10-06 with owner approval)
**Context.** Results only had one status mixing "how good is the evidence" with "did the reply pass the server checks".
A value that rests on an inference looked the same as a directly documented one, and two models agreeing on an
inferred value could be bulk-confirmed.
**Decision.** Every model suggestion now carries an **evidence status** reported by the model under shared rules for
both providers: SUPPORTED (evidence directly satisfies the codebook definition), INFERRED (best interpretation, needs an
inference the passages do not establish), AMBIGUOUS (two or more permitted values remain reasonably supported),
INSUFFICIENT (no defensible value), CONFLICTING (credible evidence supports incompatible interpretations). Separately,
a **validation status** (valid / partially_valid / invalid) records the server checks; system/validation errors are never
an evidence status. Stored per suggestion (additive migration `2026-10-06-evidence-status`: `evidence_status`,
`validation_status`, `alternatives_json`, `missing_evidence`) together with value, supporting evidence, counter-evidence,
alternative candidate values (each validated: permitted code + verbatim citation), missing evidence and rationale.
Rules: (1) INFERRED is never exported as an unreviewed value, never used to derive another field and never
bulk-confirmed; (2) INSUFFICIENT always stores a blank value (a proposed value is reported, not kept); AMBIGUOUS and
CONFLICTING keep at most the model's best candidate with status `disputed` (human review); (3) a best candidate may be
given with INFERRED or AMBIGUOUS; (4) human-final values stay in `reviews` and are untouched; (5) agreement never upgrades
an evidence status — bulk confirmation requires both providers SUPPORTED, the combined view shows each provider's own
status; (6) each variable is classified on its own evidence; the prompt says cause uncertainty never makes a documented
failure phenomenon INSUFFICIENT. An unknown evidence status is malformed output (`validation_failed`); a reply without
one is stored as "not recorded", flagged and not cached. Consistency warnings (AMBIGUOUS without alternatives,
CONFLICTING without counter-evidence, a status without a value) are warnings, not validation failures.
**Versioning.** Prompt version `wfd-prompt-2026-10-06`; OpenAI response schema `wfd-batch-v2` (evidence status enum
required). Earlier results — including the cached Claude replies from before October — therefore belong to an earlier
analysis version: they stay visible and comparable as cross-version (D-035/D-036), show evidence status "not recorded",
keep their earlier bulk eligibility with that disclosed, and are never rewritten. Re-analysing a variable after this
change sends new (paid) requests; there is no cache to reuse for the new version.
**Limit.** The evidence status is the model's own judgement under the rules; the server checks its consistency and the
citations, not whether the inference is sound. Human review remains the safeguard.


## D-039 · 2026-10-06 · Missing values: implement only what codebook v1.3 states; the rest goes to the PI team — Active (merged to `main` 2026-11-13 with owner approval; PI-M1…M3 decided by the owner 2026-11-12; PI-M4…M11 open)
**Context.** The benchmark showed disagreement on TRANSMISSION_LATENCY, DELIVERY_COVERAGE, POPULATION_AFFECTED_ESTIMATE,
HARM_LOSS_INDICATORS, MESSAGE_DISSEMINATION_TIME, END_DATE and INCIDENT_DURATION, and the workbook uses `-9` in many
variables whose codebook entry does not define it. An audit of all 82 workbook columns against the codebook and the code
(`docs/missingness/missingness_audit.csv` / `.json`, `tools/missingness_audit.py`) found: `-9` is defined for 7 variables;
the workbook uses it in 21 others; the codebook has no general missing-data policy (Appendix II's "missing data"
guidance is not written); and a numeric field without `-9` (e.g. MESSAGE_CHARACTERISTICS_LENGTH) accepted `-9` as the
number minus nine.
**Decision (implemented, codebook-stated rules only).** (1) Model suggestions may use `-9` only where the variable's own
entry defines it — now also enforced for numeric, date, text and open-list variables (reason `missing_code_not_defined`;
"-9.0" is treated as "-9"). (2) A dash or "N/A" placeholder is blank (codebook: LAT/LONG and CITY_OR_TOWN "leave blank").
(3) The codebook's own wording for `-9` is kept (e.g. TRANSMISSION_LATENCY "unknown or inapplicable") for schemas loaded
after this change. (4) Workbook `-9` and placeholders where the codebook defines none are flagged on the Schema page and
never added to the allowed values. (5) Codebook consistency rules are checked on human-final values and shown as review
flags (never changing a value): UNCERTAINTY_FLAG = 1 requires UNCERTAINTY_TYPE; blank LAT/LONG requires
GEOCODE_SPECIFICITY = 0; INCIDENT_DURATION = (END_DATE – EVENT_DATE) + 1; a researcher's `-9` where the codebook defines
none is kept but flagged. (6) INCIDENT_DURATION is never derived from a missing or reversed date (blank, never `-9`).
**Not decided (PI-M1 … PI-M11, `docs/missingness/PI_DECISIONS_missingness.md`).** Whether `-9 = Unknown` may be
suggested from silence in the retrieved passages; separating unknown from not applicable; historical `-9`/placeholders;
"absence" codes such as PERCEIVED_TIMELINESS 3; END_DATE when undocumented; INCIDENT_DURATION history; UNCERTAINTY_TYPE
for flag 0; nonuse-case message variables; DELIVERY_COVERAGE format; POPULATION_AFFECTED_ESTIMATE scope;
HARM_LOSS_INDICATORS type and attribution. Current behaviour stays until the team decides.
**Owner decisions 2026-11-12 (project owner, final; PI-M1, PI-M2, PI-M3).** (M1) `-9` means "not mentioned in the
sources we read" or "not applicable". For the 7 variables whose entry defines `-9`, the assistant may suggest `-9` =
Unknown when its passages do not mention the information: the reply must mark it INSUFFICIENT (no citation needed); the
value is then kept as a suggestion with status INSUFFICIENT — a deliberate, narrow exception to D-038 rule 2 — that
always needs human review, is never exported unreviewed and is never bulk-confirmable. `-9` = Not applicable is a finding
about the case and needs a cited passage. (M2) One `-9` is kept; every model `-9` must begin its rationale with
"Unknown:" or "Not applicable:" (server check, reason `missing_reason_not_stated`); the meaning is shown in the review
workbench and in the Excel export ("-9 reason" columns; Case_Row unchanged). Rows saved earlier show "not stated" (read
only). (M3) Historical `-9` and placeholders are kept as recorded; no stored data is changed; the assistant still never
suggests `-9` where the codebook does not define it. Prompt version `wfd-prompt-2026-11-12` (new analyses do not reuse
replies cached under earlier prompts).
**Owner decision 2026-11-13 (final; PI-M4 option c; merged to `main` 2026-11-13 with owner approval).** For 7 variables the codebook's own
"nothing documented" code may be suggested from silence in the passages (INSUFFICIENT, no citation, rationale beginning
"Not documented:", review-only, never exported unreviewed or bulk-confirmable): PERCEIVED_TIMELINESS 3,
PERCEIVED_MESSAGE_CLARITY 3, TRAINING_AND_PROCEDURAL_CONTEXT 0, MESSAGE_ARCHIVAL_STATUS 0, MESSAGE_RECEPTION_DOCUMENTATION 5,
COMMUNITY_FEEDBACK_MECHANISM 0, POLICY_OR_ADMINISTRATIVE_ACTIONS 7 (alone). Facts about the case (INTERAGENCY 0,
COMMUNICATION_ACCESS 6, POPULATION_RESPONSE 6, MEDIA 5) still need a citation; high-risk codes (FAILURE_SEVERITY material
0, EQUITY 0, TRUST 0) and the definitions under discussion (ACCESSIBILITY_ATTRIBUTES 0/3, REPORTED_OUTCOMES 7) stay
blank unless cited. The list lives in `validator.ABSENCE_FROM_SILENCE`, guarded by the codebook label. Prompt
`wfd-prompt-2026-11-13`. Still open: those two definitions and PI-M5 … PI-M11.

## D-040 · 2026-10-29 · Visual polish and "research instrument" theme — Active (merged to `main` 2026-10-29 with owner approval)
**Decision.** The interface gets a restrained "research instrument / data console" look (owner request 2026-10-29):
one-line button and tag text, hover/press/focus feedback, signal-wave mark, dot-grid background, cyan accents, LED-style
status dots, terminal-style run log, and an opt-in dark theme. Light stays the default because long evidence passages are
easier to read on light; the dark choice is stored only in the browser. **Constraints kept:** presentation only — no
change to payloads, settings keys/values, stored data, cache, costs, exports or coding rules; result-state colours stay
distinct (never confuse "not run", "no supported value", stopped, failed, invalid); no external fonts or scripts (CSP
`default-src 'self'`); animation stops under the system "reduce motion" setting. Full list: `docs/visual_polish.md`.

## D-041 · 2026-11-13 · Sources tab ordering and a wider Review variable column — Active (merged to `main` 2026-11-13 with owner approval)
**Decision.** (owner request 2026-11-13) The Sources tab gets a "Sort by" choice: **Type priority** (default — AAR,
then government / regulatory, legislative, academic / NGO, media, unknown; longer sources first inside a type),
**Length** (page count, then passage count for sources without pages — only PDFs have pages), and **Order found**
(the previous order, by S number). The type order mirrors `research.TYPE_PRIORITY`. On the Review page the variable
column is wider on desktop screens and the table side of the workbench takes more of the width (2.2 : 1 instead of
1.75 : 1), so most variable names stay on one line. **Constraints kept:** display only — the API still returns sources
by id; S numbers, stored rows, evidence retrieval, prompts, cache keys, costs and exports are unchanged; the sort choice
is stored only in the browser (`localStorage` `wfd_src_sort`). Variable names still break only after an underscore
(D-040). **Not changed:** the automatic source type. It is a keyword rule, so a news article *about* an after-action
report is typed `aar` and sorts first until a researcher corrects it in the Type box (K-57).
**Follow-up 2026-11-13 (owner request; branch `fix/review-no-hscroll`, merged to `main` 2026-11-13 with owner approval).** The Review
table must not scroll sideways on a computer screen; all seven columns stay visible. So the variable column width is a
preference (240 px) instead of a minimum, long tags inside cells wrap, and between 1001 and 1240 px the detail panel
sits below the table. Phones keep sideways scrolling with the pinned variable column.

## D-042 · 2026-11-13 · Skip a source that was being read when the server stopped — Active (merged to `main` 2026-11-13 with owner approval)
**Decision.** Record the URL being fetched in the job state before reading it. At startup recovery, a job that was
reading a URL is paused as before (D-033) and that URL is stored as a failed source with a plain reason, so Resume
does not read it again. It is never retried automatically; the owner can add its text manually.
**Why.** Without this, a source that stops the server is read again first on every Resume (owner report 2026-11-13).
A restart from a deploy can also mark an innocent source as skipped; that costs at most one source, which is visible
in the run log and Sources tab, against an endless pause loop.
**Not done here.** Reading PDFs in a separate memory-limited process (so one file cannot stop the server) — larger
change, proposed only if the crash is confirmed to be memory.

## D-043 · 2026-11-13 · Search expansion without a model: local language and keyword discovery — Active (merged to `main` 2026-11-13 with owner approval)
**Decision (owner, 2026-11-13).** From the name, approximate date and location alone the app should find sources
beyond the U.S.-oriented templates. (1) Detect the country and language from the location and add local-language,
official-domain and warning-system queries. (2) Discover keywords statistically (no model; owner chose the free
option) from first-round results that match the incident and search them automatically (owner chose automatic, shown
in the log). (3) Search user aliases. (4) Do not quote long descriptive names.
**Rules kept.** Keywords are search leads only, never evidence (D-007). Query and budget limits unchanged.
**Why statistical, not Claude.** Free and reproducible; a model step can be added later if results are too thin.
**Scope limit.** U.S. cases keep exact word matching for relevance, so verified U.S. behaviour does not change except
that aliases are searched, long names are unquoted, and discovery queries are added.
**Risks.** Hand-made word lists may be imperfect (only affects what is searched); discovered keywords can drift to a
neighbouring topic (mitigated: only results that already match the incident, at least two websites); more Tavily
credits per case.

## D-044 · 2026-11-13 · The reading limit can be raised on an existing case — Active (merged to `main` 2026-11-13 with owner approval)
**Decision (owner request 2026-11-13).** `max_fetch` stays a per-case total across all runs, and it becomes an
explicit per-case limit that can be raised or lowered (1–300) from the Re-run research dialog; every change is
recorded with who and why (like the other per-case limits, D-011).
**Why.** A re-run on a case at its limit spent search credits without reading new pages; the owner otherwise had to
create a new case.
**Ceiling 300.** More pages mean more memory on the 512 MB server (K-17) and higher later coding cost.

## D-045 · 2026-11-13 · "Search only" and "Search & analyze" run modes — Active (merged to `main` 2026-11-13 with owner approval)
**Decision (owner request after the AlertHub demonstration).** The Research form offers two mutually exclusive modes,
default **Search only**. Search only runs the existing search and retrieval stages and stops; Search & analyze is the
existing full pipeline. Sources can be viewed and exported in both, and analysis can be started later.
**Boundary.** Search only includes identity check, searches with D-043 expansion, fetch/extraction, de-duplication,
relevance screening (word match on name/place/year, no AI), source-type ranking and passages. It excludes the codebook
evidence-gap check and its follow-up searches (both organised around coding variables) and all model coding. It is not
necessarily free: searches use Tavily credits (counted in the case budget). Continuing later uses Re-analyze on the
sources already read (no new search; no gap-driven follow-up).
**Ranking.** Unchanged and already equal to the requested order: after-action reports; government / regulatory;
legislative; academic / technical (ngo_technical); news; other (`research.TYPE_PRIORITY`, D-041). Type comes from an
address/title heuristic and is a sorting signal, not proof of accuracy.
**Selection.** "Select" uses the existing per-source Exclude / Include; the export lists kept sources by default.
Excluding also removes a source from later analysis (same meaning as before).
**Change to D-036 (needs owner confirmation, K-60).** The spec says Search & analyze must not ask again after retrieval;
the optional "pause after research" box therefore defaults to unticked (was ticked). Caps still pause.
**Compatibility.** `run_mode` is stored in case settings; absent → full pipeline, so existing cases and API clients are
unchanged. Additive migration `2026-11-13-search-only` adds `sources.language` and `sources.job_id` only.
**Statuses (spec §8).** Search and analysis statuses are derived from existing jobs, sources and runs rather than
stored, so old cases get them without migration. A finished Search only task is search complete/partial + analysis
"not requested" — a success.
**Not analyzed (spec §8).** In a case with no analysis run, a variable without a suggestion is "Not analyzed", never
"Insufficient evidence". (Failed model calls keep their existing handling — K-64.)
**Selection and snapshots (spec §6).** No new snapshot mechanism: the D-036 evidence snapshot already freezes the
eligible sources, content hashes and selection state per run and is loaded once at the start of coding. "Analyze selected
sources" = Re-analyze on usable selected text; it does not run gap-driven follow-up retrieval (that stays inside
Search & analyze). Deselecting a source that a finished run cited marks those suggestions stale (existing behaviour);
the run's evidence is unchanged.
**Re-run provider choice (K-61, fixed before merge).** Choosing Search & analyze in the Re-run research dialog asks for
the coding provider(s), validated like the first form.
**Usable evidence.** Analysis requires at least one passage from a read, selected, non-duplicate, non-irrelevant source;
otherwise no job (API) and no coding call (pipeline).

## D-047 · 2026-11-24 · Per-code evidence status for multi-select variables — Active (merged to `main` 2026-11-25 with owner approval)
**Context (owner finding, Palisade Fires, POPULATION_RESPONSE_OBSERVED).** The evidence status (D-038) is one per
variable. In a multi-select variable a model can be sure of some codes and unsure of one: Claude explained in
"unresolved" why code 1 (confusion) rests on weak evidence while codes 4 and 5 are well documented, but it could only
label the whole variable. When both models returned 1, 4, 5 the comparison treated the equal code sets as agreement,
so the one code that most needed a reviewer's eye was hidden in free text.
**Decision.** For multi-select variables each selected code in `options` also carries a **code evidence status**:
SUPPORTED, INFERRED or CONFLICTING (same meanings, judged for that code alone; AMBIGUOUS / INSUFFICIENT describe a whole
variable and are not used per code — a code without a defensible basis is not selected). Rules:
(1) the variable's status must be no stronger than its weakest kept code — if it is (e.g. variable SUPPORTED, code 1
INFERRED) that is a consistency warning, the variable needs human review, and no status is ever rewritten or upgraded;
(2) a kept code that is not SUPPORTED (or has no status) makes the variable need human review: never exported as an
unreviewed value, never used to derive another field, never bulk-confirmed — even when both providers chose the same
codes; (3) when both providers chose the same codes but a code is not SUPPORTED by both, the comparison is
**"Same codes — some uncertain"** (`uncertain_codes`), naming each such code with both providers' statuses, and the
variable goes to Pending review; (4) a new-version reply that omits a per-code status, or gives an unknown one, is kept
and shown with the code as "not recorded", flagged, and not cached (like a missing variable status, D-038); it is never a
validation failure; (5) rejected codes (D-037) have no status; single-select variables are unchanged.
**Where.** Prompt rule 3 and both reply formats (`PROMPT_VERSION` `wfd-prompt-2026-11-24`); OpenAI strict schema
`wfd-batch-v3` (options require `evidence_status` ∈ the three); `validator.py` stores each kept code's status in
`validation_json.selections`; `evidence_status.py` (`code_statuses`, `uncertain_codes`, consistency checks,
`review_required`); `coding.compare_pair` (`uncertain_codes`); `agreement.py` (rule 8, status `uncertain_codes`);
`export.py` (Pending category, "Code evidence status" column in Provider_Suggestions); `web/app.js` (an uncertain code
is marked in the cell, e.g. `1?` for INFERRED and `1!` for CONFLICTING, with a tooltip; detail panel lists the status per
code for each provider). No database migration (stored inside `validation_json`).
**Versioning and cost.** New analysis version: earlier results stay visible and comparable as cross-version (D-035/
D-036), show no per-code statuses and keep the variable-level rules; no cached reply is reused for the new version, so
re-analysing a case sends new (paid) requests. Extra output is small (about 10 tokens per selected code); output
allowances are unchanged.
**Limit.** The per-code status is the model's own judgement; the server checks its form and consistency, not whether
the inference is sound. Human review remains the safeguard.
## D-046 · 2026-11-24 · Record Claude's thinking tokens — Active (merged to `main` 2026-11-24 with owner approval)
**Context.** Live ledger check (owner, 2026-11-24, case 13): Claude's billed `output_tokens` per batch were about
2.5–3× the size of the visible JSON reply on large batches and about 1.4–2× on small ones. The most likely reason is
that `claude-sonnet-5-5` already thinks adaptively before answering, even though the app never sends a `thinking`
parameter. The app could not show this: `AnthropicClient.complete` kept only the text blocks and the total
`output_tokens`, so Claude's `reasoning_tokens` were always empty while OpenAI's were recorded. This matters for the
provider comparison (is the SUPPORTED vs INFERRED difference about thinking or about model calibration?) and for output
headroom (thinking counts against `max_tokens`).
**Decision.** Read `usage.output_tokens_details.thinking_tokens` from each Claude reply and store it in the existing
`reasoning_tokens` columns of `model_calls` and `usage` (the same columns OpenAI uses). Missing or malformed breakdown →
NULL (unknown, never 0). The thinking text itself is never kept.
**What does not change.** The request body (no `thinking` / `output_config` parameter is sent), prompts, generation
settings, cache keys and analysis version — so cached replies stay valid and no re-analysis is needed. Cost math is
unchanged: thinking tokens are already inside `output_tokens`, which stays the billing total. No migration (columns
exist since the OpenAI-provider migration).
**Limit.** Whether the live API reports this breakdown for `claude-sonnet-5-5` is not verified (offline tests use scripted
replies). If it does not, the column stays NULL and nothing else changes. Turning thinking on/off or setting Claude's
effort is a separate, not-yet-decided change (it would alter the analysis version and cost).

## D-048 · 2026-11-25 (revised 2026-11-28) · Claude structured output with one fixed reply schema — Accepted, merged to `main` 2026-11-28 (owner: "merge D-048")
**Context.** GPT's replies are constrained by the strict per-batch schema (D-023); Claude's were JSON written as text,
following instructions only. That asymmetry cost real money (owner check 2026-11-24: call 298, case 11, 5,349 output
tokens, "model reply was not valid JSON"). Anthropic's Messages API supports structured outputs (`output_config.format`,
no beta header).
**Live result that changed the design (2026-11-28, owner-run `tools/claude_schema_live_check`, 4 requests, $0).** The
first version sent Claude a per-batch schema like GPT's (every variable with its own code list). For our largest batch
(12 variables) Anthropic refused both the Claude form (301 properties) and GPT's exact form (196 properties, `$ref`,
passage-id enum) with HTTP 400 "The compiled grammar is too large, which would cause performance issues" — before any
generation, not billed. So neither the per-batch schema nor "option 1" (an identical schema for both models) is
possible on Claude at this batch size. The documented limits (24 optional, 16 union types) were not the problem (we
had 0 and 0); the limit that applies has no published number.
**Decision (owner, 2026-11-28: option A).** Every Claude coding request carries ONE fixed reply schema
(`structured.generic_reply_schema()`, 25 properties, 17 enum values): exactly the `{"results": [...]}` shape Claude
already writes, with every field required, closed objects, and the fixed lists for evidence status, per-code status and
stance — but nothing batch-specific (no variable names, code lists or passage ids). It guarantees a well-formed,
complete reply (the call-298 failure cannot recur) and, being identical for every batch, compiles once and is reused.
Codes, passage ids, verbatim quotes and variable coverage are checked by the server validator, as they always were for
Claude. Claude keeps its existing prompt (`SYSTEM_PROMPT`) and parsing. Stance and status values are compared
case-insensitively (Anthropic does not guarantee enum capitalization). **Safety net:** if Anthropic refuses the schema
itself (HTTP 400 naming the grammar/schema, raised before generation, not billed), the same request is sent once more
without it and the run log says so; other errors are never re-sent. Setting `claude_structured_output` (default on,
Settings) switches it off; off = the earlier request and cache identity exactly.
**What does not change.** `PROMPT_VERSION`, the shared rules, Claude's prompt text, batching → the analysis version is
unchanged, so Claude results stay matched-version with GPT. GPT's schema, prompt and cache keys are untouched. Claude's
cache key changes (generation settings gain `"output": "json_schema"`), so re-analysing a case with Claude sends new
(paid) requests.
**Remaining difference between the providers.** GPT's schema also fixes the allowed codes and passage ids; Claude's does
not (the validator rejects invalid ones after the fact). This affects only whether an invalid code/id is impossible or
rejected — never what enters the data. To state in methods: "Both models were constrained to the same reply structure;
GPT's schema additionally restricted codes and passage ids, which for Claude were enforced by server-side validation."
**Live check 2026-11-28 (owner, Render Shell): PASS** — 1 request, 12 variables, HTTP 200 in 10.2 s, stop end_turn, 4,152 in / 1,533 out tokens, $0.0236, valid JSON with all 12 variables.

## D-049 · 2026-11-28 · PDF tables row by row; single values kept on their valid citations; validation reasons exported — Accepted, merged to `main` 2026-11-28 (owner: "D049 merge to main")
**Context (owner test, Marshall Fire, 2026-11-28; runs 33/34).** 9 of 140 provider results failed server validation
(6 Claude, 3 GPT). The owner read `suggestions.validation_json` in the Render Shell: 7 were "quote not found verbatim",
every one in source S628, the Boulder County Marshall Fire Operational AAR, in its improvement-plan table (passages P40,
P45, P46, P53, P56, P73, P75, P137). Cause: pdfplumber's plain `extract_text()` reads a page line by line, so wrapped
table cells of different columns are interleaved ("…County communication channels Communicatio allowed for information
to be ns Center missed."); both models quoted the sensible reading, which is not in the stored passage. In single-value
fields one such citation voided the whole value even when another citation was valid (ALERT_INITIATION_AUTHORITY = 3 had
a valid S673 citation). The other two: GEOCODE_SPECIFICITY (Claude, only an "alternative" citation) and
HARM_LOSS_INDICATORS (GPT, `>1000`, not a number) — correct rejections. The export did not show why anything failed.
**Decision (owner, 2026-11-28: "do 1234").**
1. **Tables row by row** (`app/ingest.py`, `_page_text_with_tables`): ruled tables detected by pdfplumber are taken out
   of the page text; each row becomes one paragraph `cell | cell | …` with each cell's text word for word; text around
   the tables is read as before, in vertical order. A page without a table gives exactly the old text. The quote check
   ignores `|`, so a quote running across two cells matches. Applies to sources fetched or uploaded from now on;
   sources already stored are not re-read (to benefit, a case's sources must be fetched again, e.g. a new case).
   Changed passage text gives a new evidence version for such a case (D-036), so its analysis is new (paid) work.
   Not handled: tables without ruling lines (pdfplumber does not detect them; text as before).
2. **Single values on their valid citations** (`app/validator.py`): for single-select, number, date, text and single
   open-list values, a citation that fails the mechanical check (passage id not supplied, quote not verbatim, length)
   is dropped and reported; if at least one valid "supports" citation remains, the value is kept as `partially_valid`
   — the same rule multi-select already had (D-037). `partially_valid` always goes to human review, is never exported
   unreviewed and never bulk-confirmed; the batch is not cached. Still `invalid`: no valid supporting citation at all,
   an invented code, a non-number, a bad date, a selected option with no valid support, and every special-value (`-9`)
   reply (unchanged, stricter rule).
3. **Export** (`app/export.py`, Provider_Suggestions): three new columns — "Proposed value (before validation)",
   "Validation reason codes", "Validation errors" — from the stored validation record.
4. **PI question PI-M12** (`docs/missingness/PI_DECISIONS_missingness.md`): GEOCODE_SPECIFICITY describes the precision
   of the coder's LAT/LONG entry, which no source states; whether it should stay source-coded, be derived from LAT/LONG,
   or get the PI-M4 "from silence" treatment. Behaviour unchanged until decided. (`>1000` belongs to PI-M11 / K-51.)
**Unchanged:** prompts, `PROMPT_VERSION`, shared rules, analysis version, cache keys, GPT and Claude request formats.
Existing stored results are not re-validated.

## D-050 · 2026-11-29 · ACCESSIBILITY_ATTRIBUTES: the models read the codebook entry as written; 0 = Not mentioned allowed from silence — Accepted, merged to `main` 2026-11-29 (owner approval)
**Context.** Marshall Fire run 2026-11-29: Claude's `0 = Not mentioned` was rejected (no supporting citation) because
PI-M4 kept ACCESSIBILITY_ATTRIBUTES (0 vs 3) "under discussion — blank unless cited". The owner ran a codebook-only,
forced-choice probe (`tools/codebook_probe.py`, branch `experiment/codebook-probe`, $0.063) on cases 15 Marshall,
6 Texas floods, 10 Hawaii missile alert, 5 Camp Fire. Claude and GPT agreed in all four: 0, 0, 0 for Texas / Hawaii /
Camp Fire (accessibility mentioned only in general terms, not tied to this incident's outcome), 1 for Marshall
(disability limited access to emergency services during the evacuation). Neither chose 3 ("Unknown / no data" read as
"topic relevant, data missing").
**Decision (owner, 2026-11-29).** "Let them interpret it by the codebook, because we do not have a definite answer
either." No added definition of 0 vs 3. The only change: code 0 ("Not mentioned") joins
`validator.ABSENCE_FROM_SILENCE` — when no passage discusses the variable the model may give 0 with evidence status
INSUFFICIENT, no citation, rationale "Not documented:", review-only (never exported unreviewed, never
bulk-confirmed), exactly like the other PI-M4 absence codes. A cited 0, 1, 2 or 3 follows the ordinary rules. A value
is still not forced (blank remains possible).
**Open for the PIs (recorded in PI_DECISIONS_missingness.md).** Whether "outcome" means the warning outcome
(receipt, understanding, action) or the wider response (evacuation, harm) — the Marshall 1 depends on it — and when 3
is meant to be used.
**Effect.** `PROMPT_VERSION` → `wfd-prompt-2026-11-29` (the variable's instructions now carry the Absence-code line),
so new analyses form a new analysis version; earlier results stay visible as cross-version. No migration, no data change.

## D-051 · 2026-11-29 · Embeddings groundwork: shared neural retrieval with recorded cost — Accepted, merged to `main` 2026-11-29 (owner: "merge D-051 to main"); not switched on
**Context.** Production retrieval is BM25 + LSA (not a neural embedding; K-11). Earlier the owner chose ONE shared
retrieval for both coding providers using OpenAI embeddings (D-036 kept: embeddings decide which passages are
retrieved, never who reads them). The existing `EMBEDDING_MODEL` hook broke three rules: its cost was not recorded or
budgeted, query vectors were not cached, and a failure silently fell back to LSA.
**Decision (owner, 2026-11-29: "do the groundwork").** `app/llm/embeddings.py` rewritten: every request writes a
`usage` row (kind `embedding`) under the case at the configured price (`text-embedding-3-small`, $0.02 / 1M tokens,
checked in OpenAI's docs 2026-11-29); no price → nothing sent; a per-case cap `max_embedding_usd_per_case` (default
$0.50, Settings, finite 0–5) is checked before every request; vectors (passages and queries) cached by model + SHA-256
of the text; no automatic retry; possibly billed failures (timeout, 5xx, unreadable reply) recorded at the estimate;
unreadable replies never cached. `app/retrieval.py`: the index carries its case id; a configured embedding that fails
raises `EmbeddingError` (the job stops with the message) instead of quietly using LSA. The retrieval method is already
part of the evidence version, so switching on embeddings gives re-analysed cases a new evidence version.
**Not done.** Not switched on: that needs `EMBEDDING_MODEL=text-embedding-3-small` in Render → Environment (owner
approval; restarts the service). Not checked live. Retrieval quality vs LSA not measured.

## D-052 · 2026-11-29 · Wrong passage ids re-attached when the exact quote is in exactly one batch passage; rejected and corrected citations in the export — Accepted, merged to `main` 2026-11-29 (owner approval)
**Context (owner check 2026-11-29, Marshall Fire case, runs 37/38).** Three results were partially valid (D-049). The
owner's Render-shell queries showed: Claude cited `S752-P22` for a sentence that is in `S762-P22` (one digit off;
S752-P22 was not in that batch); Claude quoted an article's headline, which the app prints in the passage header, not
the passage text; GPT quoted "Communications Center" where the AAR table cell reads "Communicatio ns Center". The
prompt already says "Cite only ids that appear in the evidence list"; GPT's reply schema enforces the ids, Claude's
fixed schema cannot (D-048).
**Decision (owner, 2026-11-29: "1 C").**
1. **Re-attach, never guess** (`app/validator.py`, `_check` / `relocate_quote`): when a citation's id was not sent in
   the batch, or its quote is not in the cited passage, the server looks for the exact quote (same normalisation as
   the verbatim check) in the passages of THAT batch. Found in exactly one passage and at least 30 characters long →
   the citation is moved there, marked `corrected_from`, listed in `corrected_citations`, reason code
   `citation_id_corrected`, a message "citation id corrected: A → B". A value that relies on a corrected citation is
   never plain `valid`: it is `partially_valid` (human review, never exported unreviewed, never bulk-confirmed, batch
   not cached). Found nowhere, in several passages (e.g. syndicated copies), or shorter than 30 characters → rejected
   exactly as before. Codes, numbers, dates and every other rule are unchanged.
2. **Export** (`app/export.py`, Provider_Suggestions): new column "Rejected / corrected citations" — each rejected
   citation with its reason, the id and the exact quote the model wrote, and each correction (wrong id → right id,
   quote). Rejected-citation records now store the id and quote.
**Not done (owner's choice).** "A" (space-insensitive quote matching for words split inside PDF table cells) and the
prompt change (quote only passage text, not the header; ids at both ends of a passage) — the latter would be a new
analysis version.
**Unchanged:** prompts, `PROMPT_VERSION`, analysis version, cache keys, request formats. Stored results are not
re-validated.

## D-053 · 2026-11-29 · Spacing-only quote fallback; news headlines citable for media framing only; header not quotable — Accepted, merged to `main` 2026-11-29 (owner approval)
**Context (owner check 2026-11-29, Marshall Fire runs 37/38; D-052).** GPT quoted "Boulder County Communications
Center" where the AAR table cell reads "Communicatio ns Center" (word split over two lines in a narrow PDF column).
Claude quoted the Colorado Sun headline "Marshall fire evacuation alerts only reached 1 in 5 people", which the app
prints in the passage header but is not passage text — and which differs from the article body ("as few as 1 in 10").
**Decision (owner, 2026-11-29: "do B, and A").**
- **A — spacing only** (`validator.quote_in_passage`): when the normal check fails, compare once more with all spaces
  removed; requires at least 15 non-space characters. Every letter, digit and mark must still match in order.
- **B — headlines for media framing only** (`validator.HEADLINE_VARIABLES = {MEDIA_FRAMING_AND_PUBLIC_RESPONSE}`):
  for that variable a quote may come from the stored title of a source typed `media`, cited with any passage id of
  that source; it is stored as location `headline`, shown with a HEADLINE badge in review and prefixed
  "HEADLINE: " in the Excel Evidence sheet. Every other variable rejects headline quotes (example: DELIVERY_COVERAGE
  must not take "1 in 5" from a headline whose article says 1 in 10). A non-media source's title is not a headline.
  Rationale: for media framing the headline is what is being measured; for factual variables it can mislead.
- **Prompt** (`coding.PROMPT_RULES` rule 2; `field_spec_text`; `passage_block`): the [id] header is not passage text
  and may not be quoted unless a variable's rules say so; media framing's rules say headlines may be quoted (media
  sources only); the header shows titles up to 200 characters (was 90). `PROMPT_VERSION` → `wfd-prompt-2026-11-29b`:
  a new analysis version (earlier results stay visible as cross-version); cache keys change.
- **Source inventory** (owner, 2026-11-29: "加", after comparing Marshall run 37/38: both models coded
  SOURCE_VALIDITY_ASSESSMENT = 2, Claude INFERRED / GPT SUPPORTED; Claude cited the same "54 of 215" sentence from two
  sources as two supports, GPT flagged them as not independent). For `SOURCE_INVENTORY_VARIABLES` =
  {SOURCE_VALIDITY_ASSESSMENT, FAILURE_VERIFICATION_SOURCE}, the batch that contains them gets a SOURCE INVENTORY
  section: every eligible source of the evidence version (id, type, date, title, near-duplicate/syndicated and
  relevance flags; counts; at most 120 listed), identical for both providers. It is context, not quotable evidence:
  codes still need cited passages. The variables' rules say near-duplicate copies and repeated sentences are not
  independent confirmations. Source type, title and duplicate flag are now part of the evidence fingerprint (they are
  shown to the models), so retyping a source gives a new evidence version.
**Not done:** passage ids at both ends of each passage (proposed alongside; not approved).

## D-054 · 2026-11-29 · Progress page shows the retrieval method and embedding cost by phase — Accepted, merged to `main` 2026-11-29 (owner approval)
**Context.** Embeddings were switched on 2026-11-29 (D-051). The Progress page did not show whether the gap check
and coding used embeddings or what they cost (owner, case #16). Embeddings are used only where the evidence index is
built: the evidence-gap check / follow-up (search phase of a full run) and coding; **Search only builds no index and
uses no embeddings.**
**Decision (owner, 2026-11-29).** Every embedding cost row records its job and stage (`embeddings.set_context`, set
by `Ctx.stage` and at job start; usage note "· phase search|coding (stage …)", `job_id` filled). `GET
/api/cases/{id}/job` adds `retrieval`: the configured embedding model, the method of the case's latest evidence version,
this run's embedding requests and cost split into search phase / coding phase, and the case total. The Progress page
shows "Retrieval method" and, when embeddings are configured or were used, "Embeddings (this run)" and "Embeddings
(case total)" — in Research coverage, or on their own for re-analysis runs. Display only: no cost, prompt, version
or data change. Embedding rows recorded before this change have no job id: they count in the case total only.

## D-055 · 2026-11-29 · One follow-up request for variables a complete reply left out — Accepted, merged to `main` 2026-11-29 (owner approval)
**Context (owner, Marshall Fire run 40, 2026-11-29).** All 14 Claude requests were answered normally, but one reply
(batch 8: 3,875 output tokens of which 3,467 thinking) returned only about 400 tokens of answer and left out 11 of its
variables ("Model reply omitted this variable"). The same batch in run 37 was complete. Model replies vary from run to
run; Claude's fixed reply schema (D-048) guarantees well-formed JSON but cannot list which variables must be present.
**Decision (owner, 2026-11-29: "做1").** When a readable, complete reply (not cut off, not refused, valid JSON) omits
variables, the app sends ONE follow-up request containing only those variables, with the same rules and the passages
retrieved for them (`coding.run_coding`: appended to this provider's own batch list; the shared prepared batches used
by the other provider are not changed — D-036). It goes through the same path as every batch: budget and attempt
limits checked first, ledger row, usage row labelled "follow-up for variables omitted by batch N", validation,
caching only if complete and valid. The reply already received is kept (this is not a re-send of a failed request).
At most one follow-up per batch: a variable omitted again is recorded as a model error ("also in the follow-up
request"). No follow-up for cut-off, refused, unreadable or failed replies, when Stop was pressed, or when a limit is
reached (the variable is then "not coded (limit)"). The reply that omitted variables is not cached, as before.
**Effect.** Typically one extra small request (a few cents) when it happens; no prompt, analysis-version or cache-key
change.

## D-056 · 2026-11-29 · New-research form keeps unsent entries — Accepted, merged to `main` 2026-11-30 (owner approval)
**Context (owner).** Typing an incident into the New-research form, opening a case to look something up and coming
back lost everything typed.
**Decision.** `web/app.js` (`renderHome`, `draftStore`): the form saves its entries as they are typed — name,
location, date, aliases, details, links, run mode, coding-provider choice, the pause option, and any limit changed from
its default — in this browser only (localStorage, best effort; memory if storage is unavailable). Returning to the
form restores them with a note "Unsent entries restored" and a "Clear form" button. Limits left at their default are
not stored, so a newer default from Settings (e.g. a higher budget) is shown instead of an old value. The saved
entries are removed when a case is created or with Clear form. Nothing is sent to the server; no cost, data or
version change.

## D-057 · 2026-11-30 · Batch entry of cases; batch groups on the Cases page; Analyze whole batch; batch export — Accepted (owner approval 2026-11-30; merged to main)
**Context (owner).** A study needs about 50 incidents entered at once; all their details are known.
**Decision (owner answers 2026-11-30: paste AND file upload; run mode chosen each time; batch progress list,
Analyze whole batch, combined Excel; Cases page shows each batch as one group, then its cases, then the usual case
pages).**
- **New research** has two tabs, *Single case* (unchanged) and *Batch*. Batch: a name, a paste box (rows copied from
  Excel / Google Sheets, or CSV) and/or a file (.xlsx, .xlsm, .csv, .tsv, .txt). A first row naming the columns is
  recognised (Incident/Name/Event…, Location/Place…, Date/When…, Aliases, Details/Notes, Links/URLs); otherwise
  columns are read as name, location, date, aliases, details, links. Preview shows each row; rows without a name or
  repeating another row are skipped; rows matching an existing case are warned about; at most 100 rows. The form's
  shared choices (Search only / Search & analyze, coding providers, pause, limits) apply to every case.
- **Every case in a batch is an ordinary case** with its own settings, budget, limits, sources, jobs, review and
  export (D-034/D-036 unchanged). The batch is a label (`batches` table, `cases.batch_id`, additive migration
  `2026-11-30-batches`). The confirmation shows the number of cases, per-case maximum estimate and cap, and the
  whole-batch hard ceiling (cases × cap); provider availability is checked once (free) before anything is created.
  The worker still runs one job at a time (about 8–16 hours for 50 cases).
- **Owner decision 2026-11-30: keep one job at a time (a queue).** Cases in a batch search and analyse one after
  another. Parallel runs were discussed and deferred: memory on the 0.5 CPU / 512 MB plan, search-provider and model
  rate limits (a 429 is retried a few times, then the batch fails and needs Resume), less time to notice a cost
  problem (the total ceiling is unchanged), and several cases pausing for approval at once. Revisit with measured
  times from a first small batch: option A = a "jobs at the same time" setting (default 1; search/reading only, or
  analysis with rate-limit tier checked), option B = a larger compute plan (paid; owner approval needed).
- **Cases page:** batches listed first as groups (status counts, spend); single cases below. **Batch page:** every
  case with status, sources, confirmed values, spent / cap; links to the usual case pages, which link back.
- **Analyze whole batch:** one provider choice for all (checked once, free); queues an ordinary re-analysis for each
  case that has usable source text, no active job and no earlier analysis; skipped cases are named with the reason.
  Each case keeps its own budget: a case that could exceed it pauses for approval while the others continue.
- **Batch export** (`/api/batches/{id}/export`): README, Batch_Summary, Case_Rows (workbook headers once, one row per
  case, same value rule as each case's Case_Row — reviewed only unless unreviewed is asked for, marked),
  Results_Long (case × variable with origin and review status).

## D-058 · 2026-11-30 · System values in the review table are shown as shared by both providers — Accepted (owner approval 2026-11-30; merged to main)
- **Problem (owner screenshot):** derived and generated values were drawn in one cell across the Claude and GPT columns,
  but the label filled the Claude half and the value landed under "GPT suggestion", so it looked as if GPT had coded
  the variable and Claude had not.
- **Fact:** these variables are not coded by either model. The program calculates them from the case's included,
  non-duplicate sources (counts, type summary, URL list) or generates them (dates, record status, extraction method).
  Both providers therefore have the same value by construction.
- **Decision:** display only — the cell is centred across both columns, says "same for both · calculated by the
  program, not by Claude or GPT", and shows the value on its own line. Having Claude (or GPT) code these variables
  instead was not chosen: the codebook classes them as derived/administrative, and model counts of sources would be
  less reliable than counting them.

## D-059 · 2026-11-30 · Batch entry recognises columns by content — Accepted (owner approval 2026-11-30; merged to main)
- **Problem (owner's first real batch):** the pasted rows had no header and four columns, Incident | State | County |
  Date. D-057 read headerless columns strictly in the order name, location, date, aliases, so the County became the
  date and the real date became an alias. With no year in the date, Identify found several years and stopped to ask
  which incident was meant.
- **Decision:** headerless columns are recognised by what they contain (date-like, link-like, text), place parts
  before the date are joined into the location, and the preview names each column's field so a misread is visible
  before any case is created. A row whose date has no year is warned about. Nothing about searching, coding or
  budgets changes; the order rule remains the fallback when no column looks like dates.
- Cases already created from a misread paste keep their stored fields (no automatic rewrite of existing cases).

## D-060 · 2026-11-30 · Batch pastes whose column separators were lost — Accepted (owner approval 2026-11-30; merged to main)
- **Problem (owner's second batch, case #22):** the rows arrived with single spaces instead of tabs, so each whole
  line became the incident name, place and date were empty, and Identify (no target year) asked which incident.
- **Decision:** split on 2+ spaces when there are no tabs or commas; if a line is still one column, take a trailing
  date as the date (so the year is known) and show a notice that place could not be separated and that copying
  straight from Excel / Google Sheets or uploading the file gives correct columns. Not blocking; nothing else changes.
- Placeholder place cells ("-", "n/a", "none") are dropped from the location: they carry no place and would
  only add noise to search queries. Words such as "Multi-County" or "Statewide" are kept (they carry information).

## D-062 · 2026-11-30 · Model-rows export of selected batch cases — Accepted (owner approval 2026-11-30; merged to main)
- **Owner request:** export chosen batch cases as variable columns matching the master workbook, one row per model's
  answers per case, a blank row between cases; only cases that have finished.
- **Owner choices (2026-11-30):** everything each model said (values that failed validation are written, marked
  "INVALID: …"); an extra first column "Model"; program-calculated variables filled in both rows.
- **Rules kept:** read-only (no review, value or status changes); model suggestions are labelled as unreviewed and
  never become final values; failed/not-run/stopped cells are blank and explained in Cell_Status. "Finished" = latest
  job `done` and at least one model analysis.
- **Open:** the columns are the workbook the app currently uses (`MASTER_WFD_Pilot_Workbook_v1.7`). The owner's
  sheet is v1.9; adopting v1.9 needs the file and a schema check (see K-76).

## D-064 · 2026-11-30 · Relevance, alias and memory fixes after the first real batch — Accepted (owner approval 2026-11-30; merged to main)
- **Evidence (owner exports):** "2021 Texas Amber Alert (Chucky)" was coded from three February 2021 winter-storm
  reports. "Texas Department" / "Texas DPS" were discovered keywords anchored on the name word "Texas" and became
  automatic aliases, so the reports scored "name 100%"; the year "2021" and "Texas" as name words already made any
  Texas 2021 document half-match. Reading stopped when a large scanned PDF took the server down, and Analyze whole
  batch then analysed the case although its research was paused. "Oroville Dam" read the NIST Camp Fire report,
  Hungry Horse Dam and other Butte County pages through the aliases "Butte County", "Dam Spillway", "Damage"; very long
  unrelated documents then competed for each variable's 8 passages.
- **Owner approval 2026-11-30 (all five fixes):** F1 years are not name words and state / country names in the name are
  place words (kept as name words when fewer than two others would remain); F2 aliases only from distinctive name
  words; F3 batch analysis skips paused research; F4 PDF size / page / OCR limits; F5 at most 3 passages per source per
  variable (new analysis version; reviewed and earlier results untouched).
- **F6 (found on case #48, Dallas Siren Hack):** the 20-minute time limit was measured from the job's start, so the
  30 minutes the case waited for the year choice counted; right after Choose it stopped with "time limit" and read
  no source. The limit now counts working time only (bug fix within the owner-approved D-064 work).
- Models behaved correctly on the wrong evidence (mostly INSUFFICIENT); the fixes are in source selection, not coding.
- Not verified live yet: affected cases must be re-researched and re-analysed (paid; owner asks per case).
## D-065 · 2026-11-30 · Full-detail export of selected batch cases — Accepted (owner approval 2026-11-30; merged to main)
- **Owner request:** export the selected batch cases with the same amount of detail as a single-case export.
- **Decision:** reuse the single-case Excel export for each case (so content cannot drift between the two) and stack
  each sheet's rows in one workbook, with Case ID and Case as the first two columns. Reviewed-only by default; the
  researcher can include unreviewed suggestions (marked) exactly as in the single-case export. Read-only.
## D-066 · 2026-11-30 · Previous / next case within a batch — Accepted (owner approval 2026-11-30; merged to main)
- **Owner request:** move straight to the neighbouring case from a case page instead of going back to the batch.
- **Decision:** Previous / Next buttons in the case header, in the batch page's order, staying on the same tab. Display
  only; nothing is saved or changed by navigating.

## D-067 · 2026-11-30 · Pause the job queue — Accepted (owner approval 2026-11-30; merged to main)
- **Owner request:** stopping a running case must guarantee that the server does not move on to the next queued case.
- **Decision:** a server-side queue pause. "Stop and pause queue" cancels the running job (it stops before its next
  request; a request already sent may still finish and be billed) and the worker starts no queued job until the
  researcher clicks "Resume queue". Queued jobs are kept in order, not cancelled. The pause is stored in the database
  so a restart or deploy does not silently restart the queue. Jobs queued while paused (new research, Analyze whole
  batch, Resume on a case) wait until the queue is resumed; the banner says so.

## D-068 · 2026-11-30 · Retain incident identity leads and broaden descriptive search queries — Accepted (owner approval 2026-11-30; merged to main)
- **Owner request:** improve discovery for future cases while the batch continues. Implement on `fix/retain-incident-search-leads` and wait for separate approval to merge.
- **Basis:** case #36's Search_Log quotes the entire five-word Denver incident label in core queries. Code inspection showed that successful identity-check leads were logged but only entered the fetch queue if discovered again.
- **Decision:** count the words in the original label when applying the existing three-word exact-phrase threshold. Recover successful identity-check leads for the same job and case, re-score them against current incident terms, and pass them through the existing ranking, deduplication and fetch limits.
- **Verification:** two focused offline regression tests passed. Live retrieval quality and end-to-end batch behavior await verification. Previously collected sources require a separate research run to benefit from this change.

## D-069 · 2026-11-30 · Timing records before any speed-up — Accepted (owner approval 2026-11-30; merged to main)
- **Owner plan (2026-11-30):** ① both models concurrently within a case, ② a few downloads concurrently, ③ two cases
  concurrently only after measuring. Risk review: ① needs atomic budget reservations (today's check counts only
  finished requests, so two in-flight requests could together exceed the cap), a both-stopped rule for pausing and
  resume, and restart tests; ② must keep ranking order for saving / dedupe / counting (reproducible evidence), one
  request per site, PDFs extracted one at a time, and crash-skip for every in-flight page; ③ memory and rate limits.
- **Decision (owner: "可做用时记录"):** first record where the time goes, without changing behaviour: working seconds
  per stage and per coding provider, sampled memory. The speed-up steps are decided on these numbers.
- Memory is sampled at saved steps, so short spikes between samples can be missed.

## D-070 · 2026-11-30 · "Relevant" needs distinctive name words; a state-only location weighs less — Accepted (owner approval 2026-11-30; merged to main)
- **Evidence:** "Northern California False Earthquake Alert Series" (location "CA") read red-flag, coastal-flood and PG&E
  news as relevant: after D-064 F1, "CA" counts as California, so every Northern California article got full location
  points, and the only name word they matched was "northern".
- **Owner approval 2026-11-30:** a source is "relevant" only if it matches at least half of the distinctive name words
  (or an alias at least half); a location that is only a state counts less (match 0.75, miss 0.25).
- **Anderson refinement (same approval):** "Anderson, CA Errant Earthquake Notification" read ~50 Anderson-town pages
  (population, Wikipedia, council agendas, weather) as "name 100%" through automatic aliases "Anderson CA",
  "Anderson California", "Anderson City"; the incident itself appears to have almost no online coverage. Place words in
  the name and codes are not distinctive; place-only aliases are not created and do not count.
- **Same rule, applied to the Anderson export (2026-11-30):** when the incident name contains its place ('Anderson,
  CA …'), the place is not a distinctive word, and an automatic alias made only of place words ('Anderson California',
  'Anderson City', 'Anderson Springs') is not created and cannot make a source relevant.
- Thresholds (relevant ≥ 0.6, uncertain ≥ 0.4) and the fetch threshold (0.3) are unchanged. "Uncertain" sources are
  still read and still used in analysis (unchanged; flagged on the Sources tab).
## D-071 · 2026-11-30 · Choose which queued case runs next — Accepted (owner approval 2026-11-30; merged to main)
- **Owner request:** choose which case in the queue is analysed first.
- **Decision:** a "Run next" button on queued cases (batch page and Progress page) moves that job to the front; the
  job that is running is not interrupted; other jobs keep their order; the latest click wins. Costs and budgets are
  unchanged (order only).

## D-073 · 2026-12-01 · Both providers code at the same time — Accepted (owner approval 2026-12-01: "批准1"; merged to main 2026-12-01, "批准合并D-073")
- **Why:** with both models selected, coding time was the two providers added together (first measurement, Northern
  California case: Claude ~5.7 min + GPT ~6.8 min, one after another; D-069 timing records).
- **Decision:** in a coding job with two independent providers, each runs in its own thread at the same time on the same
  shared evidence preparation, with the same prompt. Neither sees the other's answer (D-036 unchanged); separate runs,
  same evidence snapshot and analysis version. Amends D-030's "Not chosen" (parallel threads), which named the two
  conditions now met: budget reservations and safe database writes.
- **Budget stays strict (reservations):** before a request is sent, `CaseLimits.reserve` checks and reserves its
  worst-case cost and its allowed attempts in one locked step; the reservation is released only after the real charge
  (or the worst-case charge of a possibly billed failure) is in the usage ledger. Every check counts spend + all
  requests in flight, so two providers can never pass the case budget, the OpenAI budget or the attempt limits
  together. With one provider nothing changes (no other reservation exists).
- **Unchanged:** stop/resume per provider (D-030), no automatic retry of possibly billed calls, failed and truncated
  replies never cached, one shared evidence preparation, derived fields computed once after both finish.
- **Failures:** a provider's errors stay its own; an unexpected error in either thread is reported by the job after
  both threads have finished (results already stored are kept).
- **Switch:** environment variable `WFD_PROVIDER_PARALLEL=0` restores one-after-another. The legacy reviewer role
  (disabled) always runs one after another.
- **Not chosen:** running two cases at the same time (512 MB / 0.5 CPU, high risk); several batches of one provider at
  once (rate limits; no measured need).

## D-074 · 2026-12-01 · Claude's follow-up for omitted variables requires each of them — Accepted (owner approval 2026-12-01: "修复 Claude 的补问请求"; merged to main 2026-12-01, "批准合并 D-074")
- **Evidence:** Northern California case: Claude left 5 variables out of a complete reply, and left them out again in
  the D-055 follow-up (thinking used most of the output allowance). D-048's fixed reply schema guarantees well-formed
  JSON but not which variables appear.
- **Decision:** when Claude structured output is on, the follow-up request carries a small schema in which every
  omitted variable is a REQUIRED entry (exact name; same item fields as the fixed schema; no code lists or passage ids,
  which made the per-batch schema too large, D-048). A schema-valid reply cannot leave one out. Ordinary batches still
  use the fixed schema; OpenAI is unchanged (it already has a strict per-batch schema).
- **Safety net:** if Anthropic refuses the required-variable schema (HTTP 400 before any generation, not billed), the
  same request is sent with the fixed schema, then without a schema — not retries of a possibly-billed call. A reply that
  still lacks an entry is a schema error → model error, never cached, no third request (D-055 unchanged).
- **Unchanged:** budget and attempt checks, ledger labels, validation of codes, quotes and passage ids, caching rules
  (the schema is part of the cache key), setting `claude_structured_output` off = follow-up exactly as before.
- **Limit:** a required entry can still be blank / INSUFFICIENT when the evidence is thin, and a reply cut off at the
  output limit is still discarded (not cached); this guarantees an answer per variable, not a substantive one.

## D-076 · 2026-12-01 · Take a case out of its batch — Accepted (owner request 2026-12-01: #36, #39, #62, #66, #37 "从batch里移出，作为单个案例"; merged to main 2026-12-01, "批准合并，移除")
- **Decision:** a "Remove from batch" button next to the batch link on the case page (asks first) sets the case's
  batch to none. The case keeps everything (sources, results, reviews, jobs, cost records) and becomes a single case;
  the batch page, "Analyze whole batch", batch exports and previous / next no longer include it. The former batch,
  time and user are recorded in the case's settings (`_left_batches`). No database change.
- **Not provided:** moving a case into another batch, or back (not requested).
## D-075 · 2026-12-01 · Near-duplicate copies of a document count as one source — Accepted (owner approval 2026-12-01: "同一份文件的近似重复副本要不要只算作一个来源：要"; merged to main 2026-12-01, "批准合并 D-075")
- **Evidence:** batch review 2026-12-01: in #28 the same FCC report (PDF and text, 92% shared) and two copies of one
  congressional hearing (91%) were both used as evidence (22 + 67 citations from the copies); 36 quotes in the batch
  were cited from two sources of the same case. The app already marked these copies (`near_duplicate_of`, ≥ 60% of
  the copy's text found in the original) but evidence selection ignored the mark.
- **Decision:** when passages are chosen for a variable, an original and all its near-duplicate copies (followed
  through chains) share ONE D-064 allowance of 3 passages, and a passage whose text (case, spacing and punctuation
  ignored) equals one already chosen is skipped. A copy's own text that is not in the original stays usable within
  that allowance. Nothing is deleted, excluded or re-typed; the Sources page is unchanged.
- **Versions:** recorded as `near_duplicate_family` in the evidence version and the analysis version, so results coded
  with the rule are told apart from earlier results (cross-version comparison rules apply, D-035).
- **Not chosen:** excluding copies outright (a news reprint can add facts of its own); changing the 60% detection
  threshold (no evidence it is wrong).
## D-072 · 2026-11-30 · Read-only retrieval diagnostics before any passage-relevance threshold — Accepted (owner approval 2026-11-30; merged to main 2026-12-01, "批准合并 … D-072"; combined with D-075: the reason "same text as a passage already selected" / "this source and its near-duplicate copies" is recorded)
- **Owner decision (2026-11-30):** first a read-only diagnostic on a branch, reusing the existing scores, recording
  candidate, selected and cited passages. Hard thresholds are set only after real samples are labelled.
- **Rule agreed for later:** a variable for which no passage passes (or no candidate exists) is recorded as
  "retrieval evidence insufficient". That alone never derives a missing / absence code (`-9`, the D-039 / PI-M4
  absence codes): those still need the model's reading of the passages under the existing rules.
- The combined rank score is a rank fusion (relative); keyword score and meaning similarity are the absolute scores
  a future threshold could use. Diagnostics are recorded only for analyses run after this change.

## D-078 · 2026-12-01 · Incident check before analysis — Accepted (owner 2026-12-01: option b, "选b，用Claude Haiku 4.5"; branch, on `main` (checked 2026-12-10))
- **Why:** the batch review found whole sources about other incidents (same place / same hazard / other year) used as
  evidence; source-level checking catches most of them. Owner asked for a model to judge sources before analysis.
- **Decision:** before analysis (new research and re-analysis; never in Search only, never before an owner's
  "pause before coding" approval), Claude Haiku 4.5 (`incident_check_model`) reads each unchecked usable source's title,
  date and first ~3,500 characters with the case's name / place / date, 5 sources per request, and labels it
  this incident / different incident / background / unsure with a quote and a reason. Labels are shown on the Sources
  tab and in the Excel Sources sheet.
- **Automatic exclusion (option b):** only "different incident" AND only when the quote is found in that source's text
  (otherwise → unsure, kept) AND never for sources added by hand (upload, pasted text, URL entered). The reason
  (model, other incident, quote) is recorded; the researcher can select the source again; a source is not re-excluded
  once checked. Suggestions citing an excluded source become stale (as for a researcher's exclusion).
- **Cost safety:** every request is reserved against the case budget first (D-073), recorded in the usage ledger
  ("incident check"), never retried when it may have been billed (counted at worst case; sources stay unchecked and
  kept); a cut-off or unreadable reply labels nothing as different and is never cached. Results are cached by (model,
  check version, case name/place/date, source content). Estimated ~$0.10–0.15 per case.
- **Switches:** setting `incident_check` (default on), `incident_check_model` (default `claude-haiku-4-5`), environment
  `WFD_INCIDENT_CHECK=0` turns it off. D-036 unchanged: both analysis models receive the same evidence; the check produces
  no code.

