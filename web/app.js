// WFD Coding Assistant — single-page app (no build step).
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const app = $("#app");
let STATUS = null, POLL = null;
const WB = { filter: "all", q: "", sel: null, data: null, section: "" };
const L = (zh, en) => (LANG === "zh" ? zh : en);
// Display names only (2026-10-06, label-only change): provider = company, API = programming interface, model = the
// identifier the backend already supplies. Internal ids (anthropic / openai), roles and modes are unchanged.
// coder names (owner rule 2026-10-07): the model family that codes — Claude / GPT. "OpenAI" stays where the company,
// account, API or bill is meant (OpenAI API, OpenAI coding budget, OpenAI request limit, OPENAI_* settings).
const PROV = { anthropic: "Claude", openai: "GPT", openai_compatible: "OpenAI-compatible" };
const PROV_API = { anthropic: "Anthropic API", openai: "OpenAI API", openai_compatible: "OpenAI-compatible API" };
const provApi = (p) => (PROV[p] ? `${PROV[p]} — ${PROV_API[p]}` : p);                       // "Claude — Anthropic API"
// coding lines name the model family (owner choice 2026-10-06): "Claude coding — Anthropic API", "GPT coding — OpenAI API"
const CODER = { anthropic: "Claude", openai: "GPT", openai_compatible: "OpenAI-compatible" };
const provCoding = (p) => (CODER[p] ? `${CODER[p]} ${L("编码", "coding")} — ${PROV_API[p]}` : p);
const SEARCH_API = { claude: "Claude web search (Anthropic API)", tavily: "Tavily Search API", brave: "Brave Search API", searxng: "SearXNG" };
const searchName = (n) => SEARCH_API[n] || n;
// model identifiers already supplied by /api/status (Claude: the model_name setting; OpenAI: OPENAI_MODEL on the server)
const provModel = (p) => (p === "anthropic" ? ((STATUS || {}).settings || {}).model_name : ((((STATUS || {}).providers || {}).openai) || {}).model) || "";
const ABBR = { API: ["应用程序编程接口", "Application Programming Interface"], OCR: ["光学字符识别", "Optical Character Recognition"], LSA: ["潜在语义分析", "Latent Semantic Analysis"], BM25: ["BM25 排序算法（Best Matching 25）", "Best Matching 25 ranking algorithm"] };
const abbr = (a) => `<abbr title="${esc(L(ABBR[a][0], ABBR[a][1]))}">${a}</abbr>`;
// Coding-provider choices (D-036): Claude and OpenAI are EQUAL independent providers; the human decides the final value.
const MODE_TEXT = {
  single: ["一个模型（旧案例的默认设置）", "One provider (default of older cases)"],
  anthropic_only: ["仅 Claude — Anthropic API", "Claude only — Anthropic API"],
  openai_only: ["仅 GPT — OpenAI API", "GPT only — OpenAI API"],
  dual_independent: ["Claude + GPT — 独立比较", "Claude + GPT — independent comparison"],
  anthropic_primary_openai_review: ["跨模型复核（历史记录，仅供审核）", "Cross-model review (historical, audit only)"],
  openai_primary_anthropic_review: ["跨模型复核（历史记录，仅供审核）", "Cross-model review (historical, audit only)"],
};
const MODE_HELP = {
  anthropic_only: ["做一次共享研究，然后由 Claude 编码。", "One shared research process, followed by coding with Claude."],
  openai_only: ["做一次共享研究，然后由 GPT 编码。", "One shared research process, followed by coding with GPT."],
  dual_independent: ["两个模型各自独立分析同样的现有证据，彼此看不到对方的答案。为了保持服务器响应，请求可能会依次处理。", "Both providers independently analyze the same available evidence. Requests may be processed sequentially to protect server responsiveness."],
};
const DUAL_NEUTRAL = ["两个模型各自独立分析同样的现有证据，不区分主次。", "Both providers independently analyze the same available evidence. Neither provider is labeled as primary or secondary."];
const DUAL_SEQ = ["为了保持服务器响应，请求可能会依次处理。", "Requests may be processed sequentially to protect server responsiveness."];
function modeModelsHtml(mode) {
  // model identifiers for a coding-provider choice (display only)
  const line = (p, withApi) => `<span class="small mono pmodel">${withApi ? `${esc(PROV[p])}: ${esc(PROV_API[p])} · ` : `${L("模型", "Model")}: `}<span class="nowrap">${esc(provModel(p) || "—")}</span></span>`;
  if (mode === "anthropic_only") return line("anthropic", false);
  if (mode === "openai_only") return line("openai", false);
  if (mode === "dual_independent") return line("anthropic", true) + line("openai", true);
  return "";
}
const modeText = (m) => (MODE_TEXT[m] ? L(MODE_TEXT[m][0], MODE_TEXT[m][1]) : m);
const modeHelp = (m) => (MODE_HELP[m] ? L(MODE_HELP[m][0], MODE_HELP[m][1]) : "");
const INTERP_TEXT = { independent: ["独立结果", "independent result"], whole_incident: ["通读全部本事件来源（第二通道）", "whole-incident reading (second channel)"], cross_model_review: ["跨模型复核（看过另一模型的答案，仅供审核）", "cross-model review (saw the other model's answer — audit only)"] };
const interpText = (r) => (INTERP_TEXT[r] ? L(INTERP_TEXT[r][0], INTERP_TEXT[r][1]) : (r || ""));
const COMP_BADGE = { model_agreement: "ok", value_disagreement: "bad", evidence_disagreement: "warn", uncertain_codes: "warn", one_provider_blank: "warn", invalid_provider_output: "bad", needs_human_review: "dispute", human_approved: "ok" };
const COMP_TEXT = { model_agreement: ["模型一致", "Model agreement"], value_disagreement: ["取值不一致", "Value disagreement"], evidence_disagreement: ["证据不一致", "Evidence disagreement"], uncertain_codes: ["编码相同，部分存疑", "Same codes — some uncertain"], one_provider_blank: ["一方为空", "One provider blank"], invalid_provider_output: ["模型输出无效", "Invalid provider output"], both_insufficient: ["均证据不足", "Both insufficient"], needs_human_review: ["需人工复核", "Needs human review"], human_approved: ["人工已确认", "Human approved"] };
const compText = (c) => (COMP_TEXT[c] ? L(COMP_TEXT[c][0], COMP_TEXT[c][1]) : c);
const CELL_TEXT = { not_run: ["未运行", "Not run"], suggested: ["建议", "Suggested"], disputed: ["有争议", "Disputed"], partially_valid: ["部分有效", "Partially valid"], no_supported_value: ["无证据支持的值", "No supported value"], stopped: ["已停止", "Stopped"], failed: ["失败", "Failed"], invalid_output: ["输出无效", "Invalid output"], limit_reached: ["达到上限，未编码", "Limit reached"] };
const cellText = (st) => (CELL_TEXT[st] ? L(CELL_TEXT[st][0], CELL_TEXT[st][1]) : st);
// D-038: evidence status (how well the evidence supports the value) is separate from validation status (whether the
// reply passed the server checks). Older results have no evidence status: shown as "not recorded".
const ES_TEXT = { SUPPORTED: ["证据直接支持", "Supported"], INFERRED: ["推断", "Inferred"], AMBIGUOUS: ["有歧义", "Ambiguous"], INSUFFICIENT: ["证据不足", "Insufficient"], CONFLICTING: ["证据冲突", "Conflicting"], MIXED: ["各模型不同", "Differs by model"] };
const ES_HELP = { SUPPORTED: ["引用的证据直接满足编码手册定义", "The cited evidence directly satisfies the codebook definition"], INFERRED: ["最可能的解释，但需要证据未直接确立的推断；不会自动成为最终值", "Best interpretation, but it needs an inference the evidence does not directly establish; never becomes a final value automatically"], AMBIGUOUS: ["不止一个允许值都有合理依据", "More than one permitted value remains reasonably supported"], INSUFFICIENT: ["证据不足以确立可辩护的值", "The evidence does not establish a defensible value"], CONFLICTING: ["可信证据支持互不相容的解释", "Credible evidence supports incompatible interpretations"] };
const ES_BADGE = { SUPPORTED: "ok", INFERRED: "info", AMBIGUOUS: "warn", INSUFFICIENT: "", CONFLICTING: "bad", MIXED: "warn" };
const VS_TEXT = { valid: ["通过验证", "Valid"], partially_valid: ["部分通过验证", "Partially valid"], invalid: ["未通过验证", "Invalid"], not_applicable: ["不适用", "Not applicable"] };
const esText = (es) => (es ? (ES_TEXT[es] ? L(ES_TEXT[es][0], ES_TEXT[es][1]) : es) : L("未记录", "not recorded"));
const vsText = (vs) => (VS_TEXT[vs] ? L(VS_TEXT[vs][0], VS_TEXT[vs][1]) : (vs || L("未记录", "not recorded")));
function esBadge(es, recorded) {
  if (!es && !recorded) return "";
  return ` <span class="badge ${ES_BADGE[es] || "warn"} es-badge" data-es="${esc(es || "missing")}" title="${esc(ES_HELP[es] ? L(ES_HELP[es][0], ES_HELP[es][1]) : L("回复未给出证据状态", "The reply gave no evidence status"))}">${esc(esText(es))}</span>`;
}
// D-047: per-code evidence status of a multi-select value. A code that is not SUPPORTED is marked in place ("1?"),
// so agreement on the code set cannot hide which code rests on an inference.
const CODE_ES_MARK = { INFERRED: "?", CONFLICTING: "!" };
function codeValHtml(value, codeStatuses) {
  const cs = codeStatuses || [];
  if (!cs.length) return esc(value);
  const by = {};
  cs.forEach((c) => { by[String(c.code).toUpperCase()] = c.evidence_status || null; });
  return String(value).split(/\s*,\s*/).filter(Boolean).map((code) => {
    const k = code.toUpperCase();
    if (!(k in by) || by[k] === "SUPPORTED") return esc(code);
    const st = by[k];
    const tip = L("此编码的证据状态", "Evidence status of this code") + ": " + esText(st);
    return `<span class="code-unsure" data-cs="${esc(st || "missing")}" title="${esc(tip)}">${esc(code)}<sup>${CODE_ES_MARK[st] || "?"}</sup></span>`;
  }).join(", ");
}
function codeStatusLine(cs, who) {
  if (!cs || !cs.length) return "";
  return `<div class="small code-es-line"><b>${L("各编码证据状态", "Evidence status per code")}${who ? ` (${esc(who)})` : ""}:</b> ${cs.map((c) => `<span class="mono">${esc(c.code)}</span> ${esBadge(c.evidence_status, true)}`).join(" · ")}</div>`;
}
// D-039 (owner decisions 2026-11-12): which meaning a model's -9 has
const MR_TEXT = { unknown: ["未知（所读资料未提及）", "Unknown (not mentioned in the sources read)"], not_applicable: ["不适用", "Not applicable"], not_stated: ["未说明（规则生效前保存）", "not stated (saved before the -9 reason rule)"], not_documented: ["未记录（所读资料未提及）", "Not documented (nothing found in the sources read)"] };
const mrBadge = (r) => (r && MR_TEXT[r] ? ` <span class="badge wrap ${r === "not_stated" ? "" : "info"} mr-badge" data-mr="${esc(r)}" title="${esc(L("缺失/未记录编码的含义", "Meaning of the missing / absence code"))}">${esc(L(MR_TEXT[r][0], MR_TEXT[r][1]))}</span>` : "");
function statusLines(m) {
  // evidence status and validation status, always shown as two separate facts
  const alts = (m.alternatives || []);
  return `<div class="small es-lines"><b>${L("证据状态", "Evidence status")}:</b> ${esc(esText(m.evidence_status))}${m.evidence_status && ES_HELP[m.evidence_status] ? ` <span class="muted">— ${esc(L(ES_HELP[m.evidence_status][0], ES_HELP[m.evidence_status][1]))}</span>` : (!m.evidence_recorded ? ` <span class="muted">${L("（此结果早于证据状态功能）", "(result predates evidence statuses)")}</span>` : "")}
    · <b>${L("验证状态", "Validation status")}:</b> ${esc(vsText(m.validation_state))}</div>
    ${codeStatusLine(m.code_statuses)}
    ${alts.length ? `<div class="small"><b>${L("其他候选值", "Alternative values")}:</b> ${alts.map((a) => `<span class="mono">${esc(a.value)}</span>${a.provider ? ` (${esc(PROV[a.provider] || a.provider)})` : ""} [${(a.evidence || []).map((e) => esc(e.id)).join(", ")}]`).join("; ")}</div>` : ""}
    ${m.missing_reason ? `<div class="small"><b>${L("缺失/未记录编码的含义", "Meaning of the missing / absence code")}:</b>${mrBadge(m.missing_reason)}</div>` : ""}
    ${m.missing_evidence ? `<div class="small"><b>${L("缺少的证据", "Missing evidence")}:</b> ${esc(m.missing_evidence)}</div>` : ""}
    ${m.evidence_review_reason ? `<div class="small muted">${L("不会作为未复核值导出或用于推导字段", "Not exported as an unreviewed value or used for derived fields")}: ${esc(m.evidence_review_reason)}</div>` : ""}`;
}
function cellHtml(cell, row) {
  // One provider's cell. Each state has its own look so "not run", "no supported value", "stopped", "failed" and
  // "invalid output" can never be mistaken for one another or for a real value.
  const c = cell || { state: "not_run" };
  const stopNote = c.stopped_latest ? `<div><span class="cell-tag st-stopped">⏸ ${esc(L("最近一次已停止", "latest run stopped"))}</span></div>` : "";
  const roleNote = c.interpretation === "cross_model_review" ? ` <span class="badge warn" title="${esc(interpText("cross_model_review"))}">${L("跨模型复核", "cross-model")}</span>` : "";
  // owner 2026-12-06 "去掉insufficient那个符号": the table cell no longer repeats "Insufficient" (the cell already says
  // "no supported value" or "-9 Unknown"); the detail panel and exports still show every evidence status
  const esTag = ["suggested", "disputed", "partially_valid", "no_supported_value"].includes(c.state) && c.evidence_status !== "INSUFFICIENT"
    ? esBadge(c.evidence_status, c.evidence_recorded) : "";
  if (["suggested", "disputed", "partially_valid"].includes(c.state) && c.value) {
    return `<div class="cell-val st-${c.state}"><span class="mono">${c.code_statuses && c.code_statuses.length ? codeValHtml(c.value, c.code_statuses) : esc(c.value.slice(0, 48))}</span>${mrBadge(c.missing_reason)}${esTag}${c.state === "disputed" ? ` <span class="cell-tag st-disputed">${esc(cellText("disputed"))}</span>` : ""}${c.state === "partially_valid" ? ` <span class="cell-tag st-invalid_output" title="${esc(L("部分选项未通过验证，已被拒绝；保留的是有证据支持的选项", "Some selections failed validation and were rejected; the supported selections are kept"))}">${esc(cellText("partially_valid"))}</span>` : ""}${c.changed ? ` <span class="badge warn" title="${esc(L("上次", "previous") + ": " + (c.previous_value || "∅"))}">Δ</span>` : ""}${roleNote}</div>${stopNote}`;
  }
  const icon = { not_run: "—", no_supported_value: "∅", stopped: "⏸", failed: "✕", invalid_output: "⚠", limit_reached: "⛔", disputed: "≠" }[c.state] || "";
  // D-085: the provider's own uncertain candidate values, one click to accept (a human decision, recorded as such)
  const cands = (c.candidates || []).length && c.suggestion_id && !(row && row.review && ["accepted", "edited", "cleared"].includes(row.review.action))
    ? `<div class="small cand-line">${L("可能", "possible")}: ${c.candidates.map((v) => `<button class="linkish mono" data-cand-sid="${c.suggestion_id}" data-cand-val="${esc(v)}" title="${esc(L("采纳此候选值（模型认为证据不足，需你判断）", "Accept this candidate (the model found it not well supported; your judgment)"))}">${esc(v.slice(0, 30))}</button>`).join(" ")}</div>` : "";
  return `<span class="cell-tag st-${esc(c.state)}">${icon} ${esc(cellText(c.state))}</span>${esTag}${roleNote}${stopNote}${cands}`;
}
// D-095 display (owner 2026-12-06 "只改显示"; "去掉…insufficient那个符号"): when a provider's usual answer has no value
// but its whole-incident reading (second channel) does, the table cell shows that reading INSTEAD, clearly labelled
// (the usual channel's "no supported value / Insufficient" stays in the panel and the tooltip). Display only: the cell's
// state, the comparison and exports are unchanged; accepting still goes through the panel.
function wholeCellHtml(row, prov) {
  const c = (row.cells || {})[prov] || {};
  if (["suggested", "disputed", "partially_valid"].includes(c.state) && c.value) return "";
  const w = (row.providers || []).find((m) => m.interpretation === "whole_incident" && (m.provider === "openai_compatible" ? "openai" : m.provider) === prov && m.value);
  if (!w) return "";
  return `<div class="cell-val whole-alt" title="${esc(L("常规通道没有给出答案；这是该模型通读全部本事件来源后的建议（第二通道），未参与比较，点开右侧面板可采纳", "The usual channel gave no value; this is the same model's whole-incident reading (second channel), not compared — open the panel to accept it"))}"><span class="badge info">${L("通读版", "whole-incident")}</span> <span class="mono">${esc(w.value.slice(0, 48))}…</span>${esBadge(w.evidence_status, true)}</div>`;
}
const availModes = () => (STATUS.modes || []).filter((m) => m.available);
function providerCostRows(e) {
  return (e.providers || []).map((p) => `<div>${esc(provCoding(p.provider))}<br><span class="small muted">${esc(PROV[p.provider] || p.provider)} ${L("模型", "model")}: <span class="mono">${esc(p.model)}</span></span>${p.reasoning_effort ? `<br><span class="small muted" title="${esc(L("GPT 模型可以使用的内部推理量；越高可能越贵。", "How much internal reasoning the GPT model may use; higher can cost more."))}">${L("OpenAI 推理强度", "OpenAI reasoning effort")}: ${esc(p.reasoning_effort)}</span>` : ""}</div>
    <div>${p.calls != null ? `${p.calls} ${L("次请求", "request(s)")}${p.calls_uncached != null ? ` · ${L("缓存请求", "Cached requests")} ${p.calls - p.calls_uncached} · ${L("新的付费请求", "New paid requests")} ${p.calls_uncached}` : ""}<br>` : ""}${costPair(p.cost_low, p.cost_high)}${p.price_note ? ` <span class="badge warn" title="${esc(p.price_note)}">${L("价格需核对", "check price")}</span>` : ""}</div>`).join("");
}

