"""Additive, repeatable database migrations.

Rules: never drop or rewrite existing rows; only add tables/columns. Every step checks what exists first, so running
it twice (or on every start) is safe. Old code keeps working on a migrated database because it only reads the columns
it knows.

Rollback (see DEPLOY.md, "Rolling back the OpenAI provider"): `python3 -m app.migrations rollback` moves suggestion rows
that old code would misread (OpenAI results and reviewer-mode results) into `suggestions_provider_archive`, so that the
previous version again sees only Claude/primary suggestions. Human reviews, cases, sources, passages and the usage
ledger are untouched. `python3 -m app.migrations restore` moves the archived rows back.
"""
from __future__ import annotations

import sqlite3
import sys
import time

MIGRATION_ID = "2026-10-01-openai-provider"
MIGRATION_ID_2 = "2026-10-05-independent-providers"  # D-036: equal providers, evidence snapshots, analysis versions
MIGRATION_ID_3 = "2026-10-06-evidence-status"  # D-038: provider-neutral evidence status, separate validation status
MIGRATION_ID_4 = "2026-11-13-search-only"  # D-045: source language (when declared) and the search run that found it
ADD_COLUMNS_4 = {"sources": [("language", "TEXT"), ("job_id", "INTEGER")]}
MIGRATION_ID_5 = "2026-11-30-batches"  # D-057: cases entered together as a batch
ADD_COLUMNS_5 = {"cases": [("batch_id", "INTEGER")]}
MIGRATION_ID_6 = "2026-12-01-incident-check"  # D-078: incident check label per source
ADD_COLUMNS_6 = {"sources": [("incident_label", "TEXT"), ("incident_note", "TEXT"), ("incident_quote", "TEXT"),
                             ("incident_model", "TEXT"), ("incident_checked_at", "REAL"), ("incident_hash", "TEXT")]}
MIGRATION_ID_7 = "2026-12-07-deleted-cases"  # D-096: cases moved to "Deleted cases" (restorable; nothing erased)
ADD_COLUMNS_7 = {"cases": [("deleted_at", "REAL"), ("deleted_by", "TEXT"), ("deleted_batch_id", "INTEGER")]}

ADD_COLUMNS = {
    "runs": [("provider", "TEXT"), ("role", "TEXT"), ("group_id", "TEXT"), ("coding_mode", "TEXT"),
             ("independent", "INTEGER"), ("prompt_version", "TEXT")],
    "suggestions": [("provider", "TEXT"), ("model", "TEXT"), ("role", "TEXT"), ("group_id", "TEXT"),
                    ("call_id", "INTEGER"), ("cache_status", "TEXT")],
    "usage": [("call_id", "INTEGER"), ("reasoning_tokens", "INTEGER"), ("cached_input_tokens", "INTEGER"),
              ("request_id", "TEXT")],
    "reviews": [("source_provider", "TEXT"), ("method", "TEXT")],
    # D-036 (2026-10-05). New runs record which shared evidence snapshot and analysis version they interpreted, and
    # whether the interpretation was independent. The old `role` column is kept untouched for the audit trail.
    "review_history": [("source_provider", "TEXT"), ("method", "TEXT")],
}
ADD_COLUMNS_3 = {
    # NULL on rows stored before 2026-10-06 = "not recorded" (derived/displayed at read time; never rewritten)
    "suggestions": [("evidence_status", "TEXT"), ("validation_status", "TEXT"), ("alternatives_json", "TEXT"),
                    ("missing_evidence", "TEXT")],
}
ADD_COLUMNS_2 = {
    "evidence_snapshots": [("passages_json", "TEXT")],
    "runs": [("evidence_snapshot_id", "INTEGER"), ("analysis_spec_id", "INTEGER"), ("interpretation", "TEXT")],
    "suggestions": [("evidence_snapshot_id", "INTEGER"), ("analysis_spec_id", "INTEGER"), ("interpretation", "TEXT"),
                    ("cache_source_run_id", "INTEGER"), ("generated_at", "REAL")],
    "model_calls": [("evidence_snapshot_id", "INTEGER"), ("analysis_spec_id", "INTEGER"), ("interpretation", "TEXT"),
                    ("cache_source_run_id", "INTEGER")],
    "bulk_confirmations": [("evidence_snapshot_id", "INTEGER"), ("analysis_spec_id", "INTEGER"),
                           ("claude_run_id", "INTEGER"), ("openai_run_id", "INTEGER"),
                           ("claude_cache_status", "TEXT"), ("openai_cache_status", "TEXT"),
                           ("claude_generated_at", "REAL"), ("openai_generated_at", "REAL"),
                           ("comparison_class", "TEXT"), ("differences_json", "TEXT"), ("warning_shown", "TEXT"),
                           ("acknowledged", "INTEGER"), ("claude_versions_json", "TEXT"),
                           ("openai_versions_json", "TEXT"), ("selected_json", "TEXT")],
}

