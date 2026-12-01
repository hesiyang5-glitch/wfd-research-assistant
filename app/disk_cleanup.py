"""Disk report and clean-up for the server's data disk (D-077). Run in the Render Shell:

    python3 -m app.disk_cleanup                       # report only (changes nothing)
    python3 -m app.disk_cleanup --delete-downloads --yes   # delete raw downloaded pages/PDFs (keeps upload_* files)
    python3 -m app.disk_cleanup --compact-embeddings --yes # rewrite cached embedding vectors in the compact format
    python3 -m app.disk_cleanup --vacuum --yes             # give freed database space back to the disk

Nothing is changed without --yes. Downloaded raw files are never read again by the app (their text and passages are in
the database); uploaded files (upload_*) are always kept. Compacting changes only the storage format of cached vectors
(float32 instead of a JSON list); results are not changed. VACUUM needs free disk space about the size of the database
and blocks the database while it runs: pause the queue first. Refuses while a job is running unless --force.
"""
from __future__ import annotations

import argparse
import os
import shutil
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def human(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def report(data: Path, db_path: Path) -> dict:
    files = data / "files"
    downloads = [p for p in files.glob("*") if p.is_file() and not p.name.startswith("upload_")]
    uploads = [p for p in files.glob("upload_*") if p.is_file()]
    du = shutil.disk_usage(data)
    r = {"downloads": downloads, "uploads": uploads}
    print(f"disk {data}: size {human(du.total)}, used {human(du.used)}, free {human(du.free)}")
    print(f"database {db_path.name}: {human(db_path.stat().st_size) if db_path.exists() else 'missing'}")
    print(f"downloaded raw files: {len(downloads)} files, {human(sum(p.stat().st_size for p in downloads))} (not read again by the app)")
    print(f"uploaded files (kept): {len(uploads)} files, {human(sum(p.stat().st_size for p in uploads))}")
    c = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    for t, col in (("cache", "value"), ("passages", "text"), ("search_results", "snippet"), ("job_log", "message"),
                   ("suggestions", "raw_json"), ("retrieval_diagnostics", "why")):
        try:
            n, b = c.execute(f"SELECT COUNT(*), COALESCE(SUM(LENGTH({col})),0) FROM {t}").fetchone()
            print(f"  table {t:22} rows {n:>9}  ~{human(b)}")
        except sqlite3.Error:
            pass
    for k, n, b in c.execute("SELECT substr(key,1,instr(key,':')), COUNT(*), SUM(LENGTH(value)) FROM cache "
                             "GROUP BY 1 ORDER BY 3 DESC LIMIT 6"):
        print(f"  cache {k or '(no prefix)':14} rows {n:>9}  ~{human(b or 0)}")
    n_json = c.execute("SELECT COUNT(*) FROM cache WHERE key LIKE 'emb%' AND value LIKE '[%'").fetchone()[0]
    print(f"  embedding vectors still in the old (large) format: {n_json}")
    free_pages = c.execute("PRAGMA freelist_count").fetchone()[0] * c.execute("PRAGMA page_size").fetchone()[0]
    print(f"  free space inside the database (reused before the file grows; VACUUM returns it to the disk): {human(free_pages)}")
    c.close()
    return r


def main(argv=None) -> int:
    from app.config import DATA_DIR, DB_PATH
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--delete-downloads", action="store_true")
    ap.add_argument("--compact-embeddings", action="store_true")
    ap.add_argument("--vacuum", action="store_true")
    ap.add_argument("--yes", action="store_true", help="actually make the changes (otherwise report only)")
    ap.add_argument("--force", action="store_true", help="run even while a job is running")
    a = ap.parse_args(argv)
    r = report(Path(DATA_DIR), Path(DB_PATH))
    actions = a.delete_downloads or a.compact_embeddings or a.vacuum
    if not actions:
        return 0
    if not a.yes:
        print("\nNothing changed: add --yes to make these changes.")
        return 0
    c = sqlite3.connect(str(DB_PATH), timeout=60)
    running = c.execute("SELECT COUNT(*) FROM jobs WHERE status='running'").fetchone()[0]
    if running and not a.force:
        print(f"\n{running} job(s) running: pause the queue first (or add --force). Nothing changed.")
        return 2
    if a.delete_downloads:
        n = b = 0
        for p in r["downloads"]:
            try:
                size = p.stat().st_size
                p.unlink()
                n += 1
                b += size
            except OSError as e:
                print(f"  could not delete {p.name}: {e}")
        print(f"\ndeleted {n} downloaded raw files, {human(b)} freed (uploads kept: {len(r['uploads'])})")
    if a.compact_embeddings:
        import json
        from app.llm.embeddings import pack_vector
        done = 0
        while True:
            rows = c.execute("SELECT key, value FROM cache WHERE key LIKE 'emb%' AND value LIKE '[%' LIMIT 500").fetchall()
            if not rows:
                break
            for k, v in rows:
                c.execute("UPDATE cache SET value=? WHERE key=?", (json.dumps(pack_vector(json.loads(v))), k))
            c.commit()
            done += len(rows)
        print(f"\ncompacted {done} cached embedding vectors (same values, float32 storage)")
    if a.vacuum:
        size = Path(DB_PATH).stat().st_size
        free = shutil.disk_usage(DATA_DIR).free
        if free < size * 1.1:
            print(f"\nVACUUM skipped: needs about {human(size)} free, only {human(free)} free. Nothing lost; the freed space "
                  f"inside the database is still reused for new data.")
        else:
            t0 = time.time()
            c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            c.execute("VACUUM")
            print(f"\nVACUUM done in {time.time() - t0:.0f} s: database now {human(Path(DB_PATH).stat().st_size)}")
    c.close()
    du = shutil.disk_usage(DATA_DIR)
    print(f"disk now: used {human(du.used)}, free {human(du.free)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