async function api(method, path, body) {
  const r = await fetch(path, { method, headers: { "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined });
  const j = await r.json().catch(() => ({}));
  if (r.status === 401 && path !== "/api/login") { showLogin(); const e = new Error(t("login_needed")); e.login = true; throw e; }
  if (!r.ok) throw new Error(j.error || r.statusText);
  return j;
}
function showLogin(msg) {
  clearInterval(POLL); POLL = null;
  $("#userBox").innerHTML = "";
  app.innerHTML = `<div class="panel" style="max-width:420px;margin:40px auto">
    <h1>${t("login_title")}</h1><p class="sub">${t("login_sub")}</p>
    <form id="loginForm"><label for="lgName">${t("login_name")}</label><input id="lgName" autocomplete="name" required>
    <label for="lgPw">${t("login_pw")}</label><input id="lgPw" type="password" autocomplete="current-password" required>
    <div id="lgErr" class="callout bad small" ${msg ? "" : "hidden"}>${esc(msg || "")}</div>
    <button class="primary" style="margin-top:12px" type="submit">${t("login_btn")}</button></form></div>`;
  try { $("#lgName").value = localStorage.getItem("wfd_name") || ""; } catch (e) {}
  $("#loginForm").onsubmit = async (e) => {
    e.preventDefault();
    try {
      await api("POST", "/api/login", { name: $("#lgName").value, password: $("#lgPw").value });
      try { localStorage.setItem("wfd_name", $("#lgName").value); } catch (err) {}
      route();
    } catch (err) { const b = $("#lgErr"); b.hidden = false; b.textContent = err.message; }
  };
}
async function drawUser() {
  try {
    const me = await (await fetch("/api/me")).json();
    $("#userBox").innerHTML = me.login_required && me.user ? `<span class="small" style="color:#cfd9e2">${esc(me.user)}</span> <button class="small" id="logoutBtn">${t("logout")}</button>` : "";
    if ($("#logoutBtn")) $("#logoutBtn").onclick = async () => { await api("POST", "/api/logout", {}); showLogin(); };
  } catch (e) {}
}
function toast(msg, err) {
  const d = document.createElement("div"); d.className = "toast" + (err ? " err" : ""); d.textContent = msg;
  document.body.appendChild(d); setTimeout(() => d.remove(), err ? 6000 : 2600);
}
const fmtTime = (ts) => ts ? new Date(ts * 1000).toLocaleString() : "";
const money = (v) => v == null ? "?" : "$" + Number(v).toFixed(v < 1 ? 3 : 2);
function fileToB64(file) {
  return new Promise((res, rej) => { const r = new FileReader(); r.onload = () => res(String(r.result).split(",")[1]); r.onerror = rej; r.readAsDataURL(file); });
}
function applyStaticText() {
  $$("[data-t]").forEach((el) => (el.textContent = t(el.dataset.t)));
  document.documentElement.lang = LANG;
  // language switch shows which language is active (display only)
  $("#langBtn").innerHTML = `<span class="${LANG === "en" ? "on" : "off"}">EN</span><span class="sep">/</span><span class="${LANG === "zh" ? "on" : "off"}">中文</span>`;
  $("#langBtn").title = L("切换界面语言", "Switch interface language");
  const dark = document.documentElement.getAttribute("data-theme") === "dark";
  const tb = $("#themeBtn");
  if (tb) {
    tb.textContent = dark ? "☀" : "☾";
    tb.title = dark ? L("切换到浅色界面", "Switch to light theme") : L("切换到深色界面", "Switch to dark theme");
    tb.setAttribute("aria-label", tb.title);
  }
}
$("#langBtn").onclick = () => { setLang(LANG === "zh" ? "en" : "zh"); applyStaticText(); route(); };
// display theme only: stored in this browser, never sent to the server
if ($("#themeBtn")) $("#themeBtn").onclick = () => {
  const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
  document.documentElement.setAttribute("data-theme", next);
  try { localStorage.setItem("wfd_theme", next); } catch (e) {}
  applyStaticText();
};
// variable names break only after an underscore, never in the middle of a word (display only)
const varName = (n) => esc(n).replace(/_/g, "_<wbr>");
const JOB_TEXT = { done: ["已完成", "Done"], running: ["运行中", "Running"], queued: ["排队中", "Queued"], needs_input: ["需要你处理", "Needs your input"], failed: ["失败", "Failed"], cancelled: ["已取消", "Cancelled"] };
const CASE_TEXT = { new: ["新建", "New"], review: ["待复核", "In review"], needs_sources: ["需要资料", "Sources needed"], sources_ready: ["来源已就绪（未分析）", "Sources ready (not analyzed)"] };
const stText = (map, s) => (map[s] ? L(map[s][0], map[s][1]) : s);
// D-045: search and analysis statuses, shown separately
const SEARCH_ST = { not_started: ["未开始", "not started", ""], running: ["进行中", "running", "info"], waiting: ["等待你的操作", "waiting for you", "warn"],
  complete: ["完成", "complete", "ok"], partial: ["完成（部分来源未能读取）", "complete — partial retrieval", "warn"],
  no_usable_content: ["没有可用内容", "no usable content", "warn"], failed: ["失败", "failed", "bad"], stopped: ["已停止", "stopped", ""] };
const ANALYSIS_ST = { not_requested: ["未请求", "not requested", ""], waiting_for_search: ["等待搜索完成", "waiting for search", "info"],
  running: ["进行中", "running", "info"], waiting: ["等待你的操作", "waiting for you", "warn"], complete: ["完成", "complete", "ok"],
  failed: ["失败", "failed", "bad"], stopped: ["已停止", "stopped", ""], not_run_no_content: ["未运行（没有可用内容）", "not run — no usable content", "warn"] };
function statusPills(sts) {
  if (!sts) return "";
  const s = SEARCH_ST[sts.search] || [sts.search, sts.search, ""], a = ANALYSIS_ST[sts.analysis] || [sts.analysis, sts.analysis, ""];
  return `<span class="badge ${s[2]}" title="${esc(sts.search)}">${L("搜索", "Search")}: ${esc(L(s[0], s[1]))}</span> <span class="badge ${a[2]}" title="${esc(sts.analysis)}">${L("分析", "Analysis")}: ${esc(L(a[0], a[1]))}</span>`;
}

// ------------------------------------------------------------------ router
async function route() {
  clearInterval(POLL); POLL = null;
  const h = location.hash.replace(/^#/, "") || "/";
  const parts = h.split("/").filter(Boolean);
  $$("header nav a").forEach((a) => a.classList.toggle("active", a.dataset.nav === (["case", "batch"].includes(parts[0]) ? "cases" : parts[0] || "home")));
  try {
    STATUS = await api("GET", "/api/status");
    drawUser();
    if (!parts.length) return renderHome();
    if (parts[0] === "cases") return renderCases();
    if (parts[0] === "case") return renderCase(+parts[1], parts[2] || "progress");
    if (parts[0] === "batch") return renderBatch(+parts[1]);
    if (parts[0] === "schema") return renderSchema();
    if (parts[0] === "settings") return renderSettings();
    renderHome();
  } catch (e) { if (!e.login) app.innerHTML = `<div class="callout bad">${esc(e.message)}</div>`; }
}
window.addEventListener("hashchange", route);

// Settings display labels (label-only, 2026-10-06). The setting keys, values, defaults and save behaviour are unchanged;
// the internal key is kept only as a tooltip so researchers can still match it to the documentation.
const SET_LABELS = {
  search_provider: ["搜索服务", "Search service"],
  model_provider: ["已配置的模型提供方", "Configured model provider", "仅用于旧案例的“一个模型”设置（自动 = 有 Claude 密钥时用 Claude，否则用 OpenAI）。", "Used only by the older 'One provider' setting of existing cases (automatic = Claude when its key is configured, otherwise OpenAI)."],
  model_name: ["已配置的模型", "Configured model", "通过 Anthropic API 调用的 Claude 模型标识。OpenAI 模型由服务器的 OPENAI_MODEL 决定。", "Claude model identifier used with the Anthropic API. The OpenAI model is set on the server by OPENAI_MODEL."],
  max_search_rounds: ["最多搜索轮次", "Maximum search rounds"],
  max_queries: ["最多搜索次数", "Maximum search queries"],
  pages_per_query: ["每个搜索词的结果页数", "Pages per search query"],
  results_per_query: ["每个搜索词的结果数", "Results per search query"],
  max_fetch: ["最多读取的页面数", "Maximum pages to retrieve"],
  time_limit_minutes: ["研究时间上限（分钟）", "Research time limit (minutes)"],
  budget_usd: ["研究预算上限（美元）", "Research budget limit (USD)", "每个案例的总上限：所有模型编码 + 网页搜索，包含所有重新运行。", "Per case: all coding providers + web search, across every re-run."],
  passages_per_variable: ["每个变量的证据段落数", "Evidence passages per variable"],
  max_passages_per_call: ["每次模型请求的证据段落数", "Evidence passages per model request"],
  coding_mode: ["编码模型选择", "Coding-provider selection"],
  max_model_attempts_per_case: ["每个案例的模型请求上限", "Model-request limit per case", "发送给任何模型提供方的全部请求，包括重试和重新运行。", "Every request sent to any coding provider, including retries and re-runs."],
  openai_budget_usd: ["每个案例的 OpenAI 编码预算（美元）", "OpenAI coding budget per case (USD)", "包含在研究预算上限之内。", "Counted inside the research budget limit."],
  max_openai_attempts_per_case: ["每个案例的 OpenAI 请求上限", "OpenAI request limit per case"],
  claude_structured_output: ["Claude 结构化输出", "Claude structured output", "开启：Claude 的回答按一个固定的回复结构（JSON Schema）生成，格式错误不会再出现；编码和段落编号仍由服务器检查。关闭：使用原来的文字 JSON 格式。切换后已有的 Claude 缓存不会复用。", "On: Claude's reply is generated against one fixed reply schema, so format errors cannot occur; codes and passage ids are still checked by the server. Off: the earlier JSON-in-text format. Switching means earlier cached Claude replies are not reused."],
  max_embedding_usd_per_case: ["每个案例的向量检索费用上限（美元）", "Embedding cost limit per case (USD)", "只有服务器设置了 EMBEDDING_MODEL 才会使用向量检索；费用计入案例预算，超过上限就停止并说明。", "Used only when the server sets EMBEDDING_MODEL; the cost counts toward the case budget, and retrieval stops with a message when this limit would be exceeded."],
  openai_reasoning_effort: ["OpenAI 推理强度", "OpenAI reasoning effort", "GPT 模型可以使用的内部推理量；越高可能越贵。", "How much internal reasoning the GPT model may use; higher can cost more."],
  openai_reasoning_reserve_tokens: ["OpenAI 推理 token 额度", "OpenAI reasoning-token allowance", "加在可见输出额度之上的推理额度（推理也按输出计费）。", "Added to the visible-output allowance; reasoning counts as output."],
  openai_max_output_tokens: ["OpenAI 每次请求的最多输出 token", "OpenAI maximum output tokens per request"],
  openai_timeout_seconds: ["OpenAI 请求超时（秒）", "OpenAI request timeout (seconds)", "每次请求的读取超时；超时的请求不会自动重试。", "Per-request read timeout; a timed-out request is never retried."],
  follow_links: ["跟进来源中的链接", "Follow links found in sources"],
  require_approval_over_budget: ["超出预算时暂停并请求批准", "Pause for approval when over budget"],
};
const OPT_LABELS = {
  search_provider: { auto: ["自动（Claude 网页搜索）", "Automatic (Claude web search)"], claude: ["Claude 网页搜索（Anthropic API）", "Claude web search (Anthropic API)"], tavily: ["Tavily Search API", "Tavily Search API"], brave: ["Brave Search API", "Brave Search API"], searxng: ["SearXNG", "SearXNG"], none: ["无（只用手动资料）", "None (manual sources only)"] },
  model_provider: { auto: ["自动", "Automatic"], anthropic: ["Anthropic API（Claude）", "Anthropic API (Claude)"], openai: ["OpenAI API", "OpenAI API"], none: ["无（人工编码）", "None (manual coding)"] },
};
const optLabel = (n, o) => ((OPT_LABELS[n] || {})[o] ? L(OPT_LABELS[n][o][0], OPT_LABELS[n][o][1]) : o);
function setLabel(n) {
  const d = SET_LABELS[n];
  if (!d) return `<label>${esc(n)}</label>`;
  return `<label title="${esc(n)}">${esc(L(d[0], d[1]))}</label>${d[2] ? `<div class="small muted set-help">${esc(L(d[2], d[3]))}</div>` : ""}`;
}

// ------------------------------------------------------------------ home
function serviceList() {
  const s = STATUS;
  // Same status detection as before; only the wording and grouping changed (label-only, 2026-10-06).
  const li = (ok, label, text) => `<li><span class="dot ${ok}"></span><b>${label}</b> — ${text}</li>`;
  const prov = (ok, p, model, status) => `<li class="svc-prov" data-svc="${p}"><span class="dot ${ok}"></span><b>${esc(CODER[p])} ${L("编码", "coding")}</b> — ${esc(PROV[p] === "Claude" ? "Anthropic" : "OpenAI")} ${abbr("API")}
      <div class="small svc-sub">${L("模型", "Model")}: <span class="mono">${esc(model || "—")}</span><br>${L("状态", "Status")}: ${status}</div></li>`;
  const h = (txt) => `<li class="svc-head small muted">${txt}</li>`;
  return `<ul class="services" style="padding-left:0;list-style:none;margin:0">
    ${h(L("外部服务", "External services"))}
    ${li(s.search_provider ? (s.search_is_test ? "warn" : "ok") : "bad", t("svc_search"), s.search_provider ? (s.search_is_test ? t("svc_test") : esc(searchName(s.search_provider)).replace(" API", ` ${abbr("API")}`)) : t("svc_none_search"))}
    ${h(L("AI 编码模型", "AI coding providers"))}
    ${s.providers && (s.providers.anthropic.configured || s.providers.openai.configured) ? "" : li("warn", t("svc_model"), t("svc_none_model"))}
    ${s.providers ? prov(s.providers.anthropic.configured ? "ok" : "warn", "anthropic", provModel("anthropic"), s.providers.anthropic.configured ? L("已配置", "configured") : L("未配置（ANTHROPIC_API_KEY）", "not configured (ANTHROPIC_API_KEY)")) : ""}
    ${s.providers ? prov(s.providers.openai.configured ? (s.providers.openai.sdk_installed ? "ok" : "bad") : "warn", "openai", s.providers.openai.model, s.providers.openai.configured ? L("已配置", "configured") + (s.providers.openai.sdk_installed ? "" : L(" · 未安装 openai 软件包", " · openai package not installed")) : L("未配置（OPENAI_API_KEY）— OpenAI 选项不会显示", "not configured (OPENAI_API_KEY) — OpenAI options are hidden")) : ""}
    ${h(L("内部处理", "Internal processing"))}
    ${li(s.ocr_available ? "ok" : "warn", L("扫描文件文字识别", "Scanned-document text recognition"), s.ocr_available ? `Tesseract ${abbr("OCR")}` : (LANG === "zh" ? `Tesseract ${abbr("OCR")} 未安装 — 扫描页会被标记为未读取` : `Tesseract ${abbr("OCR")} not installed — scanned pages are reported as unread`))}
    ${li(s.embeddings ? "ok" : "warn", L("证据检索", "Evidence retrieval"), s.embeddings ? `${L("神经向量", "embeddings")} + ${abbr("BM25")}` : `${abbr("LSA")} + ${abbr("BM25")} <span class="small muted">${L("（LSA 是近似方法，非神经向量）", "(LSA approximation, not neural embeddings)")}</span>`)}
  </ul>
  <p class="small muted svc-abbr">${["API", "OCR", "LSA", "BM25"].map((a) => `${a} = ${esc(L(ABBR[a][0], ABBR[a][1]))}`).join(" · ")}</p>
  <p class="small muted" style="margin-top:10px">${LANG === "zh" ? "配置方法见“设置”页。" : "How to configure: see Settings."} <a href="#/settings">→</a></p>`;
}
function providerChoiceHtml(modes, sel) {
  // Three mutually exclusive, keyboard-accessible choices (native radio group). Disabled ones say why (D-036).
  return `<fieldset class="pchoice" id="providerChoice"><legend>${L("编码模型选择", "Coding-provider selection")}</legend>
    ${modes.map((m) => `<label class="pcard ${m.available ? "" : "off"} ${m.mode === sel ? "on" : ""}">
      <input type="radio" name="pmode" value="${esc(m.mode)}" ${m.mode === sel ? "checked" : ""} ${m.available ? "" : "disabled"} aria-describedby="ph_${esc(m.mode)}">
      <span><b>${esc(modeText(m.mode))}</b>${m.available ? modeModelsHtml(m.mode) : ""}<span class="small muted" id="ph_${esc(m.mode)}">${esc(m.available ? modeHelp(m.mode) : L("不可用：", "Unavailable: ") + (m.reason || ""))}</span></span></label>`).join("")}
    </fieldset>`;
}
const COST_HELP = ["预计费用：按典型输出量估算的低端值；最高估计费用：每次请求都用满全部额度的最坏情况（预算检查使用）。", "Expected cost: low end, from a typical output size. Maximum estimated cost: worst case with every request using its full allowance (used by the budget check)."];
const costPair = (lo, hi) => `<span title="${esc(L(COST_HELP[0], COST_HELP[1]))}">${L("预计费用", "Expected cost")} ${money(lo)} · ${L("最高估计费用", "Maximum estimated cost")} <b>${money(hi)}</b></span>`;
function estimateHtml(e) {
  // Labels only: every number below is the same value as before, shown with clearer names.
  const pl = (p) => p.selected
    ? `<div>${esc(provCoding(p.provider))} · <span class="mono">${esc(p.model)}</span></div><div>${costPair(p.cost_low, p.cost_high)}${p.provider === "openai" ? ` <span class="small muted">(${L("OpenAI 编码预算", "OpenAI coding budget")} ${money(e.openai_budget_usd)})</span>` : ""}${p.price_note ? ` <span class="badge warn" title="${esc(p.price_note)}">${L("价格需核对", "check price")}</span>` : ""}</div>`
    : `<div class="muted">${esc(provCoding(p.provider))}</div><div class="muted">${L("未选择", "Not selected")} — $0.00</div>`;
  return `<div class="kv">
      <div>${L("共享网页研究", "Shared web research")}${e.search_provider ? ` — ${esc(searchName(e.search_provider))}` : ""} <span class="small muted">${L("（只做一次）", "(runs once)")}</span></div><div>${!e.search_provider ? L("未配置搜索服务（只用手动添加的资料）", "no search service configured (manual sources only)") : e.search_cost_max != null ? `≤ ${money(e.search_cost_max)} <span class="small muted">(${e.search_queries_max} ${L("次查询上限", "queries max")})</span>` : L("未配置搜索价格", "no search price configured")}</div>
      ${(e.providers || []).map(pl).join("")}
      <div><b>${L("合计 — 最高估计费用", "Combined — maximum estimated cost")}</b></div><div><b>${money(e.combined_high)}</b> <span class="small muted">${L("模型：预计", "models: expected")} ${money(e.cost_low)} · ${L("最高", "maximum")} ${money(e.cost_high)}</span></div>
      <div>${L("本案例总上限", "Case cap (all providers + search)")}</div><div>${money(e.budget_usd)}</div>
      <div>${L("请求次数上限", "Request caps")}</div><div>${L("全部模型", "all providers")} ${e.max_model_attempts_per_case} · OpenAI API ${e.max_openai_attempts_per_case}</div></div>
    ${e.minimum_check ? `<div class="callout bad small">${esc(e.minimum_check)}</div>` : ""}
    ${!e.minimum_check && e.combined_high != null && (e.combined_high > e.budget_usd || (e.providers || []).some((p) => p.selected && p.provider === "openai" && p.cost_high > e.openai_budget_usd)) ? `<div class="callout warn small">${L("最坏情况高于本案例的上限。花费不会超过上限：编码开始前会暂停，请你把上限提高到一个明确的金额，或者停在那里。最坏情况假设每次请求都用满全部额度；目前唯一一次实测的完整 GPT 运行，实际花费约为最坏情况的 1/9。", "The worst case is above this case's cap. Spending never exceeds the cap: before coding, the run pauses and asks you to raise it to an explicit amount, or to stop. The worst case assumes every request uses its full allowance; in the one full GPT run measured so far, the actual cost was about 1/9 of the worst case.")}</div>` : ""}
    <p class="small muted">${L("初步估算：还不知道会找到哪些资料。最高值是预算检查使用的“最坏情况预留”。研究完成后、任何付费模型请求之前，会根据实际证据重新计算。", "Preliminary estimate: the sources are not known yet. The high end is the worst-case reserve used by the budget check. After research and before any paid model request, it is recalculated from the evidence actually found.")}</p>`;
}
// D-045: two mutually exclusive run modes on the first form. Search only is the default.
const RUN_MODES = {
  search_only: { title: ["只搜索", "Search only"], help: ["查找并整理相关来源，不运行编码分析。", "Find and organize relevant sources without running coding analysis."], start: ["搜索来源", "Search sources"] },
  search_analyze: { title: ["搜索并分析", "Search & analyze"], help: ["查找相关来源，并生成编码建议供人工复核。", "Find relevant sources and generate coding suggestions for human review."], start: ["搜索并分析", "Search & analyze"] },
};
function runModeHtml(sel) {
  return `<fieldset class="pchoice" id="runModeChoice"><legend>${L("运行方式", "What to run")}</legend>
    ${Object.entries(RUN_MODES).map(([k, m]) => `<label class="pcard ${k === sel ? "on" : ""}">
      <input type="radio" name="rmode" value="${k}" ${k === sel ? "checked" : ""} aria-describedby="rh_${k}">
      <span><b>${esc(L(m.title[0], m.title[1]))}</b><span class="small muted" id="rh_${k}">${esc(L(m.help[0], m.help[1]))}</span></span></label>`).join("")}
    </fieldset>`;
}
async function renderHome() {
  const st = STATUS.settings;
  const modes = STATUS.modes || [];
  const avail = modes.filter((m) => m.available);
  let rmode = "search_only";
  let entry = "single";  // D-057: one case, or a batch of cases sharing the choices below
  let parsed = null;     // last batch preview
  const startLabel = () => entry === "batch"
    ? `${L(RUN_MODES[rmode].start[0], RUN_MODES[rmode].start[1])} — ${parsed && parsed.n_ok ? parsed.n_ok : "…"} ${L("个案例", "cases")}`
    : L(RUN_MODES[rmode].start[0], RUN_MODES[rmode].start[1]);
  // Safe default: Claude only when available; otherwise nothing is pre-selected (never silently a costlier option).
  let pmode = avail.some((m) => m.mode === "anthropic_only") ? "anthropic_only" : null;
  app.innerHTML = `<div class="hero">
    <div class="panel form">
      <h1>${t("hero_title")}</h1><p class="sub">${t("hero_sub")}</p>
      <div class="tabs" id="entryTabs" role="tablist" style="margin-top:6px">
        <a href="#/" role="tab" data-entry="single" class="active">${L("单个案例", "Single case")}</a>
        <a href="#/" role="tab" data-entry="batch">${L("批量输入", "Batch")}</a></div>
      <label for="f_name" class="single-only">${t("f_name")}</label><input id="f_name" class="single-only" placeholder="${esc(t("f_name_ph"))}">
      <div class="grid2 single-only"><div><label for="f_location">${t("f_location")}</label><input id="f_location" placeholder="${esc(t("f_location_ph"))}"></div>
      <div><label for="f_date">${t("f_date")}</label><input id="f_date" placeholder="${esc(t("f_date_ph"))}"></div></div>
      <label for="f_aliases" class="single-only">${t("f_aliases")}</label><input id="f_aliases" class="single-only" placeholder="e.g. Kerr County flood; Camp Mystic flood">
      <div class="single-only"><label for="f_details">${t("f_details")}</label><textarea id="f_details" rows="2" placeholder="${esc(t("f_details_ph"))}"></textarea>
        <p class="small muted" style="margin:2px 0 0">${L("用于搜索和来源核查：案例名称只是描述时尤其有用。", "Used for searching and for checking sources: especially useful when the case name is only a description.")}</p>
        <label for="f_links">${t("f_links")}</label><textarea id="f_links" rows="2" placeholder="https://..."></textarea>
        <p class="small muted" style="margin:2px 0 0">${L("已经知道的报告、新闻稿、新闻链接会被优先读取。", "Reports, news releases and articles you already know are read first.")}</p></div>
      <div id="batchFields" hidden>
        <label for="b_name">${L("批次名称", "Batch name")}</label><input id="b_name" placeholder="${esc(L("例如：2026 春季 50 个洪水案例", "e.g. Spring 2026 flood cases"))}">
        <label for="b_text">${L("从 Excel 粘贴（每行一个案例）", "Paste from Excel (one case per row)")}</label>
        <textarea id="b_text" rows="7" placeholder="${esc(L("事件名称\t地点\t日期\t别名\t详细信息\t链接\nMarshall Fire\tBoulder County, Colorado\t2021-12-30", "Incident\tLocation\tDate\tAliases\tDetails\tLinks\nMarshall Fire\tBoulder County, Colorado\t2021-12-30"))}"></textarea>
        <p class="small muted" style="margin:4px 0">${L("第一行可以是列名（Incident / Location / Date / Aliases / Details / Links，或中文/常见写法）；没有列名时按“名称、地点、日期、别名、详细信息、链接”的顺序读取。最多 100 行。", "The first row may name the columns (Incident / Location / Date / Aliases / Details / Links, or common variants); without names, columns are read as name, location, date, aliases, details, links. Up to 100 rows.")}</p>
        <div class="row" style="gap:8px;align-items:center"><label class="small" style="margin:0">${L("或上传文件", "Or upload a file")}</label><input id="b_file" type="file" accept=".xlsx,.xlsm,.csv,.tsv,.txt" style="width:auto">
          <button id="b_previewBtn" class="small">${L("预览", "Preview")}</button></div>
        <div id="b_previewBox" style="margin-top:8px"></div>
      </div>
      <div id="analyzeOpts" hidden>
      ${avail.length ? providerChoiceHtml(modes, pmode) : `<div class="callout warn small" style="margin-top:12px"><b>${L("编码模型选择", "Coding-provider selection")}</b>: ${L("服务器没有配置任何模型密钥。研究照常进行，结果留给你手动编码。", "No model key is configured on the server. Research runs as usual and the results are left for manual coding.")}</div>`}
      ${avail.length ? `<label class="chk" style="margin-top:8px"><input type="checkbox" id="pauseChk" style="width:auto"> ${L("可选：研究完成后先暂停，等我批准再开始付费编码", "Optional: pause for my approval after research, before paid coding starts")}</label>` : ""}
      </div>
      <details style="margin-top:10px"><summary>${t("f_advanced")}</summary>
        <div class="grid3">
          <div><label>${t("s_rounds")}</label><input id="s_rounds" type="number" min="0" value="${st.max_search_rounds}"></div>
          <div><label>${t("s_queries")}</label><input id="s_queries" class="estIn" type="number" min="1" value="${st.max_queries}"></div>
          <div><label>${t("s_fetch")}</label><input id="s_fetch" type="number" min="1" value="${st.max_fetch}"></div>
          <div><label>${t("s_pages")}</label><input id="s_pages" type="number" min="1" max="5" value="${st.pages_per_query}"></div>
          <div><label>${t("s_time")}</label><input id="s_time" type="number" min="1" value="${st.time_limit_minutes}"></div>
          <div><label>${t("s_budget")}</label><input id="s_budget" class="estIn" type="number" min="0" step="0.5" value="${st.budget_usd}"></div>
          <div><label>${L("OpenAI 预算（美元）", "OpenAI budget ($)")}</label><input id="s_obudget" class="estIn" type="number" min="0" step="0.5" value="${st.openai_budget_usd}"></div>
        </div></details>
      <div class="panel" style="margin-top:12px" id="estBox" aria-live="polite"><h3 style="margin-top:0">${t("est_title")}</h3><div class="muted">${t("loading")}</div></div>
      ${runModeHtml(rmode)}
      <div class="row" style="margin-top:16px"><button class="primary" id="startBtn">${esc(startLabel())}</button><span class="spacer"></span><span id="draftNote" class="small muted" hidden>${L("已恢复上次未提交的内容", "Unsent entries restored")}</span><button id="clearDraftBtn" class="small" hidden>${L("清空表单", "Clear form")}</button></div>
    </div>
    <div>
      <div class="panel"><h3 style="margin-top:0">${t("services")}</h3>${serviceList()}</div>
    </div></div>`;
  let est = null;
  const formQuery = () => `budget_usd=${encodeURIComponent($("#s_budget").value)}&openai_budget_usd=${encodeURIComponent($("#s_obudget").value)}&max_queries=${encodeURIComponent($("#s_queries").value)}`;
  const refresh = async () => {
    if (rmode === "search_only") {  // no model is used: show only the search part of the estimate
      try {
        est = await api("GET", `/api/estimate_preview?mode=single&${formQuery()}`);
        $("#estBox").innerHTML = `<h3 style="margin-top:0">${t("est_title")} · <span class="small">${esc(L("只搜索", "Search only"))}</span></h3>
          <div class="kv"><div>${L("网页搜索", "Web search")}${est.search_provider ? ` — ${esc(searchName(est.search_provider))}` : ""}</div><div>${!est.search_provider ? L("未配置搜索服务（只用手动添加的资料）", "no search service configured (manual sources only)") : est.search_cost_max != null ? `≤ ${money(est.search_cost_max)} <span class="small muted">(${est.search_queries_max} ${L("次查询上限", "queries max")})</span>` : L("未配置搜索价格", "no search price configured")}</div>
          <div>${L("编码模型请求", "Coding-model requests")}</div><div>${L("无", "none")} — $0.00</div>
          <div>${L("本案例总上限", "Case cap")}</div><div>${money(est.budget_usd)}</div></div>
          <p class="small muted">${L("只做来源查找、去重、相关性检查、排序和读取。相关性检查是按事件名称、地点和年份做文字匹配，不用 AI。之后可以随时在案例里点“继续分析”。", "Only source discovery, de-duplication, relevance check, ranking and retrieval. The relevance check matches the incident name, place and year in the text; it does not use AI. You can continue to analysis later from the case.")}</p>`;
        $("#startBtn").disabled = false;
      } catch (err) { $("#estBox").innerHTML = `<div class="callout bad small">${esc(err.message)}</div>`; $("#startBtn").disabled = false; }
      return;
    }
    if (avail.length && !pmode) { $("#estBox").innerHTML = `<h3 style="margin-top:0">${t("est_title")}</h3><p class="muted">${L("请先选择编码模型。", "Choose a coding-provider option first.")}</p>`; $("#startBtn").disabled = true; return; }
    try {
      est = await api("GET", `/api/estimate_preview?mode=${encodeURIComponent(pmode || "single")}&${formQuery()}`);
      $("#estBox").innerHTML = `<h3 style="margin-top:0">${t("est_title")} · <span class="small">${esc(modeText(pmode || "single"))}</span></h3>${avail.length ? estimateHtml(est) : `<p>${t("svc_none_model")}</p>`}`;
      $("#startBtn").disabled = !!(avail.length && (!pmode || est.minimum_check));
    } catch (err) { $("#estBox").innerHTML = `<div class="callout bad small">${esc(err.message)}</div>`; $("#startBtn").disabled = true; }
  };
  $$("input[name=rmode]").forEach((r) => (r.onchange = () => {
    rmode = r.value;
    $$("#runModeChoice .pcard").forEach((c) => c.classList.toggle("on", c.querySelector("input").checked));
    $("#analyzeOpts").hidden = rmode !== "search_analyze";
    $("#startBtn").textContent = startLabel();
    refresh();
  }));
  $$("input[name=pmode]").forEach((r) => (r.onchange = () => {
    pmode = r.value;
    $$("#providerChoice .pcard").forEach((c) => c.classList.toggle("on", c.querySelector("input").checked));
    refresh();
  }));
  $$(".estIn").forEach((x) => (x.onchange = refresh));
  // D-056: keep what was typed in this form when the researcher opens another page and comes back. Stored in this
  // browser only (localStorage, best effort); cleared when the case is created or with "Clear form". Limit fields are
  // restored only if they had been changed from the defaults, so a newer default (Settings) is never hidden by a draft.
  const DRAFT_TEXT = ["f_name", "f_location", "f_date", "f_aliases", "f_details", "f_links", "b_name", "b_text"];
  const DRAFT_NUM = ["s_rounds", "s_queries", "s_fetch", "s_pages", "s_time", "s_budget", "s_obudget"];
  const numDefaults = Object.fromEntries(DRAFT_NUM.map((id) => [id, $("#" + id).value]));
  const saveDraft = () => {
    const d = { text: {}, num: {}, rmode, pmode, entry, pause: !!($("#pauseChk") && $("#pauseChk").checked) };
    DRAFT_TEXT.forEach((id) => { d.text[id] = $("#" + id).value; });
    DRAFT_NUM.forEach((id) => { if ($("#" + id).value !== numDefaults[id]) d.num[id] = $("#" + id).value; });
    const empty = DRAFT_TEXT.every((id) => !d.text[id].trim()) && !Object.keys(d.num).length;
    draftStore(empty ? null : d);
    $("#clearDraftBtn").hidden = empty;
  };
  const draft = draftStore();
  if (draft) {
    DRAFT_TEXT.forEach((id) => { if (draft.text && draft.text[id] != null) $("#" + id).value = draft.text[id]; });
    DRAFT_NUM.forEach((id) => { if (draft.num && draft.num[id] != null) $("#" + id).value = draft.num[id]; });
    if (Object.keys(draft.num || {}).length) $("#s_rounds").closest("details").open = true;
    const rm = $(`input[name=rmode][value="${draft.rmode}"]`);
    if (rm && !rm.checked) { rm.checked = true; rm.onchange(); }
    const pm = draft.pmode && $(`input[name=pmode][value="${draft.pmode}"]`);
    if (pm && !pm.checked) { pm.checked = true; pm.onchange(); }
    if ($("#pauseChk")) $("#pauseChk").checked = !!draft.pause;
    if (draft.entry === "batch") setEntry("batch");
    $("#draftNote").hidden = false;
    $("#clearDraftBtn").hidden = false;
  }
  $$(".hero .form input, .hero .form textarea").forEach((x) => x.addEventListener("input", saveDraft));
  $$(".hero .form input[type=radio], .hero .form input[type=checkbox]").forEach((x) => x.addEventListener("change", saveDraft));
  $("#clearDraftBtn").onclick = () => { draftStore(null); renderHome(); };
  refresh();
  const confirmStart = (checks) => new Promise((resolve) => {
    const unverified = Object.entries(checks || {}).filter(([, v]) => !v.verified);
    $("#modalRoot").innerHTML = `<div class="modal-bg"><div class="modal" style="width:min(600px,100%)" role="dialog" aria-modal="true" aria-labelledby="csTitle">
      <header><b id="csTitle">${L("确认开始研究", "Confirm and start research")}</b></header><div class="body">
      <div class="kv"><div>${L("编码模型选择", "Coding-provider selection")}</div><div><b>${esc(modeText(pmode))}</b>${modeModelsHtml(pmode) ? `<br>${modeModelsHtml(pmode)}` : ""}</div>
        <div>${L("网页研究", "Web research")}</div><div>${L("一次共享搜索（不会因为选了两个模型而搜索两次）", "One shared search (never repeated because two providers are selected)")}</div></div>
      ${estimateHtml(est)}
      ${unverified.length ? `<div class="callout warn small">${unverified.map(([p, v]) => `${esc(provApi(p))}: ${esc(v.reason || L("暂时无法验证", "could not verify now"))}`).join("<br>")}</div>` : ""}
      <ul class="small">
        <li>${L("实际费用取决于找到的证据和模型的输出；服务器会强制执行上面的上限。", "Actual cost depends on the evidence retrieved and on model output; the caps above are enforced by the server.")}</li>
        <li>${L("已经发出的请求即使之后停止，也可能被计费。", "A request already sent may still be billed if you stop later.")}</li>
        <li>${$("#pauseChk") && $("#pauseChk").checked ? L("研究完成后会先暂停，显示精确估算，等你批准才开始付费编码。", "After research the job pauses with an exact estimate; paid coding starts only when you approve.") : L("研究完成后会直接开始编码（仍受上限约束）。", "Coding starts right after research (still within the caps).")}</li>
        ${pmode === "dual_independent" ? `<li>${esc(modeHelp("dual_independent"))}</li>` : ""}</ul>
      <div class="row" style="margin-top:12px"><button class="primary" id="csOk">${L("确认并开始", "Confirm and start")}</button><button id="csCancel">${L("取消", "Cancel")}</button></div></div></div></div>`;
    const done = (v) => { $("#modalRoot").innerHTML = ""; resolve(v); };
    $("#csOk").onclick = () => done(true); $("#csCancel").onclick = () => done(false); $("#csOk").focus();
  });
  // ---- D-057: batch entry
  const renderPreview = () => {
    const box = $("#b_previewBox");
    if (!parsed) { box.innerHTML = ""; return; }
    const bad = parsed.rows.filter((r) => r.problems.length), warn = parsed.rows.filter((r) => r.warning);
    box.innerHTML = `<div class="small"><b>${parsed.n_ok}</b> ${L("个案例可以创建", "cases ready")}${bad.length ? ` · <span class="badge bad">${bad.length} ${L("行有问题，将跳过", "rows with problems will be skipped")}</span>` : ""}${warn.length ? ` · <span class="badge warn">${warn.length} ${L("行有提醒（见“检查”列）", "rows with warnings (see Check)")}</span>` : ""} · ${parsed.header_detected ? L("已识别列名", "column names recognised") : L("没有列名：按内容识别各列", "no column names: columns recognised by content")} — ${esc(colSummary(parsed))}</div>
      ${(parsed.issues || []).map((x) => `<div class="callout bad small">${esc(x)}</div>`).join("")}
      ${(parsed.notices || []).map((x) => `<div class="callout warn small">${esc(x)}</div>`).join("")}
      <div style="max-height:260px;overflow:auto;margin-top:6px"><table class="small"><thead><tr><th>${L("行", "Line")}</th><th>${t("f_name")}</th><th>${t("f_location")}</th><th>${t("f_date")}</th><th>${L("别名 / 说明", "Aliases / details")}</th><th>${L("检查", "Check")}</th></tr></thead><tbody>
      ${parsed.rows.map((r) => `<tr><td>${r.line}</td><td>${esc(r.name)}</td><td>${esc(r.location)}</td><td>${esc(r.date_text)}</td><td>${esc([r.aliases, (r.details || "").slice(0, 60)].filter(Boolean).join(" · "))}</td><td>${r.problems.length ? `<span class="badge bad">${esc(r.problems.join("; "))}</span>` : r.warning ? `<span class="badge warn">${esc(r.warning)}</span>` : "✓"}</td></tr>`).join("")}
      </tbody></table></div>`;
  };
  const preview = async () => {
    const f = $("#b_file").files[0];
    try {
      parsed = f ? await api("POST", "/api/batches/parse", { filename: f.name, data: await fileToB64(f) })
        : await api("POST", "/api/batches/parse", { text: $("#b_text").value });
    } catch (err) { parsed = null; toast(err.message, true); }
    renderPreview();
    $("#startBtn").textContent = startLabel();
    return parsed;
  };
  $("#b_previewBtn").onclick = (ev) => { ev.preventDefault(); preview(); };
  $("#b_file").onchange = () => preview();
  $("#b_text").addEventListener("input", () => { if (parsed && !$("#b_file").files[0]) { parsed = null; renderPreview(); $("#startBtn").textContent = startLabel(); } });
  function setEntry(e) {  // a declaration (hoisted): the saved-entries restore above may call it
    entry = e;
    $$("#entryTabs a").forEach((a) => a.classList.toggle("active", a.dataset.entry === e));
    $$(".single-only").forEach((el) => { el.hidden = e !== "single"; });  // D-057: the single-case page keeps its structure
    $("#batchFields").hidden = e !== "batch";
    $("#startBtn").textContent = startLabel();
  }
  $$("#entryTabs a").forEach((a) => (a.onclick = (ev) => { ev.preventDefault(); setEntry(a.dataset.entry); saveDraft(); }));
  const confirmBatch = (rows) => new Promise((resolve) => {
    const n = rows.length, cap = +$("#s_budget").value || est?.budget_usd || 0;
    const perHigh = rmode === "search_only" ? est?.search_cost_max : est?.combined_high;
    $("#modalRoot").innerHTML = `<div class="modal-bg"><div class="modal" style="width:min(620px,100%)" role="dialog" aria-modal="true" aria-labelledby="cbTitle">
      <header><b id="cbTitle">${L("确认开始批量研究", "Confirm and start the batch")}</b></header><div class="body">
      <div class="kv"><div>${L("批次", "Batch")}</div><div><b>${esc($("#b_name").value.trim() || L("（自动命名）", "(automatic name)"))}</b></div>
        <div>${L("案例数", "Cases")}</div><div><b>${n}</b>${parsed && parsed.n_bad ? ` <span class="small muted">(${parsed.n_bad} ${L("行有问题已跳过", "rows with problems skipped")})</span>` : ""}</div>
        <div>${L("运行方式", "What to run")}</div><div>${esc(L(RUN_MODES[rmode].title[0], RUN_MODES[rmode].title[1]))}${rmode === "search_analyze" && pmode ? ` · ${esc(modeText(pmode))}` : ""}</div>
        <div>${L("每个案例：最高估计费用", "Per case: maximum estimated cost")}</div><div>${perHigh != null ? money(perHigh) : "?"}</div>
        <div>${L("每个案例的预算上限", "Per case: budget cap")}</div><div>${money(cap)}</div>
        <div><b>${L("整批的硬性上限", "Whole batch: hard ceiling")}</b></div><div><b>${money(n * cap)}</b> <span class="small muted">(${n} × ${money(cap)})</span></div></div>
      <ul class="small">
        <li>${L("每个案例都是普通案例：有自己的预算、上限、来源、复核和导出；这里选的设置会复制到每个案例。", "Each case is an ordinary case with its own budget, limits, sources, review and export; the choices here are copied into every case.")}</li>
        <li>${L("服务器一次只运行一个任务，案例会依次进行，50 个案例可能需要 8–16 小时。关闭浏览器也会继续运行。", "The server runs one job at a time, so the cases run one after another; 50 cases can take 8–16 hours. They keep running if you close the browser.")}</li>
        ${rmode === "search_analyze" ? `<li>${L("如果某个案例的费用可能超过它的上限，那个案例会暂停等你批准，其他案例继续。", "If a case could exceed its own cap, that case pauses for your approval; the others continue.")}</li>` : `<li>${L("之后可以在批次页面点“分析整批”。", "Later you can choose Analyze whole batch on the batch page.")}</li>`}</ul>
      <div class="row" style="margin-top:12px"><button class="primary" id="cbOk">${L("确认并开始", "Confirm and start")}</button><button id="cbCancel">${L("取消", "Cancel")}</button></div></div></div></div>`;
    const done = (v) => { $("#modalRoot").innerHTML = ""; resolve(v); };
    $("#cbOk").onclick = () => done(true); $("#cbCancel").onclick = () => done(false); $("#cbOk").focus();
  });
  const startBatch = async () => {
    const p = await preview();
    const rows = p ? p.rows.filter((r) => !r.problems.length) : [];
    if (!rows.length) { toast(L("没有可以创建的案例：请粘贴或上传带事件名称的行。", "No cases to create: paste or upload rows with an incident name."), true); return; }
    if ((p.issues || []).length) { toast(p.issues.join("; "), true); return; }
    const analyze = rmode === "search_analyze";
    if (analyze && pmode) {
      const checks = (await api("POST", "/api/providers/check", { mode: pmode })).providers || {};
      const bad = Object.entries(checks).filter(([, v]) => !v.ok);
      if (bad.length) { toast(bad.map(([pp, v]) => `${provApi(pp)}: ${v.reason}`).join(" · "), true); return; }
    }
    if (!(await confirmBatch(rows))) return;
    $("#startBtn").disabled = true; $("#startBtn").textContent = t("starting");
    try {
      const r = await api("POST", "/api/batches", {
        name: $("#b_name").value.trim(), rows, start: true, run_mode: rmode,
        ...(analyze && pmode ? { mode: pmode, pause_before_coding: $("#pauseChk").checked } : {}),
        settings: { max_search_rounds: +$("#s_rounds").value, max_queries: +$("#s_queries").value, max_fetch: +$("#s_fetch").value,
          pages_per_query: +$("#s_pages").value, time_limit_minutes: +$("#s_time").value, budget_usd: +$("#s_budget").value,
          openai_budget_usd: +$("#s_obudget").value },
      });
      draftStore(null);
      location.hash = `#/batch/${r.id}`;
    } catch (e) { toast(e.message, true); $("#startBtn").disabled = false; $("#startBtn").textContent = startLabel(); }
  };
  $("#startBtn").onclick = async () => {
    if (entry === "batch") return startBatch();
    const name = $("#f_name").value.trim();
    if (!name) { toast(t("f_name"), true); $("#f_name").focus(); return; }
    $("#startBtn").disabled = true; $("#startBtn").textContent = t("starting");
    const reset = () => { $("#startBtn").disabled = false; $("#startBtn").textContent = startLabel(); };
    const analyze = rmode === "search_analyze";
    try {
      let checks = {};
      if (analyze && pmode) {  // free, non-billable availability check before anything is created or searched
        checks = (await api("POST", "/api/providers/check", { mode: pmode })).providers || {};
        const bad = Object.entries(checks).filter(([, v]) => !v.ok);
        if (bad.length) { toast(bad.map(([p, v]) => `${provApi(p)}: ${v.reason}`).join(" · "), true); reset(); return; }
        if (!(await confirmStart(checks))) { reset(); return; }
      }
      const r = await api("POST", "/api/cases", {
        name, location: $("#f_location").value, date_text: $("#f_date").value, aliases: $("#f_aliases").value,
        details: $("#f_details").value, known_links: $("#f_links").value, start: true, run_mode: rmode,
        ...(analyze && pmode ? { mode: pmode, pause_before_coding: $("#pauseChk").checked } : {}),
        settings: { max_search_rounds: +$("#s_rounds").value, max_queries: +$("#s_queries").value, max_fetch: +$("#s_fetch").value,
          pages_per_query: +$("#s_pages").value, time_limit_minutes: +$("#s_time").value, budget_usd: +$("#s_budget").value,
          openai_budget_usd: +$("#s_obudget").value },
      });
      draftStore(null);  // D-056: the case exists now; the form starts empty next time
      location.hash = `#/case/${r.id}/progress`;
    } catch (e) { toast(e.message, true); reset(); }
  };
}

// D-056: the unsent New-research form, kept in this browser only. Falls back to memory when storage is unavailable.
let _draftMem = null;
function draftStore(v) {
  const K = "wfd_new_research_draft_v1";
  if (v === undefined) {
    try { const x = localStorage.getItem(K); return x ? JSON.parse(x) : _draftMem; } catch (e) { return _draftMem; }
  }
  _draftMem = v;
  try { if (v === null) localStorage.removeItem(K); else localStorage.setItem(K, JSON.stringify(v)); } catch (e) { /* memory only */ }
  return v;
}

// ------------------------------------------------------------------ cases
function statusBadge(job, caseStatus) {
  if (!job) return `<span class="badge" title="${esc(caseStatus)}">${esc(stText(CASE_TEXT, caseStatus))}</span>`;
  const cls = { done: "ok", running: "info", queued: "info", needs_input: "warn", failed: "bad", cancelled: "" }[job.status] || "";
  return `<span class="badge ${cls}" title="${esc(job.status)}">${esc(stText(JOB_TEXT, job.status))}${job.status === "running" ? " · " + esc(t("st_" + job.stage) || job.stage) : ""}</span>`;
}
// D-096: Edit mode on the Cases page — a small × on each case moves it to "Deleted cases" (restorable, nothing erased)
let EDIT_CASES = false;
async function renderCases() {
  const [rows, batches, deleted] = await Promise.all([api("GET", "/api/cases"), api("GET", "/api/batches").catch(() => []),
    EDIT_CASES ? api("GET", "/api/cases?deleted=1").catch(() => []) : Promise.resolve([])]);
  const single = rows.filter((c) => !c.batch_id);
  const busy = (c) => c.job && ["running", "queued"].includes(c.job.status);
  const delCell = (c) => EDIT_CASES ? `<td class="del-cell">${busy(c)
    ? `<span class="small muted" title="${esc(L("运行中或排队中的案例不能删除，请先停止", "A running or queued case cannot be deleted; stop it first"))}">—</span>`
    : `<button class="del-x" data-del="${c.id}" data-name="${esc(c.name)}" title="${esc(L("删除这个案例（移到“已删除的案例”，可以恢复）", "Delete this case (moves it to Deleted cases; can be restored)"))}" aria-label="${esc(L("删除案例", "Delete case"))} ${c.id}">×</button>`}</td>` : "";
  // D-098: run number next to the case number (plain gray text, no badge: owner 2026-12-10); latest run time under the created date
  const runTag = (c) => c.n_runs > 1 ? `<div class="small muted" title="${esc(L(`搜索/分析 ${c.n_research_runs} 次，重新编码 ${c.n_recode_runs} 次`, `${c.n_research_runs} research run(s), ${c.n_recode_runs} re-coding run(s)`))}">${L(`第 ${c.n_runs} 次`, `run ${c.n_runs}`)}</div>` : "";
  const caseRow = (c) => `<tr class="click" data-id="${c.id}"><td>${c.id}${runTag(c)}</td><td><b>${esc(c.name)}</b><div class="small muted">${esc(c.location)} · ${esc(c.date_text)}</div></td>
    <td>${statusBadge(c.job, c.status)}<div class="small" style="margin-top:4px">${statusPills(c.statuses)}</div></td><td>${c.n_sources}</td><td>${c.n_confirmed}</td><td class="small">${fmtTime(c.created_at)}${c.n_runs > 1 && c.last_run_at ? `<div class="muted">${L("最近运行", "last run")} ${fmtTime(c.last_run_at)}</div>` : ""}</td>${delCell(c)}</tr>`;
  const trash = EDIT_CASES ? `<h3>${L("已删除的案例", "Deleted cases")} <span class="small muted">${deleted.length}</span></h3>
    <div class="panel" style="padding:0"><table><tbody>${deleted.map((c) => `<tr><td>${c.id}</td><td><b>${esc(c.name)}</b><div class="small muted">${esc(c.location)} · ${esc(c.date_text)}</div></td>
      <td class="small muted">${L("删除于", "deleted")} ${fmtTime(c.deleted_at)}${c.deleted_batch_id ? ` · ${L("原批次", "from batch")} #${c.deleted_batch_id}` : ""}</td>
      <td style="text-align:right"><button class="ghost" data-restore="${c.id}">${L("恢复", "Restore")}</button></td></tr>`).join("") || `<tr><td class="muted">${t("none")}</td></tr>`}</tbody></table></div>
    <p class="small muted">${L("删除只是把案例移到这里：来源、结果、审核记录和费用都保留，可以随时恢复。", "Deleting only moves a case here: its sources, results, reviews and costs are kept, and it can be restored at any time.")}</p>` : "";
  app.innerHTML = `<div class="row"><h1>${t("cases_title")}</h1><span class="spacer"></span><button id="editCases" class="${EDIT_CASES ? "" : "ghost"}">${EDIT_CASES ? L("完成", "Done") : L("编辑", "Edit")}</button></div>
    ${batches.length ? `<h3>${L("批次", "Batches")}</h3><div class="panel" style="padding:0"><table><thead><tr><th>${L("批次", "Batch")}</th><th>${L("案例", "Cases")}</th><th>${L("状态", "Status")}</th><th>${t("c_created")}</th></tr></thead>
      <tbody>${batches.map((b) => `<tr class="click" data-batch="${b.id}"><td><b>📁 ${esc(b.name)}</b><div class="small muted">${esc(L(RUN_MODES[b.run_mode]?.title[0] || "", RUN_MODES[b.run_mode]?.title[1] || ""))}${b.mode ? ` · ${esc(modeText(b.mode))}` : ""}</div></td>
        <td>${b.n_cases}</td><td class="small">${batchCounts(b.counts)}</td><td class="small">${fmtTime(b.created_at)}</td></tr>`).join("")}</tbody></table></div>
      <h3>${L("单个案例", "Single cases")}</h3>` : ""}
    <div class="panel" style="padding:0">
    <table><thead><tr><th>#</th><th>${t("c_name")}</th><th>${t("c_status")}</th><th>${t("c_sources")}</th><th>${t("c_confirmed")}</th><th>${t("c_created")}</th>${EDIT_CASES ? "<th></th>" : ""}</tr></thead>
    <tbody>${single.map(caseRow).join("") || `<tr><td colspan="${EDIT_CASES ? 7 : 6}" class="muted">${t("none")}</td></tr>`}</tbody></table></div>${trash}`;
  $("#editCases").onclick = () => { EDIT_CASES = !EDIT_CASES; clearInterval(POLL); POLL = null; renderCases(); };
  $$("button[data-del]").forEach((b) => (b.onclick = async (ev) => {
    ev.stopPropagation();
    const ok = await askDialog({ title: L(`删除案例 #${b.dataset.del}？`, `Delete case #${b.dataset.del}?`),
      body: `<p>${L(`“${esc(b.dataset.name)}”会移到“已删除的案例”。来源、结果、审核、费用记录都保留，随时可以恢复。`,
        `“${esc(b.dataset.name)}” moves to Deleted cases. Its sources, results, reviews and cost records are kept, and it can be restored at any time.`)}</p>`,
      okText: L("删除", "Delete"), cancelText: L("取消", "Cancel") });
    if (!ok) return;
    try { await api("POST", `/api/cases/${b.dataset.del}/delete`, {}); toast(L("已移到“已删除的案例”", "Moved to Deleted cases")); renderCases(); } catch (e) { toast(e.message); }
  }));
  $$("button[data-restore]").forEach((b) => (b.onclick = async () => {
    try { await api("POST", `/api/cases/${b.dataset.restore}/restore`, {}); toast(L("已恢复", "Restored")); renderCases(); } catch (e) { toast(e.message); }
  }));
  $$("tr.click[data-id]").forEach((tr) => (tr.onclick = () => (location.hash = `#/case/${tr.dataset.id}/progress`)));
  $$("tr.click[data-batch]").forEach((tr) => (tr.onclick = () => (location.hash = `#/batch/${tr.dataset.batch}`)));
  if (!EDIT_CASES && rows.some((c) => c.job && ["running", "queued"].includes(c.job.status))) POLL = setInterval(() => location.hash === "#/cases" && renderCases(), 4000);
}

// D-057: status counts of a batch, e.g. "3 done · 1 running · 46 queued"
const BATCH_STATUS = { done: ["完成", "done"], running: ["运行中", "running"], queued: ["排队中", "queued"],
  needs_input: ["等待批准", "waiting for approval"], failed: ["失败", "failed"], cancelled: ["已取消", "cancelled"], new: ["未开始", "not started"] };
function batchCounts(counts) {
  const order = ["running", "needs_input", "failed", "queued", "done", "cancelled", "new"];
  return order.filter((k) => (counts || {})[k]).map((k) => `<span class="badge ${k === "failed" ? "bad" : k === "needs_input" ? "warn" : k === "done" ? "ok" : ""}">${counts[k]} ${esc(L(...(BATCH_STATUS[k] || [k, k])))}</span>`).join(" ") || "—";
}

// D-062: finished = latest job done and a model analysis exists (same rule as the server's export)
const MR_SELECTION = {};
const FD_UNREV = {};  // D-065: the "incl. unreviewed" tick survives the page's auto-refresh
function mrSel(bid) { return (MR_SELECTION[bid] = MR_SELECTION[bid] || new Set()); }
function mrDone(c) { return !!(c.analyzed && c.job && c.job.status === "done"); }
function renderBatchKeepScroll(id) { const y = window.scrollY; renderBatch(id).then(() => window.scrollTo(0, y)); }
async function renderBatch(id) {
  const b = await api("GET", `/api/batches/${id}`);
  const active = b.cases.some((c) => c.job && ["running", "queued"].includes(c.job.status));
  let qpos = {};  // D-071: case id → position in the whole server queue (1 = next)
  try { (await api("GET", "/api/queue")).order.forEach((q, i) => { if (!(q.case_id in qpos)) qpos[q.case_id] = { pos: i + 1, job: q.id }; }); } catch (e) { /* queue unavailable */ }
  app.innerHTML = `<div class="row"><div><a href="#/cases" class="small">← ${t("cases_title")}</a><h1>📁 ${esc(b.name)}</h1>
      <div class="muted">${L("批次", "Batch")} #${b.id} · ${b.n_cases} ${L("个案例", "cases")} · ${esc(L(RUN_MODES[b.run_mode]?.title[0] || "", RUN_MODES[b.run_mode]?.title[1] || ""))}${b.mode ? ` · ${esc(modeText(b.mode))}` : ""} · ${fmtTime(b.created_at)}${(b.settings || {}).rerun_of_batch ? ` · <a href="#/batch/${b.settings.rerun_of_batch}">${L("重新分析自批次", "re-run of batch")} #${b.settings.rerun_of_batch}</a>` : ""}</div></div></div>
    <div class="panel"><div class="kv"><div>${L("状态", "Status")}</div><div>${batchCounts(b.counts)}</div>
      <div>${L("整批已花费", "Spent (whole batch)")}</div><div>${money(b.spent_usd)}</div></div>
      <p class="small muted">${L("服务器一次运行一个任务，案例依次进行。每个案例有自己的预算和上限；某个案例暂停等你批准时，其他案例继续。", "The server runs one job at a time, so cases run one after another. Each case has its own budget and limits; if one case pauses for approval, the others continue.")}</p>
      ${await queueBox()}
      <div class="row" style="gap:8px;flex-wrap:wrap"><button class="primary" id="batchAnalyzeBtn">${L("分析整批", "Analyze whole batch")}</button>
        <button id="batchRerunBtn" title="${esc(L("把这批事件复制到一个新批次，重新搜索并分析。原批次、原案例和所有记录都不改动。", "Copy these incidents into a new batch and search + analyze them again. The original batch, its cases and all their records stay unchanged."))}">${L("重新分析（新批次）", "Re-run as new batch")}</button>
        <a href="/api/batches/${b.id}/export"><button>${L("导出整批 Excel（仅已复核的值）", "Export batch Excel (reviewed values)")}</button></a>
        <a href="/api/batches/${b.id}/export?unreviewed=1"><button>${L("导出整批 Excel（含未复核建议，已标记）", "Export batch Excel (incl. unreviewed, marked)")}</button></a>
        <button id="fdExportBtn" title="${esc(L("与单个案例导出相同的全部工作表（结果、证据、模型建议、来源、搜索日志、费用等），所选案例合并在一个文件里，每行前两列标明案例。", "The same sheets as the single-case export (results, evidence, model suggestions, sources, search log, usage…) for the selected cases in one file; the first two columns of every row name the case."))}">${L("导出所选案例的完整细节", "Export full details (selected)")} <span id="fdCount"></span></button>
        <label class="small" style="display:inline-flex;align-items:center;gap:4px;white-space:nowrap"><input type="checkbox" id="fdUnrev" style="width:auto;margin:0" ${FD_UNREV[b.id] ? "checked" : ""}>${L("包含未复核的模型建议（已标记）", "incl. unreviewed suggestions (marked)")}</label>
        <button id="mrExportBtn" title="${esc(L("工作簿原有的列；每个案例一行 Claude、一行 GPT；案例之间空一行。只含已完成分析的案例。模型建议未经人工复核。", "Workbook columns; one Claude row and one GPT row per case; a blank row between cases. Finished, analysed cases only. Model suggestions are not human-reviewed."))}">${L("导出所选案例的模型答案", "Export model answers (selected)")} <span id="mrCount"></span></button></div>
      <p class="small muted" style="margin:6px 0 0">${L("勾选下表中已完成的案例（未完成的不能选），再选择导出方式。", "Tick finished cases in the table below (unfinished ones cannot be ticked), then choose an export.")}</p></div>
    <div class="panel" style="padding:0"><table><thead><tr><th><input type="checkbox" id="mrAll" title="${esc(L("全选已完成的案例", "Select all finished cases"))}" aria-label="${esc(L("全选已完成的案例", "Select all finished cases"))}"></th><th>#</th><th>${t("c_name")}</th><th>${t("c_status")}</th><th>${t("c_sources")}</th><th>${t("c_confirmed")}</th></tr></thead>
    <tbody>${b.cases.map((c) => `<tr class="click" data-id="${c.id}"><td class="mr-td">${mrDone(c) ? `<input type="checkbox" class="mr-pick" data-pick="${c.id}" ${mrSel(b.id).has(c.id) ? "checked" : ""} aria-label="${esc(L("选择", "Select") + " " + c.name)}">` : `<input type="checkbox" disabled title="${esc(L("尚未完成分析", "Not finished / not analysed yet"))}">`}</td><td>${c.id}</td><td><b>${esc(c.name)}</b><div class="small muted">${esc(c.location)} · ${esc(c.date_text)}</div></td>
      <td>${statusBadge(c.job, "")}${qpos[c.id] ? ` <span class="small muted">${L("队列第", "queue #")}${qpos[c.id].pos}${L(" 位", "")}</span>${qpos[c.id].pos > 1 ? ` <button class="small run-next" data-job="${qpos[c.id].job}" title="${esc(L("移到队列最前面：当前任务结束后先分析这个案例", "Move to the front: this case starts as soon as the current job ends"))}">${L("先跑这个", "Run next")}</button>` : ""}` : ""}<div class="small" style="margin-top:4px">${statusPills(c.statuses)}</div></td><td>${c.n_sources}</td><td>${c.n_confirmed}</td></tr>`).join("") || `<tr><td colspan="6" class="muted">${t("none")}</td></tr>`}</tbody></table></div>`;
  $$("tr.click[data-id]").forEach((tr) => (tr.onclick = (e) => { if (e.target.closest(".mr-td") || e.target.closest(".run-next")) return; location.hash = `#/case/${tr.dataset.id}/progress`; }));
  $$(".run-next").forEach((bt) => (bt.onclick = async (e) => {
    e.stopPropagation();
    const r = await api("POST", `/api/jobs/${bt.dataset.job}/run_next`);
    toast(L(`已移到队列第 ${r.position} 位`, `Moved to queue position ${r.position}`));
    renderBatchKeepScroll(id);
  }));
  $("#batchAnalyzeBtn").onclick = () => analyzeBatch(b);
  $("#batchRerunBtn").onclick = () => rerunBatchNew(b);
  wireQueueBox(() => renderBatchKeepScroll(id));
  // D-062: pick finished cases for the model-rows export; the choice survives the page's auto-refresh
  const sel = mrSel(b.id), doneIds = b.cases.filter(mrDone).map((c) => c.id);
  const sync = () => { $("#mrCount").textContent = `(${sel.size})`; $("#mrExportBtn").disabled = !sel.size;
    $("#fdCount").textContent = `(${sel.size})`; $("#fdExportBtn").disabled = !sel.size;
    $("#mrAll").checked = doneIds.length > 0 && doneIds.every((x) => sel.has(x)); $("#mrAll").disabled = !doneIds.length; };
  $$(".mr-pick").forEach((cb) => (cb.onchange = () => { const x = Number(cb.dataset.pick); cb.checked ? sel.add(x) : sel.delete(x); sync(); }));
  $("#mrAll").onchange = () => { doneIds.forEach((x) => ($("#mrAll").checked ? sel.add(x) : sel.delete(x))); renderBatchKeepScroll(id); };
  $("#fdUnrev").onchange = () => (FD_UNREV[b.id] = $("#fdUnrev").checked);
  $("#fdExportBtn").onclick = () => { if (sel.size) location.href = `/api/batches/${b.id}/export_full?cases=${[...sel].join(",")}&unreviewed=${$("#fdUnrev").checked ? 1 : 0}`; };
  $("#mrExportBtn").onclick = () => { if (sel.size) location.href = `/api/batches/${b.id}/export_models?cases=${[...sel].join(",")}`; };
  sync();
  if (!active && POLL) { clearInterval(POLL); POLL = null; }
  if (active && !POLL) POLL = setInterval(() => location.hash === `#/batch/${id}` && renderBatch(id), 5000);
}

// D-100: re-run a batch as a new batch ("new folder"); the original is only read
async function rerunBatchNew(b) {
  const modes = availModes();
  if (!modes.length) { toast(t("svc_none_model"), true); return; }
  const mode0 = (modes.find((m) => m.mode === b.mode) || modes.find((m) => m.mode === "dual_independent") || modes[0]).mode;
  const live = b.cases.filter((c) => !c.deleted);
  const bs = b.settings || {};
  const today = new Date().toISOString().slice(0, 10);
  $("#modalRoot").innerHTML = `<div class="modal-bg"><div class="modal" style="width:min(640px,100%)" role="dialog" aria-modal="true" aria-labelledby="rnTitle">
    <header><b id="rnTitle">${L("重新分析（新批次）", "Re-run as new batch")}</b></header><div class="body">
    <div class="callout small">${L("会新建一个批次，里面是这批的", "Creates a new batch with ")}<b>${live.length}</b>${L(" 个事件的新案例，重新搜索并分析。原批次、原案例、来源、模型建议、人工复核和费用记录都<b>不会改动</b>。新案例从未复核状态开始。", " new cases for the same incidents, searched and analyzed again. The original batch, cases, sources, model suggestions, human reviews and cost records are <b>not changed</b>. The new cases start unreviewed.")}</div>
    <label for="rnName">${L("新批次名称", "New batch name")}</label><input id="rnName" value="${esc(b.name + " — " + L("重新分析 ", "re-run ") + today)}">
    <label for="rnMode">${L("编码模型选择（整批相同）", "Coding-provider selection (same for the whole batch)")}</label>
    <select id="rnMode">${modes.map((m) => `<option value="${esc(m.mode)}" ${m.mode === mode0 ? "selected" : ""}>${esc(modeText(m.mode))}</option>`).join("")}</select>
    <div class="row" style="gap:12px;margin-top:8px"><div><label for="rnBudget">${L("每个案例总上限（美元）", "Cap per case (USD)")}</label><input id="rnBudget" type="number" min="0" step="0.5" style="width:110px" value="${esc(bs.budget_usd ?? 8)}"></div>
      <div><label for="rnOBudget">${L("其中 OpenAI 上限（美元）", "of which OpenAI (USD)")}</label><input id="rnOBudget" type="number" min="0" step="0.5" style="width:110px" value="${esc(bs.openai_budget_usd ?? 4)}"></div></div>
    <label style="display:inline-flex;align-items:center;gap:6px;margin-top:10px"><input type="checkbox" id="rnCopy" style="width:auto;margin:0" checked>${L("复制研究者手动添加的来源（上传、粘贴、手动链接）", "Copy sources the researcher added by hand (uploads, pasted text, links entered)")}</label>
    <div class="kv" style="margin-top:10px"><div>${L("整批最多花费（硬上限）", "Whole batch: most it can spend (hard cap)")}</div><div><b id="rnTotal"></b></div></div>
    <ul class="small"><li>${L("包括网页搜索、读取、事件核查和模型编码。每个新案例的花费都不会超过它的上限；可能超出时会暂停等你批准，其他案例继续。实际花费通常远低于上限。", "Includes web search, reading, the incident check and model coding. No new case spends more than its cap; a case that could exceed it pauses for approval while the others continue. Actual spending is usually far below the cap.")}</li>
      <li>${L("其他上限（搜索次数、读取数量等）用网站当前的默认设置。服务器依次运行这些案例。", "Other limits (searches, pages read…) use the site's current defaults. The server runs the cases one after another.")}</li></ul>
    <div class="row" style="margin-top:12px"><button class="primary" id="rnOk" ${live.length ? "" : "disabled"}>${L("确认并开始", "Confirm and start")}</button><button id="rnCancel">${L("取消", "Cancel")}</button></div></div></div></div>`;
  const total = () => { $("#rnTotal").textContent = money(live.length * (parseFloat($("#rnBudget").value) || 0)); };
  $("#rnBudget").oninput = total; total();
  $("#rnCancel").onclick = () => ($("#modalRoot").innerHTML = "");
  $("#rnOk").onclick = async () => {
    $("#rnOk").disabled = true;
    try {
      const r = await api("POST", `/api/batches/${b.id}/rerun_new`, { name: $("#rnName").value, mode: $("#rnMode").value,
        copy_manual_sources: $("#rnCopy").checked, pause_before_coding: false,
        settings: { budget_usd: parseFloat($("#rnBudget").value), openai_budget_usd: parseFloat($("#rnOBudget").value) } });
      $("#modalRoot").innerHTML = "";
      toast(`${r.n_cases} ${L("个新案例已排队", "new cases queued")}`);
      location.hash = `#/batch/${r.id}`;
    } catch (e) { toast(e.message, true); $("#rnOk").disabled = false; }
  };
}

async function analyzeBatch(b) {
  const modes = availModes();
  if (!modes.length) { toast(t("svc_none_model"), true); return; }
  let mode = (modes.find((m) => m.mode === b.mode) || modes[0]).mode;
  const eligible = b.cases.filter((c) => !c.analyzed && c.n_sources > 0 && !(c.job && ["running", "queued"].includes(c.job.status)));
  const est = await api("GET", `/api/estimate_preview?mode=${encodeURIComponent(mode)}`).catch(() => null);
  $("#modalRoot").innerHTML = `<div class="modal-bg"><div class="modal" style="width:min(620px,100%)" role="dialog" aria-modal="true" aria-labelledby="baTitle">
    <header><b id="baTitle">${L("分析整批", "Analyze whole batch")}</b></header><div class="body">
    <label for="baMode">${L("编码模型选择（整批相同）", "Coding-provider selection (same for the whole batch)")}</label>
    <select id="baMode">${modes.map((m) => `<option value="${esc(m.mode)}" ${m.mode === mode ? "selected" : ""}>${esc(modeText(m.mode))}</option>`).join("")}</select>
    <div class="kv" style="margin-top:10px"><div>${L("将开始分析的案例", "Cases to analyze")}</div><div><b>${eligible.length}</b> / ${b.cases.length} <span class="small muted">${L("（已分析、没有来源或正在运行的会跳过）", "(already analyzed, without sources, or running are skipped)")}</span></div>
      <div>${L("每个案例：模型费用（预计 – 最高）", "Per case: model cost (expected – maximum)")}</div><div id="baEst">${est ? costPair(est.cost_low, est.cost_high) : "?"}</div>
      <div>${L("整批：最高估计", "Whole batch: maximum estimate")}</div><div id="baTotal"><b>${est && est.cost_high != null ? money(eligible.length * est.cost_high) : "?"}</b></div></div>
    <ul class="small"><li>${L("每个案例仍受自己的预算和请求上限约束；可能超出的案例会暂停等你批准，其他案例继续。", "Each case stays within its own budget and request caps; a case that could exceed them pauses for approval while the others continue.")}</li>
      <li>${L("只使用已读取的来源，不会产生新的搜索费用。服务器依次运行这些案例。", "Uses the sources already read, with no new search cost. The server runs the cases one after another.")}</li></ul>
    <div class="row" style="margin-top:12px"><button class="primary" id="baOk" ${eligible.length ? "" : "disabled"}>${L("确认并开始", "Confirm and start")}</button><button id="baCancel">${L("取消", "Cancel")}</button></div></div></div></div>`;
  $("#baMode").onchange = async () => {
    mode = $("#baMode").value;
    const e2 = await api("GET", `/api/estimate_preview?mode=${encodeURIComponent(mode)}`).catch(() => null);
    $("#baEst").innerHTML = e2 ? costPair(e2.cost_low, e2.cost_high) : "?";
    $("#baTotal").innerHTML = `<b>${e2 && e2.cost_high != null ? money(eligible.length * e2.cost_high) : "?"}</b>`;
  };
  $("#baCancel").onclick = () => ($("#modalRoot").innerHTML = "");
  $("#baOk").onclick = async () => {
    $("#baOk").disabled = true;
    try {
      const r = await api("POST", `/api/batches/${b.id}/analyze`, { mode, case_ids: eligible.map((c) => c.id) });
      $("#modalRoot").innerHTML = "";
      toast(`${r.started.length} ${L("个案例已开始分析", "cases queued for analysis")}${r.skipped.length ? ` · ${r.skipped.length} ${L("个跳过", "skipped")}` : ""}`);
      renderBatch(b.id);
    } catch (e) { toast(e.message, true); $("#baOk").disabled = false; }
  };
}

// ------------------------------------------------------------------ case shell
// D-078: the incident check's label for a source (shown under its relevance)
function incidentTag(s) {
  if (!s.incident_label) return "";
  const txt = { this_incident: L("本事件", "this incident"), different_incident: L("另一事件", "different incident"),
    background: L("背景资料", "background"), unsure: L("不确定", "unsure"), unrelated: L("无关", "unrelated"),
    kept_by_reviewer: L("审核者保留", "kept by reviewer") }[s.incident_label] || s.incident_label;
  const cls = ["this_incident", "kept_by_reviewer"].includes(s.incident_label) ? "ok"
    : ["different_incident", "unrelated"].includes(s.incident_label) ? "bad" : "warn";
  return `<div class="small" style="margin-top:4px"><span class="badge ${cls}" title="${esc((s.incident_note || "") + (s.incident_quote ? " — “" + s.incident_quote + "”" : ""))}">${esc(L("事件检查", "Incident check"))}: ${esc(txt)}</span></div>`;
}
async function renderCase(id, tab) {
  const c = await api("GET", `/api/cases/${id}`);
  const tabs = ["progress", "review", "sources", "searches", "export"];
  // D-066: step to the previous / next case of the same batch, staying on the same tab
  const nav = c.batch ? `<span class="spacer"></span><div class="row case-nav" style="gap:6px;align-items:center">
      <span class="small muted">${L("批次中第", "Case")} ${c.batch.pos} / ${c.batch.n}${L(" 个", "")}</span>
      <button class="small" id="prevCase" ${c.batch.prev ? "" : "disabled"} title="${esc(L("上一个案例（同一页签）", "Previous case (same tab)"))}">← ${L("上一个", "Previous")}</button>
      <button class="small" id="nextCase" ${c.batch.next ? "" : "disabled"} title="${esc(L("下一个案例（同一页签）", "Next case (same tab)"))}">${L("下一个", "Next")} →</button></div>` : "";
  app.innerHTML = `<div class="row"><div>${c.batch ? `<a href="#/batch/${c.batch.id}" class="small">← 📁 ${esc(c.batch.name)}</a> <button class="small" id="leaveBatch" title="${esc(L("把这个案例从批次中移出，作为单个案例保留（所有结果都保留）", "Take this case out of the batch and keep it as a single case (all results are kept)"))}">${L("移出批次", "Remove from batch")}</button>` : ""}<h1>${esc(c.name)}</h1><div class="muted">${esc(c.location)} · ${esc(c.date_text)} · case #${c.id}</div>${c.deleted_at ? `<div style="margin-top:6px"><span class="badge warn">${L("这个案例在“已删除的案例”里，不能运行", "This case is in Deleted cases and cannot be run")}</span> <button class="small" id="restoreCase">${L("恢复", "Restore")}</button></div>` : ""}</div>${nav}</div>
    <div class="tabs">${tabs.map((x) => `<a href="#/case/${id}/${x}" class="${x === tab ? "active" : ""}">${t("tab_" + x)}</a>`).join("")}</div>
    <div id="tabBody"><div class="muted">${t("loading")}</div></div>`;
  if ($("#restoreCase")) $("#restoreCase").onclick = async () => { try { await api("POST", `/api/cases/${c.id}/restore`, {}); toast(L("已恢复", "Restored")); renderCase(c.id, tab); } catch (e) { toast(e.message); } };
  if (c.batch) {
    // D-076: take the case out of its batch (kept as a single case; nothing is deleted)
    $("#leaveBatch").onclick = async () => {
      const ok = await askDialog({ title: L("把这个案例移出批次？", "Remove this case from the batch?"),
        body: `<p>${L(`“${esc(c.name)}”会从批次“${esc(c.batch.name)}”中移出，作为单个案例保留。来源、结果、审核、费用记录都不变，不会删除任何东西。之后“分析整个批次”和批次导出都不再包含它。`,
          `“${esc(c.name)}” leaves the batch “${esc(c.batch.name)}” and stays as a single case. Its sources, results, reviews and cost records are unchanged; nothing is deleted. “Analyze whole batch” and batch exports will no longer include it.`)}</p>`,
        okText: L("移出批次", "Remove from batch"), cancelText: L("取消", "Cancel") });
      if (!ok) return;
      await api("POST", `/api/cases/${c.id}/leave_batch`, {});
      toast(L("已移出批次，作为单个案例保留", "Removed from the batch; kept as a single case"));
      renderCase(c.id, tab);
    };
    if (c.batch.prev) $("#prevCase").onclick = () => (location.hash = `#/case/${c.batch.prev}/${tab}`);
    if (c.batch.next) $("#nextCase").onclick = () => (location.hash = `#/case/${c.batch.next}/${tab}`);
  }
  const body = $("#tabBody");
  if (tab === "progress") return tabProgress(c, body);
  if (tab === "review") return tabReview(c, body);
  if (tab === "sources") return tabSources(c, body);
  if (tab === "searches") return tabSearches(c, body);
  if (tab === "export") return tabExport(c, body);
}

// ------------------------------------------------------------------ progress
const STAGES = ["identify", "search", "fetch", "gaps", "followup", "coding", "review"];
const STAGES_SEARCH_ONLY = ["identify", "search", "fetch", "sources"];  // D-045
async function tabProgress(c, body) {
  const draw = async () => {
    const j = await api("GET", `/api/cases/${c.id}/job`);
    if (!j) { body.innerHTML = `<div class="panel empty-state"><span>${L("这个案例还没有研究记录。", "No research has been run for this case yet.")}</span><button class="primary" id="runBtn">${t("rerun")}</button></div>`; $("#runBtn").onclick = () => startResearch(c.id); return; }
    const searchOnly = !!(j.params && j.params.search_only);
    const sts = (await api("GET", `/api/cases/${c.id}`)).statuses;
    const stages = searchOnly ? STAGES_SEARCH_ONLY : STAGES;
    const cur = stages.indexOf(j.stage);
    const st = j.state || {};
    const cov = st.coverage;
    let needs = "";
    if (j.status === "needs_input" && st.awaiting === "identity") {
      const ident = (await api("GET", `/api/cases/${c.id}`)).identity || {};
      needs = `<div class="callout warn"><b>${t("choose_incident")}</b><p>${t("choose_help")}</p>
        ${(ident.candidates || []).map((k) => `<div class="ev"><div class="row"><b>${esc(k.year)}</b><span class="badge">${k.count} results</span><span class="spacer"></span>
        ${k.year !== "(no year)" ? `<button class="small primary" data-year="${esc(k.year)}">${LANG === "zh" ? "选择此事件" : "Choose"}</button>` : ""}</div>
        ${k.examples.map((e) => `<div class="small"><a href="${esc(e.url)}" target="_blank" rel="noopener">${esc(e.title || e.url)}</a></div>`).join("")}</div>`).join("")}
        <button class="small" id="identAll">${LANG === "zh" ? "按我输入的信息继续" : "Continue with my input as entered"}</button></div>`;
    } else if (j.status === "needs_input" && st.awaiting === "budget") {
      const e = st.estimate || {}; const b = st.budget || {}; const ln = st.limit_needs || {};
      const needed = ln.budget_usd ? ln.budget_usd.needed : Math.ceil(((b.spent_usd || 0) + (e.cost_high || 0)) * 100) / 100;
      const others = Object.entries(ln).filter(([k]) => k !== "budget_usd");
      needs = `<div class="callout warn"><b>${t("budget_q")}</b><div class="kv" style="margin:8px 0">
        <div>${L("编码模型选择", "Coding-provider selection")}</div><div>${esc(modeText(st.coding_mode || "single"))}</div>
        <div>Model</div><div>${esc(e.model)}</div>${(e.providers || []).length > 1 ? providerCostRows(e) : ""}<div>${t("calls")}</div><div>${e.calls}</div><div>${t("input_tokens")}</div><div>${(e.input_tokens || 0).toLocaleString()}</div>
        <div>${t("est_cost")}</div><div>${money(e.cost_low)} – <b>${money(e.cost_high)}</b> ${t("worst_case")}</div>
        <div>${t("case_spend")}</div><div>${money(b.spent_usd)} / ${money(b.budget_usd)}</div>
        ${Object.values(ln).map((v) => `<div>${esc(v.label)}</div><div>${esc(v.current)} → <b>${esc(v.needed)}</b></div>`).join("")}</div>
        <div class="row"><button class="primary" id="approveBtn">${others.length ? L("批准以上明确数值", "Approve the explicit values above") : `${t("approve_to")} ${money(needed)}`}</button>
        <span>${t("raise_budget")}</span><input id="newBudget" type="number" min="0" max="1000" step="0.5" style="width:100px" value="${needed}"><button id="raiseBtn">OK</button>
        <button id="manualBtn">${t("manual_only")}</button></div>
        <p class="small muted">${t("budget_note")}</p></div>`;
    } else if (j.status === "needs_input" && st.awaiting === "coding_approval") {
      const e = st.estimate || {}; const b = st.budget || {};
      needs = `<div class="callout warn"><b>${L("研究已完成 — 还没有向任何模型发送请求", "Research finished — nothing has been sent to a model yet")}</b>
        <div class="kv" style="margin:8px 0"><div>${L("编码模型选择", "Coding-provider selection")}</div><div>${esc(modeText(st.coding_mode || "single"))}</div>
        ${providerCostRows(e)}<div><b>${L("合计（最坏情况）", "Combined (worst case)")}</b></div><div>${money(e.cost_low)} – <b>${money(e.cost_high)}</b></div>
        <div>${t("case_spend")}</div><div>${money(b.spent_usd)} / ${money(b.budget_usd)}</div></div>
        <p class="small">${L("这是根据实际找到的证据算出的精确估算。可以开始付费编码，也可以停在这里（不产生模型费用；研究结果会保留）。", "This estimate uses the evidence actually found. Start paid coding, or stop here at no model cost (the research is kept).")}</p>
        <div class="row"><button class="primary" id="codingOkBtn">${L("开始编码", "Start coding")}</button><button id="cancelBtn2">${L("停在这里", "Stop here")}</button></div></div>`;
    } else if (j.status === "needs_input" && st.awaiting === "interrupted") {
      needs = `<div class="callout warn"><b>${L("任务被服务器重启中断，已暂停", "Interrupted by a server restart — paused")}</b><p>${esc(j.message)}</p>
        <p class="small">${L("不会自动重新开始。点“继续”会从中断处接着做：已完成并缓存的批次免费复用，中断的那一批会重新发送（需要再次计费）。", "It will not restart by itself. Resume continues where it stopped: completed, cached batches are reused for free; the interrupted batch is sent again (billed again).")}</p>
        <div class="row"><button class="primary" id="resumeBtn">${t("resume")}</button><button class="danger" id="cancelBtn2">${t("cancel")}</button></div></div>`;
    } else if (j.status === "needs_input" && st.awaiting === "provider") {
      needs = `<div class="callout bad"><b>${L("模型服务未配置", "Model provider not configured")}</b><p>${esc(j.message)}</p>
        <div class="row"><button id="recodeBtn2">${t("recode")}</button><button id="manualBtn">${t("manual_only")}</button></div></div>`;
    } else if (j.status === "needs_input" && st.awaiting === "incident_check") {
      // D-099: stopped before coding because some sources have no up-to-date incident check
      needs = `<div class="callout warn"><b>${L("编码前已停止：有来源还没有通过事件核查", "Stopped before coding: some sources have not been incident-checked")}</b><p>${esc(j.message)}</p>
        <p class="small">${L("没有发送任何编码请求。解决原因（例如提高案例预算）后点“重新分析”：只会核查这些来源，然后编码。也可以在来源页排除它们。", "No coding request was sent. Fix the reason (e.g. raise the case budget), then Re-analyze: only these sources are checked, then coding runs. Or exclude them on the Sources tab.")}</p>
        <div class="row"><button class="primary" id="recodeBtn2">${t("recode")}</button><a href="#/case/${c.id}/sources"><button>→ ${t("tab_sources")}</button></a></div></div>`;
    } else if (j.status === "needs_input" && st.awaiting === "price") {
      needs = `<div class="callout warn"><b>${t("price_missing")}</b><p>${esc(j.message)}</p>
        <div class="row"><a href="#/settings"><button>${t("nav_settings")} →</button></a><button class="primary" id="resumeBtn">${t("resume")}</button>
        <button id="manualBtn">${t("manual_only")}</button></div></div>`;
    } else if (j.status === "needs_input") {
      needs = `<div class="callout warn"><b>${t("need_sources")}</b><p>${esc(j.message)}</p><a href="#/case/${c.id}/sources">→ ${t("tab_sources")}</a></div>`;
    }
    body.innerHTML = `<div class="panel">
      <div class="stepper ${j.status === "running" ? "running" : ""}">${stages.map((s, i) => `<div class="st ${i < cur || j.status === "done" ? "done" : i === cur ? "cur" : ""}">${s === "sources" ? esc(L("来源已就绪", "Sources ready")) : t("st_" + s)}</div>`).join("")}</div>
      <div class="bar"><i style="width:${Math.round((j.progress || 0) * 100)}%"></i></div>
      ${await queueBox()}
      <div class="row" style="margin-top:10px">${statusBadge(j)}<span>${esc(j.message || "")}</span>${await queuePosHtml(j)}<span class="spacer"></span>
      ${["running", "queued"].includes(j.status) ? `<button class="danger" id="cancelBtn">${t("cancel")}</button>`
        : searchOnly ? `<button id="rerunBtn">${t("rerun")}</button> <a href="${srcLink(c.id, "sources", false)}"><button>${L("导出来源清单", "Export source list")}</button></a> <button id="recodeBtn">${L("分析已选来源", "Analyze selected sources")}</button> <a href="#/case/${c.id}/sources"><button class="primary">${L("查看来源", "View sources")} →</button></a>`
        : `<button id="rerunBtn">${t("rerun")}</button> <button id="recodeBtn">${t("recode")}</button> <a href="#/case/${c.id}/review"><button class="primary">${t("tab_review")} →</button></a>`}</div>
      <div class="row small" style="margin-top:8px;gap:6px">${statusPills(sts)} <span class="muted">${L("· 自动保存：来源、正文和选择都已保存在服务器上，可以离开后再回来。", "· Saved automatically: sources, their text and your selections are stored on the server; you can leave and come back.")}</span></div>
      ${searchOnly && j.status === "done" ? `<div class="callout ok small">${L("只搜索已成功完成：来源查找、去重、相关性检查、排序和读取都已完成。没有运行证据缺口检查、补充搜索或编码分析——这是正常结果，不是分析失败。可以在“来源”页查看、选择和导出来源；需要时点“分析已选来源”。", "Search only finished successfully: source discovery, de-duplication, relevance check, ranking and retrieval are done. No evidence-gap check, follow-up search or coding analysis was run — this is the expected outcome, not a failed analysis. View, select and export sources on the Sources tab; choose Analyze selected sources when needed.")}</div>` : ""}
      ${j.error ? `<div class="callout bad">${esc(j.error)}</div>` : ""}${needs}
      ${providerPanel(j)}
      ${!cov && j.retrieval ? `<div class="kv">${retrievalRows(j.retrieval)}${timingRows(j.timing)}</div>` : ""}
      ${cov ? `<h3>${t("coverage")}</h3>${!cov.automatic_search_ran ? `<div class="callout warn">${LANG === "zh" ? "未进行自动网页搜索（未配置搜索服务，或本次只是重新分析）。结果只基于已有或手动补充的资料。" : "No automatic web search in this run (no search provider configured, or this was a re-analysis). Results rest only on existing or manually added sources."}</div>` : cov.research_complete ? `<div class="callout ok">${t("complete_note")}</div>` : `<div class="callout warn">${t("incomplete")}<br><span class="small">${esc((cov.limits_hit || []).join("; "))}</span></div>`}
        ${cov.search_is_test_fixture ? `<div class="callout bad">${t("svc_test")}</div>` : ""}
        <div class="kv"><div>${t("case_spend")}</div><div>${money(cov.spent_usd)} / ${money(cov.budget_usd)}${cov.search_provider && !cov.search_price_configured && !cov.search_is_test_fixture ? ` <span class="badge warn">${t("search_price_missing")}</span>` : ""}</div>
        <div>${LANG === "zh" ? "搜索服务" : "Search service"}</div><div>${esc(cov.search_provider ? searchName(cov.search_provider) : t("none"))}</div>
        ${retrievalRows(j.retrieval)}
        ${timingRows(j.timing)}
        <div>${LANG === "zh" ? "搜索（成功/失败）" : "Queries ok / failed"}</div><div>${cov.queries_ok} / ${cov.queries_failed} (${LANG === "zh" ? "轮次" : "rounds"} ${cov.rounds})</div>
        <div>${LANG === "zh" ? "已读取 / 获取失败" : "Sources read / failed"}</div><div>${cov.sources_ok} / ${cov.sources_failed}</div>
        <div>${LANG === "zh" ? "重复 / 转载" : "Duplicates / syndicated"}</div><div>${cov.exact_duplicates} / ${cov.near_duplicates}</div>
        <div>${LANG === "zh" ? "无关 / 相关性不确定" : "Irrelevant / uncertain"}</div><div>${cov.irrelevant} / ${cov.uncertain}</div>
        <div>${LANG === "zh" ? "扫描页未识别的来源" : "Sources with unread scanned pages"}</div><div>${cov.ocr_gaps}</div>
        <div>${LANG === "zh" ? "证据仍薄弱的变量" : "Variables still weak on evidence"}</div><div class="small">${cov.gaps_checked === false ? esc(L("未检查（只搜索）", "not checked (search only)")) : (cov.gaps_remaining || []).length ? `<details class="gap-list"><summary>${cov.gaps_remaining.length} ${L("个变量 — 点击展开", cov.gaps_remaining.length === 1 ? "variable — show" : "variables — show")}</summary><div class="var-chips">${cov.gaps_remaining.map((g) => `<span>${esc(g)}</span>`).join("")}</div></details>` : t("none")}</div></div>` : ""}
      ${st.coding_report ? `<p class="small muted">${LANG === "zh" ? "编码" : "Coding"}${st.coding_report.mode ? ` (${esc(modeText(st.coding_report.mode))})` : ""}: ${st.coding_report.calls} call(s), ${st.coding_report.failed_calls} failed${st.coding_report.cache_hits ? `, ${st.coding_report.cache_hits} ${L("个来自缓存（免费）", "from cache (free)")}` : ""}, ${esc(st.coding_report.semantic_method)}, ${st.coding_report.n_passages_indexed} passages indexed${st.coding_report.not_coded_budget?.length ? `, <b>${st.coding_report.not_coded_budget.length} not coded (limit)</b>` : ""}.
        ${(st.coding_report.providers || []).filter((r) => r.provider).map((r) => `<br>· ${esc(provApi(r.provider))} · <span class="mono">${esc(r.model || "")}</span> — ${r.role === "reviewer" ? esc(interpText("cross_model_review")) : esc(interpText("independent"))}: ${r.calls} call(s), ${r.failed_calls} failed, ${r.cache_hits || 0} cached, ${money(r.spent_usd)}`).join("")}
        ${st.coding_report.comparison && Object.keys(st.coding_report.comparison).length ? `<br>${L("比较", "Comparison")}: ${Object.entries(st.coding_report.comparison).map(([k, v]) => `${esc(compText(k))} ${v}`).join(" · ")} — ${L("模型一致不等于事实已核实。", "agreement is not verification.")}` : ""}</p>` : ""}
      <h3>${t("log")}</h3><div class="log">${(j.log || []).map((l) => `<div class="${l.level}">${new Date(l.at * 1000).toLocaleTimeString()} [${esc(l.stage)}] ${esc(l.message)}</div>`).join("")}</div></div>`;
    const on = (sel, fn) => { const el = $(sel, body); if (el) el.onclick = fn; };
    on("#cancelBtn", async () => { await api("POST", `/api/jobs/${j.id}/cancel`); draw(); });
    on("#cancelBtn2", async () => { await api("POST", `/api/jobs/${j.id}/cancel`); draw(); });
    wireQueueBox(draw);
    const rn = $("#runNextBtn");
    if (rn) rn.onclick = async () => { const r = await api("POST", `/api/jobs/${rn.dataset.job}/run_next`);
      toast(L(`已移到队列第 ${r.position} 位`, `Moved to queue position ${r.position}`)); draw(); };
    on("#codingOkBtn", async () => { await api("POST", `/api/jobs/${j.id}/resume`, { coding_approved: true }); draw(); });
    $$("[data-stop-prov]", body).forEach((b) => (b.onclick = async () => {
      const prov = b.dataset.stopProv;
      const ok = await askDialog({ title: `${L("停止", "Stop")} ${provCoding(prov)}`,
        body: `<p>${L("只停止这个模型；另一个模型继续运行。", "Only this provider stops; the other provider keeps running.")}</p>
          <ul class="small"><li>${L("尚未发送的批次不会再发送，也不会计费。", "Batches not yet sent will not be sent and are not billed.")}</li>
          <li><b>${L("已经发出的请求无法撤回：它可能仍会完成，并可能仍然计费；结果会保留。", "A request already sent to the API cannot be recalled: it may still finish and may still be billed; its result is kept.")}</b></li>
          <li>${L("已完成和已缓存的结果全部保留。之后可以点“继续”只补做停止的部分。", "Completed and cached results are kept. Later, Resume codes only what was stopped.")}</li></ul>`,
        okText: `${L("停止", "Stop")} ${PROV[prov] || prov}`, cancelText: L("不停止", "Keep running") });
      if (!ok) return;
      try { const r = await api("POST", `/api/jobs/${j.id}/providers/${prov}/stop`); toast(r.warning ? L("已请求停止。已发出的请求仍可能完成并计费。", "Stop requested. A request already sent may still finish and be billed.") : "ok"); draw(); }
      catch (e) { toast(e.message, true); }
    }));
    $$("[data-resume-prov]", body).forEach((b) => (b.onclick = async () => {
      const prov = b.dataset.resumeProv;
      try { const r = await api("POST", `/api/jobs/${j.id}/providers/${prov}/resume`); toast(r.resumed_in_place ? L("已撤回停止请求", "Stop request withdrawn") : `${L("已排队继续", "Resume queued")}: ${r.variables.length} ${L("个变量", "variable(s)")}`); draw(); }
      catch (e) { toast(e.message, true); }
    }));
    on("#rerunBtn", (ev) => startResearch(c.id, ev.currentTarget, true));
    on("#recodeBtn", (ev) => startRecode(c.id, null, ev.currentTarget));
    on("#recodeBtn2", (ev) => startRecode(c.id, null, ev.currentTarget));
    on("#approveBtn", async () => { await api("POST", `/api/jobs/${j.id}/resume`, { approve_over_budget: true }); draw(); });
    on("#raiseBtn", async () => { await api("POST", `/api/jobs/${j.id}/resume`, { budget_usd: +$("#newBudget").value }); draw(); });
    on("#manualBtn", async () => { await api("POST", `/api/jobs/${j.id}/resume`, { manual_only: true }); draw(); });
    on("#resumeBtn", async () => { await api("POST", `/api/jobs/${j.id}/resume`, {}); draw(); });
    on("#identAll", async () => { await api("POST", `/api/jobs/${j.id}/resume`, { identity_confirmed: true }); draw(); });
    $$("[data-year]", body).forEach((b) => (b.onclick = async () => { await api("POST", `/api/jobs/${j.id}/resume`, { identity_year: b.dataset.year }); draw(); }));
    if (!["running", "queued"].includes(j.status)) { clearInterval(POLL); POLL = null; }
    else if (!POLL) POLL = setInterval(() => { if (location.hash.includes(`/case/${c.id}/progress`)) draw(); else { clearInterval(POLL); POLL = null; } }, 2000);
  };
  draw();
}
function providerPanel(j) {
  const runs = (j.state || {}).provider_runs || {};
  const ctl = j.provider_controls || {};
  const provs = Object.keys(runs);
  if (!provs.length) return "";
  const RS = { pending: ["等待中", "waiting", ""], running: ["运行中", "running", "info"], stopped: ["已停止", "stopped", "warn"], done: ["已完成", "done", "ok"], failed: ["失败（配置错误）", "failed (configuration)", "bad"] };
  const active = ["queued", "running", "needs_input"].includes(j.status);
  return `<h3>${L("AI 编码模型", "AI coding providers")}</h3><div class="prov-ctl">${provs.map((p) => {
    const r = runs[p]; const stopReq = ctl[p] && ctl[p].stop_requested;
    const st = stopReq && ["pending", "running"].includes(r.status) ? ["正在停止…", "stopping…", "warn"] : (RS[r.status] || [r.status, r.status, ""]);
    const canStop = active && ["pending", "running"].includes(r.status) && !stopReq;
    const canResume = (stopReq && ["pending", "running"].includes(r.status)) || r.status === "stopped";
    return `<div class="prov-row" data-prov-row="${esc(p)}"><b>${esc(provApi(p))}</b> <span class="small mono">${esc(r.model || "")}</span> <span class="small muted">${esc(r.role === "reviewer" ? interpText("cross_model_review") : interpText("independent"))}</span>
      <span class="badge ${st[2]}">${esc(L(st[0], st[1]))}</span>
      ${r.calls != null ? `<span class="small muted">${r.calls} call(s) · ${r.failed_calls || 0} failed · ${r.cache_hits || 0} cached · ${money(r.spent_usd)}${(r.stopped_variables || []).length ? ` · ${r.stopped_variables.length} ${L("个变量已停止", "variable(s) stopped")}` : ""}</span>` : ""}
      <span class="spacer"></span>
      ${canStop ? `<button class="danger small" data-stop-prov="${esc(p)}">${L("停止", "Stop")} ${esc(PROV[p] || p)}</button>` : ""}
      ${canResume ? `<button class="small" data-resume-prov="${esc(p)}">${L("继续", "Resume")} ${esc(PROV[p] || p)}</button>` : ""}</div>`;
  }).join("")}</div>
  <p class="small muted">${L("“停止”只影响该模型，另一个模型不受影响。已经发出的请求无法撤回，可能仍会完成并计费。", "Stop affects only that provider; the other keeps running. A request already sent cannot be recalled and may still finish and be billed.")}</p>
  ${(j.queued_after || []).length ? `<p class="small">${L("之后排队的任务", "Queued after this job")}: ${j.queued_after.length}</p>` : ""}`;
}
// D-067: queue pause. "Stop and pause queue" cancels the job running now (before its next request) AND stops the
// server from starting the next queued case, until the researcher clicks "Resume queue". The pause is stored on the
// server, so it holds after a restart or deploy.
async function queueBox() {
  let q;
  try { q = await api("GET", "/api/queue"); } catch (e) { return ""; }
  if (q.paused) {
    return `<div class="callout warn" id="queueBox"><b>${L("队列已暂停", "Queue paused")}</b> — ${L("不会开始任何新的案例", "no new case will start")}
      (${q.queued} ${L("个在排队等待", "waiting in the queue")}).
      <button class="small primary" id="queueResumeBtn">${L("恢复队列", "Resume queue")}</button></div>`;
  }
  if (!q.running && !q.queued) return "";
  return `<div class="row" id="queueBox" style="gap:8px;align-items:center;margin:6px 0">
    <span class="small muted">${q.running ? `${L("正在运行", "Running")}: #${q.running.case_id} ${esc(q.running.name)}` : ""}${q.queued ? ` · ${q.queued} ${L("个排队中", "queued")}` : ""}</span>
    <button class="small danger" id="queueStopBtn">${L("停止并暂停队列", "Stop and pause queue")}</button></div>`;
}
// D-071: a queued case shows its place in the server queue and can be moved to the front
async function queuePosHtml(j) {
  if (!j || j.status !== "queued") return "";
  let order = [];
  try { order = (await api("GET", "/api/queue")).order || []; } catch (e) { return ""; }
  const i = order.findIndex((q) => q.id === j.id);
  if (i < 0) return "";
  return ` <span class="small muted">${L("队列第", "queue #")}${i + 1}${L(" 位", "")}</span>` + (i > 0
    ? ` <button class="small" id="runNextBtn" data-job="${j.id}">${L("先跑这个", "Run next")}</button>` : "");
}
function wireQueueBox(redraw) {
  const on = (sel, fn) => { const el = $(sel); if (el) el.onclick = fn; };
  on("#queueResumeBtn", async () => { await api("POST", "/api/queue/resume"); toast(L("队列已恢复", "Queue resumed")); redraw(); });
  on("#queueStopBtn", async () => {
    const ok = await askDialog({ title: L("停止并暂停队列？", "Stop and pause the queue?"),
      body: `<p>${L("正在运行的案例会在发出下一个请求之前停止（已发出的那一个请求可能仍会完成并收费）；之后服务器<b>不会再开始任何排队中的案例</b>，直到你点“恢复队列”。已完成的工作和排队顺序都会保留。",
        "The case running now stops before its next request (a request already sent may still finish and be billed); after that the server <b>starts no queued case</b> until you click “Resume queue”. Completed work and the queue order are kept.")}</p>`,
      okText: L("停止并暂停", "Stop and pause"), cancelText: L("不停止", "Keep running") });
    if (!ok) return;
    const r = await api("POST", "/api/queue/pause", { cancel_running: true });
    toast(L("队列已暂停", "Queue paused") + (r.cancelled.length ? ` · ${L("已取消正在运行的任务", "running job cancelled")}` : ""));
    redraw();
  });
}
// In-page dialog. Browser confirm()/prompt() can be silently blocked (settings or extensions), which made buttons
// look dead, so every confirmation is shown inside the page instead. Resolves to true / the typed text, or null.
function askDialog({ title, body = "", okText, cancelText, input = null }) {
  return new Promise((resolve) => {
    $("#modalRoot").innerHTML = `<div class="modal-bg"><div class="modal" style="width:min(560px,100%)" role="dialog" aria-modal="true">
      <header><b>${esc(title)}</b></header><div class="body">${body}
      ${input !== null ? `<label for="dlgInput">${esc(input.label || "")}</label><input id="dlgInput" value="${esc(input.value || "")}">` : ""}
      <div class="row" style="margin-top:14px"><button class="primary" id="dlgOk">${esc(okText || t("save"))}</button>
      <button id="dlgCancel">${esc(cancelText || t("close"))}</button></div></div></div></div>`;
    const done = (v) => { $("#modalRoot").innerHTML = ""; resolve(v); };
    $("#dlgOk").onclick = () => done(input !== null ? $("#dlgInput").value : true);
    $("#dlgCancel").onclick = () => done(null);
    (input !== null ? $("#dlgInput") : $("#dlgOk")).focus();
  });
}
function busy(btn, on, text) {
  if (!btn) return;
  if (on) { btn.dataset.label = btn.textContent; btn.disabled = true; if (text) btn.textContent = text; }
  else { btn.disabled = false; if (btn.dataset.label) btn.textContent = btn.dataset.label; }
}
async function startResearch(id, btn, ask = false) {
  busy(btn, true);
  try {
    if (ask) {  // re-run: show pages already read vs this case's fetch limit, which counts every run (D-044)
      const c = await api("GET", `/api/cases/${id}`);
      const full = c.fetched_count >= c.max_fetch;
      let rm = (c.settings || {}).run_mode === "search_only" ? "search_only" : "search_analyze";  // older cases: full pipeline
      // K-61: Search & analyze in this dialog also asks which coding provider(s) to use (same choices as the first form)
      const av = availModes();
      const stored = (c.settings || {}).coding_mode;
      let pm = av.some((m) => m.mode === stored) ? stored : av.some((m) => m.mode === "anthropic_only") ? "anthropic_only" : (av[0] ? av[0].mode : null);
      const provBox = () => av.length ? providerChoiceHtml(STATUS.modes || [], pm)
        : `<div class="callout warn small">${L("服务器没有配置任何模型密钥：研究照常进行，结果留给你手动编码。", "No model key is configured on the server: research runs as usual and the results are left for manual coding.")}</div>`;
      const dlg = askDialog({
        title: t("rerun"),
        body: `${runModeHtml(rm)}<div id="rrProv" style="margin-top:8px" ${rm === "search_analyze" ? "" : "hidden"}>${provBox()}<p class="small muted" style="margin:4px 0 0">${L("读取完来源后会直接开始编码（仍受本案例的预算和请求上限约束）。想先看精确费用，可以选“只搜索”，之后点“分析已选来源”。", "Coding starts right after the sources are read (still within this case's budget and request caps). To see an exact estimate first, choose Search only and then Analyze selected sources.")}</p></div><div class="kv" style="margin-top:10px"><div>${L("本案例已读取的网页（所有运行）", "Pages already read for this case (all runs)")}</div><div><b>${c.fetched_count}</b></div>
          <div>${L("本案例的读取上限", "This case's reading limit")}</div><div><b>${c.max_fetch}</b></div></div>
          ${full ? `<div class="callout warn small">${L("已达到读取上限：不提高上限的话，这次运行会搜索，但不会读取新网页。", "The reading limit is reached: without raising it, this run will search but read no new pages.")}</div>` : ""}
          <p class="small muted">${L("新的搜索会用到 Tavily 额度（按每次 $0.016 计入本案例预算）。读取更多网页会让之后的编码费用变高。上限最高 300；每次修改都会记录。", "New searches use Tavily credits (counted at $0.016 each in this case's budget). Reading more pages makes later coding cost more. Maximum 300; every change is recorded.")}</p>`,
        okText: L("开始重新研究", "Start research"), cancelText: L("取消", "Cancel"),
        input: { label: L("读取上限（本案例所有运行合计）", "Reading limit (all runs of this case)"), value: String(full ? Math.min(c.fetched_count + 60, 300) : c.max_fetch) } });
      $$("#modalRoot input[name=pmode]").forEach((r) => (r.onchange = () => {
        pm = r.value; $$("#modalRoot #providerChoice .pcard").forEach((x) => x.classList.toggle("on", x.querySelector("input").checked));
      }));
      $$("#modalRoot input[name=rmode]").forEach((r) => (r.onchange = () => {
        rm = r.value; $$("#modalRoot #runModeChoice .pcard").forEach((x) => x.classList.toggle("on", x.querySelector("input").checked));
        $("#rrProv").hidden = rm !== "search_analyze";
        $("#dlgOk").textContent = rm === "search_only" ? L("开始搜索", "Search sources") : L("开始搜索并分析", "Search & analyze");
      }));
      $("#dlgOk").textContent = rm === "search_only" ? L("开始搜索", "Search sources") : L("开始搜索并分析", "Search & analyze");
      const v = await dlg;
      if (v === null) return;
      const n = parseInt(v, 10);
      if (!(n >= 1 && n <= 300)) { toast(L("读取上限必须是 1–300 之间的整数", "The reading limit must be a whole number from 1 to 300"), true); return; }
      if (n !== c.max_fetch) await api("POST", `/api/cases/${id}/limits`, { limits: { max_fetch: n }, reason: "set before re-running research" });
      await api("POST", `/api/cases/${id}/research`, { run_mode: rm, ...(rm === "search_analyze" && pm ? { mode: pm } : {}) });
      location.hash = `#/case/${id}/progress`; route(); return;
    }
    await api("POST", `/api/cases/${id}/research`, {}); location.hash = `#/case/${id}/progress`; route(); }
  catch (e) { toast(e.message, true); }
  finally { busy(btn, false); }
}
async function startRecode(id, variables, btn) {
  busy(btn, true, LANG === "zh" ? "正在估算费用…" : "Estimating cost…");
  try {
    const modes = availModes();
    const caseMode = ((await api("GET", `/api/cases/${id}`)).settings || {}).coding_mode || "single";
    const estFor = (mode) => api("GET", `/api/cases/${id}/estimate?mode=${encodeURIComponent(mode)}${variables ? "&variables=" + encodeURIComponent(variables.join(",")) : ""}`);
    let mode = modes.some((m) => m.mode === caseMode) ? caseMode : (modes[0] ? modes[0].mode : "single");
    let e = null;
    try { e = await estFor(mode); }
    catch (err) { toast((LANG === "zh" ? "无法估算费用：" : "Could not estimate the cost: ") + err.message, true); return; }
    const body = (e) => {
      const lg = e.ledger || {}; const lim = e.limits || {};
      const twoOrMore = (e.providers || []).length > 1;
      return `<label for="modeSel">${L("编码模型选择（只显示服务器已配置密钥的选项）", "Coding-provider selection (only options configured on the server)")}</label>
        <select id="modeSel">${modes.length ? modes.map((m) => `<option value="${esc(m.mode)}" ${m.mode === mode ? "selected" : ""}>${esc(modeText(m.mode))}</option>`).join("") : `<option value="single" selected>${esc(L("未配置模型（手动编码）", "No model configured (manual coding)"))}</option>`}</select>
        ${mode === "dual_independent" ? `<p class="small muted dual-neutral" style="margin:4px 0 0">${esc(L(DUAL_NEUTRAL[0], DUAL_NEUTRAL[1]))} ${esc(L(DUAL_SEQ[0], DUAL_SEQ[1]))}</p>`
          : (modeHelp(mode) ? `<p class="small muted" style="margin:4px 0 0">${esc(modeHelp(mode))}</p>` : "")}
        ${e.manual ? `<p>${t("svc_none_model")}</p>` : `<div class="kv" style="margin-top:8px">${providerCostRows(e)}
          ${twoOrMore ? `<div><b>${L("合计", "Combined")}</b></div><div>${costPair(e.cost_low, e.cost_high)}</div>` : ""}
          ${e.cost_high_new != null && e.cost_high - e.cost_high_new > 0.005 ? `<div>${L("新增费用上限（不含缓存批次）", "Max additional cost (cached batches are free)")}</div><div><b>${money(e.cost_high_new)}</b></div>` : ""}
          <div>${t("case_spend")}</div><div>${money(lg.spent_total)} / ${money(lim.budget_usd)}</div>
          <div>${L("已花费：Claude 编码 / GPT 编码 / 网页搜索", "Spent: Claude coding / GPT coding / web search")}</div><div>${money((lg.spent_by || {}).anthropic || 0)} / ${money((lg.spent_by || {}).openai || 0)} / ${money((lg.spent_by || {}).search || 0)}</div>
          <div>${L("OpenAI 编码预算", "OpenAI coding budget")}</div><div>${money((lg.spent_by || {}).openai || 0)} / ${money(lim.openai_budget_usd)}</div>
          <div>${L("模型请求次数（本案例）", "Model requests (this case)")}</div><div>${lg.attempts_total || 0} / ${lim.max_model_attempts_per_case} · OpenAI API ${(lg.attempts_by || {}).openai || 0} / ${lim.max_openai_attempts_per_case}</div></div>
          ${Object.keys(e.limit_needs || {}).length ? `<div class="callout warn small">${L("这次运行可能超过上限；开始后会暂停，请你按明确数值批准：", "This run could exceed a limit; it will pause and ask you to approve explicit values:")} ${Object.values(e.limit_needs).map((v) => `${esc(v.label)} ${esc(v.current)} → ${esc(v.needed)}`).join("; ")}</div>` : ""}
          ${(e.price_notes || []).length ? `<div class="callout warn small">${esc(e.price_notes.join("; "))}</div>` : ""}
          ${mode === "dual_independent" ? `<p class="small">${L("不一致的变量会交给人工复核。模型一致不代表事实已核实；最终值由研究人员决定。", "Disagreements go to human review. Agreement is not verification; the researcher decides the final value.")}</p>` : ""}`}
        ${e.manual ? "" : `<details style="margin-top:8px"><summary>${L("本案例的上限（明确数值）", "This case's limits (explicit values)")}</summary>
          <div class="grid2">${[["budget_usd", L("研究预算上限（美元）", "Research budget limit ($)")], ["openai_budget_usd", L("每个案例的 OpenAI 编码预算（美元）", "OpenAI coding budget per case ($)")], ["max_openai_attempts_per_case", L("每个案例的 OpenAI 请求上限", "OpenAI request limit per case")], ["max_model_attempts_per_case", L("每个案例的模型请求上限", "Model-request limit per case")]].map(([k, lab]) => `<div><label>${esc(lab)}</label><input data-limit="${k}" value="${esc((e.limits || {})[k])}"></div>`).join("")}</div>
          <button class="small" id="saveLimits" style="margin-top:6px">${L("保存上限", "Save limits")}</button><span class="small muted"> ${L("可以提高或降低；不能取消。每次修改都会记录。", "Raise or lower; never removed. Every change is recorded.")}</span></details>`}
        <p class="small muted">${LANG === "zh" ? "费用计入本案例的预算上限。只使用已读取的资料，不会产生新的搜索费用。" : "This counts toward the case's budget cap. It uses the sources already read, with no new search cost."}</p>`;
    };
    const ok = await new Promise((resolve) => {
      $("#modalRoot").innerHTML = `<div class="modal-bg"><div class="modal" style="width:min(640px,100%)" role="dialog" aria-modal="true">
        <header><b>${esc(t("recode"))}${variables ? ": " + esc(variables.join(", ")) : ""}</b></header><div class="body"><div id="rcBody">${body(e)}</div>
        <div class="row" style="margin-top:14px"><button class="primary" id="dlgOk">${LANG === "zh" ? "开始重新分析" : "Start re-analysis"}</button>
        <button id="dlgCancel">${LANG === "zh" ? "取消" : "Cancel"}</button></div></div></div></div>`;
      const wire = () => {
        if ($("#saveLimits")) $("#saveLimits").onclick = async () => {
          const limits = {}; $$("[data-limit]").forEach((el) => (limits[el.dataset.limit] = +el.value));
          try { await api("POST", `/api/cases/${id}/limits`, { limits, reason: "set in re-analysis dialog" }); e = await estFor(mode); $("#rcBody").innerHTML = body(e); wire(); toast(t("saved")); }
          catch (err) { toast(err.message, true); }
        };
        $("#modeSel").onchange = async (ev) => {
          mode = ev.target.value; $("#dlgOk").disabled = true;
          try { e = await estFor(mode); $("#rcBody").innerHTML = body(e); wire(); }
          catch (err) { toast(err.message, true); }
          finally { $("#dlgOk").disabled = false; }
        };
      };
      wire();
      const done = (v) => { $("#modalRoot").innerHTML = ""; resolve(v); };
      $("#dlgOk").onclick = () => {
        if (!e.manual && e.cost_high == null) { toast(LANG === "zh" ? "缺少模型价格，无法估算费用。请在设置 → 价格中填写。" : "No model price, so the cost can't be estimated. Add it under Settings → Pricing.", true); return; }
        done(true);
      };
      $("#dlgCancel").onclick = () => done(null);
      $("#dlgOk").focus();
    });
    if (!ok) return;
    await api("POST", `/api/cases/${id}/recode`, { variables: variables || null, mode });
    toast(LANG === "zh" ? "已开始重新分析" : "Re-analysis started");
    location.hash = `#/case/${id}/progress`; route();
  } catch (err) { toast(err.message, true); }
  finally { busy(btn, false); }
}

// ------------------------------------------------------------------ review workbench
const CAT_BADGE = { confirmed: "ok", pending: "info", insufficient: "", disputed: "dispute", rule_missing: "bad", not_analyzed: "", manual: "" };
function codeLabel(row, v) {
  if (!v) return "";
  const m = {}; (row.codes || []).forEach((c) => (m[String(c.code).toUpperCase()] = c.label));
  return v.split(/[;,]/).map((p) => p.trim()).filter(Boolean).map((p) => m[p.toUpperCase()] ? `${p} = ${m[p.toUpperCase()]}` : p).join("; ");
}
// D-058: a system value (derived / generated) spans both provider columns. It is calculated by the program from the
// case's sources or dates, not by Claude or GPT, so it is the same for both; say so, and put the value on its own line
// so it does not look like it sits in the GPT column only.
function sysBoth(r, sys) {
  if (!sys || !sys.value) return "";
  const v = sys.value.length > 90 ? sys.value.slice(0, 90) + "…" : sys.value;
  const who = sys.basis === "retrieval_only" ? "" : `<span class="small muted sys-both">${L("两个模型共用 · 程序计算，非 Claude / GPT 编码", "same for both · calculated by the program, not by Claude or GPT")}</span>`;
  return `${who}<div class="mono sys-val">${esc(v)}</div>`;
}
// D-059: say which sheet column became which field, so a misread column is visible before anything is created
function colSummary(parsed) {
  const name = { name: L("事件", "incident"), location: L("地点", "place"), date_text: L("日期", "date"), aliases: L("别名", "aliases"), details: L("说明", "details"), known_links: L("链接", "links") };
  return Object.entries(parsed.column_map || {}).map(([i, f]) => `${L("第", "col ")}${Number(i) + 1}${L("列", "")}=${name[f] || f}`).join(", ");
}
async function tabReview(c, body) {
  WB.data = await api("GET", `/api/cases/${c.id}/results`);
  WB.srcMap = Object.fromEntries(WB.data.sources.map((s) => [s.id, s]));
  const cats = ["all", "pending", "confirmed", "insufficient", "disputed", "rule_missing", "manual", ...(WB.data.analyzed ? [] : ["not_analyzed"])];
  if (!cats.includes(WB.filter)) WB.filter = "all";
  const counts = { all: WB.data.rows.length }; WB.data.rows.forEach((r) => (counts[r.category] = (counts[r.category] || 0) + 1));
  const sections = [...new Set(WB.data.rows.map((r) => r.section).filter(Boolean))];
  body.innerHTML = `${WB.data.analyzed ? "" : `<div class="callout warn" style="margin-bottom:10px"><b>${L("这个案例还没有分析", "This case has not been analyzed")}</b> — ${L("没有任何编码建议。下面的变量是“未分析”，不代表证据不足、验证失败或模型不一致。来源可以在“来源”页查看和导出；需要时点“分析已选来源”。", "there are no coding suggestions. The variables below are “Not analyzed”: this is not insufficient evidence, a validation failure or a model disagreement. View and export sources on the Sources tab; choose Analyze selected sources when needed.")} <a href="#/case/${c.id}/sources">→ ${t("tab_sources")}</a></div>`}<div class="workbench"><div>
      <div class="row wb-tools"><div class="chips">${cats.map((k) => `<span class="chip ${WB.filter === k ? "on" : ""}" data-f="${k}" role="button" tabindex="0">${t("filter_" + k)} <span class="n">${counts[k] || 0}</span></span>`).join("")}</div><span class="spacer"></span>
      <button id="bulkBtn" class="small" disabled title="${esc(L("两个模型给出相同有效值的变量（同一次运行，或不同运行并附警告）；需要你逐一勾选并确认", "Variables where Claude and GPT gave the same valid value (same run, or separate runs with a warning); you review and confirm them"))}">${L("确认模型一致的变量…", "Confirm model agreements…")}</button></div>
      <div class="row" style="margin-bottom:8px"><input id="wbq" placeholder="${esc(t("search_vars"))}" value="${esc(WB.q)}" style="max-width:260px">
      <select id="wbsec" style="max-width:260px"><option value="">— section —</option>${sections.map((s) => `<option ${WB.section === s ? "selected" : ""}>${esc(s)}</option>`).join("")}</select>
      <span class="small muted">${t("filter_note")}</span></div>
      <div class="wb-table"><table id="wbTable"><thead><tr><th>#</th><th>${t("col_var")}</th><th>${L("Claude 建议", "Claude suggestion")}</th><th>${L("GPT 建议", "GPT suggestion")}</th><th>${L("人工最终值", "Human final")}</th><th>${L("比较", "Comparison")}</th><th>${L("复核状态", "Review status")}</th></tr></thead><tbody id="wbRows"></tbody></table></div>
    </div><div class="wb-detail panel" id="wbDetail"><p class="muted">${t("select_var")}</p></div></div>`;
  const drawRows = () => {
    const rows = WB.data.rows.filter((r) => (WB.filter === "all" || r.category === WB.filter) && (!WB.section || r.section === WB.section) &&
      (!WB.q || r.name.toLowerCase().includes(WB.q.toLowerCase())));
    const rowHtml = (r) => {
      const s = r.suggestion || {}; const rv = r.review;
      const final = rv && ["accepted", "edited", "cleared"].includes(rv.action);
      const sys = r.system && !(r.providers || []).length ? r.system : null;
      const notModel = !["sourced", "judgment"].includes(r.field_class) || r.rule_missing;
      const provCells = notModel && !(r.providers || []).length
        ? `<td colspan="2" class="val sys-cell"><span class="cell-tag st-system">${esc(r.rule_missing ? L("无编码规则", "no codebook rule") : r.field_class === "analyst_note" ? L("分析员填写", "analyst note") : r.field_class === "derived" ? L("计算得出（非模型）", "derived (not model-coded)") : r.field_class === "admin" ? L("系统生成（非模型）", "generated (not model-coded)") : L("非模型编码", "not model-coded"))}</span>${sysBoth(r, sys)}</td>`
        : sys
        ? `<td colspan="2" class="val sys-cell"><span class="cell-tag st-system">${esc(sys.basis === "retrieval_only" ? L("仅候选证据（人工编码）", "candidates only (manual coding)") : sys.basis === "derived" ? L("计算得出", "derived") : sys.basis === "generated" ? L("系统生成", "generated") : sys.status)}</span>${sysBoth(r, sys)}</td>`
        : `<td class="val pc-anthropic">${wholeCellHtml(r, "anthropic") || cellHtml((r.cells || {}).anthropic, r)}</td><td class="val pc-openai">${wholeCellHtml(r, "openai") || cellHtml((r.cells || {}).openai, r)}</td>`;
      if (r.manual && !(WB.open || new Set()).has(r.name)) {
        // D-083: researcher-entered variable, folded to one line in its codebook position
        const pre = s.status === "manual_prefill" && s.value ? `<span class="small muted">${L("表单日期预填：", "form date: ")}<span class="mono">${esc(s.value)}</span></span>` : "";
        const earlier = (r.providers || []).length;
        return `<tr class="click manual-row ${WB.sel === r.name ? "sel" : ""}" data-v="${esc(r.name)}"><td class="small muted">${r.position}</td>
        <td><b class="var-name">${varName(r.name)}</b></td>
        <td colspan="2" class="val sys-cell"><span class="cell-tag st-system">${L("人工填写", "researcher-entered")}</span> ${pre}${earlier ? ` <button class="linkish small" data-open="${esc(r.name)}" title="${esc(L("显示以前的模型输出（不作为建议）", "Show earlier model output (not a suggestion)"))}">▸ ${L("以前的模型输出", "earlier model output")}</button>` : ""}</td>
        <td class="val human-final">${final ? `<span class="final-val mono">${esc((rv.value || "∅").slice(0, 60))}</span>` : `<span class="muted small">—</span>`}</td>
        <td class="ag-cell"><span class="muted small">—</span></td>
        <td><span class="badge ${CAT_BADGE[r.category] || ""}">${t("filter_" + r.category)}</span></td></tr>`;
      }
      const fold = r.manual ? ` <button class="linkish small" data-close="${esc(r.name)}">▾ ${L("收起", "fold")}</button>` : "";
      return `<tr class="click ${r.manual ? "manual-row-open " : ""}${WB.sel === r.name ? "sel" : ""}" data-v="${esc(r.name)}"><td class="small muted">${r.position}</td>
        <td><b class="var-name">${varName(r.name)}</b>${r.issues.length ? ` <span class="badge warn" title="${esc(r.issues.join("\n"))}">!</span>` : ""}${s.stale ? ` <span class="badge bad">stale</span>` : ""}${(r.providers || []).some((m) => m.interpretation === "whole_incident") ? `<div class="small"><span class="badge info" title="${esc(interpText("whole_incident"))}">${L("+ 通读版（第二通道）", "+ whole-incident reading")}</span></div>` : ""}${fold}${s.display_kind === "form_prefill" && !r.manual ? `<div class="small muted">${L("表单预填：", "form: ")}<span class="mono">${esc(s.value)}</span></div>` : ""}</td>
        ${provCells}
        <td class="val human-final">${final ? `<span class="final-val mono">${esc((rv.value || "∅").slice(0, 60))}</span>${rv.source_provider ? `<div class="small muted">${esc(L("采纳自", "from"))} ${esc(PROV[rv.source_provider] || rv.source_provider)}</div>` : ""}` : rv && rv.action === "deferred" ? `<span class="muted small">${L("暂缓", "deferred")}</span>` : `<span class="muted small">—</span>`}</td>
        <td class="ag-cell">${r.agreement ? `<span class="badge ${agText(r.agreement.status).length > 16 ? "wrap" : ""} ${AG_BADGE[r.agreement.status] || ""}" title="${esc(r.agreement.reason || "")}">${esc(agText(r.agreement.status))}</span>` : r.comparison ? `<span class="badge ${COMP_BADGE[r.comparison.model_status] || ""}">${esc(compText(r.comparison.model_status))}</span>${r.comparison.kind === "cross_model_review" ? `<div class="small muted">${L("跨模型复核（非独立）", "cross-model (not independent)")}</div>` : r.comparison.kind === "cross_version" ? `<div class="small muted">${L("跨版本", "cross-version")}</div>` : ""}` : `<span class="muted small">—</span>`}</td>
        <td><span class="badge ${CAT_BADGE[r.category]}">${t("filter_" + r.category)}</span></td></tr>`;
    };
    // D-083 (owner 2026-12-06): neighbouring researcher-entered variables shrink to ONE line in their codebook place,
    // with a ▸ on the left; a click opens them (▾ closes them again)
    const FINAL_ACT = ["accepted", "edited", "cleared"];
    const out = [];
    for (let i = 0; i < rows.length;) {
      if (!rows[i].manual) { out.push(rowHtml(rows[i])); i++; continue; }
      let j = i;
      while (j < rows.length && rows[j].manual) j++;
      const grp = rows.slice(i, j), key = grp[0].name, open = (WB.mg = WB.mg || new Set()).has(key);
      const done = grp.filter((r) => r.review && FINAL_ACT.includes(r.review.action)).length;
      const pos = grp.length > 1 ? `${grp[0].position}–${grp[grp.length - 1].position}` : `${grp[0].position}`;
      out.push(`<tr class="click manual-group${open ? " open" : ""}" data-mg="${esc(key)}" title="${esc(open ? L("点击收起", "Click to fold") : L("点击展开", "Click to open"))}">
        <td class="mg-toggle"><span class="mg-arrow">${open ? "▾" : "▸"}</span></td>
        <td colspan="6"><span class="small muted">${pos}</span> <span class="cell-tag st-system">${L("人工填写", "researcher-entered")}</span> <span class="mono small mg-names">${grp.map((r) => varName(r.name)).join(", ")}</span> <span class="small muted">· ${done}/${grp.length} ${L("已填", "filled")}</span></td></tr>`);
      if (open) grp.forEach((r) => out.push(rowHtml(r)));
      i = j;
    }
    $("#wbRows").innerHTML = out.join("");
    $$("#wbRows tr[data-mg]").forEach((tr) => (tr.onclick = () => { const k = tr.dataset.mg; WB.mg.has(k) ? WB.mg.delete(k) : WB.mg.add(k); drawRows(); }));
    $$("#wbRows tr[data-v]").forEach((tr) => (tr.onclick = () => { WB.sel = tr.dataset.v; drawRows(); drawDetail(c); }));
    $$("#wbRows [data-cand-sid]").forEach((b) => (b.onclick = async (e) => {
      e.stopPropagation();
      const tr = b.closest("tr");
      try {
        await api("POST", `/api/cases/${c.id}/review`, { variable: tr.dataset.v, action: "accept_candidate", suggestion_id: +b.dataset.candSid, value: b.dataset.candVal });
        WB.data = await api("GET", `/api/cases/${c.id}/results`); drawRows(); drawDetail(c);
      } catch (err) { toast(err.message, true); }
    }));
    $$("#wbRows [data-open]").forEach((b) => (b.onclick = (e) => { e.stopPropagation(); (WB.open = WB.open || new Set()).add(b.dataset.open); drawRows(); }));
    $$("#wbRows [data-close]").forEach((b) => (b.onclick = (e) => { e.stopPropagation(); (WB.open = WB.open || new Set()).delete(b.dataset.close); drawRows(); }));
  };
  $$(".chip", body).forEach((ch) => {
    ch.onclick = () => { WB.filter = ch.dataset.f; tabReview(c, body); };
    ch.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); ch.click(); } };
  });
  const nElig = WB.data.rows.filter((r) => r.agreement && r.agreement.eligible).length;
  if (nElig) { $("#bulkBtn").disabled = false; $("#bulkBtn").classList.add("primary"); $("#bulkBtn").textContent = `${L("确认", "Confirm")} ${nElig} ${L("个模型一致的变量…", nElig === 1 ? "model agreement…" : "model agreements…")}`; }
  $("#bulkBtn").onclick = () => openBulkConfirm(c);
  $("#wbq").oninput = (e) => { WB.q = e.target.value; drawRows(); };
  $("#wbsec").onchange = (e) => { WB.section = e.target.value; drawRows(); };
  drawRows();
  if (WB.sel) drawDetail(c);
}
const AG_BADGE = { eligible: "info", eligible_evidence_difference: "info", eligible_cross_version: "warn", cross_version_disagreement: "bad", confirmed: "ok", cross_model_review: "warn", value_disagreement: "bad", both_insufficient: "", claude_only: "", openai_only: "", validation_failed: "bad", pending: "dispute", uncertain_codes: "warn" };
const AG_TEXT = { eligible: ["独立一致 — 分析版本相同", "Independent agreement — matched analysis version"], eligible_cross_version: ["跨版本一致 — 请核对版本差异", "Cross-version agreement — review version differences"], cross_version_disagreement: ["跨版本不一致 — 模型差异和输入差异都可能有影响", "Cross-version disagreement — model and input differences may both contribute"], cross_model_review: ["跨模型复核（仅供审核）— 非独立", "Cross-model review (audit only) — not independent"], eligible_evidence_difference: ["独立一致 — 分析版本相同（支持来源不同）", "Independent agreement — matched analysis version (different supporting sources)"], confirmed: ["独立一致 — 已人工确认", "Independent model agreement — human confirmed"], value_disagreement: ["取值不一致", "Value disagreement"], both_insufficient: ["均证据不足", "Both insufficient"], claude_only: ["仅 Claude", "Claude only"], openai_only: ["仅 GPT", "GPT only"], validation_failed: ["验证失败", "Validation failed"], pending: ["待人工复核", "Pending human review"], uncertain_codes: ["编码相同，部分存疑", "Same codes — some uncertain"] };
const agText = (s) => (AG_TEXT[s] ? L(AG_TEXT[s][0], AG_TEXT[s][1]) : s);
async function openBulkConfirm(c) {
  let d;
  try { d = await api("GET", `/api/cases/${c.id}/bulk_agreements`); } catch (e) { toast(e.message, true); return; }
  if (!d.eligible.length) { toast(L("没有可批量确认的变量", "No variables are eligible")); return; }
  $("#modalRoot").innerHTML = `<div class="modal-bg"><div class="modal" style="width:min(880px,100%)" role="dialog" aria-modal="true">
    <header><b>${L("确认模型一致的变量", "Confirm independent model agreements")}</b></header><div class="body">
    <div class="callout warn small"><b>${L("两个模型一致并不能独立证明取值正确。", "Agreement between two models does not independently prove a value is correct.")}</b>
      ${L("只有你勾选并点击“确认”后，才会写入“人工最终值”；之后仍可在每个变量里撤销或修改。", "Nothing is written until you click Confirm. Each value can still be reset or edited afterwards in that variable's review panel.")}</div>
    <p class="small">${L("可确认", "Eligible")}: <b id="bulkN">${d.eligible.length}</b> · ${L("不符合条件（保持待复核）", "Excluded (stay pending)")}: <b>${d.excluded_count}</b>
      ${Object.keys(d.excluded).length ? `<span class="muted">(${Object.entries(d.excluded).map(([k, v]) => `${esc(agTextFromLabel(k))}: ${v}`).join("; ")})</span>` : ""}</p>
    <div class="wb-table" style="max-height:52vh"><table id="bulkTable"><thead><tr><th><input type="checkbox" id="bulkAll" ${d.eligible.some((x) => x.cross_version) ? "" : "checked"} style="width:auto"></th><th>${t("col_var")}</th><th>${L("一致的取值", "Agreed value")}</th><th>Claude</th><th>GPT</th><th>${L("备注", "Note")}</th></tr></thead><tbody>
    ${d.eligible.map((x) => `<tr><td><input type="checkbox" class="bulkChk" style="width:auto" value="${esc(x.variable)}" data-cross="${x.cross_version ? 1 : 0}" ${x.cross_version ? "" : "checked"}></td><td class="mono">${esc(x.variable)}</td>
      <td><b class="mono">${esc(x.value)}</b>${x.value_label ? `<div class="small muted">${esc(x.value_label)}</div>` : ""}</td>
      <td class="small mono">${esc(x.claude.model || "")}<div class="muted">#${x.claude.suggestion_id}</div></td><td class="small mono">${esc(x.openai.model || "")}<div class="muted">#${x.openai.suggestion_id}</div></td>
      <td class="small">${x.cross_version ? `<div><span class="badge warn">${L("跨版本：取值相同，但分析版本不同", "Cross-version: same suggested value, different analysis versions")}</span></div><div class="muted">${L("不同之处", "Differs in")}: ${esc((x.differences || []).join(", "))}</div>` : ""}${x.reused_from_cache ? `<div><span class="badge info">${L("有结果从已验证缓存复用", "reused from validated cache")}</span></div>` : ""}${x.evidence_difference ? `<span class="badge warn">${L("证据来源不同（均已通过验证）", "different evidence (both validated)")}</span>` : ""}</td></tr>`).join("")}</tbody></table></div>
    <div class="callout warn small" id="xvBox" style="display:none"><b>${L("跨版本结果", "Cross-version results")}</b><p style="margin:4px 0">${esc(d.cross_version_warning || "")}</p>
      <label class="chk"><input type="checkbox" id="xvAck" style="width:auto"> ${L("我已核对版本差异和支持证据", "I have reviewed the version differences and supporting evidence")}</label></div>
    <div class="row" style="margin-top:14px"><button class="primary" id="bulkOk">${L("确认所选", "Confirm selected")} (<span id="bulkK">${d.eligible.filter((x) => !x.cross_version).length}</span>)</button><button id="bulkCancel">${L("取消", "Cancel")}</button></div></div></div></div>`;
  const upd = () => {
    const sel = $$(".bulkChk").filter((x) => x.checked); const xv = sel.some((x) => x.dataset.cross === "1");
    $("#bulkK").textContent = sel.length; $("#xvBox").style.display = xv ? "" : "none";
    $("#bulkOk").disabled = sel.length === 0 || (xv && !$("#xvAck").checked);
  };
  $("#xvAck").onchange = upd;
  $$(".bulkChk").forEach((x) => (x.onchange = upd));
  $("#bulkAll").onchange = (e) => { $$(".bulkChk").forEach((x) => (x.checked = e.target.checked)); upd(); };
  upd();
  $("#bulkCancel").onclick = () => ($("#modalRoot").innerHTML = "");
  $("#bulkOk").onclick = async () => {
    const vars = $$(".bulkChk").filter((x) => x.checked).map((x) => x.value);
    $("#bulkOk").disabled = true;
    try {
      const r = await api("POST", `/api/cases/${c.id}/bulk_confirm`, { variables: vars, confirmed: true, acknowledged_cross_version: $("#xvAck").checked });
      $("#modalRoot").innerHTML = "";
      toast(`${L("已确认", "Confirmed")}: ${r.confirmed.length}${r.skipped.length ? ` · ${L("跳过", "skipped")}: ${r.skipped.length} (${r.skipped.map((s) => s.variable + ": " + s.reason).join("; ")})` : ""}`, r.skipped.length > 0);
      tabReview(c, $("#tabBody"));
    } catch (e) { toast(e.message, true); $("#bulkOk").disabled = false; }
  };
}
function agTextFromLabel(label) { const k = Object.keys(AG_TEXT).find((x) => AG_TEXT[x][1] === label); return k ? agText(k) : label; }
// D-069: where this job's time went (working time only; time paused waiting for you is not counted)
function timingRows(t) {
  if (!t || !t.working_seconds) return "";
  const mmss = (x) => { const v = Math.round(Number(x) || 0); return `${Math.floor(v / 60)}:${String(v % 60).padStart(2, "0")}`; };
  const names = { identify: L("识别", "identify"), search: L("搜索", "search"), fetch: L("读取", "reading"), gaps: L("缺口检查", "gap check"),
    followup: L("补充搜索", "follow-up"), coding: L("编码", "coding"), review: L("完成", "finish"), sources: L("完成", "finish"), start: L("开始", "start") };
  const st = Object.entries(t.stages || {}).filter(([, v]) => v >= 1).map(([k, v]) => `${names[k] || k} ${mmss(v)}`).join(" · ");
  const prov = Object.entries(t.coding_by_provider || {}).map(([k, v]) => `${k === "anthropic" ? "Claude" : k === "openai" ? "GPT" : k} ${mmss(v)}`).join(" · ");
  return `<div>${L("用时（工作时间）", "Time (working)")}</div><div>${L("合计", "total")} ${mmss(t.working_seconds)}${st ? ` — ${st}` : ""}${prov ? ` · ${L("编码按模型", "coding by model")}: ${prov}` : ""}</div>`
    + (t.memory_peak_mb ? `<div>${L("服务器内存（抽样峰值）", "Server memory (sampled peak)")}</div><div>${Math.round(t.memory_peak_mb)} MB / 512 MB</div>` : "");
}
function retrievalRows(r) {  // D-054: retrieval method and embedding cost on the Progress page
  if (!r) return "";
  const usd = (x) => (x > 0 && x < 0.001 ? "<$0.001" : money(x));
  const method = r.method_last_index ? `BM25 + ${r.method_last_index}`
    : r.configured_model ? `BM25 + embeddings (${r.configured_model}) — ${L("尚未建立索引", "index not built yet")}` : "BM25 + LSA";
  const ph = (k) => { const v = (r.this_run || {})[k] || { requests: 0, usd: 0 }; return `${v.requests} ${L("次", v.requests === 1 ? "request" : "requests")}, ${usd(v.usd)}`; };
  const used = r.configured_model || (r.case_total && r.case_total.requests);
  return `<div>${L("检索方式", "Retrieval method")}</div><div>${esc(method)}</div>` + (used ? `
    <div>${L("向量检索（本次运行）", "Embeddings (this run)")}</div><div>${L("搜索阶段（缺口检查、补充搜索）", "search phase (gap check, follow-up)")}: ${ph("search")} · ${L("编码阶段", "coding phase")}: ${ph("coding")}${((r.this_run || {}).other || {}).requests ? ` · ${L("其他", "other")}: ${ph("other")}` : ""}</div>
    <div>${L("向量检索（本案例合计）", "Embeddings (case total)")}</div><div>${r.case_total.requests} ${L("次", r.case_total.requests === 1 ? "request" : "requests")}, ${usd(r.case_total.usd)}</div>` : "");
}
function evHtml(ev) {
  const src = WB.srcMap[ev.source_id] || {};
  const loc = ev.page ? `p. ${ev.page}` : ev.para ? `para ${ev.para}` : "";
  return `<div class="ev ${esc(ev.stance || "supports")}"><div class="row"><span class="mono small">${esc(ev.id)}</span>
    <span class="badge">${esc(ev.stance || "")}</span><span class="loc">S${ev.source_id} · ${esc(src.source_type || "")} · ${loc}</span><span class="spacer"></span>
    <button class="small" data-open="${ev.source_id}" data-pid="${esc(ev.id)}">${t("view")}</button></div>
    <div>${ev.location === "headline" ? `<span class="badge warn">${t("headline")}</span> ` : ""}<q>${esc(ev.quote)}</q></div><div class="loc">${esc((src.title || "").slice(0, 100))} ${src.excluded ? `<span class="badge bad">${t("excluded")}</span>` : ""}</div></div>`;
}
function drawDetail(c) {
  const r = WB.data.rows.find((x) => x.name === WB.sel); if (!r) return;
  const s = r.suggestion || {}; const rv = r.review; const v = s.validation || {};
  const d = $("#wbDetail");
  const editor = r.type === "categorical" && r.codes.length
    ? (r.multi ? `<div>${r.codes.concat((r.missing_codes || []).map((m) => ({ code: m, label: "special missing value" }))).map((cd) => `<label style="display:flex;gap:6px;margin:2px 0;color:var(--ink)"><input type="checkbox" style="width:auto" value="${esc(cd.code)}" class="mcode">${esc(cd.code)} = ${esc(cd.label)}</label>`).join("")}</div>`
      : `<select id="edVal"><option value="">(blank)</option>${r.codes.concat((r.missing_codes || []).map((m) => ({ code: m, label: "special missing value" }))).map((cd) => `<option value="${esc(cd.code)}">${esc(cd.code)} = ${esc(cd.label)}</option>`).join("")}</select>`)
    : `<textarea id="edVal">${esc(rv ? rv.value : s.value || "")}</textarea>`;
  d.innerHTML = `<div class="row"><h2 class="var-name" style="margin:0;font-size:15px">${varName(r.name)}</h2><span class="spacer"></span><span class="badge ${CAT_BADGE[r.category]}">${t("filter_" + r.category)}</span></div>
    <div class="small muted">${esc(r.section || "")} · ${esc(r.type)}${r.multi ? " · multi-select" : ""} · class: ${esc(r.field_class)}</div>
    <h3>${t("definition")}</h3><div class="def">${esc(r.definition || "—")}
      ${r.codes.length ? `<ul class="codes">${r.codes.map((cd) => `<li><b>${esc(cd.code)}</b> = ${esc(cd.label)}</li>`).join("")}</ul>` : ""}
      ${r.open_options.length ? `<div class="small muted" style="margin-top:6px">Listed options (open): ${esc(r.open_options.join("; "))}</div>` : ""}
      ${r.missing_codes.length ? `<div class="small" style="margin-top:6px">${L("此变量定义的特殊缺失值", "Special missing value(s) for this variable")}: <b>${esc(r.missing_codes.map((m) => (r.missing_labels || {})[m] ? `${m} = ${r.missing_labels[m]}` : m).join("; "))}</b> <span class="muted">${L("（编码手册原文；仅在来源表明未知/不适用时使用）", "(codebook wording; use only when the sources indicate it)")}</span></div>` : `<div class="small muted" style="margin-top:6px">No special missing value defined — leave blank when not established.</div>`}
      <div class="small muted" style="margin-top:6px">${t("codebook_ref")}: ${esc(r.codebook_ref || "—")}</div></div>
    ${(r.rule_flags || []).length ? `<div class="callout bad small rule-flags"><b>${L("编码手册规则检查（人工最终值）", "Codebook rule check (human-final values)")}</b><ul style="margin:4px 0 0;padding-left:18px">${r.rule_flags.map((i) => `<li>${esc(i)}</li>`).join("")}</ul></div>` : ""}
    ${r.issues.length ? `<div class="callout warn small"><b>${t("rule_issues")}</b><ul style="margin:4px 0 0;padding-left:18px">${r.issues.map((i) => `<li>${esc(i)}</li>`).join("")}</ul></div>` : ""}
    ${r.agreement ? `<div class="small" style="margin:6px 0"><span class="badge ${AG_BADGE[r.agreement.status] || ""}">${esc(agText(r.agreement.status))}</span> ${r.agreement.reason ? `<span class="muted">${esc(r.agreement.reason)}</span>` : ""}${r.review && (r.review.method === "bulk_independent_agreement" || r.review.method === "bulk_separate_run_agreement") ? ` <span class="muted">${L("（通过批量确认写入；可用“撤销复核”或“修改”更正）", "(written by bulk confirmation; use Reset or Edit to correct)")}</span>` : ""}</div>` : ""}
    ${r.comparison ? `<div class="callout ${r.comparison.model_status === "model_agreement" ? "ok" : "warn"} small"><b>${esc(compText(r.comparison.status))}</b>${r.comparison.status === "human_approved" ? ` (${L("模型比较", "models")}: ${esc(compText(r.comparison.model_status))})` : ""}${r.comparison.note ? " — " + esc(r.comparison.note) : ""}
      ${r.comparison.kind === "cross_model_review" ? `<br>${L("跨模型复核：一个模型看过另一个模型的答案，不算独立结果（仅供审核）。", "Cross-model review: one model saw the other's answer; not an independent result (audit only).")}` : ""}
      ${r.comparison.kind === "cross_version" ? `<br><b>${r.comparison.same_value ? L("取值相同，但分析版本不同。", "Same suggested value, different analysis versions.") : L("结果不同，但两个模型用的分析输入也不同。", "Results differ, but the models also used different analysis inputs.")}</b> ${L("这不是相同输入下的对照比较。", "This is not a controlled same-input comparison.")}
        <details id="vdBox" style="margin-top:4px"><summary>${L("查看版本差异", "Show version differences")}</summary><div id="vdOut" class="small">${t("loading")}</div></details>` : ""}
      ${r.comparison.reused_from_cache ? `<br>${L("有结果是从已验证的缓存中复用的（保留原始运行记录）。", "One or more results reused from validated cache (original run kept).")}` : ""}
      <br>${L("模型一致不等于事实已核实；最终值以人工复核为准。", "Model agreement is not verification; the human-reviewed value is final.")}</div>` : ""}
    ${(r.providers || []).length >= 1 ? `<h3>${L("各模型的建议（互不覆盖）", "Suggestions by model (never overwrite each other)")}</h3>${["anthropic", "openai"].filter((k) => !(r.providers || []).some((m) => m.interpretation !== "whole_incident" && (m.provider === "openai_compatible" ? "openai" : m.provider) === k)).map((k) => `<div class="panel small" style="padding:8px 12px;margin:6px 0"><b>${esc(PROV[k])}</b> ${cellHtml((r.cells || {})[k], r)}</div>`).join("")}${r.providers.map((m) => `<div class="panel" style="padding:10px 12px;margin:6px 0">
      <div class="row"><b>${esc(L(`${PROV[m.provider === "openai_compatible" ? "openai_compatible" : m.provider] || m.provider} 建议`, `${PROV[m.provider] || m.provider} suggestion`))}</b> <span class="small muted">${esc(PROV_API[m.provider] || "")}</span><span class="small mono">${esc(m.model || "")}</span>${m.interpretation === "cross_model_review" ? `<span class="badge warn">${esc(interpText(m.interpretation))}</span>` : ""}${m.interpretation === "whole_incident" ? `<span class="badge info" title="${esc(L("模型读了所有被确认为本事件的来源的开头正文，而不是按关键词挑出的段落；与常规建议并列，不参与比较", "The model read the opening text of every source confirmed as this incident, not word-searched passages; shown beside the usual suggestion, not compared"))}">${esc(interpText("whole_incident"))}</span>` : ""}
      ${m.interpretation === "whole_incident" ? `<span class="badge">${esc(m.evidence_status || "")}</span>` : cellHtml((r.cells || {})[m.provider === "openai_compatible" ? "openai" : m.provider], r)}${m.cache_status && m.cache_status !== "new" ? `<span class="badge info">${L("缓存", "cache")}</span>` : ""}<span class="spacer"></span>
      <button class="small" data-accept-sid="${m.id}" ${m.value && !["model_error", "validation_failed"].includes(m.status) ? "" : "disabled"}>${L("接受此建议", "Accept this")}</button></div>
      <div class="val" style="margin:4px 0">${esc(m.value) || `<span class="muted">(blank)</span>`}${m.value && r.codes.length ? ` <span class="small">${esc(codeLabel(r, m.value))}</span>` : ""}</div>
      ${statusLines(m)}
      ${m.rationale ? `<div class="small"><b>${t("rationale")}:</b> ${esc(m.rationale)}</div>` : ""}
      ${m.unresolved ? `<div class="small"><b>${t("unresolved")}:</b> ${esc(m.unresolved)}</div>` : ""}
      ${((m.validation || {}).selections || []).some((x) => x.outcome === "rejected") ? `<div class="callout warn small"><b>${L("被拒绝的选项", "Rejected selections")}:</b> ${m.validation.selections.filter((x) => x.outcome === "rejected").map((x) => `<span class="mono">${esc(x.code)}</span> (${esc((x.reasons || []).join(", "))})`).join("; ")}<br>${L("保留的选项", "Kept")}: <span class="mono">${esc(m.value || "—")}</span></div>` : ""}
      ${((m.validation || {}).errors || []).length ? `<div class="callout bad small">${esc(m.validation.errors.join("; "))}</div>` : ""}
      ${(m.evidence || []).map(evHtml).join("")}${(m.counter || []).map(evHtml).join("")}</div>`).join("")}<h3>${s.display_kind === "two_providers" ? L("两个模型的综合视图（一致时为共同取值，不一致时为空）", "Both providers — combined view (the shared value when they agree, blank when they differ)") : t("suggestion")}</h3>` : `<h3>${t("suggestion")}</h3>`}
    ${s.status ? `<div class="row"><span class="badge">${esc(s.status)}</span><span class="small muted">${t("basis")}: ${esc(s.basis || "")}${s.provider ? ` · ${esc(PROV[s.provider] || s.provider)} ${esc(s.model || "")}` : ""}</span></div>
      <div class="val" style="font-size:14px;margin:6px 0">${esc(s.value) || `<span class="muted">(blank)</span>`}</div>
      ${s.value && r.codes.length ? `<div class="small">${esc(codeLabel(r, s.value))}</div>` : ""}
      ${s.basis === "model" ? (s.display_kind === "two_providers" ? `<div class="small es-lines"><b>${L("证据状态", "Evidence status")}:</b> ${Object.entries(s.evidence_statuses || {}).map(([p, es]) => `${esc(PROV[p] || p)}: ${esc(esText(es))}`).join(" · ")} <span class="muted">${L("（模型一致不会提升证据状态）", "(agreement never upgrades an evidence status)")}</span> · <b>${L("验证状态", "Validation status")}:</b> ${esc(vsText(s.validation_state))}</div>${s.evidence_review_reason ? `<div class="small muted">${esc(s.evidence_review_reason)}</div>` : ""}${Object.entries(s.code_statuses_by_provider || {}).map(([p, cs]) => codeStatusLine(cs, PROV[p] || p)).join("")}` : statusLines(s)) : ""}
      ${s.stale ? `<div class="callout bad small">${t("stale")}: ${esc(s.stale_reason)} <button class="small" id="recodeOne">${t("recode")}</button></div>` : ""}
      ${r.previous ? `<div class="diff">${t("prev_run")}: <b class="mono">${esc(r.previous.value || "(blank)")}</b> (${esc(r.previous.status)}) → <b class="mono">${esc(s.value || "(blank)")}</b> (${esc(s.status)})</div>` : ""}
      ${s.rationale ? `<p><b>${t("rationale")}:</b> ${esc(s.rationale)}</p>` : ""}
      ${s.unresolved ? `<div class="callout warn small"><b>${t("unresolved")}:</b> ${esc(s.unresolved)}</div>` : ""}
      ${(v.errors || []).length ? `<div class="callout bad small"><b>${t("validation")}:</b> ${esc(v.errors.join("; "))}${v.proposed_value ? `<br>proposed: <span class="mono">${esc(v.proposed_value)}</span>` : ""}</div>` : ""}
      ${(v.warnings || []).length ? `<div class="callout warn small">${esc(v.warnings.join("; "))}</div>` : ""}
      ${(v.options || []).length > 1 ? `<div class="small"><b>Per-option evidence:</b> ${v.options.map((o) => `${esc(o.code)}: ${o.evidence.map((e) => esc(e.id)).join(", ")}`).join(" · ")}</div>` : ""}
      ${(s.evidence || []).length ? `<h3>${s.status === "manual_needed" ? t("candidates") : t("support")}</h3>${s.evidence.map(evHtml).join("")}` : ""}
      ${(s.counter || []).length ? `<h3>${t("counter")}</h3>${s.counter.map(evHtml).join("")}` : ""}` : `<p class="muted">${t("none")}</p>`}
    <h3>${t("review")}</h3>
    <div class="callout ${rv && ["accepted", "edited", "cleared"].includes(rv.action) ? "ok" : ""} small"><b>${L("人工确认的最终值", "Human-approved final value")}:</b>
      ${rv && ["accepted", "edited", "cleared"].includes(rv.action) ? `<span class="mono">${esc(rv.value || "∅")}</span> — ${esc(rv.action)}${rv.source_provider ? ` (${L("采纳自", "from")} ${esc(PROV[rv.source_provider] || rv.source_provider)})` : ""}${rv.reviewer ? " · " + esc(rv.reviewer) : ""} ${rv.reason ? "— " + esc(rv.reason) : ""} (${fmtTime(rv.updated_at)})` : `<span class="muted">${L("尚未确认（模型建议不会自动成为最终值）", "not yet approved (model suggestions never become final on their own)")}</span>`}</div>
    ${rv && rv.action === "deferred" ? `<div class="small">Current: <b>deferred</b>${rv.reviewer ? " (" + esc(rv.reviewer) + ")" : ""}</div>` : ""}
    <div class="act-group"><button class="primary" id="acceptBtn" ${s.value && (s.display_kind === "form_prefill" || !(r.comparison && r.comparison.model_status !== "model_agreement")) ? "" : "disabled"} title="${r.comparison && r.comparison.model_status !== "model_agreement" ? esc(L("模型不一致：请在上方选择要接受的建议，或直接修改", "Models differ: accept a specific model's suggestion above, or edit")) : ""}">${t("accept")}</button><button id="deferBtn">${t("defer")}</button><button class="danger" id="clearBtn">${t("clear")}</button>${rv ? `<button id="resetBtn">${t("reset")}</button>` : ""}</div>
    <label>${t("value")}</label>${editor}
    <label>${t("reason")}</label><input id="edReason">
    <div class="act-group"><button id="editBtn">${t("edit")} → ${t("save")}</button><span class="spacer"></span>
      ${["sourced", "judgment"].includes(r.field_class) && !r.rule_missing && !r.manual ? `<button id="recodeVar" title="${esc(L("只重新分析这一个变量；会先显示模式和费用估算", "Re-analyze only this variable; shows the mode and cost estimate first"))}">${L("只重新分析此变量", "Re-analyze this variable")}</button>` : ""}</div>
    <details style="margin-top:14px"><summary>${t("manual_search")}</summary><div class="row" style="margin-top:6px"><input id="msq" placeholder="${esc(t("manual_search_ph"))}"><button id="msBtn">${t("find")}</button></div><div id="msOut"></div></details>
    <details style="margin-top:8px" id="histBox"><summary>${t("history")}</summary><div id="histOut" class="small"></div></details>`;
  if (r.type === "categorical" && r.codes.length) {
    const cur = (rv ? rv.value : s.value || "").split(/[;,]/).map((x) => x.trim());
    if (r.multi) $$(".mcode", d).forEach((cb) => (cb.checked = cur.includes(cb.value)));
    else if ($("#edVal")) $("#edVal").value = cur[0] || "";
  }
  const send = async (action, extra = {}) => {
    try { await api("POST", `/api/cases/${c.id}/review`, { variable: r.name, action, reason: $("#edReason").value, ...extra }); toast(t("saved")); tabReview(c, $("#tabBody")); }
    catch (e) { toast(e.message, true); }
  };
  $("#acceptBtn").onclick = () => send("accept");
  $$("[data-accept-sid]", d).forEach((b) => (b.onclick = () => send("accept", { suggestion_id: +b.dataset.acceptSid })));
  $("#deferBtn").onclick = () => send("defer");
  $("#clearBtn").onclick = () => send("clear");
  if ($("#resetBtn")) $("#resetBtn").onclick = () => send("reset");
  $("#editBtn").onclick = () => {
    const val = r.multi && r.type === "categorical" && r.codes.length ? $$(".mcode", d).filter((x) => x.checked).map((x) => x.value).join(", ") : $("#edVal").value;
    send("edit", { value: val });
  };
  if ($("#vdBox")) $("#vdBox").ontoggle = async () => {
    if (!$("#vdBox").open) return;
    try {
      const v = await api("GET", `/api/cases/${c.id}/version_diff?variable=${encodeURIComponent(r.name)}`);
      const rowv = (lab, k) => `<tr><td>${lab}</td><td class="mono">${esc(v.claude[k] ?? L("未记录", "not recorded"))}</td><td class="mono">${esc(v.openai[k] ?? L("未记录", "not recorded"))}</td></tr>`;
      const lst = (o) => (o ? `${L("仅 Claude 版本", "only in Claude's version")}: ${esc((o.only_in_claude_version || []).join(", ") || "—")}; ${L("仅 GPT 版本", "only in GPT's version")}: ${esc((o.only_in_openai_version || []).join(", ") || "—")}${o.changed_text ? `; ${L("文字有变化", "text changed")}: ${esc(o.changed_text.join(", ") || "—")}` : ""}` : L("未记录（版本化之前的结果）", "not recorded (result from before versioning)"));
      $("#vdOut").innerHTML = `<div><b>${L("不同之处", "Differs in")}:</b> ${esc((v.differences || []).join(", ") || "—")}</div>
        <table class="small" style="margin:6px 0"><thead><tr><th></th><th>Claude</th><th>GPT</th></tr></thead><tbody>
        ${rowv(L("证据版本", "Evidence version"), "evidence_snapshot_id")}${rowv(L("编码手册版本", "Codebook version"), "codebook_version")}${rowv(L("提示词版本", "Prompt version"), "prompt_version")}${rowv(L("分析版本", "Analysis version"), "analysis_spec_id")}${rowv(L("模型", "Model"), "model")}${rowv(L("原始运行", "Original run"), "original_run_id")}
        <tr><td>${L("生成时间", "Generated")}</td><td>${esc(fmtTime(v.claude.generated_at))}</td><td>${esc(fmtTime(v.openai.generated_at))}</td></tr>${rowv(L("缓存", "Cache"), "cache_status")}</tbody></table>
        <div><b>${L("来源", "Sources")}:</b> ${"sources" in v ? lst(v.sources) : "—"}</div>
        <div><b>${L("段落", "Passages")}:</b> ${"passages" in v ? lst(v.passages) : "—"}</div>
        ${v.analysis ? `<div><b>${L("分析设置的差异", "Analysis differences")}:</b> ${esc(Object.keys(v.analysis).join(", "))}</div>` : ""}`;
    } catch (err) { $("#vdOut").textContent = err.message; }
  };
  if ($("#recodeOne")) $("#recodeOne").onclick = () => startRecode(c.id, [r.name]);
  if ($("#recodeVar")) $("#recodeVar").onclick = (ev) => startRecode(c.id, [r.name], ev.currentTarget);
  $$("[data-open]", d).forEach((b) => (b.onclick = () => openSource(+b.dataset.open, b.dataset.pid)));
  $("#msBtn").onclick = async () => {
    const res = await api("GET", `/api/cases/${c.id}/evidence_search?q=${encodeURIComponent($("#msq").value)}`);
    $("#msOut").innerHTML = `<div class="small muted">${esc(res.method)}</div>` + res.hits.map((h) => evHtml({ id: h.id, source_id: h.source_id, page: h.page, para: h.para, quote: h.text.slice(0, 400), stance: "candidate" })).join("");
    $$("[data-open]", $("#msOut")).forEach((b) => (b.onclick = () => openSource(+b.dataset.open, b.dataset.pid)));
  };
  $("#histBox").ontoggle = async () => {
    if (!$("#histBox").open) return;
    const h = await api("GET", `/api/cases/${c.id}/history?variable=${encodeURIComponent(r.name)}`);
    $("#histOut").innerHTML = `<b>Suggestions</b>${h.suggestions.map((x) => `<div>${fmtTime(x.created_at)} · run ${x.run_id} · ${esc(x.status)} · <span class="mono">${esc(x.value || "∅")}</span>${x.stale ? " (stale)" : ""}</div>`).join("")}
      <b>Reviews</b>${h.reviews.map((x) => `<div>${fmtTime(x.at)} · ${esc(x.action)}${x.reviewer ? " · " + esc(x.reviewer) : ""} · <span class="mono">${esc(x.old_value ?? "∅")} → ${esc(x.new_value ?? "∅")}</span> ${esc(x.reason || "")}</div>`).join("") || t("none")}`;
  };
}
async function openSource(sid, pid) {
  const d = await api("GET", `/api/sources/${sid}/passages`);
  const s = d.source;
  $("#modalRoot").innerHTML = `<div class="modal-bg"><div class="modal"><header><b>S${s.id}</b><span>${esc(s.title || "")}</span><span class="spacer"></span><button id="mClose">${t("close")}</button></header>
    <div class="body"><div class="small muted">${esc(s.source_type)} · ${esc(s.publisher || "")} · ${esc(s.published_date || "")} · ${s.final_url || s.url ? `<a href="${esc(s.final_url || s.url)}" target="_blank" rel="noopener">${esc(s.final_url || s.url)}</a>` : esc(s.found_via)}</div>
    ${s.ocr_status && s.ocr_status !== "not_needed" && s.ocr_status !== "not_applicable" ? `<div class="callout warn small">${esc(s.ocr_status)}</div>` : ""}
    ${d.passages.map((p) => `<div class="passage ${p.id === pid ? "hl" : ""}" id="p-${esc(p.id)}"><span class="pid">${esc(p.id)} ${p.page ? "· p." + p.page : ""} ${p.para ? "· ¶" + p.para : ""}</span><div>${esc(p.text)}</div></div>`).join("")}</div></div></div>`;
  $("#mClose").onclick = () => ($("#modalRoot").innerHTML = "");
  $(".modal-bg").onclick = (e) => { if (e.target.classList.contains("modal-bg")) $("#modalRoot").innerHTML = ""; };
  if (pid) setTimeout(() => { const el = document.getElementById("p-" + pid); if (el) el.scrollIntoView({ block: "center" }); }, 50);
}