NEW_TABLES = """
CREATE TABLE IF NOT EXISTS schema_migrations (id TEXT PRIMARY KEY, applied_at REAL, status TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS batches (
  id INTEGER PRIMARY KEY, name TEXT, created_at REAL, created_by TEXT, run_mode TEXT, mode TEXT,
  settings_json TEXT, n_cases INTEGER, note TEXT);
CREATE TABLE IF NOT EXISTS model_calls (
  id INTEGER PRIMARY KEY, case_id INTEGER, job_id INTEGER, run_id INTEGER, group_id TEXT, provider TEXT, model TEXT,
  role TEXT, batch_no INTEGER, n_batches INTEGER, variables_json TEXT, evidence_ids_json TEXT, evidence_hash TEXT,
  status TEXT, incomplete_reason TEXT, error TEXT, http_attempts INTEGER DEFAULT 0, request_id TEXT, response_id TEXT,
  input_tokens INTEGER, cached_input_tokens INTEGER, output_tokens INTEGER, reasoning_tokens INTEGER,
  max_output_tokens INTEGER, cost_usd REAL, cost_estimated INTEGER, cache_key TEXT, cache_status TEXT,
  settings_json TEXT, duration_s REAL, at REAL);
CREATE INDEX IF NOT EXISTS ix_calls_case ON model_calls(case_id, provider);
CREATE TABLE IF NOT EXISTS suggestions_provider_archive (
  id INTEGER PRIMARY KEY, archived_at REAL, row_json TEXT);
CREATE TABLE IF NOT EXISTS provider_controls (
  job_id INTEGER, provider TEXT, stop_requested INTEGER DEFAULT 0, requested_by TEXT, requested_at REAL,
  PRIMARY KEY (job_id, provider));
CREATE TABLE IF NOT EXISTS bulk_confirmations (
  id INTEGER PRIMARY KEY, batch_id TEXT, case_id INTEGER, variable TEXT, value TEXT,
  claude_suggestion_id INTEGER, openai_suggestion_id INTEGER, claude_model TEXT, openai_model TEXT,
  group_id TEXT, codebook_version TEXT, prompt_version TEXT, evidence_difference INTEGER,
  previous_value TEXT, reviewer TEXT, at REAL, method TEXT);
CREATE TABLE IF NOT EXISTS evidence_snapshots (
  id INTEGER PRIMARY KEY, case_id INTEGER, fingerprint TEXT, n_sources INTEGER, n_passages INTEGER, sources_json TEXT,
  codebook_version TEXT, retrieval_json TEXT, created_at REAL, passages_json TEXT, UNIQUE (case_id, fingerprint));
CREATE TABLE IF NOT EXISTS analysis_specs (
  id INTEGER PRIMARY KEY, spec_hash TEXT UNIQUE, prompt_version TEXT, rules_sha TEXT, response_schema_version TEXT,
  batching_json TEXT, codebook_version TEXT, created_at REAL);
CREATE TABLE IF NOT EXISTS retrieval_diagnostics (
  id INTEGER PRIMARY KEY, case_id INTEGER, snapshot_id INTEGER, variable TEXT, rank INTEGER, passage_id TEXT,
  source_id INTEGER, fused REAL, bm25 REAL, semantic REAL, selected INTEGER, why TEXT, created_at REAL);
CREATE INDEX IF NOT EXISTS ix_rdiag ON retrieval_diagnostics(case_id, snapshot_id, variable);
CREATE TABLE IF NOT EXISTS limit_changes (
  id INTEGER PRIMARY KEY, case_id INTEGER, job_id INTEGER, key TEXT, old_value TEXT, new_value TEXT,
  changed_by TEXT, reason TEXT, at REAL);
"""


def _cols(c: sqlite3.Connection, table: str) -> set[str]:
    return {r[1] for r in c.execute(f"PRAGMA table_info({table})").fetchall()}