// ------------------------------------------------------------------ sources
const TYPES = ["aar", "government", "regulatory", "legislative", "legal", "academic", "ngo_technical", "media", "other", "unknown"];
// Display order only (D-041): the S numbers, the stored rows, evidence, coding and exports are not affected.
// Type order mirrors research.TYPE_PRIORITY (AAR, then official, academic / NGO, media); the choice stays in this browser.
const SRC_TYPE_RANK = { aar: 0, government: 1, regulatory: 1, legislative: 2, legal: 2, academic: 3, ngo_technical: 3, media: 4, other: 5 };
const SRC_SORTS = ["type", "length", "found"];
let SRC_SORT = (() => { try { const v = localStorage.getItem("wfd_src_sort"); return SRC_SORTS.includes(v) ? v : "type"; } catch (e) { return "type"; } })();
function sortSources(rows, mode) {
  const rank = (s) => (s.source_type in SRC_TYPE_RANK ? SRC_TYPE_RANK[s.source_type] : 5);
  const len = (a, b) => (b.n_pages || 0) - (a.n_pages || 0) || (b.n_passages || 0) - (a.n_passages || 0);
  const out = rows.slice();
  if (mode === "type") out.sort((a, b) => rank(a) - rank(b) || len(a, b) || a.id - b.id);
  else if (mode === "length") out.sort((a, b) => len(a, b) || a.id - b.id);
  else out.sort((a, b) => a.id - b.id);
  return out;
}
const srcLink = (id, fmt, all) => `/api/cases/${id}/export?format=${fmt}&all=${all ? 1 : 0}`;  // D-045 sources-only export
async function tabSources(c, body) {
  const rows = sortSources(await api("GET", `/api/cases/${c.id}/sources`), SRC_SORT);
  const cnt = await api("GET", `/api/cases/${c.id}/source_counts`);
  const chk = await api("GET", `/api/cases/${c.id}/source_checklist`).catch(() => []);
  const job = await api("GET", `/api/cases/${c.id}/job`);
  const busyJob = job && ["running", "queued"].includes(job.status);
  const host = (u) => { try { return new URL(u).hostname.replace(/^www\./, ""); } catch (e) { return ""; } };
  const sortNames = { type: L("类型优先（AAR 在前）", "Type priority (AAR first)"), length: L("篇幅（页数，其次段落数）", "Length (pages, then passages)"), found: L("找到顺序（S 编号）", "Order found (S number)") };
  body.innerHTML = `<div class="panel"><h3 style="margin-top:0">${t("src_add")}</h3>
    <div class="grid3"><div class="add-box"><label>${t("add_url")}</label><input id="addUrl" placeholder="https://"><button id="addUrlBtn" class="add-btn">${t("add")}</button></div>
    <div class="add-box"><label>${t("add_file")} (PDF, HTML, DOCX, TXT, ${L("或整个文件夹的 .zip", "or a whole folder as .zip")})</label><input id="addFile" type="file" multiple><button id="addFileBtn" class="add-btn">${t("add")}</button></div>
    <div class="add-box"><label>${t("add_text")}</label><input id="addTitle" placeholder="${t("src_title")}"><textarea id="addText" style="margin-top:4px"></textarea><button id="addTextBtn" class="add-btn">${t("add")}</button></div></div>
    <p class="small muted">${LANG === "zh" ? "不会绕过登录或付费墙；无法访问的来源可在有合法访问权时手动补充正文。" : "Logins and paywalls are never bypassed; add text manually if you have legitimate access."}</p><div id="affBox"></div></div>
    ${chk.length ? `<div class="panel" style="margin-top:12px" id="srcChecklist"><b>${L("来源种类", "Kinds of sources")}</b>
      <span class="small muted">${L("（根据讲本事件的来源判断；缺少的可以手动补充）", "(judged from the sources about this incident; add missing ones by hand)")}</span>
      <div class="row" style="gap:6px;flex-wrap:wrap;margin-top:6px">${chk.map((k) => `<span class="badge ${k.present ? "ok" : "warn"}" title="${esc(k.present ? (L("例如 ", "e.g. ") + k.sources.map((s) => "S" + s).join(", ")) : L("仍缺", "still missing"))}">${k.present ? "✓" : L("缺", "missing")} ${esc(LANG === "zh" ? k.label_zh : k.label)}</span>`).join(" ")}</div></div>` : ""}
    <div class="panel" style="margin-top:12px" id="srcCounts"><div class="row" style="align-items:center;gap:6px;flex-wrap:wrap">
      ${[["discovered", L("搜索发现", "Discovered")], ["retrieved", L("已读取", "Retrieved")], ["relevant", L("相关", "Relevant")], ["failed", L("未能读取 / 被拒", "Failed / blocked")], ["selected", L("已选中", "Selected")], ["usable_for_analysis", L("可用于分析", "Usable for analysis")]].map(([k, lab]) => `<span class="badge" data-count="${k}">${esc(lab)} <b>${cnt[k]}</b></span>`).join(" ")}
      <span class="spacer"></span><button class="small" id="srcRefresh">${L("刷新", "Refresh")}</button>
      <button class="small primary" id="recodeAll" ${cnt.usable_for_analysis ? "" : "disabled"} title="${esc(L("用已保存的已选来源正文做编码分析，不会重新搜索", "Code the saved text of the selected sources; no new search"))}">${L("分析已选来源", "Analyze selected sources")}</button></div>
      <p class="small muted" style="margin:6px 0 0">${L("“搜索发现”= 搜索结果里的不同网址；“已读取”= 成功取得正文；“可用于分析”= 已读取、已选中、不是重复、未标为无关。来源一读取就会保存。", "Discovered = distinct addresses in search results; Retrieved = text obtained; Usable for analysis = retrieved, selected, not a duplicate, not marked irrelevant. Each source is saved as soon as it is read.")}
      ${busyJob ? `<b>${L("任务正在运行：这里显示的是到目前为止已保存的来源，不会自动更新，请点“刷新”。", "A task is running: this shows the sources saved so far; it does not update by itself — use Refresh.")}</b>` : ""}</p></div>
    <div class="panel" style="margin-top:12px" id="srcExport"><h3 style="margin-top:0">${L("导出来源", "Export sources")}</h3>
      <div class="row" style="align-items:center;gap:8px"><a id="srcXlsx" href="${srcLink(c.id, "sources", false)}"><button class="primary">${L("来源清单（Excel）", "Source list (Excel)")}</button></a>
        <a id="srcCsv" href="${srcLink(c.id, "sources_csv", false)}"><button>CSV</button></a>
        <label class="chk small" style="margin:0"><input type="checkbox" id="srcAll" style="width:auto"> ${L("包括已取消选中的来源", "Include deselected sources")}</label></div>
      <p class="small muted">${L("不需要先运行编码分析。默认导出已选中的来源，按类型优先排序：事后评估报告、政府/监管、立法、学术/技术、新闻、其他。类型优先只是排序方式，不代表来源一定准确。", "No coding analysis needed. By default the export lists the selected sources, in type priority: after-action reports, government / regulatory, legislative, academic / technical, news, other. Type priority is a way to sort, not proof of accuracy.")}</p></div>
    <div class="row" style="margin-top:12px;align-items:center;gap:8px"><label for="srcSort" class="small" style="margin:0">${L("排序", "Sort by")}</label>
      <select id="srcSort" class="small" style="width:auto">${SRC_SORTS.map((x) => `<option value="${x}" ${x === SRC_SORT ? "selected" : ""}>${sortNames[x]}</option>`).join("")}</select>
      <span class="small muted">${L("只改变显示顺序；“类型”是自动判断的，可在下方更正。", "Display order only. Type is assigned automatically and can be corrected below.")}</span></div>
    <div class="panel" style="padding:0;margin-top:8px"><table id="srcTable"><thead><tr><th>#</th><th>${t("src_title")}</th><th>${t("src_type")}</th><th>${t("src_rel")}</th><th>${t("src_status")}</th><th>${t("src_flags")}</th><th></th></tr></thead><tbody>
    ${rows.map((s) => `<tr><td class="mono small">S${s.id}</td><td><b>${esc((s.title || s.url || "").slice(0, 110))}</b>
      <div class="small muted">${esc(s.publisher || "")} ${esc(s.published_date || "")} · ${esc(s.found_via || s.origin)}</div>
      <div class="small muted">${host(s.url || s.final_url) ? esc(host(s.url || s.final_url)) + " · " : ""}${s.language ? esc(L("语言", "language")) + " " + esc(s.language) + " · " : ""}${s.job_id ? esc(L("搜索运行", "search run")) + " " + s.job_id : esc(s.origin && s.origin !== "search" ? L("用户添加", "added by user") : "")}</div>
      ${s.url ? `<div class="small">${L("原始链接", "Original link")}: <a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.url.slice(0, 90))}</a></div>` : ""}
      ${s.final_url && s.final_url !== s.url ? `<div class="small muted">${L("跳转到", "Redirected to")}: ${esc(s.final_url.slice(0, 90))}</div>` : ""}
      ${s.fetch_status !== "ok" && s.snippet ? `<div class="small"><span class="badge">${L("搜索结果摘要 — 不是读取到的正文", "Search-result snippet — not retrieved text")}</span> <span class="muted">${esc(s.snippet.slice(0, 220))}</span></div>` : ""}</td>
      <td><select data-type="${s.id}" style="width:auto">${TYPES.map((x) => `<option ${x === s.source_type ? "selected" : ""}>${x}</option>`).join("")}</select></td>
      <td><span class="badge ${s.relevance_status === "relevant" ? "ok" : s.relevance_status === "irrelevant" ? "bad" : "warn"}">${esc(s.relevance_status)}</span>
        <div class="small muted">${esc(s.relevance_reason || "")}</div>${incidentTag(s)}</td>
      <td>${s.fetch_status === "ok" ? `<span class="badge ok">${L("已读取", "retrieved")}</span><div class="small muted">${s.n_pages ? s.n_pages + " pp · " : ""}${s.n_passages || 0} passages</div>` : `<span class="badge bad">${L("未读取", "not retrieved")}</span><div class="small">${esc(s.fetch_error || s.fetch_status)}</div><div class="small muted">${L("不作为证据使用", "not used as evidence")}</div>`}</td>
      <td class="small">${s.duplicate_of ? `<span class="badge bad">${t("dup_of")} S${s.duplicate_of}</span> ` : ""}${s.near_duplicate_of ? `<span class="badge warn">${t("near_of")} S${s.near_duplicate_of} (${Math.round((s.similarity || 0) * 100)}%)</span> ` : ""}${s.excluded ? `<span class="badge bad">${L("未选中", "not selected")}</span> ${esc(s.exclude_reason || "")}` : ""}
        ${s.ocr_status && !["not_needed", "not_applicable"].includes(s.ocr_status) ? `<div class="muted">${esc(s.ocr_status)}</div>` : ""}</td>
      <td class="actions"><div class="row">${s.fetch_status === "ok" ? `<button class="small" data-open="${s.id}">${t("view")}</button>` : ""}
        <button class="small" data-excl="${s.id}" data-on="${s.excluded ? 0 : 1}" title="${esc(L("只改变是否用于分析；不会删除来源，也不会改动搜索记录或已完成的分析", "Only changes whether it is used in analysis; never deletes the source, the search record or a finished analysis"))}">${s.excluded ? L("选中", "Select") : L("取消选中", "Deselect")}</button>
        <select class="small" data-rel="${s.id}" style="width:auto"><option value="">relevance…</option><option>relevant</option><option>uncertain</option><option>irrelevant</option></select></div></td></tr>`).join("") || `<tr><td colspan="7" class="muted">${t("none")}</td></tr>`}
    </tbody></table></div>`;
  const add = async (payload) => { try { const s = await api("POST", `/api/cases/${c.id}/sources`, payload);
    if (s.zip) { const bad = s.added.filter((a) => a.fetch_status !== "ok").length; toast(`${L("从压缩包加入", "Added from the zip")}: ${s.added.length}${bad ? ` (${bad} ${L("个读取失败", "could not be read")})` : ""}${s.skipped.length ? ` · ${L("跳过", "skipped")} ${s.skipped.length} ${L("个非文档文件", "non-document files")}` : ""}`, !!bad); }
    else toast(`S${s.id}: ${s.fetch_status}${s.fetch_error ? " — " + s.fetch_error : ""}`, s.fetch_status !== "ok"); tabSources(c, body); } catch (e) { toast(e.message, true); } };
  $("#srcAll").onchange = (ev) => { $("#srcXlsx").href = srcLink(c.id, "sources", ev.target.checked); $("#srcCsv").href = srcLink(c.id, "sources_csv", ev.target.checked); };
  $("#addUrlBtn").onclick = () => add({ kind: "url", url: $("#addUrl").value.trim() });
  $("#addTextBtn").onclick = () => add({ kind: "text", title: $("#addTitle").value, text: $("#addText").value });
  $("#addFileBtn").onclick = async () => { for (const f of $("#addFile").files) await add({ kind: "file", filename: f.name, data: await fileToB64(f) }); };
  $("#recodeAll").onclick = (ev) => startRecode(c.id, null, ev.currentTarget);
  $("#srcRefresh").onclick = () => tabSources(c, body);
  $("#srcSort").onchange = (ev) => { SRC_SORT = ev.target.value; try { localStorage.setItem("wfd_src_sort", SRC_SORT); } catch (e) {} tabSources(c, body); };
  $$("[data-open]", body).forEach((b) => (b.onclick = () => openSource(+b.dataset.open)));
  const showAffected = (r) => { if (r.affected_variables && r.affected_variables.length) { $("#affBox").innerHTML = `<div class="callout warn">${t("affected")}: <span class="mono">${esc(r.affected_variables.join(", "))}</span> <button class="small" id="reAff">${t("reanalyze_affected")}</button></div>`; $("#reAff").onclick = () => startRecode(c.id, r.affected_variables); } };
  $$("[data-excl]", body).forEach((b) => (b.onclick = async () => {
    let reason = "";
    if (b.dataset.on === "1") {
      reason = await askDialog({ title: L("取消选中这份来源", "Deselect this source"), body: `<p class="small">${L("这份来源会保留在列表和搜索记录里，只是不用于之后的分析。正在进行或已完成的分析不受影响。", "The source stays in the list and the search record; it is just not used in later analysis. Running or finished analyses are not affected.")}</p>`,
        input: { label: L("理由（可选）", "Reason (optional)") }, okText: L("取消选中", "Deselect"), cancelText: LANG === "zh" ? "取消" : "Cancel" });
      if (reason === null) return;
    }
    const r = await api("PATCH", `/api/sources/${b.dataset.excl}`, { excluded: b.dataset.on === "1", reason });
    await tabSources(c, body); showAffected(r);
  }));
  $$("[data-rel]", body).forEach((s) => (s.onchange = async () => { if (!s.value) return; const r = await api("PATCH", `/api/sources/${s.dataset.rel}`, { relevance_status: s.value }); await tabSources(c, body); showAffected(r); }));
  $$("[data-type]", body).forEach((s) => (s.onchange = async () => { await api("PATCH", `/api/sources/${s.dataset.type}`, { source_type: s.value }); toast(t("saved")); if (SRC_SORT === "type") await tabSources(c, body); }));
}

// ------------------------------------------------------------------ search log
async function tabSearches(c, body) {
  const qs = await api("GET", `/api/cases/${c.id}/searches`);
  body.innerHTML = `<div class="panel" style="padding:0"><table><thead><tr><th>${t("q_round")}</th><th>${t("q_purpose")}</th><th>${t("q_query")}</th><th>${t("q_provider")}</th><th>${t("q_results")}</th></tr></thead><tbody>
    ${qs.map((q) => `<tr><td>${q.round}</td><td class="small">${esc(q.purpose)}</td><td><span class="mono">${esc(q.query)}</span> <span class="small muted">p${q.page}</span>
      ${q.error ? `<div class="small" style="color:var(--bad)">${esc(q.error)}</div>` : ""}
      <details><summary class="small">${q.results.length} results</summary>${q.results.map((r) => `<div class="small" style="margin:3px 0"><span class="badge ${r.fetched ? "ok" : ""}">${r.fetched ? t("fetched") : t("not_fetched")}</span>
        <span class="badge">id ${Number(r.identity_score).toFixed(2)}</span> <a href="${esc(r.url)}" target="_blank" rel="noopener">${esc(r.title || r.url)}</a><div class="muted">${esc((r.snippet || "").slice(0, 200))}</div></div>`).join("")}</details></td>
      <td><span class="badge ${q.provider === "TEST-FIXTURE" ? "bad" : ""}">${esc(q.provider)}</span></td><td><span class="badge ${q.status === "ok" ? "ok" : "bad"}">${esc(q.status)}</span> ${q.result_count}</td></tr>`).join("") ||
    `<tr><td colspan="5" class="muted">${t("none")}</td></tr>`}</tbody></table></div>
    <p class="small muted">${LANG === "zh" ? "搜索摘要只是发现线索，不代表已读取全文。“id”为事件身份匹配分数（名称、地点、年份）。" : "Snippets are discovery leads, not evidence of full-text reading. 'id' = identity match score (name, location, year)."}</p>`;
}