def migrate(c: sqlite3.Connection) -> list[str]:
    """Apply the additive migration. Returns the list of changes made (empty when already applied)."""
    done = []
    c.executescript(NEW_TABLES)
    for table, cols in ADD_COLUMNS.items():
        have = _cols(c, table)
        for name, typ in cols:
            if name not in have:
                c.execute(f"ALTER TABLE {table} ADD COLUMN {name} {typ}")
                done.append(f"{table}.{name}")
    c.execute("CREATE INDEX IF NOT EXISTS ix_sugg_provider ON suggestions(case_id, variable, provider)")
    n1 = len(done)
    for table, cols in ADD_COLUMNS_2.items():
        have = _cols(c, table)
        for name, typ in cols:
            if name not in have:
                c.execute(f"ALTER TABLE {table} ADD COLUMN {name} {typ}")
                done.append(f"{table}.{name}")
    n2 = len(done)
    for table, cols in ADD_COLUMNS_3.items():
        have = _cols(c, table)
        for name, typ in cols:
            if name not in have:
                c.execute(f"ALTER TABLE {table} ADD COLUMN {name} {typ}")
                done.append(f"{table}.{name}")
    n3 = len(done)
    for table, cols in ADD_COLUMNS_4.items():
        have = _cols(c, table)
        for name, typ in cols:
            if name not in have:
                c.execute(f"ALTER TABLE {table} ADD COLUMN {name} {typ}")
                done.append(f"{table}.{name}")
    n4 = len(done)
    for table, cols in ADD_COLUMNS_5.items():
        have = _cols(c, table)
        for name, typ in cols:
            if name not in have:
                c.execute(f"ALTER TABLE {table} ADD COLUMN {name} {typ}")
                done.append(f"{table}.{name}")
    n5 = len(done)
    for table, cols in ADD_COLUMNS_6.items():
        have = _cols(c, table)
        for name, typ in cols:
            if name not in have:
                c.execute(f"ALTER TABLE {table} ADD COLUMN {name} {typ}")
                done.append(f"{table}.{name}")
    n6 = len(done)
    for table, cols in ADD_COLUMNS_7.items():
        have = _cols(c, table)
        for name, typ in cols:
            if name not in have:
                c.execute(f"ALTER TABLE {table} ADD COLUMN {name} {typ}")
                done.append(f"{table}.{name}")
    for mid, n in ((MIGRATION_ID, n1), (MIGRATION_ID_2, n2 - n1), (MIGRATION_ID_3, n3 - n2), (MIGRATION_ID_4, n4 - n3),
                   (MIGRATION_ID_5, n5 - n4), (MIGRATION_ID_6, n6 - n5), (MIGRATION_ID_7, len(done) - n6)):
        row = c.execute("SELECT status FROM schema_migrations WHERE id=?", (mid,)).fetchone()
        if not row:
            c.execute("INSERT INTO schema_migrations (id, applied_at, status, note) VALUES (?,?,?,?)",
                      (mid, time.time(), "applied", f"added {n} column(s)"))
        elif row[0] != "applied":
            c.execute("UPDATE schema_migrations SET status='applied', applied_at=? WHERE id=?", (time.time(), mid))
    c.commit()
    return done


def _old_code_would_misread(row: dict) -> bool:
    """Rows the pre-OpenAI version must not see: it treats the newest suggestion per variable as THE suggestion."""
    prov, role = row.get("provider"), row.get("role")
    if role == "reviewer":
        return True
    return prov is not None and prov not in ("anthropic", "system")


def rollback(c: sqlite3.Connection) -> int:
    """Archive (not delete) suggestion rows the previous version would misread. Returns rows archived."""
    import json
    c.row_factory = sqlite3.Row
    if "provider" not in _cols(c, "suggestions"):
        return 0
    rows = [dict(r) for r in c.execute("SELECT * FROM suggestions").fetchall()]
    moved = 0
    for r in rows:
        if _old_code_would_misread(r):
            c.execute("INSERT INTO suggestions_provider_archive (id, archived_at, row_json) VALUES (?,?,?)",
                      (r["id"], time.time(), json.dumps(r)))
            c.execute("DELETE FROM suggestions WHERE id=?", (r["id"],))
            moved += 1
    c.execute("INSERT OR REPLACE INTO schema_migrations (id, applied_at, status, note) VALUES (?,?,?,?)",
              (MIGRATION_ID, time.time(), "rolled_back", f"archived {moved} suggestion row(s)"))
    c.commit()
    return moved


def restore(c: sqlite3.Connection) -> int:
    """Move archived rows back into `suggestions` (after re-deploying the OpenAI-capable version)."""
    import json
    migrate(c)
    n = 0
    for rid, js in c.execute("SELECT id, row_json FROM suggestions_provider_archive").fetchall():
        r = json.loads(js)
        cols = [k for k in r if k in _cols(c, "suggestions")]
        c.execute(f"INSERT OR IGNORE INTO suggestions ({','.join(cols)}) VALUES ({','.join('?' for _ in cols)})",
                  tuple(r[k] for k in cols))
        c.execute("DELETE FROM suggestions_provider_archive WHERE id=?", (rid,))
        n += 1
    c.commit()
    return n


if __name__ == "__main__":
    from .config import DB_PATH
    cmd = sys.argv[1] if len(sys.argv) > 1 else "migrate"
    con = sqlite3.connect(str(DB_PATH))
    if cmd == "migrate":
        print("changes:", migrate(con) or "none (already applied)")
    elif cmd == "rollback":
        print("archived suggestion rows:", rollback(con))
    elif cmd == "restore":
        print("restored suggestion rows:", restore(con))
    else:
        sys.exit("usage: python3 -m app.migrations [migrate|rollback|restore]")