// ------------------------------------------------------------------ export & runs
async function tabExport(c, body) {
  const u = await api("GET", `/api/cases/${c.id}/usage`);
  const link = (fmt, unrev) => `/api/cases/${c.id}/export?format=${fmt}&unreviewed=${unrev ? 1 : 0}`;
  const btns = (unrev) => ["xlsx", "tsv", "caserow", "json"].map((f) => `<a href="${link(f, unrev)}"><button class="${unrev ? "" : "primary"}">${{ xlsx: "Excel (XLSX)", tsv: "TSV 4-col", caserow: "Case row (XLSX)", json: "JSON" }[f]}</button></a>`).join(" ");
  body.innerHTML = `<div class="grid2"><div class="panel"><h3 style="margin-top:0">${t("exp_title")}</h3>
      <p><b>${t("exp_reviewed")}</b></p><div class="row">${btns(false)}</div>
      <p style="margin-top:16px"><b>${t("exp_unrev")}</b></p><div class="callout warn small">${LANG === "zh" ? "未复核的建议会标为 UNREVIEWED（文件名、说明列和黄色底色）。" : "Unreviewed suggestions are marked UNREVIEWED (file name, explanation column, yellow fill)."}</div><div class="row">${btns(true)}</div>
      <p class="small muted">${LANG === "zh" ? "导出保留全部字段、原顺序和真正的空白；不会修改原始工作簿。多选编码以文本写入，避免 Excel 把“1, 3”自动变成日期。" : "Exports keep all fields in workbook order with genuine blanks; the original workbook is never modified. Multi-codes are written as text so Excel cannot turn '1, 3' into a date."}</p></div>
    <div class="panel"><h3 style="margin-top:0">${t("usage")}</h3><div class="kv">
      <div>Model cost</div><div>${money(u.totals.model_usd)}</div><div>Tokens in / out</div><div>${u.totals.input_tokens.toLocaleString()} / ${u.totals.output_tokens.toLocaleString()}</div>
      <div>Search queries billed</div><div>${u.totals.search_queries_billed}</div><div>Search cost</div><div>${u.totals.search_price_unknown ? (LANG === "zh" ? "未知（未填写单价）" : "unknown (price not configured)") : money(u.totals.search_usd)}</div></div>
      <h3>${t("runs")}</h3>${u.runs.map((r) => `<div class="small">run ${r.id} · ${esc(r.mode)} · ${esc(r.model || "")} · schema v${r.schema_version_id} · ${fmtTime(r.created_at)}</div>`).join("") || t("none")}
      <div class="row" style="margin-top:10px"><button id="reBtn">${t("recode")}</button></div></div></div>`;
  $("#reBtn").onclick = (ev) => startRecode(c.id, null, ev.currentTarget);
}

// ------------------------------------------------------------------ schema
async function renderSchema() {
  const vers = await api("GET", "/api/schemas");
  const act = vers.find((v) => v.active) || vers[0];
  const s = act ? await api("GET", `/api/schemas/${act.id}`) : null;
  let issuesOnly = false;
  app.innerHTML = `<h1>${t("schema_title")}</h1><p class="sub">${t("schema_sub")}</p>
    <div class="grid2"><div class="panel"><h3 style="margin-top:0">${t("versions")}</h3>${vers.map((v) => `<div class="row small" style="margin:4px 0">${v.active ? `<span class="badge ok">${t("active")}</span>` : `<button class="small" data-act="${v.id}">${t("activate")}</button>`}
      <b>v${v.id}</b> ${esc(v.label)} <span class="muted">${fmtTime(v.created_at)} ${esc(v.change_note || "")}</span></div>`).join("")}</div>
    <div class="panel"><h3 style="margin-top:0">${t("upload_schema")}</h3><label>${t("codebook_file")}</label><input type="file" id="cbF" accept=".docx,.txt,.md">
      <label>${t("workbook_file")}</label><input type="file" id="wbF" accept=".xlsx"><label><input type="checkbox" id="actF" style="width:auto" checked> ${t("activate")}</label>
      <button class="primary" id="upBtn" style="margin-top:8px">${t("upload_schema")}</button></div></div>
    ${s ? `<div class="panel" style="margin-top:12px"><div class="row"><h3 style="margin:0">${t("mapping")} — ${esc(s.label)}</h3><span class="spacer"></span>
      <span class="small">${s.stats.n_fields} fields · ${s.stats.n_mapped} mapped · ${s.stats.n_rule_missing} rule missing · ${s.stats.n_with_issues} with issues${s.codebook_only?.length ? ` · codebook-only: ${esc(s.codebook_only.join(", "))}` : ""}</span>
      <label style="margin:0 0 0 10px"><input type="checkbox" id="issOnly" style="width:auto"> ${t("issues_only")}</label></div>
      <div style="max-height:65vh;overflow:auto;margin-top:8px"><table><thead><tr><th>#</th><th>Workbook header</th><th>Mapping</th><th>Type</th><th>Class</th><th>Codes</th><th>Issues</th><th></th></tr></thead><tbody id="mapRows"></tbody></table></div></div>` : ""}`;
  $$("[data-act]").forEach((b) => (b.onclick = async () => { await api("POST", `/api/schemas/${b.dataset.act}/activate`); renderSchema(); }));
  $("#upBtn").onclick = async () => {
    const cb = $("#cbF").files[0], wb = $("#wbF").files[0];
    if (!cb || !wb) return toast("codebook + workbook", true);
    try { const r = await api("POST", "/api/schemas", { codebook: { filename: cb.name, data: await fileToB64(cb) }, workbook: { filename: wb.name, data: await fileToB64(wb) }, activate: $("#actF").checked });
      toast(`v${r.id}: ${r.stats.n_fields} fields, ${r.stats.n_with_issues} with issues`); renderSchema(); } catch (e) { toast(e.message, true); }
  };
  if (!s) return;
  const draw = () => {
    $("#mapRows").innerHTML = s.fields.filter((f) => !issuesOnly || f.issues.length).map((f) => `<tr><td class="small">${f.position}</td><td class="mono small">${f.raw_header ? varName(f.raw_header) : "(blank)"}</td>
      <td><span class="badge ${f.mapping === "exact" ? "ok" : f.mapping === "none" ? "bad" : "warn"}">${esc(f.mapping)}</span><div class="small muted">${varName(f.codebook_name || "")}</div></td>
      <td class="small">${esc(f.type)}${f.multi ? " · multi" : ""}${f.missing_codes?.length ? " · " + esc(f.missing_codes.join(",")) : ""}</td><td class="small">${esc(f.field_class)}</td>
      <td class="small">${f.codes.map((c) => esc(c.code)).join(", ")}</td><td class="small">${f.issues.map((i) => `<div>• ${esc(i)}</div>`).join("")}</td>
      <td class="actions"><button class="small" data-edit="${esc(f.name)}">${t("edit_rule")}</button></td></tr>`).join("");
    $$("[data-edit]").forEach((b) => (b.onclick = () => editRule(s, s.fields.find((f) => f.name === b.dataset.edit))));
  };
  $("#issOnly").onchange = (e) => { issuesOnly = e.target.checked; draw(); };
  draw();
}
function editRule(s, f) {
  $("#modalRoot").innerHTML = `<div class="modal-bg"><div class="modal"><header><b class="mono">${esc(f.name)}</b><span class="spacer"></span><button id="mClose">${t("close")}</button></header><div class="body">
    <div class="callout info small">${LANG === "zh" ? "修改会生成新的规则版本（旧版本保留），并设为当前版本。已完成的分析记录其使用的版本。" : "Saving creates a new schema version (old versions are kept) and activates it. Past runs record the version they used."}</div>
    <label>Definition</label><textarea id="rDef">${esc(f.definition || "")}</textarea>
    <div class="grid3"><div><label>Type</label><select id="rType">${["categorical", "open_list", "numeric", "date", "text"].map((x) => `<option ${x === f.type ? "selected" : ""}>${x}</option>`).join("")}</select></div>
    <div><label>Multi-select</label><select id="rMulti"><option value="0">no</option><option value="1" ${f.multi ? "selected" : ""}>yes</option></select></div>
    <div><label>Class</label><select id="rClass">${["sourced", "judgment", "derived", "admin", "analyst_note", "unmapped"].map((x) => `<option ${x === f.field_class ? "selected" : ""}>${x}</option>`).join("")}</select></div></div>
    <label>Codes (one per line: code = label)</label><textarea id="rCodes" style="min-height:120px">${esc(f.codes.map((c) => `${c.code} = ${c.label}`).join("\n"))}</textarea>
    <label>Special missing values for this variable (comma-separated, e.g. -9; empty = none)</label><input id="rMiss" value="${esc((f.missing_codes || []).join(", "))}">
    ${f.issues.length ? `<label>Mark issues as resolved</label>${f.issues.map((i, k) => `<label style="display:flex;gap:6px;color:var(--ink)"><input type="checkbox" class="rIss" data-k="${k}" style="width:auto">${esc(i)}</label>`).join("")}` : ""}
    <label>${t("change_note")} *</label><input id="rNote" placeholder="e.g. PI confirmed FAILURE_TYPE allows secondary codes (meeting 2026-10-02)">
    <div class="row" style="margin-top:10px"><button class="primary" id="rSave">${t("save")}</button></div></div></div></div>`;
  $("#mClose").onclick = () => ($("#modalRoot").innerHTML = "");
  $("#rSave").onclick = async () => {
    if (!$("#rNote").value.trim()) return toast(t("change_note"), true);
    const codes = $("#rCodes").value.split("\n").map((l) => l.trim()).filter(Boolean).map((l) => { const i = l.indexOf("="); return i > 0 ? { code: l.slice(0, i).trim(), label: l.slice(i + 1).trim() } : { code: l, label: "" }; });
    const resolve = $$(".rIss").filter((x) => x.checked).map((x) => f.issues[+x.dataset.k]);
    try {
      await api("PUT", `/api/schemas/${s.id}/fields/${encodeURIComponent(f.name)}`, { definition: $("#rDef").value, type: $("#rType").value, multi: $("#rMulti").value === "1",
        field_class: $("#rClass").value, codes, missing_codes: $("#rMiss").value.split(",").map((x) => x.trim()).filter(Boolean), resolve_issues: resolve, change_note: $("#rNote").value });
      $("#modalRoot").innerHTML = ""; toast(t("saved")); renderSchema();
    } catch (e) { toast(e.message, true); }
  };
}

// ------------------------------------------------------------------ settings
// D-098 (owner 2026-12-09 "去掉花费列吧，在设置里面单独设置花费列查看"): spending is shown here, not in the case lists
async function spendingPanel() {
  const box = $("#spendBox");
  if (!box) return;
  try {
    const d = await api("GET", "/api/spending");
    const row = (c) => `<tr class="click" data-id="${c.id}"><td>${c.id}</td><td>${esc(c.name)}${c.deleted ? ` <span class="badge">${L("已删除", "deleted")}</span>` : ""}</td>
      <td class="small">${c.batch_name ? `📁 ${esc(c.batch_name)}` : `<span class="muted">${L("单个案例", "single")}</span>`}</td>
      <td class="small">${c.n_runs}</td><td>${money(c.spent_usd)}</td><td class="small muted">${money(c.budget_usd)}</td><td class="small">${c.last_run_at ? fmtTime(c.last_run_at) : ""}</td></tr>`;
    box.innerHTML = `<div class="kv"><div>${L("全部案例合计", "All cases, total")}</div><div><b>${money(d.total_usd)}</b></div>
      ${(d.batches || []).map((b) => `<div>📁 ${esc(b.name)}</div><div>${money(b.spent_usd)} <span class="small muted">(${b.n_cases} ${L("个案例", "cases")})</span></div>`).join("")}</div>
      <table style="margin-top:8px"><thead><tr><th>#</th><th>${t("c_name")}</th><th>${L("批次", "Batch")}</th><th>${L("运行次数", "Runs")}</th><th>${L("已花费", "Spent")}</th><th>${L("上限", "Cap")}</th><th>${L("最近运行", "Last run")}</th></tr></thead>
      <tbody>${(d.cases || []).map(row).join("") || `<tr><td colspan="7" class="muted">${t("none")}</td></tr>`}</tbody></table>
      <p class="small muted">${L("按花费从高到低排列；包含所有运行（搜索、事件核查、模型编码、重新编码）。上限是每个案例自己的研究预算上限。", "Highest spend first; includes every run (search, incident check, model coding, re-coding). Cap is each case's own research budget limit.")}</p>`;
    $$("#spendBox tr.click[data-id]").forEach((tr) => (tr.onclick = () => (location.hash = `#/case/${tr.dataset.id}/progress`)));
  } catch (e) { box.textContent = e.message; }
}

async function renderSettings() {
  const s = STATUS.settings, k = STATUS.secrets;
  const yn = (b) => `<span class="badge ${b ? "ok" : ""}">${b ? t("yes") : t("no")}</span>`;
  app.innerHTML = `<h1>${t("settings_title")}</h1>
  <div class="grid2"><div class="panel"><h3 style="margin-top:0">${t("keys_title")}</h3><p class="small muted">${t("keys_help")}</p>
    <div class="kv">${Object.entries(k).map(([n, v]) => `<div class="mono">${esc(n)}</div><div>${yn(v)}</div>`).join("")}</div>
    <h3>${t("services")}</h3>${serviceList()}
    <p class="small muted">Data folder: <span class="mono">${esc(STATUS.data_dir)}</span></p></div>
  <div class="panel"><h3 style="margin-top:0">${t("defaults")}</h3><div class="grid2">
    ${(() => {
      // grouping and order are display only; every field keeps its data-set key, value and options
      const sel = (n, opts) => `<div>${setLabel(n)}<select data-set="${n}">${opts.map((o) => `<option value="${o}" ${s[n] === o ? "selected" : ""}>${esc(optLabel(n, o))}</option>`).join("")}</select></div>`;
      const inp = (n) => `<div>${setLabel(n)}<input data-set="${n}" value="${esc(s[n])}"></div>`;
      const yesno = (n) => `<div>${setLabel(n)}<select data-set="${n}"><option value="true" ${s[n] ? "selected" : ""}>${t("yes")}</option><option value="false" ${!s[n] ? "selected" : ""}>${t("no")}</option></select></div>`;
      const sec = (zh, en) => `<div class="set-section">${L(zh, en)}</div>`;
      const oa = STATUS.providers && STATUS.providers.openai.configured;
      return [
        sec("网页研究", "Web research"),
        sel("search_provider", ["auto", "claude", "tavily", "brave", "searxng", "none"]),
        ...["max_search_rounds", "max_queries", "pages_per_query", "results_per_query", "max_fetch"].map(inp),
        yesno("follow_links"),
        sec("编码", "Coding"),
        `<div>${setLabel("coding_mode")}<select data-set="coding_mode"><option value="single" ${(s.coding_mode || "single") === "single" ? "selected" : ""}>${esc(modeText("single"))}</option>${availModes().map((m) => `<option value="${esc(m.mode)}" ${s.coding_mode === m.mode ? "selected" : ""}>${esc(modeText(m.mode))}</option>`).join("")}</select></div>`,
        sel("model_provider", ["auto", "anthropic", "openai", "none"]),
        inp("model_name"),
        inp("passages_per_variable"), inp("max_passages_per_call"), yesno("claude_structured_output"),
        sec("上限（每个案例）", "Limits (per case)"),
        inp("budget_usd"), inp("time_limit_minutes"), inp("max_model_attempts_per_case"), inp("max_embedding_usd_per_case"), yesno("require_approval_over_budget"),
        ...(oa ? [inp("openai_budget_usd"), inp("max_openai_attempts_per_case"),
          sec("OpenAI 请求设置", "OpenAI request settings"),
          `<div>${setLabel("openai_reasoning_effort")}<select data-set="openai_reasoning_effort">${["low", "medium", "high", "xhigh", "max"].map((o) => `<option value="${o}" ${s.openai_reasoning_effort === o ? "selected" : ""}>${o}</option>`).join("")}</select></div>`,
          inp("openai_reasoning_reserve_tokens"), inp("openai_max_output_tokens"), inp("openai_timeout_seconds")] : []),
      ].join("");
    })()}
    </div><button class="primary" id="saveSet" style="margin-top:10px">${t("save_settings")}</button>
    <p class="small muted">${LANG === "zh" ? "“每次模型请求的证据段落数”是批量大小，不是上限：证据更多时会分成更多次请求。" : "Evidence passages per model request is a batch size, not a cap: more evidence means more requests."}</p>
    <p class="small muted">${L("OpenAI 模型由服务器环境变量 OPENAI_MODEL 决定（默认 gpt-6.1-sol）。新案例使用这里的默认值；已有案例保留创建时的设置，上限可在暂停时按明确数值提高。", "The OpenAI model is set by the server's OPENAI_MODEL environment variable (default gpt-6.1-sol). New cases use these defaults; existing cases keep the settings they were created with, and their limits can be raised to explicit values when a run pauses.")}</p></div></div>
  <div class="panel" style="margin-top:12px"><h3 style="margin-top:0">${t("pricing")}</h3><p class="small muted">${LANG === "zh" ? "应用不会联网获取实时价格。请按你的账户价格修改（美元）。" : "The app never fetches live prices. Edit to match your account (USD)."}</p>
    <textarea id="priceJson" style="min-height:260px" class="mono">${esc(JSON.stringify(STATUS.pricing, null, 2))}</textarea><button id="savePrice" style="margin-top:6px">${t("save")}</button></div>
  <div class="panel" style="margin-top:14px"><h3 style="margin-top:0">${L("花费", "Spending")}</h3><div id="spendBox" class="small muted">${L("加载中…", "Loading…")}</div></div>`;
  spendingPanel();
  $("#saveSet").onclick = async () => {
    const body = {};
    $$("[data-set]").forEach((el) => { let v = el.value; if (v === "true" || v === "false") v = v === "true"; else if (!isNaN(+v) && v !== "" && !["model_name"].includes(el.dataset.set)) v = +v; body[el.dataset.set] = v; });
    try { await api("PUT", "/api/settings", body); toast(t("saved")); route(); } catch (e) { toast(e.message, true); }
  };
  $("#savePrice").onclick = async () => { try { await api("PUT", "/api/pricing", JSON.parse($("#priceJson").value)); toast(t("saved")); } catch (e) { toast(e.message, true); } };
}

applyStaticText();
route();
